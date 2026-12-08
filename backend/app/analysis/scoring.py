"""100% deterministic pure chess scoring, classification, phase, and summary functions.

Implements FR-009 through FR-014 with zero external I/O or nondeterminism.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import chess

GamePhase = Literal["opening", "middlegame", "endgame"]
MoveClassification = Literal[
    "best",
    "good",
    "inaccuracy",
    "mistake",
    "blunder",
    "missed_opportunity",
]

_WIN_PROB_SLOPE = 0.00368208
_WIN_PROB_CP_CLAMP = 10000
_CAPPED_CP_LIMIT = 1000

_PIECE_VALUES = {
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
}

_NON_PAWN_NON_KING_TYPES = (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)

_TIME_TROUBLE_LIMITS: dict[str, tuple[float, float]] = {
    "bullet": (15.0, 0.20),
    "blitz": (30.0, 0.15),
}
_DEFAULT_TIME_TROUBLE_LIMIT = (60.0, 0.10)


@dataclass(frozen=True)
class ScoredPlyInput:
    """Minimal per-ply deterministic scoring record used for game summary aggregation."""

    side_to_move: str
    eval_cp: int | None
    eval_mate: int | None
    eval_win_prob_white: float
    win_prob_loss: float
    cpl: int
    phase: GamePhase
    classification: MoveClassification
    is_critical: bool
    is_time_trouble: bool | None


@dataclass(frozen=True)
class GameSummaryMetrics:
    """Canonical game-level summary metrics persisted to GameAnalysisSummary (FR-014)."""

    engine_name: str
    analysis_depth: int
    multipv_count: int
    initial_eval_cp: int | None
    initial_eval_mate: int | None
    initial_eval_win_prob_white: float | None
    player_accuracy: float | None
    opponent_accuracy: float | None
    opening_accuracy: float | None
    middlegame_accuracy: float | None
    endgame_accuracy: float | None
    player_acpl: float | None
    best_count: int
    good_count: int
    inaccuracy_count: int
    mistake_count: int
    blunder_count: int
    missed_opportunity_count: int
    critical_moments_count: int
    time_trouble_moves_count: int | None
    tt_blunder_count: int | None = None
    tt_mistake_count: int | None = None
    tt_accuracy_sum: float | None = None
    normal_clock_moves_count: int | None = None
    normal_clock_blunder_count: int | None = None
    normal_clock_mistake_count: int | None = None
    normal_clock_accuracy_sum: float | None = None
    peak_win_prob: float | None = None
    worst_win_prob: float | None = None
    peak_advantage_cp: int | None = None
    worst_deficit_cp: int | None = None
    endgame_entry_type: str | None = None
    endgame_final_type: str | None = None
    endgame_entry_ply: int | None = None
    endgame_peak_wp: float | None = None
    endgame_worst_wp: float | None = None
    tactical_oversight_count: int | None = None
    positional_leak_count: int | None = None
    calculation_error_count: int | None = None
    patterns_version: int | None = None


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def win_prob_white_from_eval(
    eval_cp: int | None,
    eval_mate: int | None,
    delivered_mate_winner: Literal["white", "black"] | None = None,
) -> float:
    """Convert White-perspective cp/mate to White win probability in [0.0, 100.0] (FR-009)."""
    if eval_mate is not None:
        if eval_mate > 0:
            return 100.0
        if eval_mate < 0:
            return 0.0
        if delivered_mate_winner == "white":
            return 100.0
        if delivered_mate_winner == "black":
            return 0.0
        raise ValueError(
            "delivered_mate_winner ('white' or 'black') is required when eval_mate == 0."
        )

    cp = 0 if eval_cp is None else eval_cp
    clamped_cp = max(-_WIN_PROB_CP_CLAMP, min(_WIN_PROB_CP_CLAMP, cp))
    wp = 100.0 / (1.0 + math.exp(-_WIN_PROB_SLOPE * clamped_cp))
    return _clamp(wp, 0.0, 100.0)


def win_prob_for_side(win_prob_white: float, side: str) -> float:
    """Convert White win probability to the given side's perspective in [0.0, 100.0]."""
    raw = win_prob_white if side == "white" else 100.0 - win_prob_white
    return _clamp(raw, 0.0, 100.0)


