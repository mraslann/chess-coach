"""API, backfill, 100% drill-down parity, cascade-delete & 5,441-game scale tests (T014)."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.analysis.backfill_patterns import (
    backfill_game_patterns_and_endgames,
    backfill_started_at,
)
from app.analysis.patterns import PATTERNS_VERSION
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


def _seed_user_and_account(db: Session) -> tuple[User, LinkedAccount]:
    user = db.scalar(select(User).where(User.slug == DEFAULT_LOCAL_USER_SLUG))
    if user is None:
        user = User(slug=DEFAULT_LOCAL_USER_SLUG, display_name=DEFAULT_LOCAL_USER_NAME)
        db.add(user)
        db.flush()
    acc = LinkedAccount(
        user_id=user.id,
        platform="chesscom",
        normalized_username="tester",
        display_username="Tester",
    )
    db.add(acc)
    db.commit()
    db.refresh(user)
    db.refresh(acc)
    return user, acc


def _add_analyzed_game(
    db: Session,
    *,
    user_id: int,
    account_id: int,
    ext_id: str,
    played_at: datetime,
    started_at: datetime | None = None,
    time_class: str = "rapid",
    color: str = "white",
    result: str = "loss",
    rated: bool = True,
    rating: int = 1500,
    player_accuracy: float | None = 78.0,
    endgame_entry_type: str = "Rook",
    endgame_final_type: str = "Rook",
    endgame_entry_ply: int | None = 20,
    endgame_accuracy: float | None = 72.0,
    endgame_peak_wp: float | None = 60.0,
    endgame_worst_wp: float | None = 30.0,
    patterns: list[tuple[int, str, str, str, float]] | None = None,
) -> Game:
    g = Game(
        user_id=user_id,
        linked_account_id=account_id,
        platform="chesscom",
        external_game_id=ext_id,
        external_url=f"https://www.chess.com/game/live/{ext_id}",
        started_at=started_at,
        played_at=played_at,
        time_class=time_class,
        time_control="600",
        rated=rated,
        rules="chess",
        player_color=color,
        white_username="Tester" if color == "white" else "Opp",
        white_rating=rating if color == "white" else 1500,
        black_username="Opp" if color == "white" else "Tester",
        black_rating=1500 if color == "white" else rating,
        player_result=result,
        termination="resigned",
        ply_count=30,
        pgn='[Event "Live"]\n\n1. e4 e5 *',
        analysis_status="analyzed",
    )
    db.add(g)
    db.flush()

    tact = sum(
        1
        for _, k, pk, _, _ in (patterns or [])
        if k == "error_nature" and pk == "one_move_tactical_oversight"
    )
    pos = sum(
        1
        for _, k, pk, _, _ in (patterns or [])
        if k == "error_nature" and pk == "quiet_positional_leak"
    )
    calc = sum(
        1
        for _, k, pk, _, _ in (patterns or [])
        if k == "error_nature" and pk == "deeper_calculation_error"
    )

    db.add(
        GameAnalysisSummary(
            game_id=g.id,
            engine_name="Stockfish 17.1",
            analysis_depth=14,
            multipv_count=3,
            player_accuracy=player_accuracy,
            endgame_accuracy=endgame_accuracy,
            endgame_entry_type=endgame_entry_type,
            endgame_final_type=endgame_final_type,
            endgame_entry_ply=endgame_entry_ply,
            endgame_peak_wp=endgame_peak_wp,
            endgame_worst_wp=endgame_worst_wp,
            tactical_oversight_count=tact,
            positional_leak_count=pos,
            calculation_error_count=calc,
            patterns_version=PATTERNS_VERSION,
        )
    )
    for ply_num, p_kind, p_key, phase, wpl in patterns or []:
        db.add(
            GameErrorPattern(
                user_id=user_id,
                linked_account_id=account_id,
                game_id=g.id,
                ply_number=ply_num,
                pattern_kind=p_kind,
                pattern_key=p_key,
                phase=phase,
                win_prob_loss=wpl,
            )
        )
    return g


def _drilldown_to_query_params(dd: dict) -> dict[str, str]:
    params: dict[str, str] = {"page": "1", "page_size": "1"}
    for key in (
        "time_class",
        "color",
        "result",
        "snapshot_max_played_at",
        "snapshot_max_game_id",
        "window_min_played_at",
        "window_min_game_id",
        "window_before_played_at",
        "window_before_game_id",
        "played_from",
        "played_before",
        "opening_family",
        "termination_category",
        "phase_present",
        "conversion_bucket",
        "defense_bucket",
        "error_nature",
        "strategic_motif",
        "endgame_type",
        "endgame_conversion_bucket",
        "tilt_bucket",
        "session_bucket",
    ):
        val = dd.get(key)
        if val is not None:
            params[key] = str(val)
    if dd.get("rated") is not None:
        params["rated"] = "true" if dd["rated"] else "false"
    if dd.get("analyzed_only"):
        params["analyzed_only"] = "true"
    if dd.get("has_player_moves"):
        params["has_player_moves"] = "true"
    if dd.get("time_trouble_only"):
        params["time_trouble_only"] = "true"
    return params


def test_habits_endpoint_recurrence_guard_largest_remainder_and_100pct_parity(
    valid_settings,
    session_factory: sessionmaker[Session],
    healthy_engine_probe,
) -> None:
    """Verify recurrence >=3 suppression, 100.0% share sum, and 100% GET /api/games count parity."""
    with session_factory() as db:
        user, acc = _seed_user_and_account(db)
        base = datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)

        # Create 32 live games in 4 sessions (8 games each) so tilt, non-tilt, 1-3 & 6+ all >= 10!
        for i in range(32):
            sess_num = i // 8
            idx_in_sess = i % 8
            start_ts = base + timedelta(hours=sess_num * 4, minutes=idx_in_sess * 15)
            end_ts = start_ts + timedelta(minutes=12)

            pats: list[tuple[int, str, str, str, float]] = [
                (11, "error_nature", "one_move_tactical_oversight", "middlegame", 18.0),
                (15, "error_nature", "quiet_positional_leak", "middlegame", 8.0),
                (19, "error_nature", "deeper_calculation_error", "middlegame", 22.0),
            ]
            # Recurring motif in 4 games (>= 3 -> MUST appear as 'low' confidence)
            if i < 4:
                pats.append(
                    (15, "strategic_motif", "gave_up_bishop_pair_open", "middlegame", 8.0)
                )
            # One-off motif in only 2 games (< 3 -> MUST be suppressed!)
            if i in (0, 1):
                pats.append((17, "strategic_motif", "weakened_castled_king", "middlegame", 9.0))

            _add_analyzed_game(
                db,
                user_id=user.id,
                account_id=acc.id,
                ext_id=f"g-{i}",
                started_at=start_ts,
                played_at=end_ts,
                color="white" if i % 2 == 0 else "black",
                result="loss" if idx_in_sess < 5 else "win",
                rating=1500 - i * 4,
                endgame_entry_type="Rook" if i < 14 else "Pawn",
                endgame_peak_wp=90.0 if i < 10 else 60.0,
                endgame_worst_wp=15.0 if i >= 14 else 40.0,
                patterns=pats,
            )
        db.commit()

    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
    )
    client = TestClient(app)

    resp = client.get(
        "/api/overview/habits?time_class=all&color=both&rated=rated_only&window=last_30_games"
    )
    assert resp.status_code == 200
    data = resp.json()

    # 1. Largest-remainder rounding strictly sums to 100.0%
    shares = [item["share_pct"] for item in data["tactical_vs_positional"]["items"]]
    assert round(sum(shares), 1) == 100.0

    # 2. Strict recurrence guard (>= 3 games surfaced, 2-game motif suppressed!)
    leaks = data["strategic_leaks"]["items"]
    assert len(leaks) == 1
    assert leaks[0]["motif_key"] == "gave_up_bishop_pair_open"
    assert leaks[0]["distinct_games"] == 4
    assert leaks[0]["confidence"] == "low"
    assert data["strategic_leaks"]["below_threshold_count"] == 1

    # 3. Endgame Playbook totals match 100%
    assert data["endgame_playbook"]["total_endgame_games"] == 32
    rook_row = next(r for r in data["endgame_playbook"]["items"] if r["endgame_type"] == "Rook")
    assert rook_row["games_reached"] == 14
    assert rook_row["winning_games"] == 10
    assert rook_row["winning_conversion_status"] == "ok"
    assert len(rook_row["golden_rules"]) >= 3

    # 4. Tilt & Session Fatigue eligibility (both >= 10 games!)
    tf = data["tilt_and_fatigue"]
    assert tf["status"] == "ok"
    assert tf["tilt"]["score_status"] == "ok"
    assert tf["session_fatigue"]["score_status"] == "ok"

    # 5. 100% COUNT PARITY across EVERY SINGLE drill-down descriptor against GET /api/games!
    all_drilldowns = [
        *(item["drilldown"] for item in data["tactical_vs_positional"]["items"]),
        *(item["drilldown"] for item in data["strategic_leaks"]["items"]),
        *(item["drilldown"] for item in data["endgame_playbook"]["items"]),
        *(item["unconverted_drilldown"] for item in data["endgame_playbook"]["items"]),
        tf["tilt"]["drilldown"],
        tf["tilt"]["comparison_drilldown"],
        tf["session_fatigue"]["drilldown"],
        tf["session_fatigue"]["comparison_drilldown"],
    ]
    for dd in all_drilldowns:
        g_resp = client.get("/api/games", params=_drilldown_to_query_params(dd))
        assert g_resp.status_code == 200
        assert g_resp.json()["total"] == dd["expected_count"], f"Parity mismatch on {dd['label']}"

    # 6. Check Daily time_class returns not_applicable cleanly
    daily_resp = client.get("/api/overview/habits?time_class=daily")
    assert daily_resp.status_code == 200
    assert daily_resp.json()["tilt_and_fatigue"]["status"] == "not_applicable"

    # 7. Check GET /api/games/{game_id} returns error_patterns and extended summary
    first_games = client.get(
        "/api/games?strategic_motif=gave_up_bishop_pair_open&page_size=5"
    ).json()
    assert first_games["total"] == 4
    detail_resp = client.get(f"/api/games/{first_games['items'][0]['id']}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["analysis_summary"]["endgame_entry_type"] == "Rook"
    assert any(p["pattern_key"] == "gave_up_bishop_pair_open" for p in detail["error_patterns"])


def test_core_backfill_zero_stockfish_and_cascade_delete(
    db_engine,
    session_factory: sessionmaker[Session],
) -> None:
    """Core-table 2-step backfill populates started_at + patterns; delete leaves 0 orphans."""
    fen_open = "r1bq1rk1/ppp2ppp/2n2n2/1B2p3/4P3/2N2N2/PPP2PPP/R1BQ1RK1 w - - 0 8"
    import chess

    b0 = chess.Board(fen_open)
    b1 = b0.copy(stack=False)
    b1.push_uci("b5c6")
    b2 = b1.copy(stack=False)
    b2.push_uci("b7c6")

    with session_factory() as db:
        user, acc = _seed_user_and_account(db)
        g = Game(
            user_id=user.id,
            linked_account_id=acc.id,
            platform="chesscom",
            external_game_id="bf-1",
            external_url="https://www.chess.com/game/live/bf-1",
            started_at=None,  # to be backfilled from PGN header prefix!
            played_at=datetime(2026, 12, 1, 14, 15, 0, tzinfo=UTC),
            time_class="rapid",
            time_control="600",
            rated=True,
            rules="chess",
            initial_fen=fen_open,
            player_color="white",
            white_username="Tester",
            black_username="Opp",
            player_result="loss",
            termination="resigned",
            ply_count=2,
            pgn='[UTCDate "2026.12.01"]\n[StartTime "14:00:00"]\n\n1. Bxc6 bxc6 *',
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
                initial_eval_cp=40,
                initial_eval_win_prob_white=54.0,
                player_accuracy=82.0,
                patterns_version=None,
            )
        )
        db.add_all(
            [
                GamePly(
                    game_id=g.id,
                    ply_number=1,
                    side_to_move="white",
                    san="Bxc6",
                    uci="b5c6",
                    fen=b1.fen(),
                    eval_cp=-30,
                    eval_win_prob_white=46.5,
                    win_prob_loss=7.5,
                    best_move_uci="f1e1",
                    top_pvs=[{"rank": 1, "san_line": ["Re1", "Re8"]}],
                    phase="middlegame",
                    classification="inaccuracy",
                ),
                GamePly(
                    game_id=g.id,
                    ply_number=2,
                    side_to_move="black",
                    san="bxc6",
                    uci="b7c6",
                    fen=b2.fen(),
                    eval_cp=-30,
                    eval_win_prob_white=46.5,
                    win_prob_loss=0.0,
                    best_move_uci="b7c6",
                    top_pvs=[{"rank": 1, "san_line": ["bxc6", "Nxe5"]}],
                    phase="middlegame",
                    classification="best",
                ),
            ]
        )
        db.commit()
        gid = g.id
        acc_id = acc.id

    with db_engine.begin() as conn:
        started_updated = backfill_started_at(conn)
        games_bf, pats_bf = backfill_game_patterns_and_endgames(conn)
        assert started_updated == 1
        assert games_bf == 1
        assert pats_bf == 2  # 1 error_nature + 1 strategic_motif

        # Re-running is 100% idempotent
        assert backfill_started_at(conn) == 0
        assert backfill_game_patterns_and_endgames(conn) == (0, 0)

    with session_factory() as db:
        refreshed = db.get(Game, gid)
        assert refreshed is not None
        assert refreshed.started_at == datetime(2026, 12, 1, 14, 0, 0, tzinfo=UTC)
        assert refreshed.analysis_summary is not None
        assert refreshed.analysis_summary.patterns_version == PATTERNS_VERSION
        assert refreshed.analysis_summary.positional_leak_count == 1
        assert refreshed.analysis_summary.endgame_entry_type == "Non-endgame"

        # Account delete cascades cleanly with 0 orphans in game_error_patterns
        account = db.get(LinkedAccount, acc_id)
        assert account is not None
        db.delete(account)
        db.commit()
        orphan_count = db.scalar(select(func.count(GameErrorPattern.id)))
        assert orphan_count == 0


def test_scale_5441_games_under_1s_and_zero_bind_overflow(
    valid_settings,
    session_factory: sessionmaker[Session],
    healthy_engine_probe,
) -> None:
    """NFR-001 & P0-4: 5,441 live games (500 analyzed) run < 1.0s with zero IN (...) overflow."""
    with session_factory() as db:
        user, acc = _seed_user_and_account(db)
        base = datetime(2025, 1, 1, 8, 0, 0, tzinfo=UTC)

        games_bulk: list[dict] = []
        for i in range(5441):
            # Sessions of 8 games every 6 hours -> ~680 sessions, > 1,000 tilt games!
            sess_idx = i // 8
            in_sess = i % 8
            start_ts = base + timedelta(hours=sess_idx * 6, minutes=in_sess * 10)
            end_ts = start_ts + timedelta(minutes=8)
            games_bulk.append(
                {
                    "user_id": user.id,
                    "linked_account_id": acc.id,
                    "platform": "chesscom",
                    "external_game_id": f"scale-{i}",
                    "external_url": f"https://www.chess.com/game/live/scale-{i}",
                    "started_at": start_ts,
                    "played_at": end_ts,
                    "time_class": "blitz",
                    "time_control": "180+2",
                    "rated": True,
                    "rules": "chess",
                    "player_color": "white" if i % 2 == 0 else "black",
                    "white_username": "Tester",
                    "white_rating": 1500 + (i % 40),
                    "black_username": "Opp",
                    "black_rating": 1500,
                    "player_result": "loss" if in_sess < 5 else "win",
                    "termination": "resigned",
                    "opening_family_key": "italian-game",
                    "ply_count": 40,
                    "pgn": "1. e4 e5 *",
                    "analysis_status": "analyzed" if i >= 4941 else "pending",
                }
            )
        db.execute(Game.__table__.insert(), games_bulk)
        db.flush()

        analyzed_ids = list(
            db.scalars(
                select(Game.id).where(Game.analysis_status == "analyzed").order_by(Game.id.asc())
            ).all()
        )
        assert len(analyzed_ids) == 500

        summaries_bulk = [
            {
                "game_id": gid,
                "engine_name": "Stockfish 17.1",
                "analysis_depth": 14,
                "multipv_count": 3,
                "player_accuracy": 79.5,
                "endgame_accuracy": 74.0,
                "endgame_entry_type": "Rook" if idx % 2 == 0 else "Minor-piece",
                "endgame_final_type": "Rook" if idx % 2 == 0 else "Minor-piece",
                "endgame_entry_ply": 28,
                "endgame_peak_wp": 88.0 if idx % 3 == 0 else 60.0,
                "endgame_worst_wp": 18.0 if idx % 4 == 0 else 45.0,
                "tactical_oversight_count": 2,
                "positional_leak_count": 2,
                "calculation_error_count": 1,
                "patterns_version": PATTERNS_VERSION,
            }
            for idx, gid in enumerate(analyzed_ids)
        ]
        db.execute(GameAnalysisSummary.__table__.insert(), summaries_bulk)

        patterns_bulk: list[dict] = []
        for idx, gid in enumerate(analyzed_ids):
            patterns_bulk.append(
                {
                    "user_id": user.id,
                    "linked_account_id": acc.id,
                    "game_id": gid,
                    "ply_number": 15,
                    "pattern_kind": "error_nature",
                    "pattern_key": "one_move_tactical_oversight",
                    "phase": "middlegame",
                    "win_prob_loss": 16.0,
                }
            )
            patterns_bulk.append(
                {
                    "user_id": user.id,
                    "linked_account_id": acc.id,
                    "game_id": gid,
                    "ply_number": 21,
                    "pattern_kind": "error_nature",
                    "pattern_key": "quiet_positional_leak",
                    "phase": "middlegame",
                    "win_prob_loss": 8.0,
                }
            )
            if idx % 10 == 0:
                patterns_bulk.append(
                    {
                        "user_id": user.id,
                        "linked_account_id": acc.id,
                        "game_id": gid,
                        "ply_number": 21,
                        "pattern_kind": "strategic_motif",
                        "pattern_key": "gave_up_bishop_pair_open",
                        "phase": "middlegame",
                        "win_prob_loss": 8.0,
                    }
                )
        db.execute(GameErrorPattern.__table__.insert(), patterns_bulk)
        db.commit()

    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
    )
    client = TestClient(app)

    t0 = time.perf_counter()
    resp = client.get("/api/overview/habits")
    elapsed_sec = time.perf_counter() - t0
    assert resp.status_code == 200
    assert elapsed_sec < 1.0, f"Habits endpoint took {elapsed_sec:.3f}s (budget < 1.0s)"

    data = resp.json()
    assert data["partition"]["overall_games"] == 5441
    assert data["partition"]["overall_analyzed"] == 500
    tilt_dd = data["tilt_and_fatigue"]["tilt"]["drilldown"]
    assert tilt_dd["expected_count"] > 1500

    # P0-4: GET /api/games?tilt_bucket=... with > 1,500 matching live games succeeds cleanly!
    t1 = time.perf_counter()
    g_resp = client.get("/api/games", params=_drilldown_to_query_params(tilt_dd))
    g_elapsed = time.perf_counter() - t1
    assert g_resp.status_code == 200
    assert g_resp.json()["total"] == tilt_dd["expected_count"]
    assert g_elapsed < 1.0
