import type {
  GameDrilldownDescriptor,
  KeySignal,
  WindowPartitionSummary,
} from "../../api/types";
import {
  formatConfidenceLabel,
  formatNumber,
  formatSignedDelta,
} from "../../utils/format";

interface KeySignalsSectionProps {
  signals: KeySignal[];
  partition: WindowPartitionSummary;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
}

function getMagnitudeColorClass(direction: KeySignal["direction"]): string {
  switch (direction) {
    case "improvement":
      return "text-[#68A27E]";
    case "regression":
      return "text-[#CA6C6C]";
    default:
      return "text-[#C89B54]";
  }
}

function formatSignalMagnitude(signal: KeySignal): string {
  if (signal.delta !== null) {
    if (signal.unit === "per_game") {
      return formatSignedDelta(signal.delta, "", 2);
    }
    if (signal.unit === "cp") {
      const decimals = Math.abs(signal.delta) >= 10 ? 0 : 1;
      return formatSignedDelta(signal.delta, "", decimals);
    }
    return formatSignedDelta(signal.delta, "", 1);
  }
  if (signal.overall_value !== null) {
    if (signal.unit === "%") {
      return `${signal.overall_value.toFixed(0)}%`;
    }
    return signal.overall_value.toFixed(1);
  }
  return "—";
}

export function KeySignalsSection({
  signals,
  partition,
  onDrilldown,
}: KeySignalsSectionProps) {
  const hasBaselineDepth =
    partition.recent_games >= 10 && partition.baseline_games >= 10;

  return (
    <aside
      aria-labelledby="overview-key-signals-heading"
      className="lg:col-span-4 lg:pl-8 lg:border-l lg:border-[#23201C] flex flex-col min-w-0"
    >
      <div className="flex items-baseline justify-between gap-2 mb-3">
        <h2
          id="overview-key-signals-heading"
          className="text-[15px] font-semibold text-[#EFECE6]"
        >
          Notable shifts
        </h2>
        <span className="text-[12px] text-[#78726A]">
          {signals.length > 0 ? "Click any finding" : "Sample-guarded"}
        </span>
      </div>

      {signals.length === 0 ? (
        <div className="py-4 border-t border-[#201E1A]">
          <p className="text-[13px] text-[#8E887E] leading-relaxed tabular">
            {hasBaselineDepth
              ? "No material shifts detected in this window. Your recent play closely tracks your prior baseline across measured dimensions."
              : `Not enough games in both windows yet for trend findings (${formatNumber(partition.recent_games)} recent, ${formatNumber(partition.baseline_games)} earlier).`}
          </p>
        </div>
      ) : (
        <div className="divide-y divide-[#201E1A] flex-1">
          {signals.map((signal) => {
            const canDrill = signal.drilldown.expected_count > 0;
            const magnitude = formatSignalMagnitude(signal);
            const colorClass = getMagnitudeColorClass(signal.direction);

            return (
              <button
                key={signal.signal_id}
                type="button"
                disabled={!canDrill}
                onClick={() => {
                  if (canDrill) {
                    onDrilldown(signal.drilldown);
                  }
                }}
                className="w-full text-left py-3.5 px-2 -mx-2 rounded-[5px] hover:bg-[#1A1815] disabled:hover:bg-transparent disabled:cursor-default flex items-baseline gap-4 transition-colors"
              >
                <span
                  className={`w-[54px] shrink-0 text-[15px] font-semibold tabular ${colorClass}`}
                >
                  {magnitude}
                </span>
                <span className="min-w-0">
                  <span className="block text-[13.5px] font-medium text-[#EFECE6] leading-snug">
                    {signal.headline}
                  </span>
                  <span className="block text-[12px] text-[#8A847B] mt-0.5 leading-snug tabular">
                    {signal.detail}
                    <span className="text-[#736D65]">
                      {" "}
                      · {formatConfidenceLabel(signal.confidence).toLowerCase()}
                    </span>
                  </span>
                </span>
              </button>
            );
          })}
        </div>
      )}
    </aside>
  );
}
