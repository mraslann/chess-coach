import type {
  GameDetail,
  GameFiltersState,
  GameListItem,
  GamePly,
  MoveClassification,
  PlayerColor,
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

export function formatPlatformLabel(
  platform: string | null | undefined
): string {
  const key = (platform || "").trim().toLowerCase();
  if (key === "chesscom") return "Chess.com";
  if (key === "lichess") return "Lichess";
  if (key === "pgn") return "PGN";
  return key ? key.toUpperCase() : "Chess";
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
    filters.platform,
    filters.timeClass,
    filters.color,
    filters.result,
    filters.dateFrom,
    filters.dateTo,
  ].filter(Boolean).length;
}

export function countActiveFilters(filters: GameFiltersState): number {
  return [
    filters.platform,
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

export interface MovePairRow {
  moveNumber: number;
  white: GamePly | null;
  black: GamePly | null;
}

export interface ClassificationMeta {
  symbol: string;
  label: string;
  ink: string;
}

const CLASSIFICATION_META: Record<MoveClassification, ClassificationMeta> = {
  inaccuracy: { symbol: "?!", label: "Inaccuracy", ink: "#C89B54" },
  mistake: { symbol: "?", label: "Mistake", ink: "#D48A4B" },
  blunder: { symbol: "??", label: "Blunder", ink: "#CA6C6C" },
  missed_opportunity: { symbol: "◇", label: "Missed chance", ink: "#C89B54" },
  best: { symbol: "", label: "Best", ink: "#68A27E" },
  good: { symbol: "", label: "Good", ink: "#9A948A" },
};

function parseInitialMoveNumber(initialFen?: string | null): number {
  if (!initialFen) {
    return 1;
  }
  const parts = initialFen.trim().split(/\s+/);
  if (parts.length >= 6) {
    const parsed = Number.parseInt(parts[5], 10);
    if (Number.isFinite(parsed) && parsed >= 1) {
      return parsed;
    }
  }
  return 1;
}

export function buildMovePairRows(
  plies: GamePly[],
  initialFen?: string | null
): MovePairRow[] {
  const rows: MovePairRow[] = [];
  let moveNumber = parseInitialMoveNumber(initialFen);

  for (const ply of plies) {
    if (ply.side_to_move === "white") {
      const last = rows[rows.length - 1];
      if (last && last.black === null) {
        moveNumber += 1;
      }
      rows.push({ moveNumber, white: ply, black: null });
    } else {
      const last = rows[rows.length - 1];
      if (last && last.black === null && last.white !== null) {
        last.black = ply;
      } else {
        rows.push({ moveNumber, white: null, black: ply });
      }
      moveNumber += 1;
    }
  }

  return rows;
}

export function extractClocksAtPly(
  detail: GameDetail,
  plyIndex: number
): {
  whiteClock: number | null;
  blackClock: number | null;
} {
  let whiteClock: number | null = null;
  let blackClock: number | null = null;

  if (!detail.plies || detail.plies.length === 0 || plyIndex <= 0) {
    return { whiteClock, blackClock };
  }

  const endIndex = Math.min(plyIndex, detail.plies.length) - 1;
  for (let i = endIndex; i >= 0; i -= 1) {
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

export function extractPositionAtPly(
  detail: GameDetail,
  plyIndex: number
): {
  fen: string;
  lastMove?: [string, string];
} {
  if (!detail.plies || detail.plies.length === 0 || plyIndex <= 0) {
    return {
      fen: detail.initial_fen || STANDARD_START_FEN,
      lastMove: undefined,
    };
  }

  const idx = Math.min(plyIndex, detail.plies.length) - 1;
  const targetPly = detail.plies[idx];
  const uci = targetPly.uci?.trim() ?? "";
  const lastMove: [string, string] | undefined =
    uci.length >= 4 ? [uci.slice(0, 2), uci.slice(2, 4)] : undefined;

  return {
    fen: targetPly.fen || detail.initial_fen || STANDARD_START_FEN,
    lastMove,
  };
}

export function formatEvalReadout(
  evalCp: number | null | undefined,
  evalMate: number | null | undefined
): string | null {
  if (evalMate !== null && evalMate !== undefined) {
    if (evalMate === 0) {
      return "#";
    }
    if (evalMate > 0) {
      return `+M${evalMate}`;
    }
    return `-M${Math.abs(evalMate)}`;
  }

  if (evalCp !== null && evalCp !== undefined && Number.isFinite(evalCp)) {
    if (evalCp === 0) {
      return "0.0";
    }
    const sign = evalCp > 0 ? "+" : "-";
    const absCp = Math.abs(evalCp);
    if (absCp >= 1000) {
      const wholePawns = Math.min(99, Math.round(absCp / 100));
      return `${sign}${wholePawns}`;
    }
    const formatted = (absCp / 100).toFixed(1);
    if (formatted === "0.0") {
      return "0.0";
    }
    return `${sign}${formatted}`;
  }

  return null;
}

export interface FormattedPvToken {
  label: string;
  moveIndex: number;
}

export function buildPvTokens(
  sanLine: string[],
  sideToMove: PlayerColor,
  startMoveNumber: number,
  maxPlies = 6
): FormattedPvToken[] {
  const tokens: FormattedPvToken[] = [];
  if (!sanLine || sanLine.length === 0) {
    return tokens;
  }

  let moveNum = Math.max(1, startMoveNumber);
  let side: PlayerColor = sideToMove;
  const limit = Math.min(sanLine.length, maxPlies);

  for (let i = 0; i < limit; i += 1) {
    const san = sanLine[i];
    if (side === "white") {
      tokens.push({ label: `${moveNum}. ${san}`, moveIndex: i });
      side = "black";
    } else {
      tokens.push({
        label: i === 0 ? `${moveNum}… ${san}` : san,
        moveIndex: i,
      });
      side = "white";
      moveNum += 1;
    }
  }
  return tokens;
}

export function formatPvLine(
  sanLine: string[],
  plyNumber: number,
  sideToMove: PlayerColor,
  moveNumberOverride?: number,
  maxPlies = 5
): string {
  if (!sanLine || sanLine.length === 0) {
    return "";
  }

  const tokens: string[] = [];
  let moveNumber =
    moveNumberOverride !== undefined && moveNumberOverride >= 1
      ? moveNumberOverride
      : Math.max(1, Math.ceil(plyNumber / 2));
  let side: PlayerColor = sideToMove;

  const limit = Math.min(sanLine.length, maxPlies);
  for (let i = 0; i < limit; i += 1) {
    const san = sanLine[i];
    if (side === "white") {
      tokens.push(`${moveNumber}. ${san}`);
      side = "black";
    } else {
      if (i === 0) {
        tokens.push(`${moveNumber}… ${san}`);
      } else {
        tokens.push(san);
      }
      side = "white";
      moveNumber += 1;
    }
  }

  return tokens.join(" ");
}

export function getClassificationMeta(
  classification: MoveClassification | null | undefined
): ClassificationMeta | null {
  if (!classification) {
    return null;
  }
  return CLASSIFICATION_META[classification] ?? null;
}

export function isNoteworthyClassification(
  classification: MoveClassification | null | undefined
): boolean {
  return (
    classification === "inaccuracy" ||
    classification === "mistake" ||
    classification === "blunder" ||
    classification === "missed_opportunity"
  );
}

export function formatAccuracy(value: number | null | undefined): string | null {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return null;
  }
  return `${value.toFixed(1)}%`;
}

export function formatPct(
  value: number | null | undefined,
  decimals = 1
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return `${value.toFixed(decimals)}%`;
}

export function formatSignedDelta(
  value: number | null | undefined,
  suffix = "",
  decimals = 1
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  const rounded = Number(value.toFixed(decimals));
  if (rounded === 0) {
    return `0${decimals > 0 ? `.${"0".repeat(decimals)}` : ""}${suffix}`;
  }
  const sign = rounded > 0 ? "+" : "−";
  return `${sign}${Math.abs(rounded).toFixed(decimals)}${suffix}`;
}

export function formatWindowLabel(windowKey: string): string {
  switch (windowKey) {
    case "last_30_games":
      return "Last 30 games";
    case "last_50_games":
      return "Last 50 games";
    case "last_30_days":
      return "Last 30 days";
    case "last_90_days":
      return "Last 90 days";
    default:
      return windowKey;
  }
}

export function formatConfidenceLabel(confidence: string): string {
  switch (confidence) {
    case "high":
      return "High confidence";
    case "moderate":
      return "Moderate confidence";
    case "low":
      return "Low confidence";
    default:
      return "Insufficient data";
  }
}
