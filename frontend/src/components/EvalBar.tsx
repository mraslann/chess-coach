import type { PlayerColor } from "../api/types";
import { formatEvalReadout } from "../utils/format";

export interface EvalBarProps {
  analyzed: boolean;
  orientation: PlayerColor;
  winProbWhite: number | null | undefined;
  evalCp: number | null | undefined;
  evalMate: number | null | undefined;
}

export function EvalBar({
  analyzed,
  orientation,
  winProbWhite,
  evalCp,
  evalMate,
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
        aria-label="Evaluation unavailable"
        title="Evaluation unavailable"
        className="relative w-[22px] sm:w-[24px] shrink-0 self-stretch rounded-[2px] border border-[#342F28] bg-[#1A1916] overflow-hidden select-none"
      >
        <div
          aria-hidden="true"
          className="absolute inset-x-0 top-1/2 -translate-y-1/2 h-px bg-[#2C2823]"
        />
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

  return (
    <div
      role="img"
      aria-label={
        readout ? `Position evaluation ${readout}` : "Evaluation unavailable"
      }
      title={readout ? `Evaluation: ${readout}` : "Evaluation unavailable"}
      className="relative w-[22px] sm:w-[24px] shrink-0 self-stretch rounded-[2px] border border-[#342F28] bg-[#1E1C19] overflow-hidden select-none"
    >
      {/* White alabaster fill */}
      <div
        aria-hidden="true"
        className={`absolute inset-x-0 bg-[#DFD5C5] transition-[height] duration-200 ease-out ${
          orientation === "white" ? "bottom-0" : "top-0"
        }`}
        style={{ height: `${clampedWhite}%` }}
      />

      {/* Subtle equilibrium center tick */}
      <div
        aria-hidden="true"
        className="absolute inset-x-0 top-1/2 -translate-y-1/2 h-px bg-[#736D65]/35 pointer-events-none"
      />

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
