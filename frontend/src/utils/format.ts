import type { GameFiltersState, SyncStatus } from "../api/types";

const utcDateFormatter = new Intl.DateTimeFormat("en-US", {
  year: "numeric",
  month: "short",
  day: "numeric",
  timeZone: "UTC",
});

const utcTimeFormatter = new Intl.DateTimeFormat("en-GB", {
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
  timeZone: "UTC",
});

const integerFormatter = new Intl.NumberFormat("en-US");

const TERMINATION_LABELS: Record<string, string> = {
  checkmated: "Checkmate",
  resigned: "Resignation",
  timeout: "Timeout",
  abandoned: "Abandoned",
  lose: "Loss",
  agreed: "Draw agreed",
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

export function formatUtcDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return utcDateFormatter.format(date);
}

export function formatUtcTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  return `${utcTimeFormatter.format(date)} UTC`;
}

export function formatUtcDateTime(iso: string | null | undefined): string {
  if (!iso) {
    return "Never synced";
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return `${utcDateFormatter.format(date)}, ${utcTimeFormatter.format(date)} UTC`;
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
      return `${baseSec / 60} min`;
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

export function isSyncStatusActive(
  status: SyncStatus | null | undefined
): boolean {
  return status === "queued" || status === "running";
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
