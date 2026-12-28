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

interface CoachNextStepsContentProps {
  data: CoachNextStepsResponse;
  onNavigateAction: (action: CoachNavigationAction) => void;
}

export function CoachNextStepsContent({
  data,
  onNavigateAction,
}: CoachNextStepsContentProps) {
  if (data.steps.length === 0) {
    return null;
  }

  const [primary, ...secondary] = data.steps;

  return (
    <section
      aria-label="Coach recommended next steps"
      data-coach-next-steps="true"
      className="pt-6 pb-6 border-b border-[#23201C] space-y-3"
    >
      {/* Single clear hero focal action */}
      <div className="rounded-[6px] border border-[#362E22] bg-[#161512] px-5 py-4 flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#C89B54]">
              Today&apos;s focus
            </h2>
            {primary.metric_badge && (
              <span className="text-[12px] text-[#9A948A] tabular">
                · {primary.metric_badge}
              </span>
            )}
          </div>
          <h3 className="text-[16px] font-semibold text-[#EFECE6] leading-snug">
            {primary.title}
          </h3>
          <p className="text-[13px] text-[#8E887E] leading-relaxed max-w-[680px]">
            {primary.reason}
          </p>
        </div>

        <button
          type="button"
          onClick={() => onNavigateAction(primary.action)}
          className="self-start md:self-center shrink-0 h-9 px-4 rounded-[5px] bg-[#C89B54] hover:bg-[#D5A963] text-[#141311] text-[13px] font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer"
        >
          <span>{primary.action.label}</span>
          <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
        </button>
      </div>

      {/* Quiet secondary options (never competing visually with Today's focus) */}
      {secondary.length > 0 && (
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 px-1 text-[12.5px]">
          <span className="text-[#78726A]">Also ready:</span>
          {secondary.map((step) => (
            <button
              key={step.id}
              type="button"
              onClick={() => onNavigateAction(step.action)}
              className="inline-flex items-center gap-1 text-[#C7C1B8] hover:text-[#C89B54] transition-colors cursor-pointer"
            >
              <span>{step.title}</span>
              <ArrowRight className="w-3 h-3 text-[#78726A]" aria-hidden="true" />
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

export function CoachNextStepsStrip({
  filters,
  partition,
  onNavigateAction,
}: CoachNextStepsStripProps) {
  const [data, setData] = useState<CoachNextStepsResponse | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (partition.total_archive_games === 0) {
      setData(null);
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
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
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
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

  if (loading && !data) {
    return (
      <section
        aria-label="Loading today's focus"
        className="pt-6 pb-6 border-b border-[#23201C]"
      >
        <div className="h-[92px] rounded-[6px] border border-[#23201C] bg-[#161513] animate-pulse" />
      </section>
    );
  }

  if (!data || data.steps.length === 0) {
    return null;
  }

  return (
    <CoachNextStepsContent data={data} onNavigateAction={onNavigateAction} />
  );
}