def capped_white_cp(
    eval_cp: int | None,
    eval_mate: int | None,
    eval_win_prob_white: float,
) -> int:
    """Map White-perspective evaluation to capped centipawns in [-1000, +1000] (FR-009)."""
    if eval_mate is not None:
        if eval_mate > 0:
            return _CAPPED_CP_LIMIT
        if eval_mate < 0:
            return -_CAPPED_CP_LIMIT
        return _CAPPED_CP_LIMIT if eval_win_prob_white == 100.0 else -_CAPPED_CP_LIMIT

    cp = 0 if eval_cp is None else eval_cp
    return max(-_CAPPED_CP_LIMIT, min(_CAPPED_CP_LIMIT, cp))


def capped_side_cp(
    eval_cp: int | None,
    eval_mate: int | None,
    eval_win_prob_white: float,
    side: str,
) -> int:
    """Map White-perspective evaluation to capped centipawns from `side`'s perspective."""
    white_cp = capped_white_cp(eval_cp, eval_mate, eval_win_prob_white)
    return white_cp if side == "white" else -white_cp


def compute_pv1_pv2_win_prob_gap(
    top_pvs_win_prob_white: list[float],
    side_to_move: str,
) -> float:
    """Compute pre-move sharpness gap max(0, wp_mover(pv1) - wp_mover(pv2)) in [0, 100] (FR-009)."""
    if len(top_pvs_win_prob_white) < 2:
        return 0.0
    wp1 = win_prob_for_side(top_pvs_win_prob_white[0], side_to_move)
    wp2 = win_prob_for_side(top_pvs_win_prob_white[1], side_to_move)
    return _clamp(max(0.0, wp1 - wp2), 0.0, 100.0)


def mover_had_forced_mate(eval_mate_before: int | None, side_to_move: str) -> bool:
    """Return True iff the moving side had a forced mate prior to moving (FR-009)."""
    if eval_mate_before is None:
        return False
    if side_to_move == "white":
        return eval_mate_before > 0
    return eval_mate_before < 0


def compute_ply_losses(
    *,
    side_to_move: str,
    played_uci: str,
    best_move_uci: str | None,
    legal_moves_count: int,
    eval_cp_before: int | None,
    eval_mate_before: int | None,
    wp_white_before: float,
    eval_cp_after: int | None,
    eval_mate_after: int | None,
    wp_white_after: float,
) -> tuple[float, int]:
    """Compute (win_prob_loss, cpl) with played-best & single-legal-move guards (FR-009)."""
    if (best_move_uci is not None and played_uci == best_move_uci) or legal_moves_count == 1:
        return 0.0, 0

    wp_mover_before = win_prob_for_side(wp_white_before, side_to_move)
    wp_mover_after = win_prob_for_side(wp_white_after, side_to_move)
    win_prob_loss = _clamp(max(0.0, wp_mover_before - wp_mover_after), 0.0, 100.0)

    cp_mover_before = capped_side_cp(
        eval_cp_before, eval_mate_before, wp_white_before, side_to_move
    )
    cp_mover_after = capped_side_cp(eval_cp_after, eval_mate_after, wp_white_after, side_to_move)
    cpl = max(0, cp_mover_before - cp_mover_after)
    return win_prob_loss, cpl


def classify_move(
    *,
    played_uci: str,
    best_move_uci: str | None,
    legal_moves_count: int,
    win_prob_loss: float,
    win_prob_mover_before: float,
    win_prob_mover_after: float,
    pv1_pv2_win_prob_gap: float,
    mover_had_forced_mate_before: bool,
) -> MoveClassification:
    """Assign exactly one mutually exclusive move classification using FR-010 precedence."""
    # Rule 1: best
    if (
        (best_move_uci is not None and played_uci == best_move_uci)
        or legal_moves_count == 1
        or win_prob_loss < 2.0
    ):
        return "best"

    # Rule 2: good
    if win_prob_loss < 5.0:
        return "good"

    # Rule 3: missed_opportunity
    if (
        win_prob_loss >= 10.0
        and win_prob_mover_after >= 40.0
        and (win_prob_mover_after < 75.0 or mover_had_forced_mate_before)
        and (
            mover_had_forced_mate_before
            or win_prob_mover_before >= 75.0
            or (pv1_pv2_win_prob_gap >= 15.0 and win_prob_mover_before >= 65.0)
        )
    ):
        return "missed_opportunity"

    # Rule 4: inaccuracy
    if win_prob_loss < 10.0:
        return "inaccuracy"

    # Rule 5: mistake
    if win_prob_loss < 20.0:
        return "mistake"

    # Rule 6: blunder
    return "blunder"


