import type { PlayerColor } from "../api/types";
import { formatEvalReadout } from "../utils/format";

export interface EvalBarProps {
  analyzed: boolean;
  orientation: PlayerColor;
  winProbWhite: number | null | undefined;
  evalCp: number | null | undefined;
  evalMate: number | null | undefined;
  isLive?: boolean;
  isEvaluating?: boolean;
}

export function EvalBar({
  analyzed,
  orientation,
  winProbWhite,
  evalCp,
  evalMate,
  isLive = false,
  isEvaluating = false,
}: EvalBarProps) {
  const hasEval =
    analyzed &&
    winProbWhite !== null &&
    winProbWhite !== undefined &&
    Number.isFinite(winProbWhite);

  if (!hasEval) {
    return (
      <div
        role="img"
        aria-label={
          isEvaluating
            ? "Evaluating position"
            : "Evaluation unavailable"
        }
        title={
          isEvaluating
            ? "Evaluating position…"
            : "Evaluation unavailable"
        }
        className={`relative w-[22px] sm:w-[24px] shrink-0 self-stretch rounded-[2px] border overflow-hidden select-none bg-[#1A1916] ${
          isLive ? "border-[#C89B54]/60" : "border-[#342F28]"
        }`}
      >
        <div
          aria-hidden="true"
          className="absolute inset-x-0 top-1/2 -translate-y-1/2 h-px bg-[#2C2823]"
        />
        {isEvaluating && (
          <span
            aria-hidden="true"
            className="absolute top-1.5 left-1/2 -translate-x-1/2 w-1.5 h-1.5 rounded-full bg-[#C89B54] motion-safe:animate-pulse"
          />
        )}
      </div>
    );
  }

  const clampedWhite = Math.max(0, Math.min(100, winProbWhite));
  const readout = formatEvalReadout(evalCp, evalMate);
  const whiteAdvantaged = clampedWhite >= 50;
  const labelAtBottom =
    (orientation === "white" && whiteAdvantaged) ||
    (orientation === "black" && !whiteAdvantaged);

  const labelInkClass = whiteAdvantaged ? "text-[#1A1916]" : "text-[#EFECE6]";
  const isCompactReadout = Boolean(readout && readout.length >= 5);
  const sourceLabel = isLive ? "Live variation evaluation" : "Position evaluation";

  return (
    <div
      role="img"
      data-eval-source={isLive ? "live" : "stored"}
      aria-label={
        readout ? `${sourceLabel} ${readout}` : "Evaluation unavailable"
      }
      title={readout ? `${sourceLabel}: ${readout}` : "Evaluation unavailable"}
      className={`relative w-[22px] sm:w-[24px] shrink-0 self-stretch rounded-[2px] border bg-[#1E1C19] overflow-hidden select-none ${
        isLive ? "border-[#C89B54]/60" : "border-[#342F28]"
      }`}
    >
      {/* White alabaster fill with smooth eased transition (reduced-motion safe) */}
      <div
        aria-hidden="true"
        className={`absolute inset-x-0 bg-[#DFD5C5] transition-[height] duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none ${
          orientation === "white" ? "bottom-0" : "top-0"
        }`}
        style={{ height: `${clampedWhite}%` }}
      />

      {/* Subtle equilibrium center tick */}
      <div
        aria-hidden="true"
        className="absolute inset-x-0 top-1/2 -translate-y-1/2 h-px bg-[#736D65]/35 pointer-events-none"
      />

      {/* Subtle evaluating indicator dot */}
      {isEvaluating && (
        <span
          aria-hidden="true"
          className={`absolute left-1/2 -translate-x-1/2 w-1.5 h-1.5 rounded-full bg-[#C89B54] motion-safe:animate-pulse z-10 ${
            labelAtBottom ? "top-1.5" : "bottom-1.5"
          }`}
        />
      )}

      {/* Signed White-perspective readout anchored inside the advantaged end */}
      {readout && (
        <span
          className={`absolute inset-x-0 px-[1px] text-center font-bold leading-none tabular pointer-events-none ${
            isCompactReadout
              ? "text-[8.5px] tracking-[-0.05em]"
              : "text-[10px] tracking-[-0.03em]"
          } ${labelAtBottom ? "bottom-1.5" : "top-1.5"} ${labelInkClass}`}
        >
          {readout}
        </span>
      )}
    </div>
  );
}
