"""API, multi-motif drill-down parity, non-catalog fallback & scale tests for Study Hub."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

import chess
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.engine.health import EngineHealthResult
from app.main import create_app
from app.models import (
    DEFAULT_LOCAL_USER_NAME,
    DEFAULT_LOCAL_USER_SLUG,
    Game,
    GameAnalysisSummary,
    GameErrorPattern,
    GamePly,
    LinkedAccount,
    User,
)


def _seed_user_account(db: Session) -> tuple[User, LinkedAccount]:
    user = db.scalar(select(User).where(User.slug == DEFAULT_LOCAL_USER_SLUG))
    if user is None:
        user = User(slug=DEFAULT_LOCAL_USER_SLUG, display_name=DEFAULT_LOCAL_USER_NAME)
        db.add(user)
        db.flush()
    acc = LinkedAccount(
        user_id=user.id,
        platform="chesscom",
        normalized_username="studyplayer",
        display_username="StudyPlayer",
    )
    db.add(acc)
    db.commit()
    db.refresh(user)
    db.refresh(acc)
    return user, acc


def _add_game_with_plies(
    db: Session,
    *,
    user_id: int,
    account_id: int,
    ext_id: str,
    played_at: datetime,
    opening_family_key: str,
    opening_name: str,
    eco_code: str = "C50",
    player_color: str = "white",
    player_rating: int = 1500,
    rated: bool = True,
    san_moves: list[str] | None = None,
    analyzed: bool = False,
    patterns: list[tuple[str, str, int]] | None = None,
    endgame_entry_type: str = "Non-endgame",
) -> Game:
    g = Game(
        user_id=user_id,
        linked_account_id=account_id,
        platform="chesscom",
        external_game_id=ext_id,
        external_url=f"https://www.chess.com/game/live/{ext_id}",
        played_at=played_at,
        time_class="rapid",
        time_control="600",
        rated=rated,
        rules="chess",
        player_color=player_color,
        white_username="StudyPlayer" if player_color == "white" else "Opp",
        white_rating=player_rating if player_color == "white" else 1500,
        black_username="Opp" if player_color == "white" else "StudyPlayer",
        black_rating=1500 if player_color == "white" else player_rating,
        player_result="win",
        termination="resigned",
        eco_code=eco_code,
        opening_name=opening_name,
        opening_family_key=opening_family_key,
        ply_count=len(san_moves) if san_moves else 20,
        pgn="",
        analysis_status="analyzed" if analyzed else "pending",
    )
    db.add(g)
    db.flush()

    if san_moves:
        b = chess.Board()
        for idx, san in enumerate(san_moves, start=1):
            mv = b.parse_san(san)
            side = "white" if b.turn == chess.WHITE else "black"
            b.push(mv)
            db.add(
                GamePly(
                    game_id=g.id,
                    ply_number=idx,
                    side_to_move=side,
                    san=san,
                    uci=mv.uci(),
                    fen=b.fen(),
                    phase="opening",
                )
            )

    if analyzed:
        db.add(
            GameAnalysisSummary(
                game_id=g.id,
                engine_name="Stockfish 17.1",
                analysis_depth=14,
                multipv_count=3,
                analyzed_at=played_at + timedelta(minutes=2),
                player_accuracy=76.0,
                endgame_entry_type=endgame_entry_type,
                endgame_final_type=endgame_entry_type,
                patterns_version=3,
            )
        )
        for kind, key, ply_no in patterns or []:
            db.add(
                GameErrorPattern(
                    game_id=g.id,
                    user_id=user_id,
                    linked_account_id=account_id,
                    ply_number=ply_no,
                    pattern_kind=kind,
                    pattern_key=key,
                    phase="middlegame",
                    classification="mistake",
                    win_prob_loss=14.0,
                )
            )
    return g


def test_study_hub_guides_opening_fallback_and_multi_motif_parity(
    valid_settings: Settings,
    session_factory: sessionmaker[Session],
    healthy_engine_probe: EngineHealthResult,
) -> None:
    """Verify Study Hub, P0-5 multi-motif single-filter parity, and P1-3 non-catalog fallback."""
    base = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    with session_factory() as db:
        user, acc = _seed_user_account(db)

        # Seed 3 games with traded_down_when_behind AND 1 game with avoided_simplification_ahead
        # (both map to multi-motif guide `trade-discipline`). P0-5 requires selecting the single
        # highest-count filter (traded_down_when_behind -> 3 games, NOT union 4!).
        for i in range(3):
            _add_game_with_plies(
                db,
                user_id=user.id,
                account_id=acc.id,
                ext_id=f"td-{i}",
                played_at=base + timedelta(hours=i),
                opening_family_key="italian-game",
                opening_name="Italian Game",
                player_rating=1520,
                rated=(i != 2),  # include 1 unrated analyzed game -> rated=None must count all 3!
                analyzed=True,
                patterns=[("strategic_motif", "traded_down_when_behind", 15)],
            )
        _add_game_with_plies(
            db,
            user_id=user.id,
            account_id=acc.id,
            ext_id="as-1",
            played_at=base + timedelta(hours=10),
            opening_family_key="polish-opening",
            opening_name="Polish Opening",
            eco_code="A00",
            player_rating=1520,
            san_moves=["b4", "e5", "Bb2", "Bxb4", "Bxe5", "Nf6"],
            analyzed=True,
            patterns=[("strategic_motif", "avoided_simplification_when_ahead", 19)],
        )
        db.commit()

    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
    )
    with TestClient(app) as client:
        # 1. Study Hub returns all 18 guides (6+6+6) + 34 curated openings + played openings
        hub_res = client.get("/api/study/guides")
        assert hub_res.status_code == 200
        hub = hub_res.json()
        assert len(hub["tactics_checkmates"]) == 6
        assert len(hub["middlegame"]) == 6
        assert len(hub["endgame"]) == 6
        assert len(hub["curated_openings"]) == 34
        assert hub["profile"]["active_band"] == "club"
        assert len(hub["recommended"]) >= 4

        # Category filter returns exact 6 tactics_checkmates guides (and empty other buckets)
        tac_res = client.get("/api/study/guides?category=tactics_checkmates")
        assert tac_res.status_code == 200
        tac_hub = tac_res.json()
        assert len(tac_hub["tactics_checkmates"]) == 6
        assert len(tac_hub["middlegame"]) == 0
        assert len(tac_hub["endgame"]) == 0

        # 2. P0-5 multi-motif single-filter parity on `trade-discipline`
        td_res = client.get("/api/study/guides/trade-discipline")
        assert td_res.status_code == 200
        td = td_res.json()
        assert td["matching_games_count"] == 3
        assert td["drilldown"]["expected_count"] == 3
        assert td["drilldown"]["strategic_motif"] == "traded_down_when_behind"
        assert td["drilldown"]["rated"] is None
        assert td["drilldown"]["analyzed_only"] is True

        # Verify 100% parity with GET /api/games
        games_res = client.get(
            "/api/games?strategic_motif=traded_down_when_behind&analyzed_only=true"
        )
        assert games_res.status_code == 200
        assert games_res.json()["total"] == td["matching_games_count"] == 3

        # 3. Unknown guide slug -> 404
        assert client.get("/api/study/guides/does-not-exist").status_code == 404

        # 4. Curated opening detail returns 3-4 responses + player archive stats
        it_res = client.get("/api/study/openings/italian-game?color=white")
        assert it_res.status_code == 200
        it = it_res.json()
        assert it["is_curated"] is True
        assert 3 <= len(it["responses"]) <= 4
        assert it["player_stats"]["as_white"]["total_games"] == 3
        assert it["player_stats"]["as_white"]["drilldown"]["opening_family"] == "italian-game"

        # 5. Non-catalog played opening (`polish-opening`) synthesizes graceful fallback (no 404!)
        pol_res = client.get("/api/study/openings/polish-opening?color=white")
        assert pol_res.status_code == 200
        pol = pol_res.json()
        assert pol["is_curated"] is False
        assert pol["name"] == "Polish Opening"
        assert len(pol["responses"]) == 1
        assert pol["responses"][0]["san_moves"][:4] == ["b4", "e5", "Bb2", "Bxb4"]

        # 6. Unplayed non-catalog slug still returns clean 200 fallback, malformed returns 422
        unp_res = client.get("/api/study/openings/grob-attack")
        assert unp_res.status_code == 200
        assert unp_res.json()["is_curated"] is False
        assert client.get("/api/study/openings/INVALID_SLUG!!").status_code == 422


def test_study_hub_latency_at_5000_games(
    valid_settings: Settings,
    session_factory: sessionmaker[Session],
    healthy_engine_probe: EngineHealthResult,
) -> None:
    """Study Hub & bounded non-catalog fallback stay well under 1.0s at 5,000 games."""
    base = datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    with session_factory() as db:
        user, acc = _seed_user_account(db)
        rows = [
            Game(
                user_id=user.id,
                linked_account_id=acc.id,
                platform="chesscom",
                external_game_id=f"scale-{i}",
                external_url=f"https://www.chess.com/game/live/scale-{i}",
                played_at=base + timedelta(minutes=i * 10),
                time_class="rapid" if i % 2 == 0 else "blitz",
                time_control="600",
                rated=True,
                rules="chess",
                player_color="white" if i % 2 == 0 else "black",
                white_username="StudyPlayer" if i % 2 == 0 else "Opp",
                white_rating=1550,
                black_username="Opp" if i % 2 == 0 else "StudyPlayer",
                black_rating=1550,
                player_result="win" if i % 3 == 0 else "loss",
                termination="resigned",
                eco_code="C50",
                opening_name="Italian Game" if i % 5 != 0 else "Rare Gambit",
                opening_family_key="italian-game" if i % 5 != 0 else "rare-gambit",
                ply_count=20,
                pgn="",
                analysis_status="pending",
            )
            for i in range(5000)
        ]
        db.bulk_save_objects(rows)
        db.commit()

    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
    )
    with TestClient(app) as client:
        t0 = time.perf_counter()
        res1 = client.get("/api/study/guides")
        dt1 = time.perf_counter() - t0
        assert res1.status_code == 200
        assert dt1 < 1.0, f"/api/study/guides took {dt1:.3f}s"

        t1 = time.perf_counter()
        res2 = client.get("/api/study/openings/rare-gambit")
        dt2 = time.perf_counter() - t1
        assert res2.status_code == 200
        assert dt2 < 1.0, f"/api/study/openings/rare-gambit took {dt2:.3f}s"


def test_study_hub_adapts_over_time_at_constant_rating(
    valid_settings: Settings,
    session_factory: sessionmaker[Session],
    healthy_engine_probe: EngineHealthResult,
) -> None:
    """Study recommendations and played openings adapt to recent 50 games even at constant Elo."""
    base = datetime(2025, 6, 1, 10, 0, tzinfo=UTC)
    with session_factory() as db:
        user, acc = _seed_user_account(db)

        # 60 older games: all London System, 40 with weakened_castled_king
        for i in range(60):
            g = Game(
                user_id=user.id,
                linked_account_id=acc.id,
                platform="chesscom",
                external_game_id=f"old-{i}",
                external_url=f"https://www.chess.com/game/live/old-{i}",
                played_at=base + timedelta(hours=i),
                time_class="rapid",
                time_control="600",
                rated=True,
                rules="chess",
                player_color="white",
                white_username="StudyPlayer",
                white_rating=1550,
                black_username="Opp",
                black_rating=1550,
                player_result="win" if i % 2 == 0 else "loss",
                termination="resigned",
                eco_code="D02",
                opening_name="London System",
                opening_family_key="london-system",
                ply_count=30,
                pgn="",
                analysis_status="analyzed",
            )
            db.add(g)
            db.flush()
            db.add(
                GameAnalysisSummary(
                    game_id=g.id,
                    engine_name="Stockfish 17.1",
                    analysis_depth=14,
                    multipv_count=3,
                    player_accuracy=76.0,
                    patterns_version=3,
                )
            )
            if i < 40:
                db.add(
                    GameErrorPattern(
                        user_id=user.id,
                        linked_account_id=acc.id,
                        game_id=g.id,
                        ply_number=19,
                        pattern_kind="strategic_motif",
                        pattern_key="weakened_castled_king",
                        phase="middlegame",
                        win_prob_loss=16.0,
                        classification="mistake",
                    )
                )

        # 50 recent games at the EXACT SAME 1550 rating:
        # - 0 weakened_castled_king (cured!)
        # - 9 gave_up_bishop_pair_open (active new leak!)
        # - 12 Queen's Gambit + 38 Italian Game (0 London in recent 50!)
        recent_base = base + timedelta(days=60)
        for i in range(50):
            is_qg = i < 12
            g = Game(
                user_id=user.id,
                linked_account_id=acc.id,
                platform="chesscom",
                external_game_id=f"recent-{i}",
                external_url=f"https://www.chess.com/game/live/recent-{i}",
                played_at=recent_base + timedelta(hours=i),
                time_class="rapid",
                time_control="600",
                rated=True,
                rules="chess",
                player_color="white",
                white_username="StudyPlayer",
                white_rating=1550,
                black_username="Opp",
                black_rating=1550,
                player_result="win" if i % 2 == 0 else "loss",
                termination="resigned",
                eco_code="D30" if is_qg else "C50",
                opening_name="Queen's Gambit Declined" if is_qg else "Italian Game",
                opening_family_key="queens-gambit" if is_qg else "italian-game",
                ply_count=30,
                pgn="",
                analysis_status="analyzed",
            )
            db.add(g)
            db.flush()
            db.add(
                GameAnalysisSummary(
                    game_id=g.id,
                    engine_name="Stockfish 17.1",
                    analysis_depth=14,
                    multipv_count=3,
                    player_accuracy=78.0,
                    patterns_version=3,
                )
            )
            # Broad generic error_nature in every recent game must NOT drown out specific leaks!
            db.add(
                GameErrorPattern(
                    user_id=user.id,
                    linked_account_id=acc.id,
                    game_id=g.id,
                    ply_number=17,
                    pattern_kind="error_nature",
                    pattern_key="quiet_positional_leak",
                    phase="middlegame",
                    win_prob_loss=12.0,
                    classification="mistake",
                )
            )
            if i < 9:
                db.add(
                    GameErrorPattern(
                        user_id=user.id,
                        linked_account_id=acc.id,
                        game_id=g.id,
                        ply_number=21,
                        pattern_kind="strategic_motif",
                        pattern_key="gave_up_bishop_pair_open",
                        phase="middlegame",
                        win_prob_loss=15.0,
                        classification="mistake",
                    )
                )
        db.commit()

    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
    )
    with TestClient(app) as client:
        res = client.get("/api/study/guides")
        assert res.status_code == 200
        body = res.json()

        assert body["profile"]["active_band"] == "club"
        assert body["recent_window_games"] == 50

        # Active specific recent leak (bishop-pair-open-positions: 9 recent) outranks BOTH
        # generic error_nature fallbacks (position-evaluation-5-factors: 50 recent) AND cured
        # lifetime leaks (castled-king-shield-flank-attacks: 0 recent, 40 all-time)!
        mg_slugs = [g["slug"] for g in body["middlegame"]]
        assert mg_slugs.index("bishop-pair-open-positions") < mg_slugs.index(
            "position-evaluation-5-factors"
        )
        assert mg_slugs.index("position-evaluation-5-factors") < mg_slugs.index(
            "castled-king-shield-flank-attacks"
        )

        by_slug = {g["slug"]: g for g in body["middlegame"]}
        assert by_slug["bishop-pair-open-positions"]["recent_matching_games"] == 9
        assert (
            by_slug["bishop-pair-open-positions"]["recommendation_reason"]
            == "9 of your last 50 games"
        )
        assert by_slug["castled-king-shield-flank-attacks"]["recent_matching_games"] == 0
        assert by_slug["castled-king-shield-flank-attacks"]["matching_games_count"] == 40
        assert (
            by_slug["castled-king-shield-flank-attacks"]["recommendation_reason"]
            == "0 in last 50 · 40 all-time"
        )

        # Played openings sorted by recent activity first (Italian 38, QGD 12 ahead of London 0!)
        op_keys = [o["family_key"] for o in body["played_openings"]]
        assert op_keys[:3] == ["italian-game", "queens-gambit-declined", "london-system"]
        assert body["played_openings"][1]["recent_games"] == 12
        assert body["played_openings"][2]["recent_games"] == 0
        assert body["played_openings"][2]["total_games"] == 60
