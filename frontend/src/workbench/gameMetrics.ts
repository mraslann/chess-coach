/**
 * Pure deterministic helpers for Critical-Moment Stepper (FR-011),
 * Per-Game Phase Breakdown (FR-012), Evaluation Graph (FR-009),
 * and Clock Usage Chart (FR-010).
 */

import type {
  GameDetail,
  MoveClassification,
  MovePhase,
  PlayerColor,
} from "../api/types";
import { buildMovePairRows } from "../utils/format";

export interface PhaseBreakdownItem {
  phase: MovePhase;
  label: "Opening" | "Middlegame" | "Endgame";
  accuracy: number | null;
  playerMoves: number;
  firstPly: number | null;
  clickable: boolean;
}

export interface EvalChartPoint {
  plyNumber: number;
  moveNumber: number;
  label: string;
  winProbWhite: number;
  evalCp: number | null;
  evalMate: number | null;
  isCritical: boolean;
  classification: MoveClassification | null;
}

export interface ClockChartPoint {
  plyNumber: number;
  moveNumber: number;
  side: PlayerColor;
  san: string;
  timeSpentSec: number | null;
  clockRemainingSec: number | null;
  isTimeTrouble: boolean;
}

export interface ClockChartSeries {
  available: boolean;
  reason: "daily" | "no_clock_data" | null;
  points: ClockChartPoint[];
  maxTimeSpentSec: number;
}

export interface CriticalStepperState {
  criticalPlies: number[];
  total: number;
  /** 1-based index when currently on a critical main-line move (not in variation), else null. */
  currentIndex: number | null;
  prevPly: number | null;
  nextPly: number | null;
}

function buildMoveNumbers(detail: GameDetail): Map<number, number> {
  const rows = buildMovePairRows(detail.plies, detail.initial_fen);
  const map = new Map<number, number>();
  for (const row of rows) {
    if (row.white) map.set(row.white.ply_number, row.moveNumber);
    if (row.black) map.set(row.black.ply_number, row.moveNumber);
  }
  return map;
}

/**
 * FR-011: All main-line moves (1..N) with is_critical === true across BOTH White and Black.
 */
export function getCriticalPlies(detail: GameDetail | null): number[] {
  if (!detail) return [];
  const hasEval =
    detail.analysis_status === "analyzed" || Boolean(detail.analysis_summary);
  if (!hasEval) return [];
  return detail.plies
    .filter((p) => p.is_critical === true)
    .map((p) => p.ply_number);
}

/**
 * Compute stepper indicator and Prev/Next jump targets from main-line anchor ply `anchorPly`.
 * - Prev jumps to nearest critical ply strictly < anchorPly
 * - Next jumps to nearest critical ply strictly > anchorPly
 */
export function getCriticalStepperState(
  criticalPlies: number[],
  anchorPly: number,
  inVariation: boolean
): CriticalStepperState {
  const total = criticalPlies.length;
  const exactIdx = !inVariation ? criticalPlies.indexOf(anchorPly) : -1;
  const currentIndex = exactIdx >= 0 ? exactIdx + 1 : null;

  let prevPly: number | null = null;
  let nextPly: number | null = null;
  for (const ply of criticalPlies) {
    if (ply < anchorPly) {
      prevPly = ply;
    } else if (ply > anchorPly && nextPly === null) {
      nextPly = ply;
    }
  }

  return {
    criticalPlies,
    total,
    currentIndex,
    prevPly,
    nextPly,
  };
}

/**
 * FR-012: Per-game Opening, Middlegame, Endgame persisted accuracy + linked-player move counts.
 * Clicking a reached phase jumps to the first recorded move of that phase (by either side).
 */
export function buildPhaseBreakdown(
  detail: GameDetail | null
): PhaseBreakdownItem[] {
  const specs: Array<{
    phase: MovePhase;
    label: "Opening" | "Middlegame" | "Endgame";
    accKey: "opening_accuracy" | "middlegame_accuracy" | "endgame_accuracy";
  }> = [
    { phase: "opening", label: "Opening", accKey: "opening_accuracy" },
    { phase: "middlegame", label: "Middlegame", accKey: "middlegame_accuracy" },
    { phase: "endgame", label: "Endgame", accKey: "endgame_accuracy" },
  ];

  const summary = detail?.analysis_summary ?? null;
  const hasEval = Boolean(
    detail && (detail.analysis_status === "analyzed" || summary)
  );

  return specs.map(({ phase, label, accKey }) => {
    if (!detail || !hasEval) {
      return {
        phase,
        label,
        accuracy: null,
        playerMoves: 0,
        firstPly: null,
        clickable: false,
      };
    }

    const accuracy = summary ? summary[accKey] ?? null : null;
    let playerMoves = 0;
    let firstPly: number | null = null;

    for (const ply of detail.plies) {
      if (ply.phase === phase) {
        if (firstPly === null) {
          firstPly = ply.ply_number;
        }
        if (ply.side_to_move === detail.player_color) {
          playerMoves += 1;
        }
      }
    }

    const clickable = playerMoves > 0 && accuracy !== null && firstPly !== null;
    return {
      phase,
      label,
      accuracy: playerMoves > 0 ? accuracy : null,
      playerMoves,
      firstPly,
      clickable,
    };
  });
}

