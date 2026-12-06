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
  winProbLoss: number | null;
}

export interface EvalChartHighlights {
  /** Player-perspective best moment (ply 1..N) when player reached >= 60% win prob. */
  playerPeak: EvalChartPoint | null;
  /** Player-perspective worst moment (ply 1..N) when player fell to <= 40% win prob. */
  playerWorst: EvalChartPoint | null;
  /** Highest White-advantage point on the chart (ply 1..N) when >= 60%. */
  whitePeak: EvalChartPoint | null;
  /** Highest Black-advantage point on the chart (ply 1..N) when <= 40%. */
  blackPeak: EvalChartPoint | null;
  /** Largest single-move win-probability swing (>= 15%) across the game. */
  biggestSwing: { point: EvalChartPoint; swingPct: number } | null;
}

export interface ClockChartPoint {
  plyNumber: number;
  moveNumber: number;
  side: PlayerColor;
  san: string;
  timeSpentSec: number | null;
  clockRemainingSec: number | null;
  isTimeTrouble: boolean;
  classification: MoveClassification | null;
}

export interface ClockMovePair {
  moveNumber: number;
  white: ClockChartPoint | null;
  black: ClockChartPoint | null;
}

export interface ClockChartHighlights {
  niceScaleMaxSec: number;
  playerAvgSec: number | null;
  playerLongest: ClockChartPoint | null;
  overallLongest: ClockChartPoint | null;
  longThinkThresholdSec: number | null;
  /** Longest linked-player move (>= 2x avg and >= 15s) that ended in a mistake or blunder. */
  worstLongThinkError: ClockChartPoint | null;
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
      winProbLoss: null,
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
      winProbLoss:
        ply.win_prob_loss !== null &&
        ply.win_prob_loss !== undefined &&
        Number.isFinite(ply.win_prob_loss)
          ? ply.win_prob_loss
          : null,
    });
  }

  return points;
}

export function computeEvalHighlights(
  points: EvalChartPoint[],
  playerColor: PlayerColor
): EvalChartHighlights {
  if (points.length <= 1) {
    return {
      playerPeak: null,
      playerWorst: null,
      whitePeak: null,
      blackPeak: null,
      biggestSwing: null,
    };
  }

  const playerWp = (pt: EvalChartPoint) =>
    playerColor === "white" ? pt.winProbWhite : 100 - pt.winProbWhite;

  let bestWhite: EvalChartPoint | null = null;
  let bestBlack: EvalChartPoint | null = null;
  let bestPlayer: EvalChartPoint | null = null;
  let worstPlayer: EvalChartPoint | null = null;
  let biggestSwing: { point: EvalChartPoint; swingPct: number } | null = null;

  for (let i = 1; i < points.length; i += 1) {
    const pt = points[i];
    const prev = points[i - 1];

    if (pt.winProbWhite >= 60 && (!bestWhite || pt.winProbWhite > bestWhite.winProbWhite)) {
      bestWhite = pt;
    }
    if (pt.winProbWhite <= 40 && (!bestBlack || pt.winProbWhite < bestBlack.winProbWhite)) {
      bestBlack = pt;
    }

    const pWp = playerWp(pt);
    if (pWp >= 60 && (!bestPlayer || pWp > playerWp(bestPlayer))) {
      bestPlayer = pt;
    }
    if (pWp <= 40 && (!worstPlayer || pWp < playerWp(worstPlayer))) {
      worstPlayer = pt;
    }

    const swing = Math.abs(pt.winProbWhite - prev.winProbWhite);
    if (swing >= 15) {
      if (
        !biggestSwing ||
        (pt.isCritical && !biggestSwing.point.isCritical) ||
        (pt.isCritical === biggestSwing.point.isCritical && swing > biggestSwing.swingPct)
      ) {
        biggestSwing = { point: pt, swingPct: swing };
      }
    }
  }

  return {
    playerPeak: bestPlayer,
    playerWorst: worstPlayer,
    whitePeak: bestWhite,
    blackPeak: bestBlack,
    biggestSwing,
  };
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
      classification: hasEval ? (ply.classification ?? null) : null,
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

export function pickNiceClockScale(maxSec: number): number {
  const safe = Math.max(1, maxSec);
  const candidates = [
    10, 20, 30, 45, 60, 90, 120, 180, 240, 300, 420, 600, 900, 1200, 1800, 3600,
  ];
  for (const step of candidates) {
    if (safe <= step) return step;
  }
  return Math.ceil(safe / 300) * 300;
}

export function buildClockMovePairs(points: ClockChartPoint[]): ClockMovePair[] {
  const pairs: ClockMovePair[] = [];
  for (const pt of points) {
    const last = pairs[pairs.length - 1];
    if (
      last &&
      last.moveNumber === pt.moveNumber &&
      ((pt.side === "black" && last.black === null) ||
        (pt.side === "white" && last.white === null))
    ) {
      if (pt.side === "white") {
        last.white = pt;
      } else {
        last.black = pt;
      }
    } else {
      pairs.push({
        moveNumber: pt.moveNumber,
        white: pt.side === "white" ? pt : null,
        black: pt.side === "black" ? pt : null,
      });
    }
  }
  return pairs;
}

export function computeClockHighlights(
  series: ClockChartSeries,
  playerColor: PlayerColor
): ClockChartHighlights {
  const niceScaleMaxSec = pickNiceClockScale(series.maxTimeSpentSec);
  if (!series.available || series.points.length === 0) {
    return {
      niceScaleMaxSec,
      playerAvgSec: null,
      playerLongest: null,
      overallLongest: null,
      longThinkThresholdSec: null,
      worstLongThinkError: null,
    };
  }

  let playerSum = 0;
  let playerCount = 0;
  let playerLongest: ClockChartPoint | null = null;
  let overallLongest: ClockChartPoint | null = null;

  for (const pt of series.points) {
    if (pt.timeSpentSec === null) continue;
    if (
      !overallLongest ||
      (overallLongest.timeSpentSec ?? -1) < pt.timeSpentSec
    ) {
      overallLongest = pt;
    }
    if (pt.side === playerColor) {
      playerSum += pt.timeSpentSec;
      playerCount += 1;
      if (
        !playerLongest ||
        (playerLongest.timeSpentSec ?? -1) < pt.timeSpentSec
      ) {
        playerLongest = pt;
      }
    }
  }

  const playerAvgSec = playerCount > 0 ? playerSum / playerCount : null;
  const longThinkThresholdSec =
    playerAvgSec !== null ? Math.max(playerAvgSec * 2.0, 15) : null;

  let worstLongThinkError: ClockChartPoint | null = null;
  if (longThinkThresholdSec !== null) {
    for (const pt of series.points) {
      if (
        pt.side === playerColor &&
        pt.timeSpentSec !== null &&
        pt.timeSpentSec >= longThinkThresholdSec &&
        (pt.classification === "blunder" || pt.classification === "mistake")
      ) {
        if (
          !worstLongThinkError ||
          pt.timeSpentSec > (worstLongThinkError.timeSpentSec ?? -1)
        ) {
          worstLongThinkError = pt;
        }
      }
    }
  }

  return {
    niceScaleMaxSec,
    playerAvgSec,
    playerLongest,
    overallLongest,
    longThinkThresholdSec,
    worstLongThinkError,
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
