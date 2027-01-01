import { ArrowLeft, ArrowRight, CheckCircle2 } from "lucide-react";
import type { TodayPlanResponse, TodayPlanStep } from "../../api/types";

interface GuidedSessionStripProps {
  plan: TodayPlanResponse;
  activeStepNumber: number;
  hasInteracted?: boolean;
  canMarkDone?: boolean;
  markingDone?: boolean;
  onBackToToday: () => void;
  onMarkStepDone?: () => void;
  onContinueNextStep: (nextStep: TodayPlanStep) => void;
  onFinishSession: () => void;
}

export function GuidedSessionStrip({
  plan,
  activeStepNumber,
  hasInteracted = false,
  canMarkDone = false,
  markingDone = false,
  onBackToToday,
  onMarkStepDone,
  onContinueNextStep,
  onFinishSession,
}: GuidedSessionStripProps) {
  const currentStep = plan.steps.find(
    (s) => s.step_number === activeStepNumber
  );
  if (!currentStep) return null;

  const isCompleted = currentStep.status === "completed";
  const nextPendingStep = plan.steps.find(
    (s) => s.step_number !== activeStepNumber && s.status === "pending"
  );

  const progressText =
    currentStep.progress_target !== null && currentStep.progress_target > 0
      ? ` (${currentStep.progress_current ?? 0}/${currentStep.progress_target})`
      : "";

  return (
    <div
      role="region"
      aria-label="Today's guided session progress"
      data-guided-session-strip="true"
      className={`shrink-0 border-b px-3 sm:px-5 py-2 text-[12.5px] transition-colors ${
        isCompleted
          ? "bg-[#141D18] border-[#2A4234]"
          : "bg-[#171513] border-[#272420]"
      }`}
    >
      <div className="max-w-[1360px] mx-auto flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5 min-w-0">
          <button
            type="button"
            onClick={onBackToToday}
            className="inline-flex items-center gap-1 text-[#9A948A] hover:text-[#EFECE6] transition-colors cursor-pointer shrink-0"
          >
            <ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Coach</span>
          </button>
          <span className="text-[#403B35]" aria-hidden="true">
            /
          </span>
          {isCompleted ? (
            <span className="inline-flex items-center gap-1.5 font-semibold text-[#68A27E] truncate">
              <CheckCircle2 className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
              <span className="truncate">
                Step {currentStep.step_number} complete
                {nextPendingStep ? ` · Next up: ${nextPendingStep.title}` : ""}
              </span>
            </span>
          ) : (
            <span className="text-[#D6D1C7] truncate tabular">
              <span className="text-[#C89B54] font-semibold">
                Step {currentStep.step_number} of {plan.total_steps_count}
              </span>
              <span className="text-[#6F6A62]"> · </span>
              <span>
                {currentStep.title}
                {progressText}
              </span>
            </span>
          )}
        </div>

        <div className="flex items-center gap-2.5 shrink-0">
          {!isCompleted && canMarkDone && onMarkStepDone && (
            <button
              type="button"
              disabled={markingDone}
              onClick={onMarkStepDone}
              className={`h-7 px-3 rounded-[4px] text-[12px] font-semibold transition-colors cursor-pointer disabled:opacity-50 ${
                hasInteracted
                  ? "bg-[#C89B54] hover:bg-[#D5A963] text-[#141311]"
                  : "border border-[#322E28] bg-[#211F1B] hover:bg-[#2A2722] text-[#EFECE6]"
              }`}
            >
              {markingDone ? "Saving…" : "Done reviewing ✓"}
            </button>
          )}

          {isCompleted && nextPendingStep && (
            <button
              type="button"
              onClick={() => onContinueNextStep(nextPendingStep)}
              className="h-7 px-3 rounded-[4px] bg-[#C89B54] hover:bg-[#D5A963] text-[#141311] text-[12px] font-semibold inline-flex items-center gap-1 transition-colors cursor-pointer"
            >
              <span>Continue to Step {nextPendingStep.step_number}</span>
              <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
          )}

          {isCompleted && !nextPendingStep && (
            <button
              type="button"
              onClick={onFinishSession}
              className="h-7 px-3 rounded-[4px] bg-[#68A27E] hover:bg-[#77B28D] text-[#121110] text-[12px] font-semibold inline-flex items-center gap-1 transition-colors cursor-pointer"
            >
              <span>Finish today&apos;s session</span>
              <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
