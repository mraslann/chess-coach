import { memo, useEffect, useMemo, useState } from "react";
import { Loader2 } from "lucide-react";
import { getTablebaseLookup, isAbortError } from "../../api/client";
import type {
  TablebaseCategory,
  TablebaseLookupResponse,
  TablebaseMoveRead,
} from "../../api/types";

export const MAX_TABLEBASE_PIECES = 7;

const _CLIENT_TABLEBASE_CACHE = new Map<string, TablebaseLookupResponse>();
const _MAX_CLIENT_CACHE = 128;

export function countFenPieces(fen: string): number {
  const boardField = (fen || "").trim().split(/\s+/)[0] ?? "";
  let count = 0;
  for (let i = 0; i < boardField.length; i += 1) {
    const ch = boardField[i];
    if ((ch >= "a" && ch <= "z") || (ch >= "A" && ch <= "Z")) {
      count += 1;
    }
  }
  return count;
}

export function isTablebaseEligibleFen(fen: string): boolean {
  const parts = (fen || "").trim().split(/\s+/);
  if (parts.length < 4) return false;
  const pieces = countFenPieces(fen);
  if (pieces < 2 || pieces > MAX_TABLEBASE_PIECES) return false;
  // Syzygy 7-piece tablebases do not cover positions with castling rights
  return parts[2] === "-";
}

function getCacheKey(fen: string): string {
  const parts = fen.trim().split(/\s+/);
  return parts.slice(0, 4).join(" ");
}

function formatCategoryBadge(category: TablebaseCategory | null): {
  label: string;
  className: string;
} {
  switch (category) {
    case "win":
    case "maybe-win":
      return {
        label: "Winning",
        className: "text-[#68A27E] bg-[#1A261E] border-[#2C4435]",
      };
    case "cursed-win":
      return {
        label: "Cursed win (50-move draw)",
        className: "text-[#C89B54] bg-[#241E15] border-[#3F3321]",
      };
    case "draw":
      return {
        label: "Drawn",
        className: "text-[#B6B0A6] bg-[#1D1B18] border-[#302D27]",
      };
    case "blessed-loss":
      return {
        label: "Blessed loss (50-move draw)",
        className: "text-[#C89B54] bg-[#241E15] border-[#3F3321]",
      };
    case "loss":
    case "maybe-loss":
      return {
        label: "Losing",
        className: "text-[#E39A9A] bg-[#281818] border-[#4A2A2A]",
      };
    default:
      return {
        label: "Unknown",
        className: "text-[#8E887E] bg-[#1A1916] border-[#2B2823]",
      };
  }
}

function moveOutcomeDot(category: TablebaseCategory): string {
  if (category === "win" || category === "maybe-win") return "bg-[#68A27E]";
  if (category === "draw" || category === "cursed-win" || category === "blessed-loss") {
    return "bg-[#8E887E]";
  }
  return "bg-[#CA6C6C]";
}

function moveOutcomeLabel(move: TablebaseMoveRead): string {
  if (move.checkmate) return "Checkmate";
  if (move.stalemate) return "Stalemate";
  if (move.category === "win" || move.category === "maybe-win") {
    return move.dtm !== null ? `Wins (M${Math.ceil(move.dtm / 2)})` : move.dtz !== null ? `Wins (DTZ ${move.dtz})` : "Wins";
  }
  if (move.category === "draw") return "Draws";
  if (move.category === "cursed-win") return "Cursed win (50-move rule)";
  if (move.category === "blessed-loss") return "Saves via 50-move rule";
  return move.dtz !== null ? `Loses (DTZ ${move.dtz})` : "Loses";
}

export interface TablebasePanelProps {
  fen: string;
  sideToMove: "white" | "black";
  onPlayMove?: (uci: string, san: string) => void;
  className?: string;
}

