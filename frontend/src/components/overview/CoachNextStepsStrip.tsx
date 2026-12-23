import { useEffect, useState } from "react";
import { ArrowRight } from "lucide-react";
import { getCoachNextSteps, isAbortError } from "../../api/client";
import type {
  CoachNavigationAction,
  CoachNextStepsResponse,
  OverviewFilterSlice,
  WindowPartitionSummary,
} from "../../api/types";

interface CoachNextStepsStripProps {
  filters: OverviewFilterSlice;
  partition: WindowPartitionSummary;
  onNavigateAction: (action: CoachNavigationAction) => void;
}

export function CoachNextStepsStrip({
  filters,
  partition,
  onNavigateAction,
}: CoachNextStepsStripProps) {
  const [data, setData] = useState<CoachNextStepsResponse | null>(null);

  useEffect(() => {
    if (partition.total_archive_games === 0) {
      setData(null);
      return;
    }
    const controller = new AbortController();
    getCoachNextSteps(filters, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) {
          setData(res);
        }
      })
      .catch((err) => {
        if (!controller.signal.aborted && !isAbortError(err)) {
          // Quietly omit strip on transient errors; never block Overview
          setData(null);
        }
      });
    return () => controller.abort();
  }, [
    filters.platform,
    filters.time_class,
    filters.color,
    filters.rated,
    filters.window,
    partition.overall_games,
    partition.overall_analyzed,
    partition.total_archive_games,
  ]);

  if (!data || data.steps.length === 0) {
    return null;
  }

  return (
    <section
      aria-label="Coach recommended next steps"
      data-coach-next-steps="true"
      className="pt-6 pb-6 border-b border-[#23201C] space-y-3.5"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div className="flex items-baseline gap-2.5">
          <h2 className="text-[11.5px] font-semibold uppercase tracking-[0.07em] text-[#C89B54]">
            Where to go next
          </h2>
          <span className="text-[12.5px] text-[#8E887E]">
            {data.summary_line}
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 sm:gap-6">
        {data.steps.map((step, idx) => (
          <div
            key={step.id}
            className={`flex flex-col justify-between gap-3 pt-3 border-t ${
              idx === 0 ? "border-[#C89B54]/60" : "border-[#25221E]"
            }`}
          >
            <div className="space-y-1">
              <div className="flex items-baseline justify-between gap-2">
                <h3 className="text-[13.5px] font-semibold text-[#EFECE6] leading-snug">
                  {step.title}
                </h3>
                {step.metric_badge && (
                  <span className="text-[11px] text-[#9A948A] tabular shrink-0">
                    {step.metric_badge}
                  </span>
                )}
              </div>
              <p className="text-[12.5px] leading-relaxed text-[#8E887E]">
                {step.reason}
              </p>
            </div>

            <div>
              <button
                type="button"
                onClick={() => onNavigateAction(step.action)}
                className={`text-[12.5px] font-semibold inline-flex items-center gap-1 transition-colors cursor-pointer ${
                  idx === 0
                    ? "text-[#C89B54] hover:text-[#E2BD7C]"
                    : "text-[#D6D1C7] hover:text-[#C89B54]"
                }`}
              >
                <span>{step.action.label}</span>
                <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
