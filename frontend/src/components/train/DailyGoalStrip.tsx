import { CheckCircle2 } from "lucide-react";
import type { TrainingSummary } from "../../api/types";
import { formatNumber } from "../../utils/format";

export const DEFAULT_DAILY_DRILL_GOAL = 10;

interface DailyGoalStripProps {
  summary: TrainingSummary;
  onShuffle?: () => void;
  shuffleDisabled?: boolean;
}

export function DailyGoalStrip({
  summary,
  onShuffle,
  shuffleDisabled = false,
}: DailyGoalStripProps) {
  const practiced = Math.max(0, summary.practiced_today_count);
  const backlog = Math.max(
    0,
    typeof summary.total_due_count === "number"
      ? summary.total_due_count
      : summary.due_count
  );
  const defaultGoal = summary.daily_goal || DEFAULT_DAILY_DRILL_GOAL;
  const target =
    typeof summary.daily_goal_target === "number"
      ? summary.daily_goal_target
      : Math.min(defaultGoal, practiced + backlog);

  if (target <= 0 && practiced === 0) {
    return null;
  }

  const effectiveTarget = target > 0 ? target : defaultGoal;
  const goalComplete = practiced >= effectiveTarget;
  const pct = Math.min(100, Math.round((practiced / effectiveTarget) * 100));

  return (
    <section
      aria-label="Daily drill goal"
      data-daily-goal-strip="true"
      className={`rounded-[6px] border px-4 py-3 space-y-2 tabular ${
        goalComplete
          ? "border-[#2A4234] bg-[#141D18]"
          : "border-[#272420] bg-[#161513]"
      }`}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          {goalComplete && (
            <CheckCircle2
              className="w-4 h-4 text-[#68A27E] shrink-0"
              aria-hidden="true"
            />
          )}
          <span className="text-[13.5px] font-semibold text-[#EFECE6]">
            {goalComplete
              ? `Daily goal complete · Today: ${formatNumber(practiced)} of ${formatNumber(effectiveTarget)} drills`
              : `Today: ${formatNumber(practiced)} of ${formatNumber(effectiveTarget)} drills`}
          </span>
        </div>
        <div className="flex items-center gap-3 shrink-0">
          {backlog > 0 && (
            <span className="text-[12px] text-[#78726A]">
              {formatNumber(backlog)} in backlog
            </span>
          )}
          {onShuffle && (
            <button
              type="button"
              disabled={shuffleDisabled}
              onClick={onShuffle}
              className="text-[12px] font-medium text-[#C89B54] hover:underline disabled:opacity-50 cursor-pointer"
            >
              Shuffle
            </button>
          )}
        </div>
      </div>

      <div
        role="progressbar"
        aria-valuenow={Math.min(practiced, effectiveTarget)}
        aria-valuemin={0}
        aria-valuemax={effectiveTarget}
        aria-label={`Daily drill progress: ${practiced} of ${effectiveTarget} drills`}
        className="w-full h-1.5 rounded-full bg-[#24211D] overflow-hidden"
      >
        <div
          className={`h-full rounded-full transition-[width] duration-300 ${
            goalComplete ? "bg-[#68A27E]" : "bg-[#C89B54]"
          }`}
          style={{ width: `${pct}%` }}
        />
      </div>

      {goalComplete && backlog > 0 && (
        <p className="text-[12px] text-[#9A948A]">
          Nice work — you can stop here for today or keep going anytime.
        </p>
      )}
    </section>
  );
}
