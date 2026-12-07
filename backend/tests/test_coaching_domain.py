# ruff: noqa: E501
"""Unit tests for Spec 005 deterministic coaching domain modules (FR-004..FR-008)."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from types import SimpleNamespace

import chess
import httpx
import pytest

from app.coaching.clock_diagnostics import (
    compute_game_clock_diagnostics,
    compute_position_sharpness_gap,
    format_human_move_label,
)
from app.coaching.endgame import classify_game_endgame, classify_position_endgame
from app.coaching.opening_book import get_opening_book_catalog
from app.coaching.repertoire_modes import build_four_mode_repertoire, resolve_initiator_tag
from app.coaching.tablebase import lookup_endgame_tablebase
from app.config import Settings
from app.engine.interactive_evaluator import InteractivePositionEvaluator
from app.engine.uci_analyzer import PositionEvaluation, PvLine
from app.schemas import (
    ArchiveRecordSummary,
    ArchiveTrendsRead,
    ColorBreakdownItem,
    ConversionTrendsRead,
    ConversionWindowStats,
    DefenseTrendsRead,
    DefenseWindowStats,
    EngineCoverageRead,
    EngineTrendsRead,
    ErrorProfileRead,
    GameDrilldownDescriptor,
    MetricComparison,
    OpeningFamilyPerformance,
    OpeningRepertoireRead,
    OverviewFilterSlice,
    OverviewResponse,
    PartitionCounts,
    PhaseAccuracyRead,
    PhaseMetricRead,
    RatingTrajectoryRead,
    RecordSplit,
    TerminationProfileRead,
    TimeManagementRead,
    TimeManagementWindowMetrics,
    WindowPartitionSummary,
)


class _StubAnalyzer:
    cached_engine_name = "Stockfish 17.1 (stub)"

    def evaluate_position(
        self, board: chess.Board, *, depth: int, multipv: int, timeout_sec: float, game: object
    ) -> PositionEvaluation:
        legal = list(board.legal_moves)
        pvs = []
        for idx, mv in enumerate(legal[:multipv], start=1):
            pvs.append(
                PvLine(
                    rank=idx,
                    move_uci=mv.uci(),
                    move_san=board.san(mv),
                    san_line=[board.san(mv)],
                    eval_cp=320 if idx == 1 else 100,
                    eval_mate=None,
                    eval_win_prob_white=80.0 if idx == 1 else 60.0,
                )
            )
        return PositionEvaluation(
            eval_cp=320,
            eval_mate=None,
            eval_win_prob_white=80.0,
            is_terminal=False,
            depth=depth,
            top_pvs=pvs,
        )

    def close(self) -> None:
        return None


def test_endgame_six_categories_and_bare_kings():
    assert classify_position_endgame(chess.Board()) == "Non-endgame"
    assert classify_position_endgame(chess.Board("4k3/8/4K3/8/8/8/8/8 w - - 0 1")) == "Pawn"
    assert classify_position_endgame(chess.Board("4k3/4p3/4K3/4P3/8/8/8/8 w - - 0 1")) == "Pawn"
    assert classify_position_endgame(chess.Board("4k3/8/8/8/8/8/R7/4K2r w - - 0 1")) == "Rook"
    assert (
        classify_position_endgame(chess.Board("4k3/8/8/3B4/8/8/4n3/4K3 w - - 0 1")) == "Minor-piece"
    )
    assert (
        classify_position_endgame(chess.Board("4k3/8/8/3B4/8/8/R7/4K3 w - - 0 1")) == "Rook+Minor"
    )
    assert classify_position_endgame(chess.Board("4k3/8/8/3Q4/8/8/4q3/4K3 w - - 0 1")) == "Queen"


def test_game_endgame_pre_move_entry_and_monotonic_promotion():
    # Move 1 enters endgame in Pawn endgame (pre-move B_0 is K+P vs K+P) and promotes to Queen on B_1,
    # followed by another pawn promotion pushing material > 26; final_type MUST stay monotonic (Queen, NOT Non-endgame!)
    init_fen = "4k3/P1P1P3/8/8/8/8/p1p5/4K3 w - - 0 1"
    plies = [
        SimpleNamespace(
            ply_number=1,
            phase="endgame",
            fen="Q3k3/2P1P3/8/8/8/8/p1p5/4K3 b - - 0 1",
        ),
        SimpleNamespace(
            ply_number=2,
            phase="endgame",
            fen="Q3k3/2P1P3/8/8/8/8/2p5/q3K3 w - - 0 2",
        ),
        SimpleNamespace(
            ply_number=3,
            phase="endgame",
            fen="Q1Q1k3/4P3/8/8/8/8/2p5/q3K3 b - - 0 2",
        ),
        SimpleNamespace(
            ply_number=4,
            phase="endgame",
            fen="Q1Q1k3/4P3/8/8/8/8/8/q1q1K3 w - - 0 3",
        ),
    ]
    res = classify_game_endgame(initial_fen=init_fen, plies=plies)
    assert res.reached is True
    assert res.first_endgame_ply == 1
    assert res.entry_type == "Pawn"
    assert res.final_type == "Queen"

    # Non-endgame game parity
    mid_only = [SimpleNamespace(ply_number=1, phase="opening", fen=chess.STARTING_FEN)]
    res_mid = classify_game_endgame(initial_fen=None, plies=mid_only)
    assert res_mid.reached is False
    assert res_mid.entry_type == "Non-endgame"
    assert res_mid.final_type == "Non-endgame"


def test_clock_diagnostics_move1_none_rushed_cap_single_pv_and_unanalyzed():
    # Verify human move label formatting
    assert format_human_move_label(ply_number=0) == "Start"
    assert format_human_move_label(ply_number=1, san="e4", side_to_move="white") == "1. e4"
    assert format_human_move_label(ply_number=2, san="c5", side_to_move="black") == "1… c5"

    # Verify multipv < 2 sharpness gap returns None (NOT 0.0) when legal_moves > 1
    assert (
        compute_position_sharpness_gap(
            legal_moves_count=20,
            top_pvs=[{"eval_win_prob_white": 55.0}],
            side_to_move="white",
        )
        is None
    )
    assert (
        compute_position_sharpness_gap(legal_moves_count=1, top_pvs=[], side_to_move="white") == 0.0
    )

    # Daily game -> not applicable
    daily = compute_game_clock_diagnostics(
        time_class="daily", player_color="white", initial_fen=None, plies=[], is_analyzed=True
    )
    assert daily.applicable is False

    # Construct 30+0 Rapid game where avg_think ~ 115s -> 55s MUST NOT trigger rushed_critical_mistake (Rapid cap = 10s)!
    # Also test:
    # - Move 1 White has time_spent_sec=None -> excluded from avg, think_quality=None (NEVER 'normal')
    # - Single-PV long think (>1 legal move, 1 PV) -> sharpness_gap=None -> NEVER false 'wasted_think'
    # - Forced single-legal-move long think -> 'wasted_think'
    # - Fast 2.5s critical blunder -> 'rushed_critical_mistake'
    # - Long think on sharp best move -> 'justified_think'
    b0 = chess.Board()
    b1 = b0.copy()
    b1.push_san("e4")
    b2 = b1.copy()
    b2.push_san("e5")
    # Forced single legal move position for White (king in check with only 1 legal move Kxg2)
    forced_pre = "7k/8/8/8/8/8/6q1/7K w - - 0 1"
    forced_post = "7k/8/8/8/8/8/6K1/8 b - - 0 1"

    plies = [
        # Ply 1: Move 1 White (time_spent_sec=None -> must be None, not 'normal')
        SimpleNamespace(
            ply_number=1,
            side_to_move="white",
            san="e4",
            fen=b1.fen(),
            time_spent_sec=None,
            clock_remaining_sec=1800.0,
            classification="best",
            is_critical=False,
            is_time_trouble=False,
            top_pvs=[{"eval_win_prob_white": 52.0}, {"eval_win_prob_white": 51.0}],
        ),
        SimpleNamespace(
            ply_number=2,
            side_to_move="black",
            san="e5",
            fen=b2.fen(),
            time_spent_sec=None,
            clock_remaining_sec=1800.0,
            classification="best",
            is_critical=False,
            is_time_trouble=False,
            top_pvs=[{"eval_win_prob_white": 52.0}, {"eval_win_prob_white": 51.0}],
        ),
        # Ply 3: 55s think on critical blunder with avg ~115s (<= 0.5*avg, but > 10s Rapid rushed cap -> normal, NOT rushed!)
        SimpleNamespace(
            ply_number=3,
            side_to_move="white",
            san="Nf3",
            fen=b2.fen(),
            time_spent_sec=55.0,
            clock_remaining_sec=1745.0,
            classification="blunder",
            is_critical=True,
            is_time_trouble=False,
            top_pvs=[{"eval_win_prob_white": 75.0}, {"eval_win_prob_white": 50.0}],
        ),
        SimpleNamespace(
            ply_number=4,
            side_to_move="black",
            san="Nc6",
            fen=b2.fen(),
            time_spent_sec=10.0,
            clock_remaining_sec=1790.0,
            classification="best",
            is_critical=False,
            is_time_trouble=False,
            top_pvs=[{"eval_win_prob_white": 50.0}, {"eval_win_prob_white": 50.0}],
        ),
        # Ply 5: Long think (260s) with only 1 stored PV on multi-move board -> sharpness_gap=None -> NOT wasted_think!
        SimpleNamespace(
            ply_number=5,
            side_to_move="white",
            san="Bc4",
            fen=b2.fen(),
            time_spent_sec=260.0,
            clock_remaining_sec=1485.0,
            classification="best",
            is_critical=False,
            is_time_trouble=False,
            top_pvs=[{"eval_win_prob_white": 54.0}],
        ),
        SimpleNamespace(
            ply_number=6,
            side_to_move="black",
            san="Nf6",
            fen=forced_pre,
            time_spent_sec=10.0,
            clock_remaining_sec=1780.0,
            classification="best",
            is_critical=False,
            is_time_trouble=False,
            top_pvs=[{"eval_win_prob_white": 50.0}, {"eval_win_prob_white": 50.0}],
        ),
        # Ply 7: Long think (260s >= 2 * avg) on forced single-legal-move board -> wasted_think!
        SimpleNamespace(
            ply_number=7,
            side_to_move="white",
            san="Kxg2",
            fen=forced_post,
            time_spent_sec=260.0,
            clock_remaining_sec=1225.0,
            classification="best",
            is_critical=False,
            is_time_trouble=False,
            top_pvs=[],
        ),
        SimpleNamespace(
            ply_number=8,
            side_to_move="black",
            san="Kg8",
            fen=b2.fen(),
            time_spent_sec=10.0,
            clock_remaining_sec=1770.0,
            classification="best",
            is_critical=False,
            is_time_trouble=False,
            top_pvs=[{"eval_win_prob_white": 50.0}, {"eval_win_prob_white": 50.0}],
        ),
        # Ply 9: Fast 2.5s critical blunder (not time trouble) -> rushed_critical_mistake!
        SimpleNamespace(
            ply_number=9,
            side_to_move="white",
            san="d3",
            fen=b2.fen(),
            time_spent_sec=2.5,
            clock_remaining_sec=1222.5,
            classification="blunder",
            is_critical=True,
            is_time_trouble=False,
            top_pvs=[{"eval_win_prob_white": 72.0}, {"eval_win_prob_white": 48.0}],
        ),
        SimpleNamespace(
            ply_number=10,
            side_to_move="black",
            san="d6",
            fen=b2.fen(),
            time_spent_sec=10.0,
            clock_remaining_sec=1760.0,
            classification="best",
            is_critical=False,
            is_time_trouble=False,
            top_pvs=[{"eval_win_prob_white": 50.0}, {"eval_win_prob_white": 50.0}],
        ),
        # Ply 11: Long think (260s) on sharp best move -> justified_think!
        SimpleNamespace(
            ply_number=11,
            side_to_move="white",
            san="Nc3",
            fen=b2.fen(),
            time_spent_sec=260.0,
            clock_remaining_sec=962.5,
            classification="best",
            is_critical=True,
            is_time_trouble=False,
            top_pvs=[{"eval_win_prob_white": 80.0}, {"eval_win_prob_white": 55.0}],
        ),
        SimpleNamespace(
            ply_number=12,
            side_to_move="black",
            san="Be7",
            fen=b2.fen(),
            time_spent_sec=10.0,
            clock_remaining_sec=1750.0,
            classification="best",
            is_critical=False,
            is_time_trouble=False,
            top_pvs=[{"eval_win_prob_white": 50.0}, {"eval_win_prob_white": 50.0}],
        ),
        # Extra normal moves so avg ~ 115s and 2*avg ~ 230s < 260s!
        SimpleNamespace(
            ply_number=13,
            side_to_move="white",
            san="a3",
            fen=b2.fen(),
            time_spent_sec=30.0,
            clock_remaining_sec=932.5,
            classification="good",
            is_critical=False,
            is_time_trouble=False,
            top_pvs=[{"eval_win_prob_white": 55.0}, {"eval_win_prob_white": 54.0}],
        ),
        SimpleNamespace(
            ply_number=14,
            side_to_move="black",
            san="a6",
            fen=b2.fen(),
            time_spent_sec=10.0,
            clock_remaining_sec=1740.0,
            classification="best",
            is_critical=False,
            is_time_trouble=False,
            top_pvs=[{"eval_win_prob_white": 50.0}, {"eval_win_prob_white": 50.0}],
        ),
        SimpleNamespace(
            ply_number=15,
            side_to_move="white",
            san="h3",
            fen=b2.fen(),
            time_spent_sec=40.0,
            clock_remaining_sec=892.5,
            classification="good",
            is_critical=False,
            is_time_trouble=False,
            top_pvs=[{"eval_win_prob_white": 55.0}, {"eval_win_prob_white": 54.0}],
        ),
        SimpleNamespace(
            ply_number=16,
            side_to_move="black",
            san="h6",
            fen=b2.fen(),
            time_spent_sec=10.0,
            clock_remaining_sec=1730.0,
            classification="best",
            is_critical=False,
            is_time_trouble=False,
            top_pvs=[{"eval_win_prob_white": 50.0}, {"eval_win_prob_white": 50.0}],
        ),
        SimpleNamespace(
            ply_number=17,
            side_to_move="white",
            san="O-O",
            fen=b2.fen(),
            time_spent_sec=20.0,
            clock_remaining_sec=872.5,
            classification="good",
            is_critical=False,
            is_time_trouble=False,
            top_pvs=[{"eval_win_prob_white": 55.0}, {"eval_win_prob_white": 54.0}],
        ),
    ]

    diag = compute_game_clock_diagnostics(
        time_class="rapid",
        player_color="white",
        initial_fen=None,
        plies=plies,
        is_analyzed=True,
    )
    by_ply = {m.ply_number: m for m in diag.moves}
    assert diag.applicable is True
    assert by_ply[1].is_long_think is None
    assert by_ply[1].think_quality is None
    assert by_ply[3].think_quality == "normal"  # 55s capped cleanly!
    assert by_ply[5].sharpness_gap is None
    assert by_ply[5].think_quality == "normal"  # never false wasted_think on 1-PV!
    assert by_ply[7].legal_moves_count == 1
    assert by_ply[7].think_quality == "wasted_think"
    assert by_ply[9].think_quality == "rushed_critical_mistake"
    assert by_ply[11].think_quality == "justified_think"

    # Unanalyzed game returns raw clocks with think_quality=None
    unanalyzed = compute_game_clock_diagnostics(
        time_class="rapid",
        player_color="white",
        initial_fen=None,
        plies=plies,
        is_analyzed=False,
    )
    assert unanalyzed.applicable is True
    assert all(m.think_quality is None for m in unanalyzed.moves)


def test_bundled_cc0_opening_book_legality_and_speed():
    t0 = time.monotonic()
    catalog = get_opening_book_catalog()
    elapsed_ms = (time.monotonic() - t0) * 1000
    assert len(catalog.entries) >= 30
    assert elapsed_ms < 200  # first load

    # Lookup speed (< 50ms NFR)
    b = chess.Board()
    for mv in ("e4", "c5", "Nf3", "d6"):
        b.push_san(mv)
    t1 = time.monotonic()
    hit = catalog.lookup_by_board(b)
    assert (time.monotonic() - t1) * 1000 < 50.0
    assert hit["found"] is True
    assert hit["family_key"] == "sicilian-defense"
    assert len(hit["counter_lines"]) >= 1

    # Query match
    matches = catalog.lookup_by_query("slav-defense")
    assert matches and matches[0].eco == "D10"
    assert resolve_initiator_tag(family_key="sicilian-defense", player_color="white") == "faced"
    assert resolve_initiator_tag(family_key="london-system", player_color="white") == "played"
    assert resolve_initiator_tag(family_key="kings-pawn-game", player_color="white") == "mutual"


def _dummy_overview(*, color_filter: str = "both", analyzed_count: int = 20) -> OverviewResponse:
    now = datetime.now(UTC)
    dd = GameDrilldownDescriptor(label="Sample games", expected_count=10)
    mc = MetricComparison(
        overall=50.0,
        recent=50.0,
        baseline=50.0,
        delta=0.0,
        sample_overall=20,
        sample_recent=10,
        sample_baseline=10,
        min_sample_required=10,
        confidence="low",
        status="ok",
    )
    rs = RecordSplit(wins=10, draws=2, losses=8, total=20, score_pct=55.0)
    pc = PartitionCounts(overall=10, recent=5, baseline=5)
    tt_win = TimeManagementWindowMetrics(
        clocked_analyzed_games=analyzed_count,
        games_with_time_trouble=0,
        tt_moves=0,
        tt_games=0,
        normal_moves=0,
        normal_games=0,
        within_slice_confidence="insufficient",
        within_slice_status="insufficient_data",
    )
    white_openings = [
        # Unclassified must be excluded from ALL 4 modes
        OpeningFamilyPerformance(
            color="white",
            family_key="unclassified",
            display_name="Unclassified Opening",
            total_games=15,
            wins=12,
            draws=0,
            losses=3,
            overall_score_pct=80.0,
            recent_games=5,
            baseline_games=10,
            confidence="insufficient",
            drilldown=dd,
        ),
        # Proven strength -> Double Down
        OpeningFamilyPerformance(
            color="white",
            family_key="london-system",
            display_name="London System",
            total_games=40,
            wins=24,
            draws=4,
            losses=12,
            overall_score_pct=65.0,
            recent_games=15,
            recent_score_pct=66.0,
            baseline_games=25,
            baseline_score_pct=64.0,
            delta_score_pct=2.0,
            confidence="moderate",
            drilldown=dd,
        ),
        # Strong overall (58%) BUT eligible sharp recent drop (-12pp) -> Revise & Counter takes precedence!
        OpeningFamilyPerformance(
            color="white",
            family_key="italian-game",
            display_name="Italian Game",
            total_games=30,
            wins=17,
            draws=1,
            losses=12,
            overall_score_pct=58.3,
            recent_games=10,
            recent_score_pct=48.0,
            baseline_games=20,
            baseline_score_pct=60.0,
            delta_score_pct=-12.0,
            confidence="low",
            drilldown=dd,
        ),
        # Consistent leak faced as White -> Revise & Counter ('faced')
        OpeningFamilyPerformance(
            color="white",
            family_key="sicilian-defense",
            display_name="Sicilian Defense",
            total_games=25,
            wins=9,
            draws=2,
            losses=14,
            overall_score_pct=40.0,
            recent_games=10,
            baseline_games=15,
            confidence="low",
            drilldown=dd,
        ),
        # Hidden gem: strictly 3..9 games, high score
        OpeningFamilyPerformance(
            color="white",
            family_key="vienna-game",
            display_name="Vienna Game",
            total_games=7,
            wins=5,
            draws=1,
            losses=1,
            overall_score_pct=78.6,
            recent_games=3,
            baseline_games=4,
            confidence="insufficient",
            drilldown=dd,
        ),
    ]
    black_openings = [
        OpeningFamilyPerformance(
            color="black",
            family_key="caro-kann-defense",
            display_name="Caro-Kann Defense",
            total_games=22,
            wins=13,
            draws=2,
            losses=7,
            overall_score_pct=63.6,
            recent_games=10,
            baseline_games=12,
            confidence="low",
            drilldown=dd,
        ),
    ]
    return OverviewResponse(
        filters=OverviewFilterSlice(color=color_filter),  # type: ignore[arg-type]
        partition=WindowPartitionSummary(
            computed_at=now,
            window="last_30_games",
            overall_games=100,
            recent_games=30,
            baseline_games=70,
            overall_analyzed=analyzed_count,
            recent_analyzed=min(analyzed_count, 30),
            baseline_analyzed=max(0, analyzed_count - 30),
            total_archive_games=100,
            unrated_games_in_slice=0,
        ),
        key_signals=[],
        archive=ArchiveTrendsRead(
            record=ArchiveRecordSummary(
                overall=rs,
                recent=rs,
                baseline=rs,
                score_comparison=mc,
                recent_drilldown=dd,
                overall_drilldown=dd,
            ),
            color_breakdown=[
                ColorBreakdownItem(
                    color="white",
                    overall=rs,
                    recent=rs,
                    baseline=rs,
                    score_comparison=mc,
                    drilldown=dd,
                ),
                ColorBreakdownItem(
                    color="black",
                    overall=rs,
                    recent=rs,
                    baseline=rs,
                    score_comparison=mc,
                    drilldown=dd,
                ),
            ],
            time_control_breakdown=[],
            rating_trajectory=RatingTrajectoryRead(
                available_pools=[],
                total_rated_games=100,
                recent_rated_games=30,
                baseline_rated_games=70,
                points=[],
            ),
            terminations=TerminationProfileRead(
                wins_total=pc,
                losses_total=pc,
                draws_total=pc,
                draw_rate=mc,
                win_categories=[],
                loss_categories=[],
                draw_categories=[],
            ),
            openings=OpeningRepertoireRead(white=white_openings, black=black_openings),
        ),
        engine=EngineTrendsRead(
            coverage=EngineCoverageRead(
                total_matching_games=100,
                analyzed_matching_games=analyzed_count,
                recent_total_games=30,
                recent_analyzed_games=min(analyzed_count, 30),
                baseline_total_games=70,
                baseline_analyzed_games=max(0, analyzed_count - 30),
                eligible_player_move_games_overall=analyzed_count,
                eligible_player_move_games_recent=min(analyzed_count, 30),
                eligible_player_move_games_baseline=max(0, analyzed_count - 30),
                has_sufficient_comparison_coverage=analyzed_count >= 20,
            ),
            overall_accuracy=mc,
            overall_accuracy_drilldown=dd,
            player_acpl=mc,
            phases=PhaseAccuracyRead(
                opening=PhaseMetricRead(accuracy=mc, drilldown=dd),
                middlegame=PhaseMetricRead(accuracy=mc, drilldown=dd),
                endgame=PhaseMetricRead(accuracy=mc, drilldown=dd),
            ),
            errors=ErrorProfileRead(
                total_player_moves_overall=500,
                total_player_moves_recent=200,
                total_player_moves_baseline=300,
                blunders_per_game=mc,
                blunders_per_100=mc,
                mistakes_per_game=mc,
                mistakes_per_100=mc,
                inaccuracies_per_game=mc,
                inaccuracies_per_100=mc,
                missed_opportunities_per_game=mc,
                missed_opportunities_per_100=mc,
                blunders_mistakes_per_100=mc,
                drilldown=dd,
            ),
            conversion=ConversionTrendsRead(
                overall=ConversionWindowStats(
                    winning_games=10, converted=7, unconverted=3, drawn=1, lost=2, rate_pct=70.0
                ),
                recent=ConversionWindowStats(
                    winning_games=5, converted=3, unconverted=2, drawn=1, lost=1, rate_pct=60.0
                ),
                baseline=ConversionWindowStats(
                    winning_games=5, converted=4, unconverted=1, drawn=0, lost=1, rate_pct=80.0
                ),
                comparison=mc,
                converted_drilldown=dd,
                unconverted_drilldown=dd,
                all_drilldown=dd,
            ),
            defense=DefenseTrendsRead(
                overall=DefenseWindowStats(
                    worse_games=10, saved=3, won=1, drawn=2, lost=7, rate_pct=30.0
                ),
                recent=DefenseWindowStats(
                    worse_games=5, saved=1, won=0, drawn=1, lost=4, rate_pct=20.0
                ),
                baseline=DefenseWindowStats(
                    worse_games=5, saved=2, won=1, drawn=1, lost=3, rate_pct=40.0
                ),
                comparison=mc,
                saved_drilldown=dd,
                lost_drilldown=dd,
                all_drilldown=dd,
            ),
            time_management=TimeManagementRead(
                status="insufficient_data",
                overall=tt_win,
                recent=tt_win,
                baseline=tt_win,
                game_rate_comparison=mc,
                tt_error_rate_comparison=mc,
                drilldown=dd,
            ),
        ),
    )


def test_repertoire_modes_disjoint_unclassified_excluded_single_color_and_archive_only():
    rep = build_four_mode_repertoire(_dummy_overview(color_filter="both", analyzed_count=20))
    dd_keys = {(x["family_key"], x["color"]) for x in rep["double_down"]}
    rc_keys = {(x["family_key"], x["color"]) for x in rep["revise_and_counter"]}
    hg_keys = {(x["family_key"], x["color"]) for x in rep["hidden_gems"]}
    new_keys = {(x["family_key"], x["color"]) for x in rep["new_openings_to_try"]}

    # Unclassified MUST NOT appear anywhere
    all_keys = {k for k, _ in (dd_keys | rc_keys | hg_keys | new_keys)}
    assert "unclassified" not in all_keys

    # Strictly disjoint historical buckets; Italian Game (-12pp regression) MUST be in Revise & Counter ONLY
    assert dd_keys.isdisjoint(rc_keys)
    assert dd_keys.isdisjoint(hg_keys)
    assert rc_keys.isdisjoint(hg_keys)
    assert ("italian-game", "white") in rc_keys
    assert ("italian-game", "white") not in dd_keys
    assert ("london-system", "white") in dd_keys
    assert ("vienna-game", "white") in hg_keys

    # Sicilian faced as White gets Alapin counter line
    sic = next(x for x in rep["revise_and_counter"] if x["family_key"] == "sicilian-defense")
    assert sic["initiator_tag"] == "faced"
    assert len(sic["book_lines"]) >= 1

    # Single-color filter evaluates strictly active color
    rep_white = build_four_mode_repertoire(_dummy_overview(color_filter="white", analyzed_count=0))
    assert rep_white["style_profile"]["source"] == "archive_only"
    for mode in ("double_down", "revise_and_counter", "hidden_gems", "new_openings_to_try"):
        assert all(item["color"] == "white" for item in rep_white[mode])


@pytest.mark.asyncio
async def test_tablebase_skips_over_7_pieces_and_falls_back_on_error():
    settings = Settings(tablebase_enabled=True, tablebase_timeout_sec=1.0)
    evaluator = InteractivePositionEvaluator(settings=settings, analyzer=_StubAnalyzer())
    try:
        # > 7 pieces: immediately not_applicable with zero HTTP calls
        called = False

        def fail_handler(req: httpx.Request) -> httpx.Response:
            nonlocal called
            called = True
            return httpx.Response(500)

        async with httpx.AsyncClient(transport=httpx.MockTransport(fail_handler)) as client:
            res_start = await lookup_endgame_tablebase(
                board=chess.Board(),
                settings=settings,
                interactive_evaluator=evaluator,
                http_client=client,
            )
            assert res_start.applicable is False
            assert res_start.source == "not_applicable"
            assert called is False

            # <= 7 pieces + 429 rate-limit -> automatic deterministic local Stockfish fallback
            tb_board = chess.Board("4k3/4P3/4K3/8/8/8/8/8 w - - 0 1")
            res_fb = await lookup_endgame_tablebase(
                board=tb_board,
                settings=settings,
                interactive_evaluator=evaluator,
                http_client=client,
            )
            assert called is True
            assert res_fb.applicable is True
            assert res_fb.source == "local_engine_fallback"
            assert res_fb.outcome == "win"
            assert len(res_fb.best_moves) >= 1

        # <= 7 pieces + 200 Syzygy response
        def ok_handler(req: httpx.Request) -> httpx.Response:
            assert "User-Agent" in req.headers
            return httpx.Response(
                200,
                json={
                    "category": "win",
                    "dtz": 12,
                    "dtm": 15,
                    "moves": [{"uci": "e6f6", "category": "loss", "dtz": -11}],
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(ok_handler)) as client:
            res_ok = await lookup_endgame_tablebase(
                board=chess.Board("4k3/4P3/4K3/8/8/8/8/8 w - - 0 1"),
                settings=settings,
                interactive_evaluator=evaluator,
                http_client=client,
            )
            assert res_ok.source == "tablebase"
            assert res_ok.outcome == "win"
            assert res_ok.best_moves[0].san == "Kf6"
    finally:
        evaluator.close()


async def test_tablebase_fallback_handles_engine_unavailable_cleanly():
    from app.coaching.tools import ToolExecutionContext, tool_analyze_candidate_line
    from app.engine.interactive_evaluator import InteractiveEngineUnavailableError

    class _UnavailableEvaluator:
        def __init__(self) -> None:
            self.calls = 0

        async def evaluate(self, **_kwargs):
            self.calls += 1
            raise InteractiveEngineUnavailableError("Stockfish binary missing")

    settings = Settings(tablebase_enabled=False)
    ev = _UnavailableEvaluator()
    tb = await lookup_endgame_tablebase(
        board=chess.Board("4k3/4P3/4K3/8/8/8/8/8 w - - 0 1"),
        settings=settings,
        interactive_evaluator=ev,  # type: ignore[arg-type]
    )
    assert tb.applicable is True
    assert tb.source == "unavailable"
    assert tb.outcome == "unknown"
    assert tb.best_moves == []
    assert tb.note is not None and "unavailable" in tb.note.lower()

    # Illegal candidate line MUST reject immediately BEFORE calling Stockfish
    ev2 = _UnavailableEvaluator()
    ctx = ToolExecutionContext(
        session_factory=None,  # type: ignore[arg-type]
        user_id=1,
        linked_account_id=1,
        settings=settings,
        interactive_evaluator=ev2,  # type: ignore[arg-type]
    )
    illegal_res = await tool_analyze_candidate_line(
        ctx, {"candidate_moves": ["Qxh8"]}
    )
    assert illegal_res["ok"] is False
    assert illegal_res["legal"] is False
    assert ev2.calls == 0
