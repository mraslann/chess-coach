import { useState } from "react";
import { MessageSquare, Send, SlidersHorizontal } from "lucide-react";
import { askOverviewCoach, getErrorMessage } from "../../api/client";
import type {
  AnalysisStatus,
  CoachingMessageRead,
  CoachNavigationAction,
  CoachStatusResponse,
  GameDrilldownDescriptor,
  LinkedAccountSummary,
  OverviewColorFilter,
  OverviewFilterSlice,
  OverviewRatedScope,
  OverviewResponse,
  OverviewTimeClassFilter,
  OverviewWindowType,
  PlatformFilter,
  PlayerColor,
  TodayPlanResponse,
  TodayPlanStep,
} from "../../api/types";
import { DEFAULT_OVERVIEW_FILTERS } from "../../api/types";
import { formatWindowLabel } from "../../utils/format";
import { CollapsibleSection } from "../CollapsibleSection";
import { WorkspacePageShell } from "../PageHeader";
import { TodayView } from "../today/TodayView";
import { CoachSetupPrompt } from "./CoachSetupPrompt";
import { OverviewCoachBrief } from "./OverviewCoachBrief";

interface CoachViewProps {
  account: LinkedAccountSummary;
  todayPlan: TodayPlanResponse | null;
  todayLoading: boolean;
  todayError: string | null;
  filters: OverviewFilterSlice;
  onFiltersChange: (next: OverviewFilterSlice) => void;
  overviewData: OverviewResponse | null;
  coachStatus: CoachStatusResponse | null;
  isSyncing: boolean;
  analysisStatus: AnalysisStatus | null;
  analysisBusy: boolean;
  onRetryToday: () => void;
  onSyncNow: () => void;
  onStartStep: (step: TodayPlanStep) => void;
  onOpenInsights: () => void;
  onOpenPracticeDrills: () => void;
  onAnalyzeLatest50: () => Promise<void>;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
  onOpenOpeningGuide?: (familyKey: string, color: PlayerColor) => void;
  onNavigateCoachAction?: (action: CoachNavigationAction) => void;
}

const TIME_CLASS_OPTIONS: { value: OverviewTimeClassFilter; label: string }[] =
  [
    { value: "all", label: "All speeds" },
    { value: "rapid", label: "Rapid" },
    { value: "blitz", label: "Blitz" },
    { value: "bullet", label: "Bullet" },
    { value: "daily", label: "Daily" },
  ];

const COLOR_OPTIONS: { value: OverviewColorFilter; label: string }[] = [
  { value: "both", label: "Both colors" },
  { value: "white", label: "White" },
  { value: "black", label: "Black" },
];

const RATED_OPTIONS: { value: OverviewRatedScope; label: string }[] = [
  { value: "rated_only", label: "Rated only" },
  { value: "all", label: "All games" },
];

const WINDOW_OPTIONS: { value: OverviewWindowType; label: string }[] = [
  { value: "last_30_games", label: "Last 30 games" },
  { value: "last_50_games", label: "Last 50 games" },
  { value: "last_30_days", label: "Last 30 days" },
  { value: "last_90_days", label: "Last 90 days" },
];

const QUICK_COACH_PROMPTS = [
  "What is costing me the most rating right now?",
  "Which opening should I fix first?",
  "How should I spend my study time this week?",
];

const FILTER_SELECT_CLASS =
  "bg-transparent border border-[#272420] hover:border-[#3D3932] hover:bg-[#181614] hover:text-[#EFECE6] rounded-[5px] py-[5px] pl-[10px] text-[13px] text-[#D5D0C7] leading-snug transition-colors";