/**
 * FR-009: Build Evaluation Graph points from Start (ply 0) through final ply N.
 * Preserves prior persisted data during Re-analyze upgrades.
 */
export function buildEvalSeries(detail: GameDetail | null): EvalChartPoint[] {
  if (!detail || detail.plies.length === 0) return [];
  const summary = detail.analysis_summary ?? null;
  const hasEval = detail.analysis_status === "analyzed" || Boolean(summary);
  if (!hasEval) return [];

  const moveNumbers = buildMoveNumbers(detail);
  const startWp =
    summary?.initial_eval_win_prob_white !== null &&
    summary?.initial_eval_win_prob_white !== undefined &&
    Number.isFinite(summary.initial_eval_win_prob_white)
      ? Math.max(0, Math.min(100, summary.initial_eval_win_prob_white))
      : 50.0;

  const firstMoveNumber = moveNumbers.get(1) ?? 1;
  const points: EvalChartPoint[] = [
    {
      plyNumber: 0,
      moveNumber: firstMoveNumber,
      label: "Start",
      winProbWhite: startWp,
      evalCp: summary?.initial_eval_cp ?? null,
      evalMate: summary?.initial_eval_mate ?? null,
      isCritical: false,
      classification: null,
    },
  ];

  let lastWp = startWp;
  for (const ply of detail.plies) {
    const wp =
      ply.eval_win_prob_white !== null &&
      ply.eval_win_prob_white !== undefined &&
      Number.isFinite(ply.eval_win_prob_white)
        ? Math.max(0, Math.min(100, ply.eval_win_prob_white))
        : lastWp;
    lastWp = wp;

    const moveNum =
      moveNumbers.get(ply.ply_number) ??
      Math.max(1, Math.ceil(ply.ply_number / 2));
    const prefix =
      ply.side_to_move === "white" ? `${moveNum}.` : `${moveNum}…`;

    points.push({
      plyNumber: ply.ply_number,
      moveNumber: moveNum,
      label: `${prefix} ${ply.san}`,
      winProbWhite: wp,
      evalCp: ply.eval_cp ?? null,
      evalMate: ply.eval_mate ?? null,
      isCritical: ply.is_critical === true,
      classification: ply.classification ?? null,
    });
  }

  return points;
}

/**
 * FR-010: Build Clock Usage Chart series on BOTH analyzed and unanalyzed live clocked games.
 * Unavailable when time_class === "daily" OR 0 moves have non-null time_spent_sec.
 * Safely handles 0.0s premoves (all-zero games use floor maxTimeSpentSec = 1 to avoid NaN/0-div).
 */
export function buildClockSeries(detail: GameDetail | null): ClockChartSeries {
  if (!detail) {
    return {
      available: false,
      reason: "no_clock_data",
      points: [],
      maxTimeSpentSec: 1,
    };
  }

  if ((detail.time_class || "").trim().toLowerCase() === "daily") {
    return {
      available: false,
      reason: "daily",
      points: [],
      maxTimeSpentSec: 1,
    };
  }

  const hasEval =
    detail.analysis_status === "analyzed" || Boolean(detail.analysis_summary);
  const moveNumbers = buildMoveNumbers(detail);
  const points: ClockChartPoint[] = [];
  let nonNullCount = 0;
  let maxSpent = 0;

  for (const ply of detail.plies) {
    const spent =
      ply.time_spent_sec !== null &&
      ply.time_spent_sec !== undefined &&
      Number.isFinite(ply.time_spent_sec)
        ? Math.max(0, ply.time_spent_sec)
        : null;
    if (spent !== null) {
      nonNullCount += 1;
      if (spent > maxSpent) maxSpent = spent;
    }

    const moveNum =
      moveNumbers.get(ply.ply_number) ??
      Math.max(1, Math.ceil(ply.ply_number / 2));

    points.push({
      plyNumber: ply.ply_number,
      moveNumber: moveNum,
      side: ply.side_to_move,
      san: ply.san,
      timeSpentSec: spent,
      clockRemainingSec: ply.clock_remaining_sec,
      isTimeTrouble: Boolean(hasEval && ply.is_time_trouble === true),
    });
  }

  if (nonNullCount === 0) {
    return {
      available: false,
      reason: "no_clock_data",
      points: [],
      maxTimeSpentSec: 1,
    };
  }

  return {
    available: true,
    reason: null,
    points,
    maxTimeSpentSec: maxSpent > 0 ? maxSpent : 1,
  };
}

export function formatDurationCompact(seconds: number): string {
  const safe = Math.max(0, seconds);
  if (safe < 10) {
    const rounded = Math.round(safe * 10) / 10;
    return `${Number.isInteger(rounded) ? rounded : rounded.toFixed(1)}s`;
  }
  const whole = Math.round(safe);
  if (whole < 60) {
    return `${whole}s`;
  }
  const mins = Math.floor(whole / 60);
  const rem = whole % 60;
  return rem > 0 ? `${mins}m ${rem}s` : `${mins}m`;
}