def detect_phase(
    board: chess.Board,
    ply_number: int,
    previous_phase: GamePhase | None = None,
) -> GamePhase:
    """Compute monotonic game phase from static pre-move board B_{k-1} (FR-011)."""
    if previous_phase == "endgame":
        return "endgame"

    white_q = len(board.pieces(chess.QUEEN, chess.WHITE))
    black_q = len(board.pieces(chess.QUEEN, chess.BLACK))
    white_r = len(board.pieces(chess.ROOK, chess.WHITE))
    black_r = len(board.pieces(chess.ROOK, chess.BLACK))
    white_minors = len(board.pieces(chess.KNIGHT, chess.WHITE)) + len(
        board.pieces(chess.BISHOP, chess.WHITE)
    )
    black_minors = len(board.pieces(chess.KNIGHT, chess.BLACK)) + len(
        board.pieces(chess.BISHOP, chess.BLACK)
    )

    total_material = (
        _PIECE_VALUES[chess.QUEEN] * (white_q + black_q)
        + _PIECE_VALUES[chess.ROOK] * (white_r + black_r)
        + _PIECE_VALUES[chess.KNIGHT] * (white_minors + black_minors)
    )

    # Endgame criteria (a), (b), or (c)
    endgame_a = white_q == 0 and black_q == 0 and total_material <= 26
    endgame_b = total_material <= 20
    endgame_c = (
        (white_q > 0 or black_q > 0)
        and (white_q == 0 or (white_r == 0 and white_minors <= 1))
        and (black_q == 0 or (black_r == 0 and black_minors <= 1))
        and total_material <= 26
    )
    if endgame_a or endgame_b or endgame_c:
        return "endgame"

    if previous_phase == "middlegame":
        return "middlegame"

    # Middlegame criteria (a), (b), or (c)
    if ply_number >= 21 or total_material <= 48:
        return "middlegame"

    if ply_number >= 11:
        developed = 0
        for piece_type in _NON_PAWN_NON_KING_TYPES:
            for sq in board.pieces(piece_type, chess.WHITE):
                if chess.square_rank(sq) >= 1:  # ranks 2-8 (0-indexed 1..7)
                    developed += 1
            for sq in board.pieces(piece_type, chess.BLACK):
                if chess.square_rank(sq) <= 6:  # ranks 1-7 (0-indexed 0..6)
                    developed += 1
        if developed >= 6:
            return "middlegame"

    return "opening"


def is_critical_moment(
    *,
    win_prob_white_before: float,
    win_prob_white_after: float,
    win_prob_loss: float,
    pv1_pv2_win_prob_gap: float,
    win_prob_mover_before: float,
) -> bool:
    """Return True iff ply is a turning-point or sharp single-resource critical moment (FR-012)."""
    already_decided_white = win_prob_white_before >= 92.0 and win_prob_white_after >= 92.0
    already_decided_black = win_prob_white_before <= 8.0 and win_prob_white_after <= 8.0
    if already_decided_white or already_decided_black:
        return False

    return win_prob_loss >= 15.0 or (pv1_pv2_win_prob_gap >= 20.0 and win_prob_mover_before >= 25.0)


