import { ArrowRight, CheckCircle2, Lock, RefreshCw } from "lucide-react";
import type {
  AnalysisStatus,
  LinkedAccountSummary,
  TodayPlanResponse,
  TodayPlanStep,
} from "../../api/types";
import { formatNumber } from "../../utils/format";
import { WorkspacePageShell } from "../PageHeader";

interface TodayViewProps {
  account: LinkedAccountSummary;
  displayName?: string | null;
  plan: TodayPlanResponse | null;
  loading: boolean;
  error: string | null;
  isSyncing: boolean;
  analysisStatus: AnalysisStatus | null;
  analysisBusy: boolean;
  embedded?: boolean;
  onRetry: () => void;
  onSyncNow: () => void;
  onStartStep: (step: TodayPlanStep) => void;
  onOpenInsights: () => void;
  onOpenPracticeDrills: () => void;
}

function getGreeting(): string {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

export function TodayView({
  account,
  displayName,
  plan,
  loading,
  error,
  isSyncing,
  analysisStatus,
  analysisBusy,
  embedded = false,
  onRetry,
  onSyncNow,
  onStartStep,
  onOpenInsights,
  onOpenPracticeDrills,
}: TodayViewProps) {
  const greetingName = (displayName || account.display_username || "").trim();
  const nextPendingStepNumber =
    plan?.steps.find((s) => s.status === "pending")?.step_number ?? null;

  const runningCount = analysisStatus?.running_games ?? 0;
  const queuedCount = analysisStatus?.queued_games ?? 0;
  const activelyAnalyzing = runningCount > 0 || queuedCount > 0;

  const content = (
    <div className={embedded ? "space-y-5" : "max-w-[780px] mx-auto space-y-6"}>
        {/* Calm Header */}
        <header className="flex flex-wrap items-baseline justify-between gap-3 pb-4 border-b border-[#23201C]">
          <div className="min-w-0">
            <h1 className="text-[22px] sm:text-[24px] font-bold tracking-[-0.025em] text-[#EFECE6]">
              {greetingName ? `${getGreeting()}, ${greetingName}` : getGreeting()}
            </h1>
            <p className="mt-1 text-[13.5px] text-[#9A948A]">
              {plan && plan.all_completed
                ? "You finished today's plan. Come back tomorrow or keep practicing anytime."
                : "Your daily 10-minute session, built from your recent games."}
            </p>
          </div>
          {plan && plan.total_steps_count > 0 && (
            <div className="flex items-center gap-3 text-[12.5px] tabular shrink-0">
              {plan.rating_label && (
                <span className="text-[#9A948A]">{plan.rating_label}</span>
              )}
              <span
                className={`font-semibold ${
                  plan.all_completed ? "text-[#68A27E]" : "text-[#C89B54]"
                }`}
              >
                {plan.completed_steps_count} of {plan.total_steps_count} done
              </span>
            </div>
          )}
        </header>

        {/* Quiet live analysis indicator if Stockfish is currently running */}
        {activelyAnalyzing && (
          <div
            aria-live="polite"
            className="px-4 py-2.5 rounded-[6px] border border-[#2C2720] bg-[#161513] flex items-center justify-between gap-3 text-[12.5px] text-[#B6B0A6] tabular"
          >
            <div className="flex items-center gap-2">
              <span
                className="w-1.5 h-1.5 rounded-full bg-[#C89B54] motion-safe:animate-pulse shrink-0"
                aria-hidden="true"
              />
              <span>
                Stockfish is analyzing your games in the background (
                {formatNumber(analysisStatus?.analyzed_games ?? 0)} of{" "}
                {formatNumber(analysisStatus?.total_games ?? 0)} analyzed)…
              </span>
            </div>
          </div>
        )}

        {/* Body States */}
        {loading && !plan ? (
          <div
            aria-label="Loading today's plan"
            className="rounded-[6px] border border-[#23201C] bg-[#161513] divide-y divide-[#23201C] animate-pulse"
          >
            {[1, 2, 3].map((i) => (
              <div key={i} className="p-5 h-[88px]" />
            ))}
          </div>
        ) : error && !plan ? (
          <div
            role="alert"
            className="rounded-[6px] border border-[#422929] bg-[#1E1616] p-5 flex items-center justify-between gap-3"
          >
            <p className="text-[13px] text-[#E39A9A]">{error}</p>
            <button
              type="button"
              onClick={onRetry}
              className="px-3 py-1.5 rounded-[4px] bg-[#24211D] border border-[#322E28] text-[12px] font-semibold text-[#EFECE6] cursor-pointer"
            >
              Retry
            </button>
          </div>
        ) : plan && plan.total_games === 0 ? (
          <section
            data-today-empty="true"
            className="rounded-[6px] border border-[#272420] bg-[#151412] p-6 sm:p-8 space-y-3"
          >
            <h2 className="text-[17px] font-semibold text-[#EFECE6]">
              {isSyncing
                ? "Importing your games…"
                : "Sync your games to build today's plan"}
            </h2>
            <p className="text-[13.5px] text-[#9A948A] leading-relaxed max-w-[540px]">
              {isSyncing
                ? "Your recent games are downloading now. As soon as they arrive, we will prepare your 3-step session automatically."
                : `Pull your recent games for ${account.display_username} to unlock your daily review, personal mistake drills, and opening practice.`}
            </p>
            {!isSyncing && (
              <div className="pt-1">
                <button
                  type="button"
                  onClick={onSyncNow}
                  className="h-9 px-4 rounded-[5px] bg-[#C89B54] hover:bg-[#D5A963] text-[#141311] text-[13px] font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer"
                >
                  <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Sync games now</span>
                </button>
              </div>
            )}
          </section>
        ) : plan ? (
          <>
            {/* The 3-Step Guided Checklist Card */}
            <section
              aria-label="Today's 3-step checklist"
              data-today-plan-card="true"
              className="rounded-[6px] border border-[#272420] bg-[#151412] divide-y divide-[#23201C] overflow-hidden"
            >
              {plan.steps.map((step) => {
                const isNext = step.step_number === nextPendingStepNumber;
                const isDone = step.status === "completed";
                const isLocked = step.status === "locked";
                const disabled =
                  isLocked ||
                  (step.action.kind === "analyze_batch" && analysisBusy);

                return (
                  <div
                    key={step.step_key}
                    data-today-step={step.step_number}
                    data-today-step-status={step.status}
                    className={`relative px-5 py-4 sm:py-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4 transition-colors ${
                      isNext ? "bg-[#191714]" : ""
                    }`}
                  >
                    {isNext && (
                      <span
                        aria-hidden="true"
                        className="absolute left-0 top-0 bottom-0 w-[3px] bg-[#C89B54]"
                      />
                    )}

                    <div className="flex items-start gap-3.5 min-w-0">
                      {/* Step Indicator */}
                      <div className="mt-0.5 shrink-0">
                        {isDone ? (
                          <CheckCircle2
                            className="w-5 h-5 text-[#68A27E]"
                            aria-label="Completed"
                          />
                        ) : isLocked ? (
                          <div className="w-5 h-5 rounded-full border border-[#322E28] bg-[#1B1A17] flex items-center justify-center">
                            <Lock
                              className="w-3 h-3 text-[#6F6A62]"
                              aria-hidden="true"
                            />
                          </div>
                        ) : (
                          <div
                            className={`w-5 h-5 rounded-full text-[11.5px] font-bold flex items-center justify-center tabular ${
                              isNext
                                ? "bg-[#C89B54] text-[#141311]"
                                : "border border-[#3D3830] text-[#9A948A]"
                            }`}
                          >
                            {step.step_number}
                          </div>
                        )}
                      </div>

                      {/* Step Copy */}
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <h2
                            className={`text-[15px] font-semibold leading-snug ${
                              isDone
                                ? "text-[#9A948A] line-through decoration-[#4A463F]"
                                : isLocked
                                  ? "text-[#78726A]"
                                  : "text-[#EFECE6]"
                            }`}
                          >
                            {step.title}
                          </h2>
                          {isNext && (
                            <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#C89B54]">
                              Up next
                            </span>
                          )}
                        </div>
                        <p className="text-[13px] text-[#8E887E] leading-relaxed tabular">
                          {step.subtitle}
                        </p>

                        {/* Compact progress bar for Step 2 drills when in progress */}
                        {step.progress_target !== null &&
                          step.progress_target > 0 &&
                          !isLocked && (
                            <div className="pt-1 max-w-[220px]">
                              <div className="w-full h-1.5 rounded-full bg-[#24211D] overflow-hidden">
                                <div
                                  className={`h-full rounded-full transition-[width] duration-300 ${
                                    isDone ? "bg-[#68A27E]" : "bg-[#C89B54]"
                                  }`}
                                  style={{
                                    width: `${Math.min(
                                      100,
                                      Math.round(
                                        ((step.progress_current ?? 0) /
                                          step.progress_target) *
                                          100
                                      )
                                    )}%`,
                                  }}
                                />
                              </div>
                            </div>
                          )}
                      </div>
                    </div>

                    {/* Step CTA */}
                    <div className="pl-8 sm:pl-0 shrink-0">
                      {isLocked ? (
                        <span className="text-[12px] text-[#6F6A62]">
                          {step.cta_label}
                        </span>
                      ) : isNext ? (
                        <button
                          type="button"
                          disabled={disabled}
                          onClick={() => onStartStep(step)}
                          className="h-9 px-4 rounded-[5px] bg-[#C89B54] hover:bg-[#D5A963] disabled:opacity-55 text-[#141311] text-[13px] font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer"
                        >
                          <span>{step.cta_label}</span>
                          <ArrowRight
                            className="w-3.5 h-3.5"
                            aria-hidden="true"
                          />
                        </button>
                      ) : isDone ? (
                        <button
                          type="button"
                          onClick={() => onStartStep(step)}
                          className="text-[12.5px] font-medium text-[#9A948A] hover:text-[#EFECE6] hover:underline transition-colors cursor-pointer"
                        >
                          {step.cta_label}
                        </button>
                      ) : (
                        <button
                          type="button"
                          disabled={disabled}
                          onClick={() => onStartStep(step)}
                          className="h-8 px-3.5 rounded-[5px] border border-[#322E28] bg-[#1B1A17] hover:bg-[#24211D] text-[12.5px] font-medium text-[#EFECE6] inline-flex items-center gap-1.5 transition-colors cursor-pointer"
                        >
                          <span>{step.cta_label}</span>
                          <ArrowRight
                            className="w-3 h-3 text-[#8E887E]"
                            aria-hidden="true"
                          />
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </section>

            {/* All-Done Calm Summary OR Quiet Single-Line Insight Link */}
            {plan.all_completed ? (
              <section
                data-today-complete-card="true"
                className="rounded-[6px] border border-[#2A4234] bg-[#141D18] px-5 py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
              >
                <div className="space-y-0.5">
                  <p className="text-[14px] font-semibold text-[#EFECE6]">
                    Today&apos;s session is complete
                  </p>
                  <p className="text-[12.5px] text-[#9A948A]">
                    Want to do more? Keep drilling mistakes or check your long-term progress.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-3 shrink-0">
                  <button
                    type="button"
                    onClick={onOpenPracticeDrills}
                    className="h-8 px-3.5 rounded-[5px] bg-[#213328] hover:bg-[#294032] border border-[#32523F] text-[12.5px] font-semibold text-[#EFECE6] cursor-pointer"
                  >
                    Keep practicing
                  </button>
                  <button
                    type="button"
                    onClick={onOpenInsights}
                    className="text-[12.5px] font-medium text-[#C89B54] hover:underline cursor-pointer"
                  >
                    View insights →
                  </button>
                </div>
              </section>
            ) : (
              <div className="flex flex-wrap items-center justify-between gap-2 px-1 text-[12.5px] text-[#8E887E]">
                <span>
                  {plan.top_pattern_line ??
                    "Your stats, opening table, and trends stay one click away."}
                </span>
                <button
                  type="button"
                  onClick={onOpenInsights}
                  className="inline-flex items-center gap-1 font-medium text-[#C89B54] hover:underline cursor-pointer shrink-0"
                >
                  <span>View full insights</span>
                  <ArrowRight className="w-3 h-3" aria-hidden="true" />
                </button>
              </div>
            )}
          </>
        ) : null}
      </div>
  );

  if (embedded) {
    return content;
  }

  return (
    <WorkspacePageShell ariaLabel="Today's study plan">
      {content}
    </WorkspacePageShell>
  );
}
