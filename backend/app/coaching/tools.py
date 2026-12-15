"""Five read-only deterministic chess tools strictly scoped to `(user_id, linked_account_id)`."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import chess
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.analytics.endgame_playbook import (
    STRATEGIC_MOTIF_CATALOG,
    TACTICAL_MOTIF_CATALOG,
    get_endgame_playbook,
)
from app.analytics.habits_service import get_player_habits
from app.analytics.overview_service import get_player_overview
from app.coaching.clock_diagnostics import (
    compute_game_clock_diagnostics,
    compute_position_sharpness_gap,
    format_human_move_label,
)
from app.coaching.endgame import classify_game_endgame, classify_position_endgame
from app.coaching.opening_book import get_opening_book_catalog
from app.coaching.providers.base import LLMToolDefinition
from app.coaching.rating_profile import resolve_coaching_level_profile
from app.coaching.repertoire_modes import build_four_mode_repertoire
from app.coaching.tablebase import lookup_endgame_tablebase
from app.config import Settings
from app.engine.interactive_evaluator import (
    InteractiveEngineUnavailableError,
    InteractivePositionEvaluator,
    PositionValidationError,
    build_validated_board,
)
from app.models import Game, utc_now
from app.schemas import GameDrilldownDescriptor, OverviewHabitsResponse, OverviewResponse
from app.training.impact import build_coach_training_summary


@dataclass
class ToolExecutionContext:
    """Ownership-scoped execution context for read-only coaching tools.

    Holds `session_factory` (NOT a long-lived `Session`) so DB connections are checked
    out strictly inside individual read-only DB tool calls and NEVER held open across
    LLM provider or network calls.
    """

    session_factory: sessionmaker[Session]
    user_id: int
    linked_account_id: int
    settings: Settings
    interactive_evaluator: InteractivePositionEvaluator
    # Optional active game / overview cache populated as tools run (used by verifier whitelist)
    active_game_id: int | None = None
    http_client: httpx.AsyncClient | None = None
    last_overview: OverviewResponse | None = None
    allowed_drilldowns: list[GameDrilldownDescriptor] | None = None
    locked_slice_key: tuple[str, str, str, str] | None = None
    locked_overview: OverviewResponse | None = None
    locked_repertoire: dict[str, object] | None = None
    locked_habits: OverviewHabitsResponse | None = None
    locked_allowed_drilldowns: list[GameDrilldownDescriptor] | None = None

    @staticmethod
    def _extract_drilldowns(
        overview: OverviewResponse,
        repertoire: dict[str, object],
        habits: OverviewHabitsResponse | None = None,
    ) -> list[GameDrilldownDescriptor]:
        descriptors: list[GameDrilldownDescriptor] = [
            overview.archive.record.recent_drilldown,
            overview.archive.record.overall_drilldown,
            overview.engine.overall_accuracy_drilldown,
            overview.engine.phases.opening.drilldown,
            overview.engine.phases.middlegame.drilldown,
            overview.engine.phases.endgame.drilldown,
            overview.engine.errors.drilldown,
            overview.engine.conversion.converted_drilldown,
            overview.engine.conversion.unconverted_drilldown,
            overview.engine.conversion.all_drilldown,
            overview.engine.defense.saved_drilldown,
            overview.engine.defense.lost_drilldown,
            overview.engine.defense.all_drilldown,
            overview.engine.time_management.drilldown,
        ]
        for sig in overview.key_signals:
            descriptors.append(sig.drilldown)
        for item in overview.archive.color_breakdown:
            descriptors.append(item.drilldown)
        for item in overview.archive.time_control_breakdown:
            descriptors.append(item.drilldown)
        for item in overview.archive.openings.white:
            descriptors.append(item.drilldown)
        for item in overview.archive.openings.black:
            descriptors.append(item.drilldown)
        for mode_key in ("double_down", "revise_and_counter", "hidden_gems"):
            for entry in repertoire.get(mode_key, []):  # type: ignore[union-attr]
                if isinstance(entry, dict) and entry.get("drilldown"):
                    descriptors.append(GameDrilldownDescriptor.model_validate(entry["drilldown"]))
        if habits is not None:
            for en_item in habits.tactical_vs_positional.items:
                descriptors.append(en_item.drilldown)
            for tm_item in habits.tactical_breakdown.items:
                descriptors.append(tm_item.drilldown)
                if tm_item.recent_drilldown is not None:
                    descriptors.append(tm_item.recent_drilldown)
            for sl_item in habits.strategic_leaks.items:
                descriptors.append(sl_item.drilldown)
                if sl_item.recent_drilldown is not None:
                    descriptors.append(sl_item.recent_drilldown)
            for eg_item in habits.endgame_playbook.items:
                descriptors.append(eg_item.drilldown)
                descriptors.append(eg_item.unconverted_drilldown)
            if habits.tilt_and_fatigue.tilt is not None:
                descriptors.append(habits.tilt_and_fatigue.tilt.drilldown)
                descriptors.append(habits.tilt_and_fatigue.tilt.comparison_drilldown)
            if habits.tilt_and_fatigue.session_fatigue is not None:
                descriptors.append(habits.tilt_and_fatigue.session_fatigue.drilldown)
                descriptors.append(habits.tilt_and_fatigue.session_fatigue.comparison_drilldown)
        return descriptors

    def lock_overview_snapshot(
        self,
        *,
        time_class: str,
        color: str,
        rated: str,
        window: str,
        overview: OverviewResponse,
        repertoire: dict[str, object],
        habits: OverviewHabitsResponse | None = None,
    ) -> list[GameDrilldownDescriptor]:
        """Freeze the generation-time snapshot overview, habits & drill-down whitelist."""
        descriptors = self._extract_drilldowns(overview, repertoire, habits)
        self.locked_slice_key = (time_class, color, rated, window)
        self.locked_overview = overview
        self.locked_repertoire = repertoire
        self.locked_habits = habits
        self.locked_allowed_drilldowns = list(descriptors)
        self.last_overview = overview
        self.allowed_drilldowns = list(descriptors)
        return list(descriptors)

    def register_overview(
        self,
        overview: OverviewResponse,
        repertoire: dict[str, object],
        habits: OverviewHabitsResponse | None = None,
    ) -> None:
        """Record an Overview lookup unless a generation-time snapshot is locked."""
        if self.locked_allowed_drilldowns is not None:
            return
        self.last_overview = overview
        self.allowed_drilldowns = self._extract_drilldowns(overview, repertoire, habits)


TOOL_DEFINITIONS: list[LLMToolDefinition] = [
    LLMToolDefinition(
        name="evaluate_position",
        description=(
            "Evaluate a legal chess position using the local Stockfish engine. Returns "
            "White-POV centipawns/mate, White win probability (0-100), terminal status, "
            "top SAN candidate lines, deterministic endgame type, and move sharpness gap."
        ),
        parameters={
            "type": "object",
            "properties": {
                "fen": {
                    "type": "string",
                    "description": "Root FEN (omit or empty for standard starting position).",
                },
                "moves_uci": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Optional ordered UCI moves from `fen` preserving repetition history."
                    ),
                },
                "multipv": {
                    "type": "integer",
                    "description": "Number of candidate lines (1-3, default 3).",
                },
            },
        },
    ),
    LLMToolDefinition(
        name="analyze_candidate_line",
        description=(
            "Strictly validate legality of a proposed sequence of moves (SAN or UCI) from an "
            "anchor position, then evaluate the resulting position with local Stockfish."
        ),
        parameters={
            "type": "object",
            "properties": {
                "fen": {
                    "type": "string",
                    "description": "Anchor board FEN (standard start if omitted).",
                },
                "anchor_moves_uci": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional UCI moves from root FEN to reach the anchor position.",
                },
                "candidate_moves": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "1..16 candidate moves in SAN or UCI notation to validate and evaluate."
                    ),
                },
            },
            "required": ["candidate_moves"],
        },
    ),
    LLMToolDefinition(
        name="get_game_context",
        description=(
            "Fetch deterministic persisted details for one of the player's games: metadata, "
            "analysis summary, phase accuracies, monotonic endgame type and golden playbook "
            "rules, tactical vs. positional error patterns and strategic leaks, critical moments, "
            "clock/long-think diagnostics (justified vs. wasted thinks), and surrounding moves."
        ),
        parameters={
            "type": "object",
            "properties": {
                "game_id": {
                    "type": "integer",
                    "description": "Numeric game ID owned by the active player.",
                },
                "around_ply": {
                    "type": "integer",
                    "description": (
                        "Optional half-move position index (0..N) to center move details around."
                    ),
                },
            },
            "required": ["game_id"],
        },
    ),
    LLMToolDefinition(
        name="query_player_patterns",
        description=(
            "Query deterministic Player Overview aggregates (Recent vs. Prior Baseline), "
            "sample sizes (n), confidence guards, KeySignals, phase/conversion/clock metrics, "
            "disjoint 4-mode Opening Repertoire diagnostics, Spec 006 Habits diagnostics "
            "(tactical vs. positional error split, recurrence-guarded recurring strategic leaks, "
            "Endgame Playbook breakdown by type, and sample-guarded Tilt & Session Fatigue), "
            "AND Spec 008 `training` summary (due drills, mastered count, and sample-guarded "
            "before-vs-after Verified Improvement status per practiced theme)."
        ),
        parameters={
            "type": "object",
            "properties": {
                "time_class": {
                    "type": "string",
                    "enum": ["all", "rapid", "blitz", "bullet", "daily"],
                },
                "color": {
                    "type": "string",
                    "enum": ["both", "white", "black"],
                },
                "rated": {
                    "type": "string",
                    "enum": ["rated_only", "all"],
                },
                "window": {
                    "type": "string",
                    "enum": ["last_30_games", "last_50_games", "last_30_days", "last_90_days"],
                },
            },
        },
    ),
    LLMToolDefinition(
        name="lookup_opening_or_tablebase",
        description=(
            "Look up (a) bundled offline CC0 opening identity and legal starter/counter lines by "
            "FEN, move history, or opening name/family_key, AND/OR (b) <=7-piece endgame tablebase "
            "truth (with automatic local Stockfish fallback)."
        ),
        parameters={
            "type": "object",
            "properties": {
                "fen": {
                    "type": "string",
                    "description": "Board FEN for opening identity or <=7-piece tablebase truth.",
                },
                "moves_uci": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional UCI move sequence from standard start.",
                },
                "opening_query": {
                    "type": "string",
                    "description": (
                        "Optional opening name, ECO code, or family_key (e.g. 'sicilian-defense')."
                    ),
                },
            },
        },
    ),
]


def _clamp_multipv(raw: Any) -> int:
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return 3
    return max(1, min(3, val))


async def tool_evaluate_position(
    ctx: ToolExecutionContext,
    args: dict[str, Any],
) -> dict[str, Any]:
    fen = args.get("fen")
    moves_uci = args.get("moves_uci") or []
    if not isinstance(moves_uci, list):
        return {"ok": False, "error": "moves_uci must be a list of UCI strings."}
    multipv = _clamp_multipv(args.get("multipv", 3))

    try:
        board = build_validated_board(
            fen if isinstance(fen, str) else None, [str(m) for m in moves_uci]
        )
        eval_res = await ctx.interactive_evaluator.evaluate(
            root_fen=fen if isinstance(fen, str) else None,
            moves_uci=[str(m) for m in moves_uci],
            depth=ctx.settings.stockfish_interactive_depth,
            multipv=multipv,
        )
    except PositionValidationError as exc:
        return {"ok": False, "error": str(exc)}
    except InteractiveEngineUnavailableError as exc:
        return {"ok": False, "error": str(exc)}

    assert eval_res is not None
    legal_count = board.legal_moves.count()
    pv_dicts = [pv.model_dump() for pv in eval_res.top_pvs]
    sharpness_gap = (
        None
        if eval_res.is_terminal
        else compute_position_sharpness_gap(
            legal_moves_count=legal_count,
            top_pvs=pv_dicts,
            side_to_move=eval_res.side_to_move,
        )
    )
    endgame_type = classify_position_endgame(board)

    return {
        "ok": True,
        "fen": eval_res.fen,
        "side_to_move": eval_res.side_to_move,
        "eval_cp_white_pov": eval_res.eval_cp,
        "eval_mate_white_pov": eval_res.eval_mate,
        "win_prob_white": eval_res.eval_win_prob_white,
        "win_prob_side_to_move": round(
            eval_res.eval_win_prob_white
            if eval_res.side_to_move == "white"
            else 100.0 - eval_res.eval_win_prob_white,
            2,
        ),
        "is_terminal": eval_res.is_terminal,
        "terminal_reason": eval_res.terminal_reason,
        "endgame_type": endgame_type,
        "legal_moves_count": legal_count,
        "sharpness_gap": sharpness_gap,
        "engine_name": eval_res.engine_name,
        "depth": eval_res.depth,
        "top_lines": [
            {
                "rank": pv.rank,
                "move_san": pv.move_san,
                "san_line": pv.san_line,
                "eval_cp_white_pov": pv.eval_cp,
                "eval_mate_white_pov": pv.eval_mate,
                "win_prob_white": pv.eval_win_prob_white,
            }
            for pv in eval_res.top_pvs
        ],
    }


async def tool_analyze_candidate_line(
    ctx: ToolExecutionContext,
    args: dict[str, Any],
) -> dict[str, Any]:
    fen = args.get("fen")
    anchor_moves = args.get("anchor_moves_uci") or []
    candidate_moves = args.get("candidate_moves")
    if not isinstance(candidate_moves, list) or not (1 <= len(candidate_moves) <= 16):
        return {
            "ok": False,
            "error": "candidate_moves must be a non-empty list of 1 to 16 moves.",
        }
    if not isinstance(anchor_moves, list):
        return {"ok": False, "error": "anchor_moves_uci must be a list of UCI strings."}

    try:
        board = build_validated_board(
            fen if isinstance(fen, str) else None,
            [str(m) for m in anchor_moves],
        )
    except PositionValidationError as exc:
        return {"ok": False, "error": str(exc)}

    anchor_fen = board.fen()
    anchor_turn = "white" if board.turn == chess.WHITE else "black"

    # Validate candidate move legality FIRST so illegal sequences reject without Stockfish work
    canonical_san: list[str] = []
    applied_uci: list[str] = [str(m).strip().lower() for m in anchor_moves]

    for step_idx, raw_move in enumerate(candidate_moves, start=1):
        token = str(raw_move or "").strip()
        if not token:
            return {
                "ok": False,
                "legal": False,
                "illegal_step": step_idx,
                "illegal_move": token,
                "error": f"Empty move at step {step_idx}.",
            }
        parsed: chess.Move | None = None
        try:
            parsed = board.parse_san(token)
        except ValueError:
            try:
                cand_uci = chess.Move.from_uci(token.lower())
                if cand_uci in board.legal_moves:
                    parsed = cand_uci
            except ValueError:
                parsed = None

        if parsed is None or parsed not in board.legal_moves:
            sample_legal = [board.san(mv) for mv in list(board.legal_moves)[:8]]
            return {
                "ok": False,
                "legal": False,
                "illegal_step": step_idx,
                "illegal_move": token,
                "error": f"Illegal move '{token}' at step {step_idx} from position {board.fen()}.",
                "sample_legal_moves": sample_legal,
            }

        canonical_san.append(board.san(parsed))
        applied_uci.append(parsed.uci())
        board.push(parsed)

    # Evaluate anchor baseline & resulting position only after legality is proven
    try:
        anchor_eval = await ctx.interactive_evaluator.evaluate(
            root_fen=fen if isinstance(fen, str) else None,
            moves_uci=[str(m) for m in anchor_moves],
            depth=ctx.settings.stockfish_interactive_depth,
            multipv=1,
        )
        result_eval = await ctx.interactive_evaluator.evaluate(
            root_fen=fen if isinstance(fen, str) else None,
            moves_uci=applied_uci,
            depth=ctx.settings.stockfish_interactive_depth,
            multipv=3,
        )
    except (PositionValidationError, InteractiveEngineUnavailableError) as exc:
        return {"ok": False, "error": str(exc)}
    assert anchor_eval is not None
    assert result_eval is not None

    wp_before_mover = (
        anchor_eval.eval_win_prob_white
        if anchor_turn == "white"
        else 100.0 - anchor_eval.eval_win_prob_white
    )
    wp_after_mover = (
        result_eval.eval_win_prob_white
        if anchor_turn == "white"
        else 100.0 - result_eval.eval_win_prob_white
    )

    return {
        "ok": True,
        "legal": True,
        "anchor_fen": anchor_fen,
        "anchor_side_to_move": anchor_turn,
        "canonical_san_line": canonical_san,
        "resulting_fen": result_eval.fen,
        "resulting_side_to_move": result_eval.side_to_move,
        "eval_cp_white_pov": result_eval.eval_cp,
        "eval_mate_white_pov": result_eval.eval_mate,
        "win_prob_white": result_eval.eval_win_prob_white,
        "anchor_mover_win_prob_delta": round(wp_after_mover - wp_before_mover, 2),
        "is_terminal": result_eval.is_terminal,
        "terminal_reason": result_eval.terminal_reason,
        "endgame_type": classify_position_endgame(board),
        "top_replies": [
            {
                "rank": pv.rank,
                "move_san": pv.move_san,
                "san_line": pv.san_line,
                "eval_cp_white_pov": pv.eval_cp,
                "eval_mate_white_pov": pv.eval_mate,
                "win_prob_white": pv.eval_win_prob_white,
            }
            for pv in result_eval.top_pvs
        ],
    }


def tool_get_game_context(
    ctx: ToolExecutionContext,
    args: dict[str, Any],
) -> dict[str, Any]:
    raw_gid = args.get("game_id", ctx.active_game_id)
    try:
        game_id = int(raw_gid)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return {"ok": False, "error": "game_id must be a valid integer."}

    with ctx.session_factory() as db:
        game = db.scalar(
            select(Game)
            .options(
                selectinload(Game.plies),
                selectinload(Game.analysis_summary),
                selectinload(Game.error_patterns),
            )
            .where(
                Game.id == game_id,
                Game.user_id == ctx.user_id,
                Game.linked_account_id == ctx.linked_account_id,
            )
        )
        if game is None:
            return {"ok": False, "error": "Game not found for the active linked account."}
        plies = list(game.plies)
        summary = game.analysis_summary
        error_patterns = list(game.error_patterns)
    is_analyzed = game.analysis_status == "analyzed" and summary is not None

    endgame_info = (
        classify_game_endgame(initial_fen=game.initial_fen, plies=plies) if is_analyzed else None
    )
    clock_info = compute_game_clock_diagnostics(
        time_class=game.time_class,
        player_color=game.player_color,
        initial_fen=game.initial_fen,
        plies=plies,
        is_analyzed=is_analyzed,
    )
    clock_by_ply = {m.ply_number: m for m in clock_info.moves}

    critical_moments: list[dict[str, Any]] = []
    if is_analyzed:
        for idx, ply in enumerate(plies):
            if not ply.is_critical:
                continue
            pre_fen = plies[idx - 1].fen if idx > 0 else (game.initial_fen or chess.STARTING_FEN)
            label = format_human_move_label(
                ply_number=ply.ply_number,
                san=ply.san,
                side_to_move=ply.side_to_move,
                initial_fen=game.initial_fen,
                pre_move_fen=pre_fen,
            )
            c_diag = clock_by_ply.get(ply.ply_number)
            critical_moments.append(
                {
                    "ply": ply.ply_number,
                    "move_label": label,
                    "side_to_move": ply.side_to_move,
                    "is_player_move": ply.side_to_move == game.player_color,
                    "phase": ply.phase,
                    "classification": ply.classification,
                    "win_prob_loss": round(ply.win_prob_loss, 1)
                    if ply.win_prob_loss is not None
                    else None,
                    "eval_cp_white_pov": ply.eval_cp,
                    "eval_mate_white_pov": ply.eval_mate,
                    "win_prob_white": round(ply.eval_win_prob_white, 1)
                    if ply.eval_win_prob_white is not None
                    else None,
                    "best_move_san": ply.best_move_san,
                    "best_line_san": (
                        list(ply.top_pvs[0].get("san_line", []))
                        if ply.top_pvs and isinstance(ply.top_pvs[0], dict)
                        else ([ply.best_move_san] if ply.best_move_san else [])
                    ),
                    "pre_move_anchor_ply": ply.ply_number - 1,
                    "time_spent_sec": c_diag.time_spent_sec if c_diag else ply.time_spent_sec,
                    "think_quality": c_diag.think_quality if c_diag else None,
                    "sharpness_gap": c_diag.sharpness_gap if c_diag else None,
                }
            )

    around_ply_raw = args.get("around_ply")
    surrounding_moves: list[dict[str, Any]] = []
    if plies:
        if around_ply_raw is not None:
            try:
                center = max(1, min(len(plies), int(around_ply_raw)))
            except (TypeError, ValueError):
                center = len(plies)
            start_i = max(0, center - 7)
            end_i = min(len(plies), center + 6)
            window_plies = plies[start_i:end_i]
        else:
            window_plies = plies[:12] + (plies[-8:] if len(plies) > 20 else plies[12:])

        for ply in window_plies:
            idx = ply.ply_number - 1
            pre_fen = plies[idx - 1].fen if idx > 0 else (game.initial_fen or chess.STARTING_FEN)
            label = format_human_move_label(
                ply_number=ply.ply_number,
                san=ply.san,
                side_to_move=ply.side_to_move,
                initial_fen=game.initial_fen,
                pre_move_fen=pre_fen,
            )
            c_diag = clock_by_ply.get(ply.ply_number)
            surrounding_moves.append(
                {
                    "ply": ply.ply_number,
                    "move_label": label,
                    "side_to_move": ply.side_to_move,
                    "san": ply.san,
                    "phase": ply.phase if is_analyzed else None,
                    "classification": ply.classification if is_analyzed else None,
                    "eval_cp_white_pov": ply.eval_cp if is_analyzed else None,
                    "eval_mate_white_pov": ply.eval_mate if is_analyzed else None,
                    "win_prob_white": round(ply.eval_win_prob_white, 1)
                    if is_analyzed and ply.eval_win_prob_white is not None
                    else None,
                    "best_move_san": ply.best_move_san if is_analyzed else None,
                    "time_spent_sec": ply.time_spent_sec,
                    "clock_remaining_sec": ply.clock_remaining_sec,
                    "think_quality": c_diag.think_quality if c_diag else None,
                    "sharpness_gap": c_diag.sharpness_gap if c_diag else None,
                }
            )

    def _serialize_clock_list(items: list[Any]) -> list[dict[str, Any]]:
        return [
            {
                "ply": m.ply_number,
                "move_label": m.move_label,
                "time_spent_sec": m.time_spent_sec,
                "clock_remaining_sec": m.clock_remaining_sec,
                "sharpness_gap": m.sharpness_gap,
                "classification": m.classification,
                "think_quality": m.think_quality,
            }
            for m in items[:5]
        ]

    # Spec 006 deterministic error patterns & endgame playbook cues for this game
    game_error_patterns_payload: dict[str, Any] | None = None
    endgame_playbook_payload: dict[str, Any] | None = None
    if is_analyzed and summary is not None:
        plies_by_num = {p.ply_number: p for p in plies}
        tact_cnt = summary.tactical_oversight_count
        pos_cnt = summary.positional_leak_count
        calc_cnt = summary.calculation_error_count
        if tact_cnt is None or pos_cnt is None or calc_cnt is None:
            tact_cnt = sum(
                1
                for ep in error_patterns
                if ep.pattern_kind == "error_nature"
                and ep.pattern_key == "one_move_tactical_oversight"
            )
            pos_cnt = sum(
                1
                for ep in error_patterns
                if ep.pattern_kind == "error_nature" and ep.pattern_key == "quiet_positional_leak"
            )
            calc_cnt = sum(
                1
                for ep in error_patterns
                if ep.pattern_kind == "error_nature"
                and ep.pattern_key == "deeper_calculation_error"
            )

        strategic_leak_hits: list[dict[str, Any]] = []
        tactical_motif_hits: list[dict[str, Any]] = []
        for ep in error_patterns:
            if ep.pattern_kind not in ("strategic_motif", "tactical_motif"):
                continue
            p_obj = plies_by_num.get(ep.ply_number)
            pre_fen = (
                plies[ep.ply_number - 2].fen
                if ep.ply_number >= 2 and ep.ply_number - 2 < len(plies)
                else (game.initial_fen or chess.STARTING_FEN)
            )
            m_label = (
                format_human_move_label(
                    ply_number=ep.ply_number,
                    san=p_obj.san,
                    side_to_move=p_obj.side_to_move,
                    initial_fen=game.initial_fen,
                    pre_move_fen=pre_fen,
                )
                if p_obj is not None
                else f"Move {(ep.ply_number + 1) // 2}"
            )
            if ep.pattern_kind == "strategic_motif":
                meta = STRATEGIC_MOTIF_CATALOG.get(ep.pattern_key)
                strategic_leak_hits.append(
                    {
                        "ply": ep.ply_number,
                        "move_label": m_label,
                        "motif_key": ep.pattern_key,
                        "title": meta.title if meta else ep.pattern_key,
                        "win_prob_loss": round(ep.win_prob_loss, 1),
                        "coaching_cue": meta.coaching_cue if meta else "",
                    }
                )
            else:
                t_meta = TACTICAL_MOTIF_CATALOG.get(ep.pattern_key)
                tactical_motif_hits.append(
                    {
                        "ply": ep.ply_number,
                        "move_label": m_label,
                        "motif_key": ep.pattern_key,
                        "title": t_meta.title if t_meta else ep.pattern_key,
                        "win_prob_loss": round(ep.win_prob_loss, 1),
                        "coaching_cue": t_meta.coaching_cue if t_meta else "",
                    }
                )
        game_error_patterns_payload = {
            "tactical_oversights": int(tact_cnt or 0),
            "quiet_positional_leaks": int(pos_cnt or 0),
            "deeper_calculation_errors": int(calc_cnt or 0),
            "tactical_motifs": tactical_motif_hits[:8],
            "strategic_leaks": strategic_leak_hits[:8],
        }
        if endgame_info is not None and endgame_info.reached:
            pb = get_endgame_playbook(endgame_info.entry_type)
            if pb is not None:
                endgame_playbook_payload = {
                    "endgame_type": pb.endgame_type,
                    "golden_rules": list(pb.golden_rules),
                    "typical_pitfalls": list(pb.typical_pitfalls),
                }

    return {
        "ok": True,
        "game_id": game.id,
        "analysis_status": game.analysis_status,
        "is_analyzed": is_analyzed,
        "player_color": game.player_color,
        "player_result": game.player_result,
        "termination": game.termination,
        "time_class": game.time_class,
        "time_control": game.time_control,
        "rated": game.rated,
        "eco_code": game.eco_code,
        "opening_name": game.opening_name,
        "opening_family_key": game.opening_family_key,
        "total_half_moves": len(plies),
        "total_full_moves": (len(plies) + 1) // 2,
        "player_rating": game.white_rating if game.player_color == "white" else game.black_rating,
        "opponent_rating": game.black_rating if game.player_color == "white" else game.white_rating,
        "analysis_summary": (
            {
                "engine_name": summary.engine_name,
                "analysis_depth": summary.analysis_depth,
                "player_accuracy": round(summary.player_accuracy, 1)
                if summary.player_accuracy is not None
                else None,
                "opponent_accuracy": round(summary.opponent_accuracy, 1)
                if summary.opponent_accuracy is not None
                else None,
                "opening_accuracy": round(summary.opening_accuracy, 1)
                if summary.opening_accuracy is not None
                else None,
                "middlegame_accuracy": round(summary.middlegame_accuracy, 1)
                if summary.middlegame_accuracy is not None
                else None,
                "endgame_accuracy": round(summary.endgame_accuracy, 1)
                if summary.endgame_accuracy is not None
                else None,
                "blunder_count": summary.blunder_count,
                "mistake_count": summary.mistake_count,
                "inaccuracy_count": summary.inaccuracy_count,
                "missed_opportunity_count": summary.missed_opportunity_count,
                "critical_moments_count": summary.critical_moments_count,
                "peak_win_prob": round(summary.peak_win_prob, 1)
                if summary.peak_win_prob is not None
                else None,
                "worst_win_prob": round(summary.worst_win_prob, 1)
                if summary.worst_win_prob is not None
                else None,
            }
            if is_analyzed and summary is not None
            else None
        ),
        "endgame": (
            {
                "reached": endgame_info.reached,
                "first_endgame_ply": endgame_info.first_endgame_ply,
                "entry_type": endgame_info.entry_type,
                "final_type": endgame_info.final_type,
            }
            if endgame_info is not None
            else None
        ),
        "endgame_playbook": endgame_playbook_payload,
        "error_patterns": game_error_patterns_payload,
        "clock_diagnostics": {
            "applicable": clock_info.applicable,
            "reason": clock_info.reason,
            "avg_think_sec": clock_info.avg_think_sec,
            "long_think_threshold_sec": clock_info.long_think_threshold_sec,
            "justified_thinks": _serialize_clock_list(clock_info.justified_thinks),
            "costly_long_thinks": _serialize_clock_list(clock_info.costly_long_thinks),
            "wasted_thinks": _serialize_clock_list(clock_info.wasted_thinks),
            "rushed_critical_mistakes": _serialize_clock_list(clock_info.rushed_critical_mistakes),
        },
        "critical_moments": critical_moments[:10],
        "surrounding_moves": surrounding_moves,
    }


def tool_query_player_patterns(
    ctx: ToolExecutionContext,
    args: dict[str, Any],
) -> dict[str, Any]:
    time_class = str(args.get("time_class") or "all")
    color = str(args.get("color") or "both")
    rated = str(args.get("rated") or "rated_only")
    window = str(args.get("window") or "last_30_games")

    if time_class not in {"all", "rapid", "blitz", "bullet", "daily"}:
        time_class = "all"
    if color not in {"both", "white", "black"}:
        color = "both"
    if rated not in {"rated_only", "all"}:
        rated = "rated_only"
    if window not in {"last_30_games", "last_50_games", "last_30_days", "last_90_days"}:
        window = "last_30_games"

    if (
        ctx.locked_slice_key == (time_class, color, rated, window)
        and ctx.locked_overview is not None
        and ctx.locked_repertoire is not None
        and ctx.locked_habits is not None
    ):
        overview = ctx.locked_overview
        repertoire = ctx.locked_repertoire
        habits = ctx.locked_habits
        with ctx.session_factory() as db:
            coaching_profile = resolve_coaching_level_profile(db, ctx.user_id)
            training_summary = build_coach_training_summary(db, user_id=ctx.user_id)
    else:
        snap_now = utc_now()
        with ctx.session_factory() as db:
            overview = get_player_overview(
                db,
                user_id=ctx.user_id,
                time_class=time_class,  # type: ignore[arg-type]
                color=color,  # type: ignore[arg-type]
                rated=rated,  # type: ignore[arg-type]
                window=window,  # type: ignore[arg-type]
                rating_time_class=None,
                computed_at=snap_now,
            )
            habits = get_player_habits(
                db,
                user_id=ctx.user_id,
                time_class=time_class,  # type: ignore[arg-type]
                color=color,  # type: ignore[arg-type]
                rated=rated,  # type: ignore[arg-type]
                window=window,  # type: ignore[arg-type]
                computed_at=snap_now,
            )
            coaching_profile = resolve_coaching_level_profile(db, ctx.user_id)
            training_summary = build_coach_training_summary(db, user_id=ctx.user_id, now=snap_now)
        repertoire = build_four_mode_repertoire(overview)
        ctx.register_overview(overview, repertoire, habits)

    return {
        "ok": True,
        "coaching_profile": {
            "coaching_level": coaching_profile.coaching_level,
            "active_band": coaching_profile.active_band,
            "detected_band": coaching_profile.detected_band,
            "detected_rating": coaching_profile.detected_rating,
            "rating_source": coaching_profile.rating_source,
            "source_time_class": coaching_profile.source_time_class,
        },
        "filters": overview.filters.model_dump(mode="json"),
        "partition": {
            "window": overview.partition.window,
            "overall_games": overview.partition.overall_games,
            "recent_games": overview.partition.recent_games,
            "baseline_games": overview.partition.baseline_games,
            "overall_analyzed": overview.partition.overall_analyzed,
            "recent_analyzed": overview.partition.recent_analyzed,
            "baseline_analyzed": overview.partition.baseline_analyzed,
        },
        "record": {
            "overall_score_pct": overview.archive.record.overall.score_pct,
            "recent_score_pct": overview.archive.record.recent.score_pct,
            "baseline_score_pct": overview.archive.record.baseline.score_pct,
            "comparison_confidence": overview.archive.record.score_comparison.confidence,
            "comparison_status": overview.archive.record.score_comparison.status,
        },
        "key_signals": [
            {
                "signal_id": s.signal_id,
                "category": s.category,
                "direction": s.direction,
                "confidence": s.confidence,
                "headline": s.headline,
                "detail": s.detail,
                "sample_recent": s.sample_recent,
                "sample_baseline": s.sample_baseline,
                "sample_overall": s.sample_overall,
                "drilldown_label": s.drilldown.label,
                "drilldown_expected_count": s.drilldown.expected_count,
            }
            for s in overview.key_signals[:6]
        ],
        "engine_trends": {
            "analyzed_matching_games": overview.engine.coverage.analyzed_matching_games,
            "has_sufficient_comparison_coverage": (
                overview.engine.coverage.has_sufficient_comparison_coverage
            ),
            "overall_accuracy": overview.engine.overall_accuracy.model_dump(mode="json"),
            "opening_accuracy": overview.engine.phases.opening.accuracy.model_dump(mode="json"),
            "middlegame_accuracy": overview.engine.phases.middlegame.accuracy.model_dump(
                mode="json"
            ),
            "endgame_accuracy": overview.engine.phases.endgame.accuracy.model_dump(mode="json"),
            "blunders_per_100": overview.engine.errors.blunders_per_100.model_dump(mode="json"),
            "conversion": {
                "overall_winning_games": overview.engine.conversion.overall.winning_games,
                "overall_unconverted": overview.engine.conversion.overall.unconverted,
                "overall_rate_pct": overview.engine.conversion.overall.rate_pct,
                "recent_rate_pct": overview.engine.conversion.recent.rate_pct,
                "baseline_rate_pct": overview.engine.conversion.baseline.rate_pct,
                "confidence": overview.engine.conversion.comparison.confidence,
            },
            "defense": {
                "overall_worse_games": overview.engine.defense.overall.worse_games,
                "overall_saved": overview.engine.defense.overall.saved,
                "overall_rate_pct": overview.engine.defense.overall.rate_pct,
                "confidence": overview.engine.defense.comparison.confidence,
            },
            "time_management": {
                "status": overview.engine.time_management.status,
                "games_with_time_trouble": (
                    overview.engine.time_management.overall.games_with_time_trouble
                ),
                "time_trouble_game_rate_pct": (
                    overview.engine.time_management.overall.time_trouble_game_rate_pct
                ),
                "penalty_error_rate_delta": (
                    overview.engine.time_management.overall.penalty_error_rate_delta
                ),
                "within_slice_confidence": (
                    overview.engine.time_management.overall.within_slice_confidence
                ),
            },
        },
        "repertoire_modes": repertoire,
        "habits": {
            "tactical_vs_positional": [
                {
                    "key": item.key,
                    "label": item.label,
                    "share_pct": item.share_pct,
                    "per_game": item.per_game.overall,
                    "distinct_games": item.distinct_games,
                    "recent_delta_per_game": (
                        item.per_game.delta if item.per_game.status == "ok" else None
                    ),
                    "confidence": item.per_game.confidence,
                }
                for item in habits.tactical_vs_positional.items
            ],
            "tactical_breakdown": [
                {
                    "motif_key": tm.motif_key,
                    "title": tm.title,
                    "distinct_games": tm.distinct_games,
                    "occurrences": tm.occurrences,
                    "recent_games": tm.recent_games,
                    "baseline_games": tm.baseline_games,
                    "recent_rate_pct": (tm.rate_comparison.recent if tm.rate_comparison else None),
                    "baseline_rate_pct": (
                        tm.rate_comparison.baseline if tm.rate_comparison else None
                    ),
                    "rate_delta_pct": (
                        tm.rate_comparison.delta
                        if tm.rate_comparison and tm.rate_comparison.status == "ok"
                        else None
                    ),
                    "trend_status": (
                        tm.rate_comparison.status if tm.rate_comparison else "insufficient_data"
                    ),
                    "trend_confidence": (
                        tm.rate_comparison.confidence if tm.rate_comparison else "insufficient"
                    ),
                    "avg_win_prob_loss": tm.avg_win_prob_loss,
                    "total_win_prob_loss": tm.total_win_prob_loss,
                    "study_guide_slug": tm.study_guide_slug,
                    "coaching_cue": tm.coaching_cue,
                }
                for tm in habits.tactical_breakdown.items
            ],
            "recurring_strategic_leaks": [
                {
                    "motif_key": leak.motif_key,
                    "title": leak.title,
                    "distinct_games": leak.distinct_games,
                    "occurrences": leak.occurrences,
                    "recent_games": leak.recent_games,
                    "baseline_games": leak.baseline_games,
                    "recent_rate_pct": (
                        leak.rate_comparison.recent if leak.rate_comparison else None
                    ),
                    "baseline_rate_pct": (
                        leak.rate_comparison.baseline if leak.rate_comparison else None
                    ),
                    "rate_delta_pct": (
                        leak.rate_comparison.delta
                        if leak.rate_comparison and leak.rate_comparison.status == "ok"
                        else None
                    ),
                    "trend_status": (
                        leak.rate_comparison.status if leak.rate_comparison else "insufficient_data"
                    ),
                    "trend_confidence": (
                        leak.rate_comparison.confidence if leak.rate_comparison else "insufficient"
                    ),
                    "avg_win_prob_loss": leak.avg_win_prob_loss,
                    "total_win_prob_loss": leak.total_win_prob_loss,
                    "blunder_count": leak.blunder_count,
                    "mistake_count": leak.mistake_count,
                    "missed_opportunity_count": leak.missed_opportunity_count,
                    "confidence": leak.confidence,
                    "coaching_cue": leak.coaching_cue,
                }
                for leak in habits.strategic_leaks.items
            ],
            "below_threshold_strategic_motifs_suppressed": (
                habits.strategic_leaks.below_threshold_count
            ),
            "endgame_by_type": [
                {
                    "endgame_type": eg.endgame_type,
                    "games_reached": eg.games_reached,
                    "score_pct": eg.score_pct,
                    "endgame_accuracy": eg.accuracy.overall,
                    "accuracy_delta": (eg.accuracy.delta if eg.accuracy.status == "ok" else None),
                    "accuracy_confidence": eg.accuracy.confidence,
                    "winning_games": eg.winning_games,
                    "winning_unconverted": eg.winning_unconverted,
                    "winning_conversion_pct": eg.winning_conversion_pct,
                    "winning_conversion_status": eg.winning_conversion_status,
                    "worse_games": eg.worse_games,
                    "defensive_save_pct": eg.defensive_save_pct,
                    "defensive_save_status": eg.defensive_save_status,
                    "golden_rules": eg.golden_rules,
                }
                for eg in habits.endgame_playbook.items
                if eg.games_reached > 0
            ],
            "tilt_and_fatigue": {
                "status": habits.tilt_and_fatigue.status,
                "not_applicable_reason": habits.tilt_and_fatigue.not_applicable_reason,
                "tilt": (
                    {
                        "target_games": habits.tilt_and_fatigue.tilt.target.games,
                        "baseline_games": habits.tilt_and_fatigue.tilt.baseline.games,
                        "target_score_pct": habits.tilt_and_fatigue.tilt.target.score_pct,
                        "baseline_score_pct": habits.tilt_and_fatigue.tilt.baseline.score_pct,
                        "score_delta_pct": (
                            habits.tilt_and_fatigue.tilt.score_delta_pct
                            if habits.tilt_and_fatigue.tilt.score_status == "ok"
                            else None
                        ),
                        "score_status": habits.tilt_and_fatigue.tilt.score_status,
                        "score_confidence": habits.tilt_and_fatigue.tilt.score_confidence,
                        "rating_net_change": habits.tilt_and_fatigue.tilt.target.rating_net_change,
                        "accuracy_delta_pct": (
                            habits.tilt_and_fatigue.tilt.accuracy_delta_pct
                            if habits.tilt_and_fatigue.tilt.accuracy_status == "ok"
                            else None
                        ),
                        "accuracy_status": habits.tilt_and_fatigue.tilt.accuracy_status,
                    }
                    if habits.tilt_and_fatigue.tilt is not None
                    else None
                ),
                "session_fatigue": (
                    {
                        "target_games": habits.tilt_and_fatigue.session_fatigue.target.games,
                        "baseline_games": habits.tilt_and_fatigue.session_fatigue.baseline.games,
                        "target_score_pct": (
                            habits.tilt_and_fatigue.session_fatigue.target.score_pct
                        ),
                        "baseline_score_pct": (
                            habits.tilt_and_fatigue.session_fatigue.baseline.score_pct
                        ),
                        "score_delta_pct": (
                            habits.tilt_and_fatigue.session_fatigue.score_delta_pct
                            if habits.tilt_and_fatigue.session_fatigue.score_status == "ok"
                            else None
                        ),
                        "score_status": habits.tilt_and_fatigue.session_fatigue.score_status,
                        "score_confidence": (
                            habits.tilt_and_fatigue.session_fatigue.score_confidence
                        ),
                        "rating_net_change": (
                            habits.tilt_and_fatigue.session_fatigue.target.rating_net_change
                        ),
                        "accuracy_delta_pct": (
                            habits.tilt_and_fatigue.session_fatigue.accuracy_delta_pct
                            if habits.tilt_and_fatigue.session_fatigue.accuracy_status == "ok"
                            else None
                        ),
                        "accuracy_status": habits.tilt_and_fatigue.session_fatigue.accuracy_status,
                    }
                    if habits.tilt_and_fatigue.session_fatigue is not None
                    else None
                ),
            },
        },
        "training": training_summary,
    }


async def tool_lookup_opening_or_tablebase(
    ctx: ToolExecutionContext,
    args: dict[str, Any],
) -> dict[str, Any]:
    fen = args.get("fen")
    moves_uci = args.get("moves_uci") or []
    opening_query = args.get("opening_query")
    catalog = get_opening_book_catalog()

    result: dict[str, Any] = {"ok": True}

    if isinstance(opening_query, str) and opening_query.strip():
        matches = catalog.lookup_by_query(opening_query)
        result["opening_query_matches"] = [
            {
                "eco": e.eco,
                "name": e.name,
                "family_key": e.family_key,
                "initiator": e.initiator,
                "recommended_side": e.recommended_side,
                "style_tags": list(e.style_tags),
                "starter_line_san": list(e.san_moves),
                "description": e.description,
                "ideas": list(e.ideas),
                "pitfall": e.pitfall,
                "counter_lines": [
                    {
                        "for_side": cl.for_side,
                        "label": cl.label,
                        "eco": cl.eco,
                        "san_moves": list(cl.san_moves),
                        "idea": cl.idea,
                    }
                    for cl in e.counter_lines
                ],
            }
            for e in matches
        ]

    if (isinstance(fen, str) and fen.strip()) or (isinstance(moves_uci, list) and moves_uci):
        try:
            board = build_validated_board(
                fen if isinstance(fen, str) and fen.strip() else None,
                [str(m) for m in moves_uci] if isinstance(moves_uci, list) else [],
            )
        except PositionValidationError as exc:
            return {"ok": False, "error": str(exc)}

        result["position_opening"] = catalog.lookup_by_board(board)
        tb = await lookup_endgame_tablebase(
            board=board,
            settings=ctx.settings,
            interactive_evaluator=ctx.interactive_evaluator,
            http_client=ctx.http_client,
        )
        result["tablebase"] = {
            "applicable": tb.applicable,
            "piece_count": tb.piece_count,
            "source": tb.source,
            "outcome_for_side_to_move": tb.outcome,
            "side_to_move": tb.side_to_move,
            "dtz": tb.dtz,
            "dtm": tb.dtm,
            "eval_cp_white_pov": tb.eval_cp,
            "eval_mate_white_pov": tb.eval_mate,
            "win_prob_white": tb.eval_win_prob_white,
            "best_moves": [
                {
                    "san": m.san,
                    "uci": m.uci,
                    "category": m.category,
                    "dtz": m.dtz,
                    "dtm": m.dtm,
                }
                for m in tb.best_moves
            ],
            "note": tb.note,
        }

    if "opening_query_matches" not in result and "position_opening" not in result:
        return {
            "ok": False,
            "error": "Provide `fen`, `moves_uci`, or `opening_query` for opening/tablebase lookup.",
        }
    return result


async def execute_coach_tool(
    ctx: ToolExecutionContext,
    *,
    tool_name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    """Dispatch one of the exact 5 read-only deterministic chess tools."""
    if tool_name == "evaluate_position":
        return await tool_evaluate_position(ctx, arguments)
    if tool_name == "analyze_candidate_line":
        return await tool_analyze_candidate_line(ctx, arguments)
    if tool_name == "get_game_context":
        return tool_get_game_context(ctx, arguments)
    if tool_name == "query_player_patterns":
        return tool_query_player_patterns(ctx, arguments)
    if tool_name == "lookup_opening_or_tablebase":
        return await tool_lookup_opening_or_tablebase(ctx, arguments)
    return {
        "ok": False,
        "error": (
            f"Unknown tool '{tool_name}'. Allowed read-only tools: "
            "evaluate_position, analyze_candidate_line, get_game_context, "
            "query_player_patterns, lookup_opening_or_tablebase."
        ),
    }