export const TablebasePanel = memo(function TablebasePanel({
  fen,
  sideToMove,
  onPlayMove,
  className = "",
}: TablebasePanelProps) {
  const eligible = useMemo(() => isTablebaseEligibleFen(fen), [fen]);
  const cacheKey = useMemo(() => (eligible ? getCacheKey(fen) : ""), [eligible, fen]);

  const [data, setData] = useState<TablebaseLookupResponse | null>(() =>
    eligible ? _CLIENT_TABLEBASE_CACHE.get(getCacheKey(fen)) ?? null : null
  );
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!eligible) {
      setData(null);
      setLoading(false);
      return;
    }

    const cached = _CLIENT_TABLEBASE_CACHE.get(cacheKey);
    if (cached) {
      setData(cached);
      setLoading(false);
      return;
    }

    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      setLoading(true);
      getTablebaseLookup(fen, controller.signal)
        .then((res) => {
          if (controller.signal.aborted) return;
          if (res.available) {
            _CLIENT_TABLEBASE_CACHE.set(cacheKey, res);
            if (_CLIENT_TABLEBASE_CACHE.size > _MAX_CLIENT_CACHE) {
              const firstKey = _CLIENT_TABLEBASE_CACHE.keys().next().value;
              if (firstKey) _CLIENT_TABLEBASE_CACHE.delete(firstKey);
            }
          }
          setData(res);
        })
        .catch((err) => {
          if (controller.signal.aborted || isAbortError(err)) return;
          setData(null);
        })
        .finally(() => {
          if (!controller.signal.aborted) {
            setLoading(false);
          }
        });
    }, 120);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [eligible, cacheKey, fen]);

  if (!eligible) return null;

  if (loading && !data) {
    return (
      <div
        className={`py-2.5 border-y border-[#23201C] flex items-center gap-2 text-[11.5px] text-[#8E887E] ${className}`}
      >
        <Loader2
          className="w-3 h-3 text-[#C89B54] motion-safe:animate-spin"
          aria-hidden="true"
        />
        <span>Checking 7-piece Syzygy tablebase…</span>
      </div>
    );
  }

  if (!data || !data.available) return null;

  const badge = formatCategoryBadge(data.category);
  const sideLabel = sideToMove === "white" ? "White to move" : "Black to move";

  return (
    <div
      data-tablebase-panel="true"
      className={`py-3 border-y border-[#23201C] space-y-2.5 ${className}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#8E887E]">
            7-Piece Tablebase
          </span>
          <span
            className={`px-1.5 py-0.5 rounded-[3px] border text-[11px] font-semibold ${badge.className}`}
          >
            {badge.label}
          </span>
        </div>
        <div className="text-[11px] text-[#7D776E] tabular">
          {sideLabel}
          {data.dtm !== null && ` · Mate in ${Math.ceil(data.dtm / 2)}`}
          {data.dtm === null && data.dtz !== null && data.dtz > 0 && ` · DTZ ${data.dtz}`}
        </div>
      </div>

      {data.moves.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          {data.moves.slice(0, 10).map((m) => (
            <button
              key={m.uci}
              type="button"
              disabled={!onPlayMove}
              onClick={() => onPlayMove?.(m.uci, m.san)}
              title={`${m.san} — ${moveOutcomeLabel(m)}`}
              className="h-7 px-2 rounded-[4px] border border-[#2A2621] hover:border-[#C89B54]/60 bg-[#161513] hover:bg-[#1E1C18] text-[12px] text-[#EFECE6] tabular inline-flex items-center gap-1.5 transition-colors cursor-pointer disabled:cursor-default"
            >
              <span
                className={`w-1.5 h-1.5 rounded-full shrink-0 ${moveOutcomeDot(m.category)}`}
                aria-hidden="true"
              />
              <span className="font-semibold">{m.san}</span>
              {m.checkmate ? (
                <span className="text-[10.5px] text-[#68A27E]">#</span>
              ) : m.dtm !== null ? (
                <span className="text-[10.5px] text-[#8E887E]">
                  M{Math.ceil(m.dtm / 2)}
                </span>
              ) : m.dtz !== null && m.category !== "draw" ? (
                <span className="text-[10.5px] text-[#78726A]">
                  {m.dtz}
                </span>
              ) : null}
            </button>
          ))}
        </div>
      )}
    </div>
  );
});