def _parse_optional_float(raw: str) -> float | None:
    text = raw.strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def parse_time_control_seconds(time_control: str) -> tuple[float | None, float]:
    """Parse (base_sec, increment_sec) from Chess.com time_control string.

    Returns `base_sec = None` for daily formats (`1/259200`), unparseable strings, or `base <= 0`.
    """
    tc = (time_control or "").strip()
    if not tc or "/" in tc:
        return None, 0.0

    base_part, inc_part = tc.split("+", 1) if "+" in tc else (tc, "")

    parsed_base = _parse_optional_float(base_part)
    base_sec = parsed_base if parsed_base is not None and parsed_base > 0.0 else None

    parsed_inc = _parse_optional_float(inc_part)
    increment_sec = parsed_inc if parsed_inc is not None and parsed_inc >= 0.0 else 0.0

    return base_sec, increment_sec


def compute_time_trouble(
    time_class: str,
    time_control: str,
    clock_remaining_sec: float | None,
    time_spent_sec: float | None,
) -> bool | None:
    """Compute live-clock low-time tag (`None` for daily or clockless plies) (FR-013)."""
    normalized_class = (time_class or "").strip().lower()
    if normalized_class == "daily" or clock_remaining_sec is None:
        return None

    base_sec, increment_sec = parse_time_control_seconds(time_control)
    cap_sec, base_ratio = _TIME_TROUBLE_LIMITS.get(normalized_class, _DEFAULT_TIME_TROUBLE_LIMIT)
    threshold_sec = min(cap_sec, base_ratio * base_sec) if base_sec is not None else cap_sec

    if time_spent_sec is not None:
        pre_move_clock_sec = max(0.0, clock_remaining_sec + time_spent_sec - increment_sec)
        effective_clock_sec = min(
            clock_remaining_sec,
            pre_move_clock_sec,
            max(0.0, clock_remaining_sec - increment_sec),
        )
    else:
        effective_clock_sec = clock_remaining_sec

    return effective_clock_sec <= threshold_sec


def move_accuracy_from_loss(win_prob_loss: float) -> float:
    """Compute per-ply move accuracy in [0.0, 100.0] from win_prob_loss (FR-014)."""
    if win_prob_loss <= 0.0:
        return 100.0
    raw = 103.1668 * math.exp(-0.04354 * win_prob_loss) - 3.1669
    return _clamp(raw, 0.0, 100.0)


def _mean_accuracy(plies: list[ScoredPlyInput]) -> float | None:
    if not plies:
        return None
    total = sum(move_accuracy_from_loss(p.win_prob_loss) for p in plies)
    return _clamp(total / len(plies), 0.0, 100.0)


