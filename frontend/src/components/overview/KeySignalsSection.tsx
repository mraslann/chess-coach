import { useState } from "react";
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

const DEFAULT_VISIBLE_TAKEAWAYS = 3;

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
      return formatSignedDelta(signal.delta / 100, "", 2);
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
  const [expanded, setExpanded] = useState(false);
  const hasBaselineDepth =
    partition.recent_games >= 10 && partition.baseline_games >= 10;
  const visibleSignals = expanded
    ? signals
    : signals.slice(0, DEFAULT_VISIBLE_TAKEAWAYS);
  const hasMore = signals.length > DEFAULT_VISIBLE_TAKEAWAYS;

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
          Key takeaways
        </h2>
        {signals.length > 0 && (
          <span className="text-[12px] text-[#78726A]">Click to inspect</span>
        )}
      </div>

      {signals.length === 0 ? (
        <div className="py-4 border-t border-[#201E1A]">
          <p className="text-[13px] text-[#8E887E] leading-relaxed tabular">
            {hasBaselineDepth
              ? "No major shifts in this window — recent results track your baseline."
              : `Play a few more games for trend takeaways (${formatNumber(partition.recent_games)} recent, ${formatNumber(partition.baseline_games)} earlier).`}
          </p>
        </div>
      ) : (
        <>
          <div className="divide-y divide-[#201E1A]">
            {visibleSignals.map((signal) => {
              const canDrill = signal.drilldown.expected_count > 0;
              const magnitude = formatSignalMagnitude(signal);
              const colorClass = getMagnitudeColorClass(signal.direction);

              return (
                <button
                  key={signal.signal_id}
                  type="button"
                  disabled={!canDrill}
                  title={`${signal.detail} (${formatConfidenceLabel(signal.confidence)})`}
                  onClick={() => {
                    if (canDrill) {
                      onDrilldown(signal.drilldown);
                    }
                  }}
                  className="w-full text-left py-3 px-2 -mx-2 rounded-[5px] hover:bg-[#1A1815] disabled:hover:bg-transparent disabled:cursor-default flex items-baseline gap-3.5 transition-colors cursor-pointer"
                >
                  <span
                    className={`w-[50px] shrink-0 text-[15px] font-semibold tabular ${colorClass}`}
                  >
                    {magnitude}
                  </span>
                  <span className="min-w-0">
                    <span className="block text-[13.5px] font-medium text-[#EFECE6] leading-snug">
                      {signal.headline}
                    </span>
                    <span className="block text-[12px] text-[#8A847B] mt-0.5 leading-snug truncate tabular">
                      {signal.detail}
                    </span>
                  </span>
                </button>
              );
            })}
          </div>

          {hasMore && (
            <button
              type="button"
              onClick={() => setExpanded((prev) => !prev)}
              className="mt-3 self-start text-[12px] font-medium text-[#C89B54] hover:underline cursor-pointer"
            >
              {expanded
                ? "Show fewer takeaways"
                : `Show all ${signals.length} takeaways`}
            </button>
          )}
        </>
      )}
    </aside>
  );
}
