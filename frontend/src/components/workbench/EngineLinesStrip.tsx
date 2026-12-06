import { RefreshCw } from "lucide-react";
import type { PlayerColor, TerminalReason, TopPvLine } from "../../api/types";
import { formatEvalReadout } from "../../utils/format";

export interface EngineLinesStripProps {
  source: "stored" | "live" | "none";
  inVariation: boolean;
  liveEngineEnabled: boolean;
  isEvaluating: boolean;
  evalError: string | null;
  isTerminal: boolean;
  terminalReason: TerminalReason | null;
  engineName: string;
  depth: number | null;
  sideToMove: PlayerColor;
  startMoveNumber: number;
  topPvs: TopPvLine[];
  canEvaluateOnDemand: boolean;
  onEvaluateOnDemand: () => void;
  onPreviewPv: (sanLine: string[], landMoveIndex: number) => void;
}

function formatTerminalLabel(reason: TerminalReason | null): string {
  switch (reason) {
    case "checkmate":
      return "Checkmate";
    case "stalemate":
      return "Stalemate";
    case "insufficient_material":
      return "Draw by insufficient material";
    case "fivefold_repetition":
      return "Draw by fivefold repetition";
    case "seventyfive_moves":
      return "Draw by 75-move rule";
    default:
      return "Game over";
  }
}

interface FormattedPvToken {
  label: string;
  moveIndex: number;
}

function buildPvTokens(
  sanLine: string[],
  sideToMove: PlayerColor,
  startMoveNumber: number,
  maxPlies = 6
): FormattedPvToken[] {
  const tokens: FormattedPvToken[] = [];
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

export function EngineLinesStrip({
  source,
  inVariation,
  liveEngineEnabled,
  isEvaluating,
  evalError,
  isTerminal,
  terminalReason,
  engineName,
  depth,
  sideToMove,
  startMoveNumber,
  topPvs,
  canEvaluateOnDemand,
  onEvaluateOnDemand,
  onPreviewPv,
}: EngineLinesStripProps) {
  const title =
    inVariation && !liveEngineEnabled && source !== "live"
      ? "Live evaluation paused"
      : source === "live" || inVariation
        ? "Live variation"
        : "Engine lines";

  const metaParts: string[] = [engineName];
  if (isEvaluating) {
    metaParts.push("Evaluating…");
  } else if (source === "live") {
    metaParts.push("Live");
    if (depth && depth > 0) metaParts.push(`Depth ${depth}`);
  } else if (source === "stored" && depth && depth > 0) {
    metaParts.push(`Depth ${depth}`);
  } else if (inVariation && !liveEngineEnabled) {
    metaParts.length = 0;
    metaParts.push("Board exploration active");
  }

  return (
    <div
      aria-label="Engine candidate lines"
      className="pb-3 border-b border-[#23201C]"
    >
      <div className="flex items-baseline justify-between gap-2 mb-1.5">
        <span className="text-xs font-semibold text-[#EFECE6] shrink-0">
          {title}
        </span>
        <span className="text-[11px] text-[#7D776E] tabular truncate">
          {metaParts.join(" · ")}
        </span>
      </div>

      {evalError ? (
        <div
          role="alert"
          className="flex items-center justify-between gap-2 py-1 text-xs text-[#E39A9A]"
        >
          <span className="truncate">{evalError}</span>
          <button
            type="button"
            onClick={onEvaluateOnDemand}
            className="inline-flex items-center gap-1 text-[#EFECE6] hover:text-[#C89B54] font-semibold shrink-0 transition-colors"
          >
            <RefreshCw className="w-3 h-3" aria-hidden="true" />
            <span>Retry</span>
          </button>
        </div>
      ) : isTerminal ? (
        <p className="text-xs text-[#8E887E] py-1">
          {formatTerminalLabel(terminalReason)} — no legal moves remain.
        </p>
      ) : inVariation && !liveEngineEnabled && source !== "live" ? (
        <p className="text-xs text-[#78726A] py-1">
          Enable Live engine to evaluate custom variations.
        </p>
      ) : topPvs.length > 0 ? (
        <div className="space-y-1 text-[12px] tabular">
          {topPvs.slice(0, 3).map((pv, idx) => {
            const scoreLabel =
              formatEvalReadout(pv.eval_cp, pv.eval_mate) ?? "0.0";
            const tokens = buildPvTokens(
              pv.san_line && pv.san_line.length > 0
                ? pv.san_line
                : [pv.move_san],
              sideToMove,
              startMoveNumber
            );
            const fullSanLine =
              pv.san_line && pv.san_line.length > 0
                ? pv.san_line
                : [pv.move_san];

            return (
              <div
                key={`${pv.rank}-${pv.move_uci}`}
                className="flex items-baseline gap-2 px-1.5 py-0.5 rounded-[3px] hover:bg-[#1B1916] transition-colors min-w-0"
              >
                <button
                  type="button"
                  title="Preview continuation on board"
                  onClick={() => onPreviewPv(fullSanLine, 0)}
                  className={`w-[38px] shrink-0 text-left font-semibold cursor-pointer ${
                    idx === 0 ? "text-[#C89B54]" : "text-[#A8A298]"
                  }`}
                >
                  {scoreLabel}
                </button>
                <div className="flex items-baseline gap-1 overflow-hidden whitespace-nowrap min-w-0">
                  {tokens.map((tok) => (
                    <button
                      key={`${pv.rank}-${tok.moveIndex}`}
                      type="button"
                      onClick={() => onPreviewPv(fullSanLine, tok.moveIndex)}
                      className="text-[#D5D0C7] hover:text-[#EFECE6] hover:underline cursor-pointer shrink-0"
                    >
                      {tok.label}
                    </button>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      ) : isEvaluating ? (
        <p className="text-xs text-[#8E887E] py-1">
          Calculating local Stockfish lines…
        </p>
      ) : canEvaluateOnDemand ? (
        <div className="flex items-center justify-between gap-2 py-1 text-xs">
          <span className="text-[#78726A] truncate">
            Play a move or run local evaluation
          </span>
          <button
            type="button"
            onClick={onEvaluateOnDemand}
            className="px-2 py-0.5 rounded-[4px] border border-[#2D2A25] bg-[#191815] hover:bg-[#22201C] text-[#EFECE6] font-semibold shrink-0 transition-colors"
          >
            Evaluate position
          </button>
        </div>
      ) : (
        <p className="text-xs text-[#78726A] py-1">
          No candidate lines available for this position.
        </p>
      )}
    </div>
  );
}