export function CoachView({
  account,
  todayPlan,
  todayLoading,
  todayError,
  filters,
  onFiltersChange,
  overviewData,
  coachStatus,
  isSyncing,
  analysisStatus,
  analysisBusy,
  onRetryToday,
  onSyncNow,
  onStartStep,
  onOpenInsights,
  onOpenPracticeDrills,
  onAnalyzeLatest50,
  onDrilldown,
  onOpenOpeningGuide,
  onNavigateCoachAction,
}: CoachViewProps) {
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [question, setQuestion] = useState("");
  const [threadId, setThreadId] = useState<number | null>(null);
  const [messages, setMessages] = useState<CoachingMessageRead[]>([]);
  const [asking, setAsking] = useState(false);
  const [askError, setAskError] = useState<string | null>(null);

  const configured = Boolean(coachStatus?.configured);
  const hasGames = (todayPlan?.total_games ?? overviewData?.partition.total_archive_games ?? 0) > 0;

  const activePlatform: PlatformFilter = filters.platform ?? "all";
  const activeFilterCount = [
    activePlatform !== "all",
    filters.time_class !== "all",
    filters.color !== "both",
    filters.rated !== "rated_only",
    filters.window !== "last_30_games",
  ].filter(Boolean).length;

  async function submitQuestion(raw?: string) {
    const text = (raw ?? question).trim();
    if (!text || asking || !configured) return;
    setAsking(true);
    setAskError(null);
    try {
      const res = await askOverviewCoach(filters, {
        thread_id: threadId,
        question: text,
      });
      setThreadId(res.thread.id);
      setMessages(res.thread.messages);
      setQuestion("");
    } catch (err) {
      setAskError(getErrorMessage(err, "Couldn't reach your coach right now."));
    } finally {
      setAsking(false);
    }
  }

  return (
    <WorkspacePageShell ariaLabel="Coach home">
      <div className="max-w-[780px] mx-auto space-y-8">
        {/* 1. Unified Guided Daily Plan (Hero) */}
        <TodayView
          embedded
          account={account}
          displayName={account.display_username}
          plan={todayPlan}
          loading={todayLoading}
          error={todayError}
          isSyncing={isSyncing}
          analysisStatus={analysisStatus}
          analysisBusy={analysisBusy}
          onRetry={onRetryToday}
          onSyncNow={onSyncNow}
          onStartStep={onStartStep}
          onOpenInsights={onOpenInsights}
          onOpenPracticeDrills={onOpenPracticeDrills}
        />

        {/* 2. Inline Ask Your Coach */}
        {hasGames && (
          <section
            aria-label="Ask your coach"
            data-coach-quick-ask="true"
            className="rounded-[6px] border border-[#26231F] bg-[#151412] p-5 space-y-4"
          >
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <div className="flex items-center gap-2">
                <MessageSquare
                  className="w-4 h-4 text-[#C89B54] shrink-0"
                  aria-hidden="true"
                />
                <h2 className="text-[15px] font-semibold text-[#EFECE6]">
                  Ask your coach
                </h2>
              </div>
              <span className="text-[12px] text-[#78726A] tabular">
                Grounded in your {formatWindowLabel(filters.window).toLowerCase()}
              </span>
            </div>

            {!configured ? (
              <CoachSetupPrompt
                title="AI Coach"
                setupHint={coachStatus?.setup_hint}
              />
            ) : (
              <>
                {messages.length === 0 && (
                  <div className="flex flex-wrap gap-2">
                    {QUICK_COACH_PROMPTS.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        disabled={asking}
                        onClick={() => void submitQuestion(prompt)}
                        className="px-3 py-1.5 rounded-[5px] border border-[#2B2822] bg-[#1A1815] hover:border-[#C89B54]/60 hover:text-[#EFECE6] text-[12.5px] text-[#BDB7AD] transition-colors cursor-pointer disabled:opacity-50"
                      >
                        {prompt}
                      </button>
                    ))}
                  </div>
                )}

                {messages.length > 0 && (
                  <div className="space-y-3 max-h-[340px] overflow-y-auto pr-1">
                    {messages.map((msg) => (
                      <div
                        key={msg.id}
                        className={`rounded-[5px] px-3.5 py-2.5 text-[13px] leading-relaxed ${
                          msg.role === "user"
                            ? "bg-[#1D1B17] border border-[#2B2822] text-[#EFECE6]"
                            : "bg-[#121110] border border-[#23201C] text-[#D6D1C7]"
                        }`}
                      >
                        <p className="whitespace-pre-wrap">{msg.content}</p>
                        {msg.attachments?.navigation_actions &&
                          msg.attachments.navigation_actions.length > 0 &&
                          onNavigateCoachAction && (
                            <div className="mt-2.5 flex flex-wrap gap-2">
                              {msg.attachments.navigation_actions.map(
                                (act, idx) => (
                                  <button
                                    key={`${msg.id}-nav-${idx}`}
                                    type="button"
                                    onClick={() => onNavigateCoachAction(act)}
                                    className="px-2.5 py-1 rounded-[4px] border border-[#C89B54]/50 bg-[#C89B54]/10 hover:bg-[#C89B54]/18 text-[12px] font-medium text-[#EFECE6] cursor-pointer"
                                  >
                                    {act.label}
                                  </button>
                                )
                              )}
                            </div>
                          )}
                      </div>
                    ))}
                  </div>
                )}

                {askError && (
                  <p role="alert" className="text-[12.5px] text-[#E39A9A]">
                    {askError}
                  </p>
                )}

                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    void submitQuestion();
                  }}
                  className="flex items-center gap-2"
                >
                  <input
                    type="text"
                    value={question}
                    onChange={(e) => setQuestion(e.target.value)}
                    disabled={asking}
                    placeholder="Ask anything about your recent games, openings, or habits…"
                    className="flex-1 min-w-0 h-9 px-3 rounded-[5px] bg-[#121110] border border-[#2A2622] focus:border-[#C89B54] text-[13px] text-[#EFECE6] placeholder:text-[#6F6961] focus:outline-none"
                  />
                  <button
                    type="submit"
                    disabled={asking || !question.trim()}
                    className="h-9 px-3.5 rounded-[5px] bg-[#C89B54] hover:bg-[#D5A963] disabled:bg-[#26231F] disabled:text-[#6F6961] text-[#141311] text-[12.5px] font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer disabled:cursor-not-allowed shrink-0"
                  >
                    <Send className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>{asking ? "Thinking…" : "Ask"}</span>
                  </button>
                </form>
              </>
            )}
          </section>
        )}

        {/* 3. Optional Full Coaching Brief (collapsed by default so Coach home stays calm) */}
        {hasGames && configured && overviewData && (
          <CollapsibleSection
            id="coach-full-brief-heading"
            title="Full coaching brief"
            summary={`Priorities & repertoire notes · ${formatWindowLabel(filters.window)}`}
            defaultOpen={false}
          >
            <div className="space-y-4">
              <div className="flex justify-end">
                <button
                  type="button"
                  aria-expanded={filtersOpen}
                  onClick={() => setFiltersOpen((prev) => !prev)}
                  className={`inline-flex items-center gap-1.5 h-7 px-2.5 rounded-[4px] border text-[12px] font-medium transition-colors cursor-pointer ${
                    filtersOpen || activeFilterCount > 0
                      ? "border-[#C89B54]/60 bg-[#C89B54]/10 text-[#EFECE6]"
                      : "border-[#2D2923] bg-[#171613] hover:bg-[#1E1C18] text-[#D6D1C7]"
                  }`}
                >
                  <SlidersHorizontal className="w-3 h-3" aria-hidden="true" />
                  <span>Scope</span>
                  {activeFilterCount > 0 && (
                    <span className="text-[11px] font-semibold text-[#C89B54] tabular">
                      ({activeFilterCount})
                    </span>
                  )}
                </button>
              </div>

              {filtersOpen && (
                <div
                  role="region"
                  aria-label="Coach scope filters"
                  className="grid grid-cols-2 sm:flex flex-wrap items-center gap-2"
                >
                  <select
                    aria-label="Time control"
                    value={filters.time_class}
                    onChange={(e) =>
                      onFiltersChange({
                        ...filters,
                        time_class: e.target.value as OverviewTimeClassFilter,
                        rating_time_class:
                          e.target.value === "all"
                            ? filters.rating_time_class
                            : null,
                      })
                    }
                    className={FILTER_SELECT_CLASS}
                  >
                    {TIME_CLASS_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>

                  <select
                    aria-label="Color"
                    value={filters.color}
                    onChange={(e) =>
                      onFiltersChange({
                        ...filters,
                        color: e.target.value as OverviewColorFilter,
                      })
                    }
                    className={FILTER_SELECT_CLASS}
                  >
                    {COLOR_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>

                  <select
                    aria-label="Rated scope"
                    value={filters.rated}
                    onChange={(e) =>
                      onFiltersChange({
                        ...filters,
                        rated: e.target.value as OverviewRatedScope,
                      })
                    }
                    className={FILTER_SELECT_CLASS}
                  >
                    {RATED_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>

                  <select
                    aria-label="Comparison window"
                    value={filters.window}
                    onChange={(e) =>
                      onFiltersChange({
                        ...filters,
                        window: e.target.value as OverviewWindowType,
                      })
                    }
                    className={FILTER_SELECT_CLASS}
                  >
                    {WINDOW_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>

                  {activeFilterCount > 0 && (
                    <button
                      type="button"
                      onClick={() => onFiltersChange(DEFAULT_OVERVIEW_FILTERS)}
                      className="text-[12px] text-[#C89B54] hover:underline px-1.5 py-1 cursor-pointer"
                    >
                      Reset
                    </button>
                  )}
                </div>
              )}

              <OverviewCoachBrief
                filters={filters}
                partition={overviewData.partition}
                coachStatus={coachStatus}
                analysisBusy={analysisBusy}
                onAnalyzeLatest50={onAnalyzeLatest50}
                onDrilldown={onDrilldown}
                onOpenOpeningGuide={onOpenOpeningGuide}
                onNavigateCoachAction={onNavigateCoachAction}
              />
            </div>
          </CollapsibleSection>
        )}
      </div>
    </WorkspacePageShell>
  );
}
