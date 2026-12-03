import type {
  GameDetail,
  GameFiltersState,
  GameListItem,
  GamePly,
  SyncStatus,
} from "../api/types";

export const STANDARD_START_FEN =
  "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

const localDateFormatter = new Intl.DateTimeFormat("en-US", {
  year: "numeric",
  month: "short",
  day: "numeric",
});

const localShortDateFormatter = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
});

const integerFormatter = new Intl.NumberFormat("en-US");

const TERMINATION_LABELS: Record<string, string> = {
  checkmated: "Checkmate",
  resigned: "Resignation",
  timeout: "Timeout",
  abandoned: "Abandoned",
  lose: "Loss",
  agreed: "Agreement",
  stalemate: "Stalemate",
  repetition: "Repetition",
  insufficient: "Insufficient material",
  "50move": "50-move rule",
  timevsinsufficient: "Time vs. insufficient",
  unknown: "Finished",
};

const TIME_CLASS_LABELS: Record<string, string> = {
  bullet: "Bullet",
  blitz: "Blitz",
  rapid: "Rapid",
  daily: "Daily",
};

export interface MovePair {
  moveNumber: number;
  white: string | null;
  black: string | null;
}

export function formatNumber(value: number): string {
  return integerFormatter.format(value);
}

export function formatLocalDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return localDateFormatter.format(date);
}

export function formatShortLocalDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return localShortDateFormatter.format(date);
}

/**
 * Convert a browser-local YYYY-MM-DD calendar date into the UTC ISO instant
 * representing local 00:00:00.000 (or 23:59:59.999 when `endOfDay` is true).
 */
export function localDateInputToIso(
  yyyyMmDd: string,
  endOfDay = false
): string | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(yyyyMmDd.trim());
  if (!match) {
    return null;
  }
  const year = Number(match[1]);
  const month = Number(match[2]) - 1;
  const day = Number(match[3]);
  const localDt = endOfDay
    ? new Date(year, month, day, 23, 59, 59, 999)
    : new Date(year, month, day, 0, 0, 0, 0);
  if (Number.isNaN(localDt.getTime())) {
    return null;
  }
  return localDt.toISOString();
}

export function formatRelativeSyncTime(iso: string | null | undefined): string {
  if (!iso) {
    return "Not synced yet";
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "Synced";
  }
  const diffSec = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));
  if (diffSec < 60) {
    return "Synced just now";
  }
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) {
    return `Synced ${diffMin}m ago`;
  }
  const diffHours = Math.floor(diffMin / 60);
  if (diffHours < 24) {
    return `Synced ${diffHours}h ago`;
  }
  return `Synced ${localShortDateFormatter.format(date)}`;
}

export function formatClockSeconds(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) {
    return "—";
  }
  const totalSec = Math.max(0, Math.floor(seconds));
  const hours = Math.floor(totalSec / 3600);
  const mins = Math.floor((totalSec % 3600) / 60);
  const secs = totalSec % 60;
  const mm = String(mins).padStart(2, "0");
  const ss = String(secs).padStart(2, "0");
  if (hours > 0) {
    return `${hours}:${mm}:${ss}`;
  }
  return `${mm}:${ss}`;
}

function lookupLabel(
  labels: Record<string, string>,
  value: string | null | undefined,
  fallback: string
): string {
  if (!value) {
    return fallback;
  }
  const normalized = value.trim().toLowerCase();
  if (normalized in labels) {
    return labels[normalized];
  }
  return normalized.charAt(0).toUpperCase() + normalized.slice(1);
}

export function formatTermination(code: string | null | undefined): string {
  return lookupLabel(TERMINATION_LABELS, code, "Finished");
}

export function formatTimeClass(timeClass: string | null | undefined): string {
  return lookupLabel(TIME_CLASS_LABELS, timeClass, "Standard");
}

export function formatTimeControl(raw: string | null | undefined): string {
  if (!raw) {
    return "—";
  }
  const trimmed = raw.trim();

  // Correspondence format such as "1/86400" or "1/259200"
  const dailyMatch = /^1\/(\d+)$/.exec(trimmed);
  if (dailyMatch) {
    const seconds = Number(dailyMatch[1]);
    if (seconds > 0 && seconds % 86400 === 0) {
      const days = seconds / 86400;
      return days === 1 ? "1 day" : `${days} days`;
    }
    return trimmed;
  }

  // Base + increment such as "180+2" or "600+5"
  const incMatch = /^(\d+)\+(\d+)$/.exec(trimmed);
  if (incMatch) {
    const baseSec = Number(incMatch[1]);
    const incSec = Number(incMatch[2]);
    let baseLabel: string;
    if (baseSec >= 60 && baseSec % 60 === 0) {
      baseLabel = String(baseSec / 60);
    } else if (baseSec >= 60) {
      baseLabel = (baseSec / 60).toFixed(1);
    } else {
      baseLabel = `${baseSec}s`;
    }
    return `${baseLabel}+${incSec}`;
  }

  // Base only such as "600" or "180"
  if (/^\d+$/.test(trimmed)) {
    const baseSec = Number(trimmed);
    if (baseSec >= 60 && baseSec % 60 === 0) {
      return `${baseSec / 60}+0`;
    }
    if (baseSec >= 60) {
      const mins = Math.floor(baseSec / 60);
      const rem = baseSec % 60;
      return `${mins}m ${rem}s`;
    }
    return `${baseSec}s`;
  }

  return trimmed;
}

