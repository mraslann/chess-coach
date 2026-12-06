import { formatAccuracy, formatMoveCount } from "../../utils/format";
import type { PhaseBreakdownItem } from "../../workbench/gameMetrics";

export interface PhaseBreakdownProps {
  hasEvaluationData: boolean;
  items: PhaseBreakdownItem[];
  onJumpToPly: (ply: number) => void;
}

function barFillClass(accuracy: number): string {
  if (accuracy >= 80) return "bg-[#68A27E]/80";
  if (accuracy >= 65) return "bg-[#D5D0C7]/75";
  return "bg-[#CA6C6C]/80";
}

function accuracyTextClass(accuracy: number): string {
  if (accuracy < 65) return "text-[#CA6C6C]";
  return "text-[#EFECE6]";
}

export function PhaseBreakdown({
  hasEvaluationData,
  items,
  onJumpToPly,
}: PhaseBreakdownProps) {
  return (
    <div className="min-w-0">
      <div className="flex items-baseline justify-between gap-2 mb-3.5">
        <h2 className="text-[13.5px] font-semibold text-[#EFECE6]">
          Accuracy by phase
        </h2>
        {hasEvaluationData && (
          <span className="text-xs text-[#78726A]">Click to jump</span>
        )}
      </div>

      {!hasEvaluationData ? (
        <div className="rounded-[3px] bg-[#161513] border border-[#23201C] px-4 py-6 text-center text-xs text-[#7D776E]">
          Phase accuracy breakdown appears once this game is analyzed.
        </div>
      ) : (
        <div className="space-y-3.5 text-[13px] tabular">
          {items.map((item) => {
            const accLabel = formatAccuracy(item.accuracy);
            const widthPct =
              item.accuracy !== null
                ? Math.max(0, Math.min(100, item.accuracy))
                : 0;

            const content = (
              <>
                <div className="flex justify-between items-baseline mb-1 gap-2">
                  <span className="text-[#D5D0C7] group-hover:text-[#EFECE6] transition-colors">
                    {item.label}
                    {item.playerMoves > 0 && (
                      <span className="text-[#78726A] text-xs ml-1.5">
                        {formatMoveCount(item.playerMoves)}
                      </span>
                    )}
                  </span>
                  <span
                    className={`font-medium ${
                      item.accuracy !== null
                        ? accuracyTextClass(item.accuracy)
                        : "text-[#68635B]"
                    }`}
                  >
                    {accLabel ?? "—"}
                  </span>
                </div>
                <div className="h-[4px] bg-[#1E1C19] rounded-full overflow-hidden">
                  {item.accuracy !== null && (
                    <div
                      className={`h-full ${barFillClass(item.accuracy)}`}
                      style={{ width: `${widthPct}%` }}
                    />
                  )}
                </div>
              </>
            );

            if (item.clickable && item.firstPly !== null) {
              return (
                <button
                  key={item.phase}
                  type="button"
                  onClick={() => onJumpToPly(item.firstPly!)}
                  className="w-full text-left group cursor-pointer focus:outline-none focus-visible:ring-1 focus-visible:ring-[#C89B54]/60 rounded-[3px]"
                >
                  {content}
                </button>
              );
            }

            return (
              <div
                key={item.phase}
                aria-disabled="true"
                className="w-full text-left opacity-70"
              >
                {content}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