def aggregate_game_summary(
    *,
    player_color: str,
    time_class: str,
    engine_name: str,
    analysis_depth: int,
    multipv_count: int,
    initial_eval_cp: int | None,
    initial_eval_mate: int | None,
    initial_eval_win_prob_white: float | None,
    plies: list[ScoredPlyInput],
) -> GameSummaryMetrics:
    """Aggregate canonical game-level summary metrics for 0-ply, 1-ply, and full games (FR-014)."""
    if not plies:
        return GameSummaryMetrics(
            engine_name=engine_name,
            analysis_depth=0,
            multipv_count=max(1, multipv_count),
            initial_eval_cp=None,
            initial_eval_mate=None,
            initial_eval_win_prob_white=None,
            player_accuracy=None,
            opponent_accuracy=None,
            opening_accuracy=None,
            middlegame_accuracy=None,
            endgame_accuracy=None,
            player_acpl=None,
            best_count=0,
            good_count=0,
            inaccuracy_count=0,
            mistake_count=0,
            blunder_count=0,
            missed_opportunity_count=0,
            critical_moments_count=0,
            time_trouble_moves_count=None,
            tt_blunder_count=None,
            tt_mistake_count=None,
            tt_accuracy_sum=None,
            normal_clock_moves_count=None,
            normal_clock_blunder_count=None,
            normal_clock_mistake_count=None,
            normal_clock_accuracy_sum=None,
            peak_win_prob=None,
            worst_win_prob=None,
            peak_advantage_cp=None,
            worst_deficit_cp=None,
        )

    player_plies = [p for p in plies if p.side_to_move == player_color]
    opponent_plies = [p for p in plies if p.side_to_move != player_color]

    player_accuracy = _mean_accuracy(player_plies)
    opponent_accuracy = _mean_accuracy(opponent_plies)
    opening_accuracy = _mean_accuracy([p for p in player_plies if p.phase == "opening"])
    middlegame_accuracy = _mean_accuracy([p for p in player_plies if p.phase == "middlegame"])
    endgame_accuracy = _mean_accuracy([p for p in player_plies if p.phase == "endgame"])

    player_acpl = sum(p.cpl for p in player_plies) / len(player_plies) if player_plies else None

    counts = {
        "best": 0,
        "good": 0,
        "inaccuracy": 0,
        "mistake": 0,
        "blunder": 0,
        "missed_opportunity": 0,
    }
    for p in player_plies:
        counts[p.classification] += 1

    critical_moments_count = sum(1 for p in player_plies if p.is_critical)

    time_trouble_moves_count: int | None = None
    tt_blunder_count: int | None = None
    tt_mistake_count: int | None = None
    tt_accuracy_sum: float | None = None
    normal_clock_moves_count: int | None = None
    normal_clock_blunder_count: int | None = None
    normal_clock_mistake_count: int | None = None
    normal_clock_accuracy_sum: float | None = None
    if (time_class or "").strip().lower() != "daily":
        clocked_player_plies = [p for p in player_plies if p.is_time_trouble is not None]
        if clocked_player_plies:
            tt_plies = [p for p in clocked_player_plies if p.is_time_trouble]
            normal_plies = [p for p in clocked_player_plies if not p.is_time_trouble]
            time_trouble_moves_count = len(tt_plies)
            tt_blunder_count = sum(1 for p in tt_plies if p.classification == "blunder")
            tt_mistake_count = sum(1 for p in tt_plies if p.classification == "mistake")
            tt_accuracy_sum = sum(move_accuracy_from_loss(p.win_prob_loss) for p in tt_plies)
            normal_clock_moves_count = len(normal_plies)
            normal_clock_blunder_count = sum(
                1 for p in normal_plies if p.classification == "blunder"
            )
            normal_clock_mistake_count = sum(
                1 for p in normal_plies if p.classification == "mistake"
            )
            normal_clock_accuracy_sum = sum(
                move_accuracy_from_loss(p.win_prob_loss) for p in normal_plies
            )

    player_wps = [win_prob_for_side(p.eval_win_prob_white, player_color) for p in plies]
    player_cps = [
        capped_side_cp(p.eval_cp, p.eval_mate, p.eval_win_prob_white, player_color) for p in plies
    ]

    return GameSummaryMetrics(
        engine_name=engine_name,
        analysis_depth=analysis_depth,
        multipv_count=max(1, multipv_count),
        initial_eval_cp=initial_eval_cp,
        initial_eval_mate=initial_eval_mate,
        initial_eval_win_prob_white=initial_eval_win_prob_white,
        player_accuracy=player_accuracy,
        opponent_accuracy=opponent_accuracy,
        opening_accuracy=opening_accuracy,
        middlegame_accuracy=middlegame_accuracy,
        endgame_accuracy=endgame_accuracy,
        player_acpl=player_acpl,
        best_count=counts["best"],
        good_count=counts["good"],
        inaccuracy_count=counts["inaccuracy"],
        mistake_count=counts["mistake"],
        blunder_count=counts["blunder"],
        missed_opportunity_count=counts["missed_opportunity"],
        critical_moments_count=critical_moments_count,
        time_trouble_moves_count=time_trouble_moves_count,
        tt_blunder_count=tt_blunder_count,
        tt_mistake_count=tt_mistake_count,
        tt_accuracy_sum=tt_accuracy_sum,
        normal_clock_moves_count=normal_clock_moves_count,
        normal_clock_blunder_count=normal_clock_blunder_count,
        normal_clock_mistake_count=normal_clock_mistake_count,
        normal_clock_accuracy_sum=normal_clock_accuracy_sum,
        peak_win_prob=max(player_wps),
        worst_win_prob=min(player_wps),
        peak_advantage_cp=max(player_cps),
        worst_deficit_cp=min(player_cps),
    )
