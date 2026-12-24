"""TDD tests for pre-beta fixes:
1. Statistical rigor & practice-volume gate on training impact verdicts.
2. Calm daily drill goal counted by distinct drills in the user's local timezone.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import chess
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.analytics.cache import clear_analytics_cache
from app.api import ensure_default_local_user
from app.coaching.prompts import build_overview_brief_prompt, build_overview_qa_prompt
from app.config import Settings
from app.db import Base
from app.engine.health import EngineHealthResult
from app.main import create_app
from app.models import (
    Game,
    GameAnalysisSummary,
    GameErrorPattern,
    LinkedAccount,
    TrainingAttempt,
    TrainingDrill,
)
from app.training import impact as impact_mod
from app.training.harvester import DRILLS_HARVESTER_VERSION
from app.training.impact import (
    build_coach_training_summary,
    compute_training_impact,
)


def _make_session_factory() -> tuple[TestClient, sessionmaker[Session], int, int]:
    clear_analytics_cache()
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with sf() as db:
        user = ensure_default_local_user(db)
        acct = LinkedAccount(
            user_id=user.id,
            platform="chesscom",
            normalized_username="prebeta_player",
            display_username="PreBetaPlayer",
        )
        db.add(acct)
        db.commit()
        user_id = user.id
        acct_id = acct.id

    app = create_app(
        settings=Settings(auth_mode="local"),
        session_factory=sf,
        engine_health_fn=lambda: EngineHealthResult(ok=True, name="Stockfish", path="/sf"),
    )
    return TestClient(app), sf, user_id, acct_id


def _seed_motif_impact_scenario(
    db: Session,
    *,
    user_id: int,
    acct_id: int,
    theme_key: str,
    n_before: int,
    k_before: int,
    n_after: int,
    k_after: int,
    attempts_count: int,
    drills_practiced: int,
    first_drill_at: datetime,
) -> None:
    """Seed pre-drill (k_before hits) and post-drill (k_after hits) analyzed games."""
    anchor_game_id: int | None = None
    for i in range(n_before):
        played_at = first_drill_at - timedelta(hours=(n_before - i) * 3)
        g = Game(
            user_id=user_id,
            linked_account_id=acct_id,
            platform="chesscom",
            external_game_id=f"{theme_key}-before-{i}",
            external_url=f"https://www.chess.com/game/live/before-{i}",
            played_at=played_at,
            time_class="rapid",
            time_control="600",
            rated=True,
            rules="chess",
            player_color="white",
            white_username="PreBetaPlayer",
            black_username=f"OppB{i}",
            player_result="loss",
            termination="resigned",
            ply_count=30,
            analysis_status="analyzed",
            pgn="1. e4 e5 *",
        )
        db.add(g)
        db.flush()
        if anchor_game_id is None:
            anchor_game_id = g.id
        db.add(
            GameAnalysisSummary(
                game_id=g.id,
                engine_name="Stockfish",
                analysis_depth=14,
                multipv_count=3,
                player_accuracy=75.0,
                opponent_accuracy=80.0,
            )
        )
        if i < k_before:
            db.add(
                GameErrorPattern(
                    user_id=user_id,
                    linked_account_id=acct_id,
                    game_id=g.id,
                    ply_number=12,
                    pattern_kind="tactical_motif",
                    pattern_key=theme_key,
                    phase="middlegame",
                    win_prob_loss=20.0,
                    classification="blunder",
                )
            )

    for j in range(n_after):
        played_at = first_drill_at + timedelta(hours=(j + 1) * 3)
        g = Game(
            user_id=user_id,
            linked_account_id=acct_id,
            platform="chesscom",
            external_game_id=f"{theme_key}-after-{j}",
            external_url=f"https://www.chess.com/game/live/after-{j}",
            played_at=played_at,
            time_class="rapid",
            time_control="600",
            rated=True,
            rules="chess",
            player_color="white",
            white_username="PreBetaPlayer",
            black_username=f"OppA{j}",
            player_result="win",
            termination="checkmated",
            ply_count=30,
            analysis_status="analyzed",
            pgn="1. e4 e5 *",
        )
        db.add(g)
        db.flush()
        db.add(
            GameAnalysisSummary(
                game_id=g.id,
                engine_name="Stockfish",
                analysis_depth=14,
                multipv_count=3,
                player_accuracy=80.0,
                opponent_accuracy=75.0,
            )
        )
        if j < k_after:
            db.add(
                GameErrorPattern(
                    user_id=user_id,
                    linked_account_id=acct_id,
                    game_id=g.id,
                    ply_number=14,
                    pattern_kind="tactical_motif",
                    pattern_key=theme_key,
                    phase="middlegame",
                    win_prob_loss=20.0,
                    classification="blunder",
                )
            )

    assert anchor_game_id is not None
    created_drills: list[TrainingDrill] = []
    for d_idx in range(max(1, drills_practiced)):
        drill = TrainingDrill(
            user_id=user_id,
            linked_account_id=acct_id,
            game_id=anchor_game_id,
            ply_number=10 + d_idx,
            fen_before="6k1/5ppp/8/8/8/8/5PPP/4R1K1 w - - 0 25",
            side_to_move="white",
            played_uci="h2h3",
            played_san="h3",
            best_move_uci="e1e8",
            best_move_san="Re8#",
            win_prob_white_before=100.0,
            win_prob_loss=40.0,
            classification="blunder",
            phase="middlegame",
            category="tactics",
            primary_theme=theme_key,
            secondary_themes=[],
            theme_tags=f"|{theme_key}|",
            game_played_at=first_drill_at - timedelta(days=5),
            opponent_username="OppB0",
            status="review",
            due_at=first_drill_at + timedelta(days=3),
            interval_days=3,
            ease_factor=2.5,
            repetitions=1,
            attempts_count=1,
            clean_solves_count=1,
        )
        db.add(drill)
        db.flush()
        created_drills.append(drill)

    for a_idx in range(attempts_count):
        drill = created_drills[a_idx % len(created_drills)]
        db.add(
            TrainingAttempt(
                user_id=user_id,
                linked_account_id=acct_id,
                drill_id=drill.id,
                mode="drill",
                primary_theme=theme_key,
                theme_tags=f"|{theme_key}|",
                candidate_uci="e1e8",
                verdict="solved",
                hints_used=0,
                win_prob_loss_vs_best=0.0,
                attempted_at=first_drill_at + timedelta(minutes=a_idx),
            )
        )
    db.commit()


def _seed_endgame_accuracy_scenario(
    db: Session,
    *,
    user_id: int,
    acct_id: int,
    before_accuracies: list[float],
    after_accuracies: list[float],
    attempts_count: int,
    first_drill_at: datetime,
) -> None:
    anchor_game_id: int | None = None
    for i, acc in enumerate(before_accuracies):
        g = Game(
            user_id=user_id,
            linked_account_id=acct_id,
            platform="chesscom",
            external_game_id=f"eg-before-{i}",
            external_url=f"https://www.chess.com/game/live/egb-{i}",
            played_at=first_drill_at - timedelta(hours=(len(before_accuracies) - i) * 4),
            time_class="rapid",
            time_control="600",
            rated=True,
            rules="chess",
            player_color="white",
            white_username="PreBetaPlayer",
            black_username=f"EgOppB{i}",
            player_result="loss",
            termination="resigned",
            ply_count=45,
            analysis_status="analyzed",
            pgn="1. e4 e5 *",
        )
        db.add(g)
        db.flush()
        if anchor_game_id is None:
            anchor_game_id = g.id
        db.add(
            GameAnalysisSummary(
                game_id=g.id,
                engine_name="Stockfish",
                analysis_depth=14,
                multipv_count=3,
                player_accuracy=acc,
                opponent_accuracy=78.0,
                endgame_entry_type="Rook",
                endgame_accuracy=acc,
            )
        )

    for j, acc in enumerate(after_accuracies):
        g = Game(
            user_id=user_id,
            linked_account_id=acct_id,
            platform="chesscom",
            external_game_id=f"eg-after-{j}",
            external_url=f"https://www.chess.com/game/live/ega-{j}",
            played_at=first_drill_at + timedelta(hours=(j + 1) * 4),
            time_class="rapid",
            time_control="600",
            rated=True,
            rules="chess",
            player_color="white",
            white_username="PreBetaPlayer",
            black_username=f"EgOppA{j}",
            player_result="win",
            termination="checkmated",
            ply_count=45,
            analysis_status="analyzed",
            pgn="1. e4 e5 *",
        )
        db.add(g)
        db.flush()
        db.add(
            GameAnalysisSummary(
                game_id=g.id,
                engine_name="Stockfish",
                analysis_depth=14,
                multipv_count=3,
                player_accuracy=acc,
                opponent_accuracy=75.0,
                endgame_entry_type="Rook",
                endgame_accuracy=acc,
            )
        )

    assert anchor_game_id is not None
    drill = TrainingDrill(
        user_id=user_id,
        linked_account_id=acct_id,
        game_id=anchor_game_id,
        ply_number=40,
        fen_before="6k1/5ppp/8/8/8/8/5PPP/4R1K1 w - - 0 25",
        side_to_move="white",
        played_uci="h2h3",
        played_san="h3",
        best_move_uci="e1e8",
        best_move_san="Re8#",
        win_prob_white_before=90.0,
        win_prob_loss=30.0,
        classification="blunder",
        phase="endgame",
        category="endgames",
        primary_theme="endgame:Rook",
        secondary_themes=[],
        theme_tags="|endgame:Rook|",
        game_played_at=first_drill_at - timedelta(days=2),
        opponent_username="EgOppB0",
        status="review",
        due_at=first_drill_at + timedelta(days=3),
        interval_days=3,
        ease_factor=2.5,
        repetitions=2,
        attempts_count=attempts_count,
        clean_solves_count=attempts_count,
    )
    db.add(drill)
    db.flush()
    for a_idx in range(attempts_count):
        db.add(
            TrainingAttempt(
                user_id=user_id,
                linked_account_id=acct_id,
                drill_id=drill.id,
                mode="drill",
                primary_theme="endgame:Rook",
                theme_tags="|endgame:Rook|",
                candidate_uci="e1e8",
                verdict="solved",
                hints_used=0,
                win_prob_loss_vs_best=0.0,
                attempted_at=first_drill_at + timedelta(minutes=a_idx),
            )
        )
    db.commit()


# ---------------------------------------------------------------------------
# Fix 1: Stop overclaiming "Verified improvement"
# ---------------------------------------------------------------------------


def test_real_example_3_drills_58_to_54_5_is_early_trend() -> None:
    """Real observed case: 3 drills practiced, 58.0% (n=100) -> 54.5% (n=22) MUST be Early trend."""
    _client, sf, user_id, acct_id = _make_session_factory()
    first_drill_at = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
    with sf() as db:
        _seed_motif_impact_scenario(
            db,
            user_id=user_id,
            acct_id=acct_id,
            theme_key="hung_piece",
            n_before=100,
            k_before=58,
            n_after=22,
            k_after=12,  # 12/22 = 54.5%
            attempts_count=3,
            drills_practiced=3,
            first_drill_at=first_drill_at,
        )
        impact = compute_training_impact(db, user_id=user_id)

    item = impact.themes[0]
    assert item.before_value == 58.0
    assert item.after_value == 54.5
    assert item.status == "ok"
    assert item.verdict == "early_trend"
    assert item.verdict_label == "Early trend"
    assert item.confidence == "low"


def test_large_well_practiced_improvement_is_verified() -> None:
    """>= MIN_VERIFIED_PRACTICE_ATTEMPTS AND p < 0.05 -> Verified improvement."""
    min_attempts = getattr(impact_mod, "MIN_VERIFIED_PRACTICE_ATTEMPTS", None)
    assert isinstance(min_attempts, int) and min_attempts >= 15
    _client, sf, user_id, acct_id = _make_session_factory()
    first_drill_at = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    with sf() as db:
        _seed_motif_impact_scenario(
            db,
            user_id=user_id,
            acct_id=acct_id,
            theme_key="hung_piece",
            n_before=60,
            k_before=30,  # 50.0%
            n_after=40,
            k_after=6,  # 15.0%, p < 0.001
            attempts_count=min_attempts,
            drills_practiced=10,
            first_drill_at=first_drill_at,
        )
        impact = compute_training_impact(db, user_id=user_id)

    item = impact.themes[0]
    assert item.status == "ok"
    assert item.verdict == "improving"
    assert item.verdict_label == "Verified improvement"
    assert item.confidence in ("moderate", "high")


def test_low_practice_with_strong_statistically_significant_drop_is_early_trend() -> None:
    """Even a large significant drop with low practice stays Early trend."""
    _client, sf, user_id, acct_id = _make_session_factory()
    first_drill_at = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    with sf() as db:
        _seed_motif_impact_scenario(
            db,
            user_id=user_id,
            acct_id=acct_id,
            theme_key="fork_or_double_attack",
            n_before=50,
            k_before=30,  # 60.0%
            n_after=30,
            k_after=3,  # 10.0%, p < 0.0001
            attempts_count=3,
            drills_practiced=3,
            first_drill_at=first_drill_at,
        )
        impact = compute_training_impact(db, user_id=user_id)

    item = impact.themes[0]
    assert item.status == "ok"
    assert item.verdict == "early_trend"
    assert item.verdict_label == "Early trend"
    assert item.confidence == "low"


def test_weak_negative_change_uses_neutral_wording_while_strong_regression_flags() -> None:
    """Weak negative drift gets neutral wording; strong regression flags Still recurring."""
    _client, sf, user_id, acct_id = _make_session_factory()
    first_drill_at = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    with sf() as db:
        _seed_motif_impact_scenario(
            db,
            user_id=user_id,
            acct_id=acct_id,
            theme_key="hung_piece",
            n_before=100,
            k_before=93,  # 93.0%
            n_after=22,
            k_after=21,  # 95.5%, Fisher p = 1.0
            attempts_count=25,
            drills_practiced=10,
            first_drill_at=first_drill_at,
        )
        weak_impact = compute_training_impact(db, user_id=user_id)

    weak_item = weak_impact.themes[0]
    assert weak_item.verdict == "early_dip"
    assert weak_item.verdict_label not in ("Still recurring", "Needs attention")
    assert weak_item.confidence == "low"

    # Now test a statistically significant worsening (20% -> 55%, p < 0.001)
    _client2, sf2, user_id2, acct_id2 = _make_session_factory()
    with sf2() as db:
        _seed_motif_impact_scenario(
            db,
            user_id=user_id2,
            acct_id=acct_id2,
            theme_key="hung_piece",
            n_before=60,
            k_before=12,  # 20.0%
            n_after=40,
            k_after=22,  # 55.0%, p < 0.001
            attempts_count=25,
            drills_practiced=10,
            first_drill_at=first_drill_at,
        )
        strong_impact = compute_training_impact(db, user_id=user_id2)

    strong_item = strong_impact.themes[0]
    assert strong_item.verdict == "needs_work"
    assert strong_item.verdict_label == "Still recurring"
    assert strong_item.confidence in ("moderate", "high")


def test_accuracy_metric_respects_sample_variance_via_welch_test() -> None:
    """High-variance +4.5% accuracy shift is Early trend; low-variance +8.0% verifies."""
    first_drill_at = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)

    # High variance: mean 70.0 -> 74.5 (+4.5%), std ~ 20 -> Welch p > 0.5
    _c1, sf1, u1, a1 = _make_session_factory()
    with sf1() as db:
        _seed_endgame_accuracy_scenario(
            db,
            user_id=u1,
            acct_id=a1,
            before_accuracies=[50.0, 90.0] * 8,  # n=16, mean=70, std~20.6
            after_accuracies=[54.5, 94.5] * 8,  # n=16, mean=74.5, std~20.6
            attempts_count=25,
            first_drill_at=first_drill_at,
        )
        noisy_impact = compute_training_impact(db, user_id=u1)

    noisy_item = noisy_impact.themes[0]
    assert noisy_item.delta == 4.5
    assert noisy_item.verdict == "early_trend"
    assert noisy_item.verdict_label == "Early trend"
    assert noisy_item.confidence == "low"

    # Low variance: mean 70.0 -> 78.0 (+8.0%), std ~ 2.1 -> Welch p < 0.0001
    _c2, sf2, u2, a2 = _make_session_factory()
    with sf2() as db:
        _seed_endgame_accuracy_scenario(
            db,
            user_id=u2,
            acct_id=a2,
            before_accuracies=[68.0, 72.0] * 10,  # n=20, mean=70
            after_accuracies=[76.0, 80.0] * 10,  # n=20, mean=78
            attempts_count=25,
            first_drill_at=first_drill_at,
        )
        clean_impact = compute_training_impact(db, user_id=u2)

    clean_item = clean_impact.themes[0]
    assert clean_item.delta == 8.0
    assert clean_item.verdict == "improving"
    assert clean_item.verdict_label == "Verified improvement"
    assert clean_item.confidence in ("moderate", "high")


def test_coach_training_summary_and_prompts_distinguish_early_trend() -> None:
    """AI coach summary exposes attempts_total and early_trend; prompts forbid overclaiming."""
    _client, sf, user_id, acct_id = _make_session_factory()
    first_drill_at = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
    with sf() as db:
        _seed_motif_impact_scenario(
            db,
            user_id=user_id,
            acct_id=acct_id,
            theme_key="hung_piece",
            n_before=100,
            k_before=58,
            n_after=22,
            k_after=12,
            attempts_count=3,
            drills_practiced=3,
            first_drill_at=first_drill_at,
        )
        summary = build_coach_training_summary(db, user_id=user_id)

    theme = summary["active_themes"][0]
    assert theme["attempts_total"] == 3
    assert theme["verdict"] == "early_trend"
    assert theme["verdict_label"] == "Early trend"

    brief_prompt = build_overview_brief_prompt("club")
    qa_prompt = build_overview_qa_prompt("club")
    assert "early_trend" in brief_prompt
    assert "early_trend" in qa_prompt


# ---------------------------------------------------------------------------
# Fix 2: Replace discouraging drill backlog with a calm local-day goal
# ---------------------------------------------------------------------------


def _seed_due_drills(
    db: Session,
    *,
    user_id: int,
    acct_id: int,
    count: int,
    played_at: datetime,
) -> list[int]:
    game = Game(
        user_id=user_id,
        linked_account_id=acct_id,
        platform="chesscom",
        external_game_id=f"daily-goal-game-{count}",
        external_url="https://www.chess.com/game/live/daily",
        played_at=played_at,
        time_class="rapid",
        time_control="600",
        rated=True,
        rules="chess",
        player_color="white",
        white_username="PreBetaPlayer",
        black_username="OppDaily",
        player_result="loss",
        termination="resigned",
        ply_count=40,
        analysis_status="analyzed",
        pgn="1. e4 e5 *",
    )
    db.add(game)
    db.flush()
    db.add(
        GameAnalysisSummary(
            game_id=game.id,
            engine_name="Stockfish",
            analysis_depth=14,
            multipv_count=3,
            player_accuracy=75.0,
            opponent_accuracy=80.0,
            drills_harvested_version=DRILLS_HARVESTER_VERSION,
        )
    )
    drill_ids: list[int] = []
    for idx in range(count):
        drill = TrainingDrill(
            user_id=user_id,
            linked_account_id=acct_id,
            game_id=game.id,
            ply_number=idx + 1,
            fen_before=chess.STARTING_FEN,
            side_to_move="white",
            played_uci="e2e4",
            played_san="e4",
            best_move_uci="d2d4",
            best_move_san="d4",
            win_prob_white_before=60.0,
            win_prob_loss=20.0,
            classification="blunder",
            phase="middlegame",
            category="tactics",
            primary_theme="hung_piece",
            secondary_themes=[],
            theme_tags="|hung_piece|",
            game_played_at=played_at,
            opponent_username="OppDaily",
            status="new",
            due_at=played_at,
        )
        db.add(drill)
        db.flush()
        drill_ids.append(drill.id)
    db.commit()
    return drill_ids


def test_daily_goal_counts_distinct_drills_and_allows_continuing_after_goal() -> None:
    """0 done -> partly done (distinct drills, dismiss excluded) -> goal met (keep training)."""
    client, sf, user_id, acct_id = _make_session_factory()
    fixed_now = datetime(2026, 12, 23, 14, 0, tzinfo=UTC)

    with sf() as db:
        drill_ids = _seed_due_drills(
            db,
            user_id=user_id,
            acct_id=acct_id,
            count=15,
            played_at=fixed_now - timedelta(days=1),
        )

    with patch("app.api.training.utc_now", return_value=fixed_now), client:
        # 1. Zero done today
        q0 = client.get("/api/training/queue?tz=UTC").json()
        assert q0["summary"]["daily_goal"] == 10
        assert q0["summary"]["daily_goal_target"] == 10
        assert q0["summary"]["practiced_today_count"] == 0
        assert q0["summary"]["due_count"] == 15

        # 2. Log 2 attempts on drill_ids[0] + 1 attempt each on drill_ids[1] and drill_ids[2]
        with sf() as db:
            for d_id, mins in [
                (drill_ids[0], 10),
                (drill_ids[0], 12),  # duplicate attempt on same drill -> still counts as 1!
                (drill_ids[1], 15),
                (drill_ids[2], 20),
            ]:
                db.add(
                    TrainingAttempt(
                        user_id=user_id,
                        linked_account_id=acct_id,
                        drill_id=d_id,
                        mode="drill",
                        primary_theme="hung_piece",
                        theme_tags="|hung_piece|",
                        candidate_uci="d2d4",
                        verdict="solved",
                        hints_used=0,
                        win_prob_loss_vs_best=0.0,
                        attempted_at=fixed_now - timedelta(minutes=mins),
                    )
                )
                drill_obj = db.get(TrainingDrill, d_id)
                assert drill_obj is not None
                drill_obj.status = "review"
                drill_obj.due_at = fixed_now + timedelta(days=2)
            db.commit()

        # Dismiss drill_ids[3] -> MUST NOT count toward today's goal
        dismiss_resp = client.post(f"/api/training/drills/{drill_ids[3]}/dismiss")
        assert dismiss_resp.status_code == 200

        q_part = client.get("/api/training/queue?tz=UTC").json()
        assert q_part["summary"]["practiced_today_count"] == 3
        assert q_part["summary"]["daily_goal_target"] == 10

        # 3. Complete 7 more distinct drills -> goal met (10/10), remaining drills still returned!
        with sf() as db:
            for offset, d_id in enumerate(drill_ids[4:11]):
                db.add(
                    TrainingAttempt(
                        user_id=user_id,
                        linked_account_id=acct_id,
                        drill_id=d_id,
                        mode="drill",
                        primary_theme="hung_piece",
                        theme_tags="|hung_piece|",
                        candidate_uci="d2d4",
                        verdict="solved",
                        hints_used=0,
                        win_prob_loss_vs_best=0.0,
                        attempted_at=fixed_now - timedelta(minutes=30 + offset),
                    )
                )
                drill_obj = db.get(TrainingDrill, d_id)
                assert drill_obj is not None
                drill_obj.status = "review"
                drill_obj.due_at = fixed_now + timedelta(days=2)
            db.commit()

        q_done = client.get("/api/training/queue?tz=UTC").json()
        assert q_done["summary"]["practiced_today_count"] == 10
        assert q_done["summary"]["daily_goal_target"] == 10
        assert q_done["summary"]["due_count"] == 4
        assert len(q_done["items"]) == 4  # User can keep training cleanly after meeting goal


def test_daily_goal_fewer_than_10_drills_available() -> None:
    """When only 4 drills are available, daily_goal_target scales down cleanly to 4."""
    client, sf, user_id, acct_id = _make_session_factory()
    fixed_now = datetime(2026, 12, 23, 14, 0, tzinfo=UTC)

    with sf() as db:
        drill_ids = _seed_due_drills(
            db,
            user_id=user_id,
            acct_id=acct_id,
            count=4,
            played_at=fixed_now - timedelta(days=1),
        )

    with patch("app.api.training.utc_now", return_value=fixed_now), client:
        q0 = client.get("/api/training/queue?tz=UTC").json()
        assert q0["summary"]["daily_goal"] == 10
        assert q0["summary"]["daily_goal_target"] == 4
        assert q0["summary"]["practiced_today_count"] == 0

        with sf() as db:
            for d_id in drill_ids[:2]:
                db.add(
                    TrainingAttempt(
                        user_id=user_id,
                        linked_account_id=acct_id,
                        drill_id=d_id,
                        mode="drill",
                        primary_theme="hung_piece",
                        theme_tags="|hung_piece|",
                        candidate_uci="d2d4",
                        verdict="solved",
                        hints_used=0,
                        win_prob_loss_vs_best=0.0,
                        attempted_at=fixed_now - timedelta(minutes=5),
                    )
                )
                drill_obj = db.get(TrainingDrill, d_id)
                assert drill_obj is not None
                drill_obj.status = "review"
                drill_obj.due_at = fixed_now + timedelta(days=2)
            db.commit()

        q2 = client.get("/api/training/queue?tz=UTC").json()
        assert q2["summary"]["practiced_today_count"] == 2
        assert q2["summary"]["daily_goal_target"] == 4


def test_daily_goal_local_midnight_boundary() -> None:
    """Attempts before local midnight do NOT count; attempts after local midnight DO count."""
    client, sf, user_id, acct_id = _make_session_factory()
    # 2026-12-23 01:00 UTC:
    # - Africa/Cairo (UTC+2): 2026-12-23 03:00 local -> midnight was 2026-12-22 22:00 UTC
    # - America/New_York (UTC-5): 2026-12-22 20:00 local -> midnight was 2026-12-22 05:00 UTC
    fixed_now = datetime(2026, 12, 23, 1, 0, tzinfo=UTC)

    with sf() as db:
        drill_ids = _seed_due_drills(
            db,
            user_id=user_id,
            acct_id=acct_id,
            count=12,
            played_at=fixed_now - timedelta(days=2),
        )
        # Attempt 1: 2026-12-22 21:30 UTC (23:30 Cairo Dec 22 = yesterday; 16:30 NY = today)
        db.add(
            TrainingAttempt(
                user_id=user_id,
                linked_account_id=acct_id,
                drill_id=drill_ids[0],
                mode="drill",
                primary_theme="hung_piece",
                theme_tags="|hung_piece|",
                candidate_uci="d2d4",
                verdict="solved",
                hints_used=0,
                win_prob_loss_vs_best=0.0,
                attempted_at=datetime(2026, 12, 22, 21, 30, tzinfo=UTC),
            )
        )
        # Attempt 2: 2026-12-22 22:05 UTC (00:05 Cairo Dec 23 = today; 17:05 NY = today)
        db.add(
            TrainingAttempt(
                user_id=user_id,
                linked_account_id=acct_id,
                drill_id=drill_ids[1],
                mode="drill",
                primary_theme="hung_piece",
                theme_tags="|hung_piece|",
                candidate_uci="d2d4",
                verdict="solved",
                hints_used=0,
                win_prob_loss_vs_best=0.0,
                attempted_at=datetime(2026, 12, 22, 22, 5, tzinfo=UTC),
            )
        )
        db.commit()

    with patch("app.api.training.utc_now", return_value=fixed_now), client:
        cairo_q = client.get("/api/training/queue?tz=Africa/Cairo").json()
        assert cairo_q["summary"]["practiced_today_count"] == 1

        ny_q = client.get("/api/training/queue?tz=America/New_York").json()
        assert ny_q["summary"]["practiced_today_count"] == 2

        # Also verify tz_offset_minutes fallback (JS convention: UTC+2 -> -120, UTC-5 -> +300)
        cairo_offset_q = client.get("/api/training/queue?tz_offset_minutes=-120").json()
        assert cairo_offset_q["summary"]["practiced_today_count"] == 1

        ny_offset_q = client.get("/api/training/queue?tz_offset_minutes=300").json()
        assert ny_offset_q["summary"]["practiced_today_count"] == 2


def test_overview_next_steps_uses_calm_daily_goal_copy() -> None:
    """Overview 'Where to go next' card frames Train around today's daily goal, not raw backlog."""
    client, sf, user_id, acct_id = _make_session_factory()
    fixed_now = datetime(2026, 12, 23, 14, 0, tzinfo=UTC)

    with sf() as db:
        drill_ids = _seed_due_drills(
            db,
            user_id=user_id,
            acct_id=acct_id,
            count=25,
            played_at=fixed_now - timedelta(days=1),
        )
        for d_id in drill_ids[:3]:
            db.add(
                TrainingAttempt(
                    user_id=user_id,
                    linked_account_id=acct_id,
                    drill_id=d_id,
                    mode="drill",
                    primary_theme="hung_piece",
                    theme_tags="|hung_piece|",
                    candidate_uci="d2d4",
                    verdict="solved",
                    hints_used=0,
                    win_prob_loss_vs_best=0.0,
                    attempted_at=fixed_now - timedelta(minutes=10),
                )
            )
        db.commit()

    with patch("app.analytics.coach_navigator.utc_now", return_value=fixed_now), client:
        res = client.get("/api/overview/next-steps?tz=UTC")
        assert res.status_code == 200
        steps = res.json()["steps"]
        train_step = next(s for s in steps if s["action"]["kind"] == "train_theme")
        assert "due" not in (train_step["metric_badge"] or "").lower()
        assert "total due" not in train_step["reason"].lower()
        assert "3" in (train_step["metric_badge"] or "")
        assert "10" in (train_step["metric_badge"] or "")
