"""Game-level deterministic Stockfish orchestration and atomic persistence (FR-006, FR-008..014)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

import chess
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.exc import StaleDataError

from app.analysis.patterns import (
    DetectedPatternRow,
    PatternPlyInput,
    classify_game_patterns_and_endgame,
)
from app.analysis.scoring import (
    GamePhase,
    GameSummaryMetrics,
    MoveClassification,
    ScoredPlyInput,
    aggregate_game_summary,
    classify_move,
    compute_ply_losses,
    compute_pv1_pv2_win_prob_gap,
    compute_time_trouble,
    detect_phase,
    is_critical_moment,
    mover_had_forced_mate,
    win_prob_for_side,
)
from app.engine.uci_analyzer import EngineAnalyzer
from app.models import AnalysisJob, Game, GameAnalysisSummary, GameErrorPattern, utc_now
from app.training.harvester import harvest_drills_for_game

logger = logging.getLogger(__name__)

DEFAULT_HEARTBEAT_INTERVAL_PLIES = 15


@dataclass(frozen=True)
class PlySnapshot:
    """Immutable ply input extracted before releasing the DB session."""

    ply_number: int
    side_to_move: str
    san: str
    uci: str
    clock_remaining_sec: float | None
    time_spent_sec: float | None


@dataclass(frozen=True)
class GameAnalysisSnapshot:
    """Immutable game + job input extracted during job claim (zero DB session held in engine)."""

    game_id: int
    job_id: int
    user_id: int
    initial_fen: str | None
    player_color: str
    time_class: str
    time_control: str
    target_depth: int
    depth_preset: str
    plies: tuple[PlySnapshot, ...]


@dataclass(frozen=True)
class AnalyzedPlyResult:
    """Deterministic analysis fields computed for a single GamePly."""

    ply_number: int
    eval_cp: int | None
    eval_mate: int | None
    eval_win_prob_white: float
    win_prob_loss: float
    cpl: int
    best_move_uci: str | None
    best_move_san: str | None
    top_pvs: list[dict[str, Any]]
    phase: GamePhase
    classification: MoveClassification
    is_critical: bool
    is_time_trouble: bool | None


@dataclass(frozen=True)
class GameAnalysisOutput:
    """Complete deterministic output ready for atomic commit."""

    summary: GameSummaryMetrics
    plies: list[AnalyzedPlyResult]
    patterns: tuple[DetectedPatternRow, ...] = ()


def analyze_game_snapshot(
    snapshot: GameAnalysisSnapshot,
    *,
    analyzer: EngineAnalyzer,
    multipv: int,
    timeout_sec: float,
    heartbeat_callback: Callable[[], None] | None = None,
    heartbeat_interval_plies: int = DEFAULT_HEARTBEAT_INTERVAL_PLIES,
) -> GameAnalysisOutput:
    """Run deterministic engine evaluation & scoring strictly in memory (zero DB I/O)."""
    total_plies = len(snapshot.plies)
    if total_plies == 0:
        summary = aggregate_game_summary(
            player_color=snapshot.player_color,
            time_class=snapshot.time_class,
            engine_name=analyzer.engine_name,
            analysis_depth=0,
            multipv_count=multipv,
            initial_eval_cp=None,
            initial_eval_mate=None,
            initial_eval_win_prob_white=None,
            plies=[],
        )
        classified_empty = classify_game_patterns_and_endgame(
            initial_fen=snapshot.initial_fen,
            player_color=snapshot.player_color,
            initial_eval_cp=None,
            initial_eval_mate=None,
            initial_eval_win_prob_white=None,
            plies=[],
        )
        summary = replace(
            summary,
            endgame_entry_type=classified_empty.endgame_entry_type,
            endgame_final_type=classified_empty.endgame_final_type,
            endgame_entry_ply=classified_empty.endgame_entry_ply,
            endgame_peak_wp=classified_empty.endgame_peak_wp,
            endgame_worst_wp=classified_empty.endgame_worst_wp,
            tactical_oversight_count=classified_empty.tactical_oversight_count,
            positional_leak_count=classified_empty.positional_leak_count,
            calculation_error_count=classified_empty.calculation_error_count,
            patterns_version=classified_empty.patterns_version,
        )
        return GameAnalysisOutput(summary=summary, plies=[], patterns=())

    board = chess.Board(snapshot.initial_fen) if snapshot.initial_fen else chess.Board()
    game_token = object()

    # Evaluate initial position B_0 with configured MultiPV
    eval_b0 = analyzer.evaluate_position(
        board,
        depth=snapshot.target_depth,
        multipv=multipv,
        timeout_sec=timeout_sec,
        game=game_token,
    )
    prev_eval = eval_b0

    analyzed_plies: list[AnalyzedPlyResult] = []
    scored_inputs: list[ScoredPlyInput] = []
    pattern_inputs: list[PatternPlyInput] = []
    previous_phase: GamePhase | None = None

    for idx, ply in enumerate(snapshot.plies, start=1):
        legal_moves_count = board.legal_moves.count()
        phase = detect_phase(board, ply.ply_number, previous_phase)
        previous_phase = phase

        best_pv = prev_eval.top_pvs[0] if prev_eval.top_pvs else None
        best_move_uci = best_pv.move_uci if best_pv is not None else None
        best_move_san = best_pv.move_san if best_pv is not None else None
        top_pvs_payload = [pv.to_dict() for pv in prev_eval.top_pvs]

        pv_gap = compute_pv1_pv2_win_prob_gap(
            [pv.eval_win_prob_white for pv in prev_eval.top_pvs],
            ply.side_to_move,
        )
        had_forced_mate = mover_had_forced_mate(prev_eval.eval_mate, ply.side_to_move)

        # Advance board with cumulative move stack preserved from B_0
        move = chess.Move.from_uci(ply.uci)
        if move not in board.legal_moves:
            raise ValueError(
                f"Illegal stored UCI move {ply.uci!r} at ply {ply.ply_number} "
                f"for game {snapshot.game_id}."
            )
        board.push(move)
        fen_after = board.fen()

        # Evaluate post-move position B_k: MultiPV=1 on final position B_P (FR-008)
        next_multipv = 1 if idx == total_plies else multipv
        after_eval = analyzer.evaluate_position(
            board,
            depth=snapshot.target_depth,
            multipv=next_multipv,
            timeout_sec=timeout_sec,
            game=game_token,
        )

        win_prob_loss, cpl = compute_ply_losses(
            side_to_move=ply.side_to_move,
            played_uci=ply.uci,
            best_move_uci=best_move_uci,
            legal_moves_count=legal_moves_count,
            eval_cp_before=prev_eval.eval_cp,
            eval_mate_before=prev_eval.eval_mate,
            wp_white_before=prev_eval.eval_win_prob_white,
            eval_cp_after=after_eval.eval_cp,
            eval_mate_after=after_eval.eval_mate,
            wp_white_after=after_eval.eval_win_prob_white,
        )

        wp_mover_before = win_prob_for_side(prev_eval.eval_win_prob_white, ply.side_to_move)
        wp_mover_after = win_prob_for_side(after_eval.eval_win_prob_white, ply.side_to_move)

        classification = classify_move(
            played_uci=ply.uci,
            best_move_uci=best_move_uci,
            legal_moves_count=legal_moves_count,
            win_prob_loss=win_prob_loss,
            win_prob_mover_before=wp_mover_before,
            win_prob_mover_after=wp_mover_after,
            pv1_pv2_win_prob_gap=pv_gap,
            mover_had_forced_mate_before=had_forced_mate,
        )

        critical = is_critical_moment(
            win_prob_white_before=prev_eval.eval_win_prob_white,
            win_prob_white_after=after_eval.eval_win_prob_white,
            win_prob_loss=win_prob_loss,
            pv1_pv2_win_prob_gap=pv_gap,
            win_prob_mover_before=wp_mover_before,
        )

        time_trouble = compute_time_trouble(
            snapshot.time_class,
            snapshot.time_control,
            ply.clock_remaining_sec,
            ply.time_spent_sec,
        )

        analyzed_plies.append(
            AnalyzedPlyResult(
                ply_number=ply.ply_number,
                eval_cp=after_eval.eval_cp,
                eval_mate=after_eval.eval_mate,
                eval_win_prob_white=after_eval.eval_win_prob_white,
                win_prob_loss=win_prob_loss,
                cpl=cpl,
                best_move_uci=best_move_uci,
                best_move_san=best_move_san,
                top_pvs=top_pvs_payload,
                phase=phase,
                classification=classification,
                is_critical=critical,
                is_time_trouble=time_trouble,
            )
        )
        scored_inputs.append(
            ScoredPlyInput(
                side_to_move=ply.side_to_move,
                eval_cp=after_eval.eval_cp,
                eval_mate=after_eval.eval_mate,
                eval_win_prob_white=after_eval.eval_win_prob_white,
                win_prob_loss=win_prob_loss,
                cpl=cpl,
                phase=phase,
                classification=classification,
                is_critical=critical,
                is_time_trouble=time_trouble,
            )
        )
        # Strictly persisted-ply inputs (never unpersisted B_N.top_pvs) for 100% backfill parity
        pattern_inputs.append(
            PatternPlyInput(
                ply_number=ply.ply_number,
                side_to_move=ply.side_to_move,
                uci=ply.uci,
                fen=fen_after,
                eval_cp=after_eval.eval_cp,
                eval_mate=after_eval.eval_mate,
                eval_win_prob_white=after_eval.eval_win_prob_white,
                win_prob_loss=win_prob_loss,
                best_move_uci=best_move_uci,
                phase=phase,
                classification=classification,
                top_pvs=top_pvs_payload,
            )
        )

        prev_eval = after_eval

        if (
            heartbeat_callback is not None
            and heartbeat_interval_plies > 0
            and idx % heartbeat_interval_plies == 0
        ):
            heartbeat_callback()

    summary = aggregate_game_summary(
        player_color=snapshot.player_color,
        time_class=snapshot.time_class,
        engine_name=analyzer.engine_name,
        analysis_depth=snapshot.target_depth,
        multipv_count=multipv,
        initial_eval_cp=eval_b0.eval_cp,
        initial_eval_mate=eval_b0.eval_mate,
        initial_eval_win_prob_white=eval_b0.eval_win_prob_white,
        plies=scored_inputs,
    )
    classified = classify_game_patterns_and_endgame(
        initial_fen=snapshot.initial_fen,
        player_color=snapshot.player_color,
        initial_eval_cp=eval_b0.eval_cp,
        initial_eval_mate=eval_b0.eval_mate,
        initial_eval_win_prob_white=eval_b0.eval_win_prob_white,
        plies=pattern_inputs,
    )
    summary = replace(
        summary,
        endgame_entry_type=classified.endgame_entry_type,
        endgame_final_type=classified.endgame_final_type,
        endgame_entry_ply=classified.endgame_entry_ply,
        endgame_peak_wp=classified.endgame_peak_wp,
        endgame_worst_wp=classified.endgame_worst_wp,
        tactical_oversight_count=classified.tactical_oversight_count,
        positional_leak_count=classified.positional_leak_count,
        calculation_error_count=classified.calculation_error_count,
        patterns_version=classified.patterns_version,
    )
    return GameAnalysisOutput(summary=summary, plies=analyzed_plies, patterns=classified.patterns)


def commit_game_analysis(
    db: Session,
    *,
    game_id: int,
    job_id: int,
    output: GameAnalysisOutput,
    now_fn: Callable[[], datetime] = utc_now,
) -> bool:
    """Atomically persist ply annotations, game summary, and completion status.

    Verifies BOTH Game and AnalysisJob still exist inside the commit transaction so
    concurrent account unlinks abort cleanly without raising or retrying (FR-006).
    Returns True if committed, False if aborted due to concurrent deletion / non-running job.
    """
    game = db.scalar(
        select(Game)
        .options(
            selectinload(Game.plies),
            selectinload(Game.analysis_summary),
            selectinload(Game.error_patterns),
            selectinload(Game.training_drills),
        )
        .where(Game.id == game_id)
        .with_for_update()
    )
    job = db.get(AnalysisJob, job_id)
    if game is None or job is None:
        db.rollback()
        logger.info(
            "Aborting analysis commit for game %s / job %s: deleted concurrently.",
            game_id,
            job_id,
        )
        return False

    if job.status != "running":
        db.rollback()
        logger.info(
            "Aborting analysis commit for game %s / job %s: job status is %s.",
            game_id,
            job_id,
            job.status,
        )
        return False

    now = now_fn()

    plies_by_number = {ply.ply_number: ply for ply in game.plies}
    for result in output.plies:
        ply_row = plies_by_number.get(result.ply_number)
        if ply_row is None:
            continue
        ply_row.eval_cp = result.eval_cp
        ply_row.eval_mate = result.eval_mate
        ply_row.eval_win_prob_white = result.eval_win_prob_white
        ply_row.win_prob_loss = result.win_prob_loss
        ply_row.cpl = result.cpl
        ply_row.best_move_uci = result.best_move_uci
        ply_row.best_move_san = result.best_move_san
        ply_row.top_pvs = result.top_pvs
        ply_row.phase = result.phase
        ply_row.classification = result.classification
        ply_row.is_critical = result.is_critical
        ply_row.is_time_trouble = result.is_time_trouble

    summary_data = output.summary
    summary_row = game.analysis_summary
    if summary_row is None:
        summary_row = GameAnalysisSummary(game_id=game.id)
        db.add(summary_row)

    summary_row.engine_name = summary_data.engine_name[:120]
    summary_row.analysis_depth = summary_data.analysis_depth
    summary_row.multipv_count = summary_data.multipv_count
    summary_row.analyzed_at = now
    summary_row.initial_eval_cp = summary_data.initial_eval_cp
    summary_row.initial_eval_mate = summary_data.initial_eval_mate
    summary_row.initial_eval_win_prob_white = summary_data.initial_eval_win_prob_white
    summary_row.player_accuracy = summary_data.player_accuracy
    summary_row.opponent_accuracy = summary_data.opponent_accuracy
    summary_row.opening_accuracy = summary_data.opening_accuracy
    summary_row.middlegame_accuracy = summary_data.middlegame_accuracy
    summary_row.endgame_accuracy = summary_data.endgame_accuracy
    summary_row.player_acpl = summary_data.player_acpl
    summary_row.best_count = summary_data.best_count
    summary_row.good_count = summary_data.good_count
    summary_row.inaccuracy_count = summary_data.inaccuracy_count
    summary_row.mistake_count = summary_data.mistake_count
    summary_row.blunder_count = summary_data.blunder_count
    summary_row.missed_opportunity_count = summary_data.missed_opportunity_count
    summary_row.critical_moments_count = summary_data.critical_moments_count
    summary_row.time_trouble_moves_count = summary_data.time_trouble_moves_count
    summary_row.tt_blunder_count = summary_data.tt_blunder_count
    summary_row.tt_mistake_count = summary_data.tt_mistake_count
    summary_row.tt_accuracy_sum = summary_data.tt_accuracy_sum
    summary_row.normal_clock_moves_count = summary_data.normal_clock_moves_count
    summary_row.normal_clock_blunder_count = summary_data.normal_clock_blunder_count
    summary_row.normal_clock_mistake_count = summary_data.normal_clock_mistake_count
    summary_row.normal_clock_accuracy_sum = summary_data.normal_clock_accuracy_sum
    summary_row.peak_win_prob = summary_data.peak_win_prob
    summary_row.worst_win_prob = summary_data.worst_win_prob
    summary_row.peak_advantage_cp = summary_data.peak_advantage_cp
    summary_row.worst_deficit_cp = summary_data.worst_deficit_cp
    summary_row.endgame_entry_type = summary_data.endgame_entry_type
    summary_row.endgame_final_type = summary_data.endgame_final_type
    summary_row.endgame_entry_ply = summary_data.endgame_entry_ply
    summary_row.endgame_peak_wp = summary_data.endgame_peak_wp
    summary_row.endgame_worst_wp = summary_data.endgame_worst_wp
    summary_row.tactical_oversight_count = summary_data.tactical_oversight_count
    summary_row.positional_leak_count = summary_data.positional_leak_count
    summary_row.calculation_error_count = summary_data.calculation_error_count
    summary_row.patterns_version = summary_data.patterns_version

    # Atomically reconcile error patterns by unique key (P0-1: zero duplicate-key IntegrityError
    # on re-analysis and zero premature flush/write-lock before db.commit()).
    existing_by_key = {
        (row.ply_number, row.pattern_kind, row.pattern_key): row for row in game.error_patterns
    }
    reconciled_patterns: list[GameErrorPattern] = []
    seen_keys: set[tuple[int, str, str]] = set()
    for pat in output.patterns:
        key = (pat.ply_number, pat.pattern_kind, pat.pattern_key)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        existing = existing_by_key.get(key)
        if existing is not None:
            existing.user_id = game.user_id
            existing.linked_account_id = game.linked_account_id
            existing.phase = pat.phase
            existing.win_prob_loss = pat.win_prob_loss
            existing.classification = pat.classification
            reconciled_patterns.append(existing)
        else:
            reconciled_patterns.append(
                GameErrorPattern(
                    user_id=game.user_id,
                    linked_account_id=game.linked_account_id,
                    game_id=game.id,
                    ply_number=pat.ply_number,
                    pattern_kind=pat.pattern_kind,
                    pattern_key=pat.pattern_key,
                    phase=pat.phase,
                    win_prob_loss=pat.win_prob_loss,
                    classification=pat.classification,
                )
            )
    game.error_patterns = reconciled_patterns

    game.analysis_status = "analyzed"
    job.status = "completed"
    job.finished_at = now
    job.locked_at = None
    job.error_message = None

    try:
        # Harvest personal mistake drills inside unlink-safety block (P1-3 & P0-3)
        harvest_drills_for_game(
            db,
            game,
            plies=list(game.plies),
            patterns=list(reconciled_patterns),
            summary=summary_row,
            existing_drills=list(game.training_drills),
            now=now,
        )
        db.commit()
    except (IntegrityError, StaleDataError):
        db.rollback()
        if db.get(Game, game_id) is None or db.get(AnalysisJob, job_id) is None:
            logger.info(
                "Aborting analysis commit for game %s / job %s: deleted concurrently.",
                game_id,
                job_id,
            )
            return False
        raise
    return True
