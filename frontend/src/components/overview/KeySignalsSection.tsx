import { ArrowUpRight } from "lucide-react";
import type {
  GameDrilldownDescriptor,
  KeySignal,
  WindowPartitionSummary,
} from "../../api/types";
import { formatConfidenceLabel, formatNumber } from "../../utils/format";

interface KeySignalsSectionProps {
  signals: KeySignal[];
  partition: WindowPartitionSummary;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
}

function getSignalEdgeClass(direction: KeySignal["direction"]): string {
  switch (direction) {
    case "improvement":
      return "bg-[#68A27E]";
    case "regression":
      return "bg-[#CA6C6C]";
    default:
      return "bg-[#C89B54]";
  }
}

function getSignalTagMeta(direction: KeySignal["direction"]): {
  label: string;
  textClass: string;
} {
  switch (direction) {
    case "improvement":
      return { label: "Improving", textClass: "text-[#68A27E]" };
    case "regression":
      return { label: "Slipping", textClass: "text-[#CA6C6C]" };
    default:
      return { label: "Recurring pattern", textClass: "text-[#C89B54]" };
  }
}

export function KeySignalsSection({
  signals,
  partition,
  onDrilldown,
}: KeySignalsSectionProps) {
  const hasBaselineDepth =
    partition.recent_games >= 10 && partition.baseline_games >= 10;

  return (
    <section
      aria-labelledby="overview-key-signals-heading"
      className="py-5 border-b border-[#272420]"
    >
      <div className="flex items-baseline justify-between gap-3">
        <h2
          id="overview-key-signals-heading"
          className="text-[15px] font-bold tracking-[-0.02em] text-[#EFECE6]"
        >
          Key signals
        </h2>
        <span className="text-xs text-[#736D65] tabular">
          {signals.length > 0
            ? `${signals.length} verified ${signals.length === 1 ? "finding" : "findings"}`
            : "Sample-guarded"}
        </span>
      </div>

      {signals.length === 0 ? (
        <div className="mt-3 px-4 py-3.5 bg-[#151412] border border-[#24211D] rounded-[4px]">
          <p className="text-[13px] text-[#BDB7AD] leading-relaxed">
            {hasBaselineDepth
              ? "No statistically significant shifts detected in this window. Your recent play closely tracks your prior baseline across measured dimensions."
              : `Not enough games in both windows yet for trend signals (${formatNumber(partition.recent_games)} recent, ${formatNumber(partition.baseline_games)} prior baseline).`}
          </p>
        </div>
      ) : (
        <div className="mt-3 divide-y divide-[#201E1A] border-t border-b border-[#24211D]">
          {signals.map((signal) => {
            const tag = getSignalTagMeta(signal.direction);
            const canDrill = signal.drilldown.expected_count > 0;
            return (
              <div
                key={signal.signal_id}
                className="relative pl-4 pr-2 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 hover:bg-[#161513] transition-colors"
              >
                <span
                  aria-hidden="true"
                  className={`absolute left-0 top-2.5 bottom-2.5 w-[2px] rounded-full ${getSignalEdgeClass(signal.direction)}`}
                />
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5">
                    <span
                      className={`text-[11px] font-bold uppercase tracking-[0.04em] ${tag.textClass}`}
                    >
                      {tag.label}
                    </span>
                    <span className="text-[11px] text-[#736D65]">
                      {formatConfidenceLabel(signal.confidence)}
                    </span>
                  </div>
                  <p className="text-[14px] font-semibold text-[#EFECE6] leading-snug">
                    {signal.headline}
                  </p>
                  <p className="text-xs text-[#9A948A] tabular leading-relaxed">
                    {signal.detail}
                  </p>
                </div>

                {canDrill && (
                  <button
                    type="button"
                    onClick={() => onDrilldown(signal.drilldown)}
                    className="self-start sm:self-center shrink-0 inline-flex items-center gap-1 px-2.5 py-1.5 rounded-[4px] border border-[#2E2A24] bg-[#1A1916] hover:bg-[#24221D] hover:border-[#4A3F30] text-xs font-semibold text-[#D6D1C7] hover:text-[#EFECE6] transition-colors tabular"
                  >
                    <span>
                      Inspect {formatNumber(signal.drilldown.expected_count)}{" "}
                      {signal.drilldown.expected_count === 1 ? "game" : "games"}
                    </span>
                    <ArrowUpRight className="w-3.5 h-3.5 text-[#C89B54]" aria-hidden="true" />
                  </button>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
