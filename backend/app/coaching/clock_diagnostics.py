"""Deterministic clock & long-think diagnostics ("Justified vs. Wasted Think", FR-006).

Pure domain logic enforcing:
- Exclusion of missing/Move-1 think times from average and classification (`None`, never `'normal'`)
- Time-control long-think floors (Bullet 5s, Blitz 15s, Rapid 30s)
- Capped `rushed_critical_mistake` thresholds (Bullet 1s/2s, Blitz 2s/5s, Rapid 3s/10s)
- Exact `B_{k-1}` single-legal-move check vs. `sharpness_gap = None` when `< 2` PVs
- Clean unanalyzed & Daily/clockless handling
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

import chess

from app.analysis.scoring import compute_pv1_pv2_win_prob_gap

ThinkQuality = Literal[
    "justified_think",
    "costly_long_think",
    "wasted_think",
    "rushed_critical_mistake",
    "normal",
]

_LONG_THINK_FLOOR_SEC: dict[str, float] = {
    "bullet": 5.0,
    "blitz": 15.0,
    "rapid": 30.0,
}

# (fast_floor_sec, rushed_cap_sec)
_RUSHED_BOUNDS_SEC: dict[str, tuple[float, float]] = {
    "bullet": (1.0, 2.0),
    "blitz": (2.0, 5.0),
    "rapid": (3.0, 10.0),
}

_GOOD_CLASSIFICATIONS = frozenset({"best", "good"})
_ERROR_CLASSIFICATIONS = frozenset({"inaccuracy", "mistake", "blunder", "missed_opportunity"})
_MAJOR_ERROR_CLASSIFICATIONS = frozenset({"mistake", "blunder", "missed_opportunity"})


@dataclass(frozen=True)
class MoveClockDiagnostic:
    ply_number: int
    move_label: str
    side_to_move: str
    time_spent_sec: float | None
    clock_remaining_sec: float | None
    legal_moves_count: int
    sharpness_gap: float | None
    is_long_think: bool | None
    is_time_trouble: bool | None
    think_quality: ThinkQuality | None
    classification: str | None
    is_critical: bool | None


@dataclass(frozen=True)
class GameClockDiagnostics:
    applicable: bool
    reason: str | None
    avg_think_sec: float | None
    long_think_threshold_sec: float | None
    moves: list[MoveClockDiagnostic]
    justified_thinks: list[MoveClockDiagnostic]
    costly_long_thinks: list[MoveClockDiagnostic]
    wasted_thinks: list[MoveClockDiagnostic]
    rushed_critical_mistakes: list[MoveClockDiagnostic]


def format_human_move_label(
    *,
    ply_number: int,
    san: str | None = None,
    side_to_move: str | None = None,
    initial_fen: str | None = None,
    pre_move_fen: str | None = None,
) -> str:
    """Format half-move index `0..N` into human chess label (`Start`, `24. Nf3`, `24… Qxd5`)."""
    if ply_number <= 0:
        return "Start"

    fullmove: int | None = None
    turn_side = side_to_move

    if pre_move_fen:
        parts = pre_move_fen.strip().split()
        if len(parts) >= 6 and parts[5].isdigit():
            fullmove = max(1, int(parts[5]))
        if not turn_side and len(parts) >= 2:
            turn_side = "white" if parts[1] == "w" else "black"

    if fullmove is None:
        base_fullmove = 1
        start_black = False
        if initial_fen:
            parts = initial_fen.strip().split()
            if len(parts) >= 6 and parts[5].isdigit():
                base_fullmove = max(1, int(parts[5]))
            if len(parts) >= 2 and parts[1] == "b":
                start_black = True
        offset = ply_number - 1 + (1 if start_black else 0)
        fullmove = base_fullmove + (offset // 2)
        if not turn_side:
            turn_side = "black" if (offset % 2 == 1) else "white"

    sep = "." if turn_side == "white" else "…"
    cleaned_san = (san or "").strip()
    if cleaned_san:
        return (
            f"{fullmove}{sep} {cleaned_san}"
            if turn_side == "white"
            else f"{fullmove}{sep} {cleaned_san}"
        )
    return f"Move {fullmove}"


def compute_position_sharpness_gap(
    *,
    legal_moves_count: int,
    top_pvs: list[dict[str, Any]] | None,
    side_to_move: str,
) -> float | None:
    """Compute pre-move sharpness gap with strict `multipv < 2` safety (`FR-004` / `FR-006`).

    - When `legal_moves_count <= 1`: returns `0.0` (forced move).
    - When `legal_moves_count > 1` and `< 2` PVs are stored: returns `None` (`unavailable`),
      NEVER `0.0`, preventing false `wasted_think` classification on single-PV games.
    """
    if legal_moves_count <= 1:
        return 0.0
    if not top_pvs or len(top_pvs) < 2:
        return None
    wps: list[float] = []
    for pv in top_pvs[:2]:
        val = (
            pv.get("eval_win_prob_white")
            if isinstance(pv, dict)
            else getattr(pv, "eval_win_prob_white", None)
        )
        if val is None:
            return None
        wps.append(float(val))
    return round(compute_pv1_pv2_win_prob_gap(wps, side_to_move), 2)


def compute_game_clock_diagnostics(
    *,
    time_class: str,
    player_color: str,
    initial_fen: str | None,
    plies: list[object],
    is_analyzed: bool,
) -> GameClockDiagnostics:
    """Compute deterministic per-move clock & think-quality diagnostics for a game (FR-006)."""
    tc = (time_class or "").strip().lower()
    if tc == "daily":
        return GameClockDiagnostics(
            applicable=False,
            reason="Clock coaching does not apply to Daily correspondence games.",
            avg_think_sec=None,
            long_think_threshold_sec=None,
            moves=[],
            justified_thinks=[],
            costly_long_thinks=[],
            wasted_thinks=[],
            rushed_critical_mistakes=[],
        )

    # Collect linked-player moves with recorded think times (strictly excluding None / Move 1)
    player_think_times: list[float] = []
    for ply in plies:
        if getattr(ply, "side_to_move", None) != player_color:
            continue
        ts = getattr(ply, "time_spent_sec", None)
        if ts is not None:
            player_think_times.append(float(ts))

    if not player_think_times:
        return GameClockDiagnostics(
            applicable=False,
            reason="No recorded move think times exist for this game.",
            avg_think_sec=None,
            long_think_threshold_sec=None,
            moves=[],
            justified_thinks=[],
            costly_long_thinks=[],
            wasted_thinks=[],
            rushed_critical_mistakes=[],
        )

    avg_think = sum(player_think_times) / len(player_think_times)
    floor_sec = _LONG_THINK_FLOOR_SEC.get(tc, 30.0)
    long_threshold = max(2.0 * avg_think, floor_sec)
    fast_floor, rushed_cap = _RUSHED_BOUNDS_SEC.get(tc, (3.0, 10.0))

    diagnostics: list[MoveClockDiagnostic] = []
    justified: list[MoveClockDiagnostic] = []
    costly: list[MoveClockDiagnostic] = []
    wasted: list[MoveClockDiagnostic] = []
    rushed: list[MoveClockDiagnostic] = []

    for idx, ply in enumerate(plies):
        side = str(getattr(ply, "side_to_move", ""))
        if side != player_color:
            continue

        ply_num = int(getattr(ply, "ply_number", idx + 1))
        san = str(getattr(ply, "san", ""))
        pre_fen = (
            getattr(plies[idx - 1], "fen", None) if idx > 0 else (initial_fen or chess.STARTING_FEN)
        )
        try:
            pre_board = chess.Board(pre_fen) if pre_fen else chess.Board()
            legal_count = pre_board.legal_moves.count()
        except ValueError:
            legal_count = 2

        move_label = format_human_move_label(
            ply_number=ply_num,
            san=san,
            side_to_move=side,
            initial_fen=initial_fen,
            pre_move_fen=pre_fen,
        )

        raw_ts = getattr(ply, "time_spent_sec", None)
        time_spent = float(raw_ts) if raw_ts is not None else None
        raw_rem = getattr(ply, "clock_remaining_sec", None)
        clock_rem = float(raw_rem) if raw_rem is not None else None

        classification = getattr(ply, "classification", None) if is_analyzed else None
        is_critical = getattr(ply, "is_critical", None) if is_analyzed else None
        is_tt = getattr(ply, "is_time_trouble", None) if is_analyzed else None
        top_pvs = getattr(ply, "top_pvs", None) if is_analyzed else None

        sharpness_gap = (
            compute_position_sharpness_gap(
                legal_moves_count=legal_count,
                top_pvs=top_pvs,
                side_to_move=side,
            )
            if is_analyzed
            else None
        )

        # Missing think time (Move 1 / clock anomalies) -> strictly None (NOT 'normal')
        if time_spent is None:
            is_long_think: bool | None = None
            think_quality: ThinkQuality | None = None
        else:
            is_long_think = time_spent >= long_threshold
            if not is_analyzed or classification is None:
                think_quality = None
            else:
                raw_eval_cp = getattr(ply, "eval_cp", None)
                player_eval_cp = (
                    int(raw_eval_cp)
                    if (raw_eval_cp is not None and side == "white")
                    else (-int(raw_eval_cp) if raw_eval_cp is not None else None)
                )
                is_converting_winning_attack = (
                    legal_count > 1
                    and classification in _GOOD_CLASSIFICATIONS
                    and player_eval_cp is not None
                    and player_eval_cp >= 500
                )
                is_forcing_check_or_mate = legal_count > 1 and (
                    san.endswith(("+", "#")) or getattr(ply, "eval_mate", None) is not None
                )
                is_sharp_or_critical = bool(is_critical) or (
                    sharpness_gap is not None and sharpness_gap >= 10.0
                )
                is_routine_or_forced = (
                    (not bool(is_critical))
                    and (not is_forcing_check_or_mate)
                    and (not is_converting_winning_attack)
                    and (legal_count == 1 or (sharpness_gap is not None and sharpness_gap < 5.0))
                )

                if is_long_think:
                    if is_sharp_or_critical and classification in _GOOD_CLASSIFICATIONS:
                        think_quality = "justified_think"
                    elif is_sharp_or_critical and classification in _ERROR_CLASSIFICATIONS:
                        think_quality = "costly_long_think"
                    elif is_routine_or_forced:
                        think_quality = "wasted_think"
                    else:
                        think_quality = "normal"
                else:
                    rushed_limit = min(0.5 * avg_think, rushed_cap)
                    is_fast = (time_spent <= rushed_limit) or (time_spent <= fast_floor)
                    if (
                        not bool(is_tt)
                        and is_sharp_or_critical
                        and classification in _MAJOR_ERROR_CLASSIFICATIONS
                        and is_fast
                    ):
                        think_quality = "rushed_critical_mistake"
                    else:
                        think_quality = "normal"

        diag = MoveClockDiagnostic(
            ply_number=ply_num,
            move_label=move_label,
            side_to_move=side,
            time_spent_sec=round(time_spent, 1) if time_spent is not None else None,
            clock_remaining_sec=round(clock_rem, 1) if clock_rem is not None else None,
            legal_moves_count=legal_count,
            sharpness_gap=sharpness_gap,
            is_long_think=is_long_think,
            is_time_trouble=is_tt,
            think_quality=think_quality,
            classification=classification,
            is_critical=is_critical,
        )
        diagnostics.append(diag)
        if think_quality == "justified_think":
            justified.append(diag)
        elif think_quality == "costly_long_think":
            costly.append(diag)
        elif think_quality == "wasted_think":
            wasted.append(diag)
        elif think_quality == "rushed_critical_mistake":
            rushed.append(diag)

    return GameClockDiagnostics(
        applicable=True,
        reason=None,
        avg_think_sec=round(avg_think, 1),
        long_think_threshold_sec=round(long_threshold, 1),
        moves=diagnostics,
        justified_thinks=justified,
        costly_long_thinks=costly,
        wasted_thinks=wasted,
        rushed_critical_mistakes=rushed,
    )