export function formatResultLabel(result: "win" | "loss" | "draw"): string {
  if (result === "win") return "Win";
  if (result === "loss") return "Loss";
  return "Draw";
}

export function formatMoveCount(moveCount: number): string {
  if (moveCount === 1) return "1 move";
  return `${formatNumber(moveCount)} moves`;
}

export function formatOutcomeSummary(game: GameListItem): string {
  const code = (game.termination || "").trim().toLowerCase();
  if (game.player_result === "draw") {
    if (!code || code === "unknown") {
      return "Game drawn";
    }
    if (code === "timevsinsufficient") {
      return "Drawn by time vs. insufficient material";
    }
    return `Drawn by ${formatTermination(code).toLowerCase()}`;
  }

  const whiteWon =
    (game.player_result === "win" && game.player_color === "white") ||
    (game.player_result === "loss" && game.player_color === "black");
  const winner = whiteWon ? "White" : "Black";

  if (!code || code === "unknown" || code === "lose") {
    return `${winner} won`;
  }
  if (code === "abandoned") {
    return `${winner} won by abandonment`;
  }
  return `${winner} won by ${formatTermination(code).toLowerCase()}`;
}

export function isSyncStatusActive(
  status: SyncStatus | null | undefined
): boolean {
  return status === "queued" || status === "running";
}

export function countNonSearchFilters(filters: GameFiltersState): number {
  return [
    filters.timeClass,
    filters.color,
    filters.result,
    filters.dateFrom,
    filters.dateTo,
  ].filter(Boolean).length;
}

export function countActiveFilters(filters: GameFiltersState): number {
  return [
    filters.timeClass,
    filters.color,
    filters.result,
    filters.dateFrom,
    filters.dateTo,
    filters.search.trim(),
  ].filter(Boolean).length;
}

export function isDateRangeInvalid(dateFrom: string, dateTo: string): boolean {
  return Boolean(dateFrom && dateTo && dateFrom > dateTo);
}

export function buildMovePairs(plies: GamePly[]): MovePair[] {
  const pairs: MovePair[] = [];
  let moveNumber = 1;

  for (const ply of plies) {
    if (ply.side_to_move === "white") {
      const last = pairs[pairs.length - 1];
      if (last && last.black === null) {
        moveNumber += 1;
      }
      pairs.push({ moveNumber, white: ply.san, black: null });
    } else {
      const last = pairs[pairs.length - 1];
      if (last && last.black === null && last.white !== null) {
        last.black = ply.san;
      } else {
        pairs.push({ moveNumber, white: null, black: ply.san });
      }
      moveNumber += 1;
    }
  }

  return pairs;
}

export function extractFinalClocks(detail: GameDetail): {
  whiteClock: number | null;
  blackClock: number | null;
} {
  let whiteClock: number | null = null;
  let blackClock: number | null = null;

  for (let i = detail.plies.length - 1; i >= 0; i -= 1) {
    const ply = detail.plies[i];
    if (ply.clock_remaining_sec === null) {
      continue;
    }
    if (ply.side_to_move === "white" && whiteClock === null) {
      whiteClock = ply.clock_remaining_sec;
    } else if (ply.side_to_move === "black" && blackClock === null) {
      blackClock = ply.clock_remaining_sec;
    }
    if (whiteClock !== null && blackClock !== null) {
      break;
    }
  }

  return { whiteClock, blackClock };
}

export function extractFinalPosition(detail: GameDetail): {
  fen: string;
  lastMove?: [string, string];
} {
  if (!detail.plies || detail.plies.length === 0) {
    return {
      fen: detail.initial_fen || STANDARD_START_FEN,
      lastMove: undefined,
    };
  }

  const lastPly = detail.plies[detail.plies.length - 1];
  const uci = lastPly.uci?.trim() ?? "";
  const lastMove: [string, string] | undefined =
    uci.length >= 4 ? [uci.slice(0, 2), uci.slice(2, 4)] : undefined;

  return {
    fen: lastPly.fen || detail.initial_fen || STANDARD_START_FEN,
    lastMove,
  };
}
