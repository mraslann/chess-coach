"""Coach tool enrichment, P1-2 verifier non-collision & zero-key safety tests (T018)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session, sessionmaker

from app.analysis.patterns import PATTERNS_VERSION
from app.analytics.habits_service import get_player_habits
from app.analytics.overview_service import get_player_overview
from app.coaching.repertoire_modes import build_four_mode_repertoire
from app.coaching.tools import (
    ToolExecutionContext,
    tool_get_game_context,
    tool_query_player_patterns,
)
from app.coaching.verifier import VerificationCounter, match_verified_drilldown
from app.engine.interactive_evaluator import InteractivePositionEvaluator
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


def _seed_habits_coach_fixture(session_factory: sessionmaker[Session]) -> tuple[int, int, int]:
    import chess

    b0 = chess.Board()
    b1 = b0.copy(stack=False)
    b1.push_uci("e2e4")

    with session_factory() as db:
        user = User(slug=DEFAULT_LOCAL_USER_SLUG, display_name=DEFAULT_LOCAL_USER_NAME)
        db.add(user)
        db.flush()
        acc = LinkedAccount(
            user_id=user.id,
            platform="chesscom",
            normalized_username="coach_tester",
            display_username="CoachTester",
        )
        db.add(acc)
        db.flush()

        base = datetime(2026, 12, 1, 9, 0, 0, tzinfo=UTC)
        first_game_id = 0
        for i in range(6):
            g = Game(
                user_id=user.id,
                linked_account_id=acc.id,
                platform="chesscom",
                external_game_id=f"c-{i}",
                external_url=f"https://www.chess.com/game/live/c-{i}",
                started_at=base + timedelta(minutes=i * 12),
                played_at=base + timedelta(minutes=i * 12 + 10),
                time_class="rapid" if i < 4 else "blitz",
                time_control="600",
                rated=True,
                rules="chess",
                player_color="white",
                white_username="CoachTester",
                white_rating=1500,
                black_username="Opp",
                black_rating=1500,
                player_result="loss" if i < 3 else "win",
                termination="resigned",
                ply_count=1,
                pgn="1. e4 *",
                analysis_status="analyzed",
            )
            db.add(g)
            db.flush()
            if i == 0:
                first_game_id = g.id

            db.add(
                GamePly(
                    game_id=g.id,
                    ply_number=1,
                    side_to_move="white",
                    san="e4",
                    uci="e2e4",
                    fen=b1.fen(),
                    eval_cp=20,
                    eval_win_prob_white=52.0,
                    win_prob_loss=8.0,
                    best_move_uci="d2d4",
                    phase="endgame",
                    classification="inaccuracy",
                )
            )
            db.add(
                GameAnalysisSummary(
                    game_id=g.id,
                    engine_name="Stockfish 17.1",
                    analysis_depth=14,
                    multipv_count=3,
                    player_accuracy=77.0,
                    endgame_accuracy=70.0,
                    endgame_entry_type="Rook" if i < 4 else "Minor-piece",
                    endgame_final_type="Rook" if i < 4 else "Minor-piece",
                    endgame_entry_ply=1,
                    endgame_peak_wp=90.0 if i < 2 else 55.0,
                    endgame_worst_wp=30.0,
                    tactical_oversight_count=0,
                    positional_leak_count=1,
                    calculation_error_count=0,
                    patterns_version=PATTERNS_VERSION,
                )
            )
            db.add(
                GameErrorPattern(
                    user_id=user.id,
                    linked_account_id=acc.id,
                    game_id=g.id,
                    ply_number=1,
                    pattern_kind="error_nature",
                    pattern_key="quiet_positional_leak",
                    phase="endgame",
                    win_prob_loss=8.0,
                )
            )
            if i < 4:
                db.add(
                    GameErrorPattern(
                        user_id=user.id,
                        linked_account_id=acc.id,
                        game_id=g.id,
                        ply_number=1,
                        pattern_kind="strategic_motif",
                        pattern_key="gave_up_bishop_pair_open",
                        phase="endgame",
                        win_prob_loss=8.0,
                    )
                )
            if i < 2:
                # 2-game motif must NEVER surface as recurring in query_player_patterns
                db.add(
                    GameErrorPattern(
                        user_id=user.id,
                        linked_account_id=acc.id,
                        game_id=g.id,
                        ply_number=1,
                        pattern_kind="strategic_motif",
                        pattern_key="weakened_castled_king",
                        phase="endgame",
                        win_prob_loss=9.0,
                    )
                )
        db.commit()
        return user.id, acc.id, first_game_id


def test_tools_query_player_patterns_locked_and_non_locked_plus_game_context(
    valid_settings,
    session_factory: sessionmaker[Session],
) -> None:
    """Verify enriched habits on locked AND non-locked slices (P2-3) + get_game_context."""
    user_id, acc_id, game_id = _seed_habits_coach_fixture(session_factory)
    evaluator = InteractivePositionEvaluator(settings=valid_settings)
    try:
        ctx = ToolExecutionContext(
            session_factory=session_factory,
            user_id=user_id,
            linked_account_id=acc_id,
            settings=valid_settings,
            interactive_evaluator=evaluator,
        )

        # 1. Non-locked query_player_patterns (P2-3) returns full verified habits block!
        non_locked = tool_query_player_patterns(
            ctx,
            {
                "time_class": "all",
                "color": "both",
                "rated": "rated_only",
                "window": "last_30_games",
            },
        )
        assert non_locked["ok"] is True
        habits = non_locked["habits"]
        assert len(habits["recurring_strategic_leaks"]) == 1
        assert habits["recurring_strategic_leaks"][0]["motif_key"] == "gave_up_bishop_pair_open"
        assert habits["below_threshold_strategic_motifs_suppressed"] == 1
        assert any(
            e["endgame_type"] == "Rook" and len(e["golden_rules"]) >= 3
            for e in habits["endgame_by_type"]
        )
        # P2-2: Under-sampled tilt & session_fatigue MUST suppress deltas to None in LLM payload!
        tilt_tool = habits["tilt_and_fatigue"]["tilt"]
        fatigue_tool = habits["tilt_and_fatigue"]["session_fatigue"]
        assert tilt_tool is not None and tilt_tool["score_status"] != "ok"
        assert tilt_tool["score_delta_pct"] is None
        assert tilt_tool["accuracy_delta_pct"] is None
        assert fatigue_tool is not None and fatigue_tool["score_status"] != "ok"
        assert fatigue_tool["score_delta_pct"] is None
        assert fatigue_tool["accuracy_delta_pct"] is None

        # 2. get_game_context includes error_patterns & endgame_playbook
        g_ctx = tool_get_game_context(ctx, {"game_id": game_id})
        assert g_ctx["ok"] is True
        assert g_ctx["error_patterns"]["quiet_positional_leaks"] == 1
        leaks_ctx = g_ctx["error_patterns"]["strategic_leaks"]
        assert leaks_ctx[0]["motif_key"] == "gave_up_bishop_pair_open"
        assert g_ctx["endgame_playbook"]["endgame_type"] in {
            "Rook",
            "Pawn",
            "Minor-piece",
            "Rook+Minor",
            "Queen",
        }
    finally:
        evaluator.close()


def test_p1_2_verifier_endgame_vs_unconverted_non_collision_and_case_insensitivity(
    valid_settings,
    session_factory: sessionmaker[Session],
) -> None:
    """P1-2: Rook general != Rook unconverted; case-insensitive Minor-piece; strips fakes."""
    user_id, acc_id, _ = _seed_habits_coach_fixture(session_factory)
    snap_now = datetime(2026, 12, 8, 10, 0, 0, tzinfo=UTC)
    with session_factory() as db:
        ov = get_player_overview(db, user_id=user_id, computed_at=snap_now)
        hb = get_player_habits(db, user_id=user_id, computed_at=snap_now)
    rep = build_four_mode_repertoire(ov)

    evaluator = InteractivePositionEvaluator(settings=valid_settings)
    try:
        ctx = ToolExecutionContext(
            session_factory=session_factory,
            user_id=user_id,
            linked_account_id=acc_id,
            settings=valid_settings,
            interactive_evaluator=evaluator,
        )
        allowed = ctx.lock_overview_snapshot(
            time_class="all",
            color="both",
            rated="rated_only",
            window="last_30_games",
            overview=ov,
            repertoire=rep,
            habits=hb,
        )

        counter = VerificationCounter()
        # General Rook endgame (conversion=None) must NOT return winning_unconverted!
        rook_gen = match_verified_drilldown(
            raw_drilldown={"endgame_type": "rook"},
            allowed_drilldowns=allowed,
            counter=counter,
        )
        assert rook_gen is not None
        assert rook_gen.endgame_type == "Rook"
        assert rook_gen.endgame_conversion_bucket is None
        assert rook_gen.expected_count == 4

        # Unconverted Rook endgame MUST return winning_unconverted (expected_count=2), NOT general!
        rook_unconv = match_verified_drilldown(
            raw_drilldown={
                "endgame_type": "ROOK",
                "endgame_conversion_bucket": "winning_unconverted",
            },
            allowed_drilldowns=allowed,
            counter=counter,
        )
        assert rook_unconv is not None
        assert rook_unconv.endgame_type == "Rook"
        assert rook_unconv.endgame_conversion_bucket == "winning_unconverted"
        assert rook_unconv.expected_count == 2

        # Case-insensitive "minor-piece" + string-form motif + tilt
        minor_dd = match_verified_drilldown(
            raw_drilldown={"endgame_type": "minor-piece"},
            allowed_drilldowns=allowed,
            counter=counter,
        )
        assert minor_dd is not None and minor_dd.endgame_type == "Minor-piece"

        str_motif = match_verified_drilldown(
            raw_drilldown="gave_up_bishop_pair_open",
            allowed_drilldowns=allowed,
            counter=counter,
        )
        assert str_motif is not None and str_motif.strategic_motif == "gave_up_bishop_pair_open"

        str_tilt = match_verified_drilldown(
            raw_drilldown="after_2_plus_losses",
            allowed_drilldowns=allowed,
            counter=counter,
        )
        assert str_tilt is not None and str_tilt.tilt_bucket == "after_2_plus_losses"

        # Suppressed 2-game motif is NOT in allowed_drilldowns -> MUST be stripped!
        suppressed = match_verified_drilldown(
            raw_drilldown={"strategic_motif": "weakened_castled_king"},
            allowed_drilldowns=allowed,
            counter=counter,
        )
        assert suppressed is None
        assert counter.drilldowns_stripped == 1
    finally:
        evaluator.close()


def test_overview_coach_quantified_staleness_and_rolling_window_expiry(
    valid_settings,
    session_factory: sessionmaker[Session],
) -> None:
    """Overview Coach brief reports exact new games/analyses and expires 24h rolling windows."""
    from app.coaching.service import CoachService, canonical_overview_slice_key
    from app.models import OverviewCoachBrief, utc_now

    user_id, acc_id, _ = _seed_habits_coach_fixture(session_factory)
    evaluator = InteractivePositionEvaluator(settings=valid_settings)
    service = CoachService(
        session_factory=session_factory,
        settings=valid_settings,
        interactive_evaluator=evaluator,
    )
    try:
        # 1. Seed a saved brief for last_30_games with older counts (4 games vs actual 6)
        slice_30 = canonical_overview_slice_key(
            time_class="all", color="both", rated="rated_only", window="last_30_games"
        )
        slice_days = canonical_overview_slice_key(
            time_class="all", color="both", rated="rated_only", window="last_30_days"
        )
        empty_brief = {
            "headline": "Cached brief.",
            "coverage_note": None,
            "priorities": [],
            "repertoire": {
                "double_down": [],
                "revise_and_counter": [],
                "hidden_gems": [],
                "new_openings_to_try": [],
            },
        }
        empty_audit = {
            "provider_label": "gemini",
            "model_name": "gemini-3.5-flash",
            "tool_calls": [],
            "verifier_passed": True,
            "variations_checked": 0,
            "variations_stripped": 0,
            "citations_checked": 0,
            "citations_stripped": 0,
            "drilldowns_checked": 0,
            "drilldowns_stripped": 0,
        }
        with session_factory() as db:
            ov_days = get_player_overview(db, user_id=user_id, window="last_30_days")
            db.add(
                OverviewCoachBrief(
                    user_id=user_id,
                    linked_account_id=acc_id,
                    slice_key=slice_30,
                    time_class="all",
                    color="both",
                    rated="rated_only",
                    window="last_30_games",
                    snapshot_overall_games=4,
                    snapshot_analyzed_games=3,
                    snapshot_max_game_id=1,
                    provider_label="gemini",
                    model_name="gemini-3.5-flash",
                    brief_json=empty_brief,
                    audit_json=empty_audit,
                )
            )
            # Rolling 30-day brief with matching counts, but updated 30 hours ago!
            aged_row = OverviewCoachBrief(
                user_id=user_id,
                linked_account_id=acc_id,
                slice_key=slice_days,
                time_class="all",
                color="both",
                rated="rated_only",
                window="last_30_days",
                snapshot_overall_games=ov_days.partition.overall_games,
                snapshot_analyzed_games=ov_days.partition.overall_analyzed,
                snapshot_max_game_id=ov_days.partition.snapshot_max_game_id,
                provider_label="gemini",
                model_name="gemini-3.5-flash",
                brief_json=empty_brief,
                audit_json=empty_audit,
                updated_at=utc_now() - timedelta(hours=30),
            )
            db.add(aged_row)
            db.commit()

            state_30 = service.get_overview_brief_state(
                db,
                user_id=user_id,
                time_class="all",
                color="both",
                rated="rated_only",
                window="last_30_games",
            )
            assert state_30.is_stale is True
            assert state_30.new_games_since_brief == 2
            assert state_30.new_analyzed_since_brief == 3
            assert any("2 new games" in r for r in state_30.stale_reasons)
            assert any("3 newly analyzed games" in r for r in state_30.stale_reasons)

            state_days = service.get_overview_brief_state(
                db,
                user_id=user_id,
                time_class="all",
                color="both",
                rated="rated_only",
                window="last_30_days",
            )
            assert state_days.is_stale is True
            assert state_days.new_games_since_brief == 0
            assert state_days.stale_reasons == ["Rolling date window advanced"]
    finally:
        evaluator.close()
