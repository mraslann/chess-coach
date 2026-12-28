import { useCallback, useEffect, useRef, useState } from "react";
import { RefreshCw, SlidersHorizontal } from "lucide-react";
import {
  getErrorMessage,
  getOverviewHabits,
  isAbortError,
} from "../../api/client";
import type {
  AnalysisStatus,
  AuthMode,
  CoachNavigationAction,
  CoachStatusResponse,
  GameDrilldownDescriptor,
  LinkedAccountSummary,
  OverviewColorFilter,
  OverviewFilterSlice,
  OverviewHabitsResponse,
  OverviewRatedScope,
  OverviewResponse,
  OverviewTimeClassFilter,
  OverviewWindowType,
  PlatformFilter,
  PlayerColor,
  TimeClass,
} from "../../api/types";
import { DEFAULT_OVERVIEW_FILTERS } from "../../api/types";
import { formatNumber, formatWindowLabel } from "../../utils/format";
import type { OverviewSectionTab } from "../../utils/navigation";
import { CoachSetupPrompt } from "../coach/CoachSetupPrompt";
import { OverviewCoachBrief } from "../coach/OverviewCoachBrief";
import { CollapsibleSection } from "../CollapsibleSection";
import { WorkspacePageShell } from "../PageHeader";
import { ArchiveTrendsSection } from "./ArchiveTrendsSection";
import { CoachNextStepsStrip } from "./CoachNextStepsStrip";
import { EngineTrendsSection } from "./EngineTrendsSection";
import { HabitsView } from "./HabitsView";
import { KeySignalsSection } from "./KeySignalsSection";
import {
  OpeningsSection,
  type RepertoireJumpTarget,
} from "./OpeningsSection";
import { RatingTrajectoryChart } from "./RatingTrajectoryChart";
import { WeeklyDigestModal } from "./WeeklyDigestModal";

interface OverviewViewProps {
  account: LinkedAccountSummary;
  authMode?: AuthMode;
  filters: OverviewFilterSlice;
  onFiltersChange: (next: OverviewFilterSlice) => void;
  data: OverviewResponse | null;
  loading: boolean;
  refreshing: boolean;
  error: string | null;
  isSyncing: boolean;
  analysisStatus: AnalysisStatus | null;
  analysisBusy: boolean;
  analysisError: string | null;
  coachStatus?: CoachStatusResponse | null;
  sectionTab?: OverviewSectionTab;
  onSectionTabChange?: (next: OverviewSectionTab) => void;
  onRetry: () => void;
  onSyncNow: () => void;
  onAnalyzeLatest50: () => Promise<void>;
  onResumeAnalysis: () => Promise<void>;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
  onOpenOpeningGuide?: (familyKey: string, color: PlayerColor) => void;
  onOpenStudyGuide?: (slug: string) => void;
  onPracticeTheme?: (themeKey: string) => void;
  onOpenGameAtPly?: (gameId: number, ply: number) => void;
  onOpenInAnalyze?: (movesUci: string[], label?: string) => void;
  onNavigateCoachAction?: (action: CoachNavigationAction) => void;
  repertoireTarget?: RepertoireJumpTarget | null;
  onOpenAccountSettings?: () => void;
}

const PLATFORM_OPTIONS: { value: PlatformFilter; label: string }[] = [
  { value: "all", label: "All sources" },
  { value: "chesscom", label: "Chess.com" },
  { value: "lichess", label: "Lichess" },
  { value: "pgn", label: "Uploaded PGN" },
];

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

const FILTER_SELECT_CLASS =
  "bg-transparent border border-[#272420] hover:border-[#3D3932] hover:bg-[#181614] hover:text-[#EFECE6] rounded-[5px] py-[5px] pl-[10px] text-[13px] text-[#D5D0C7] leading-snug transition-colors";

const OVERVIEW_SECTION_TABS: { value: OverviewSectionTab; label: string }[] = [
  { value: "summary", label: "Summary" },
  { value: "openings", label: "Openings" },
  { value: "performance", label: "Performance" },
  { value: "habits", label: "Habits" },
  { value: "coach", label: "Coach" },
];

export function OverviewView({
  account,
  authMode = "local",
  filters,
  onFiltersChange,
  data,
  loading,
  refreshing,
  error,
  isSyncing,
  analysisStatus,
  analysisBusy,
  analysisError,
  coachStatus = null,
  sectionTab: controlledSectionTab,
  onSectionTabChange,
  onRetry,
  onSyncNow,
  onAnalyzeLatest50,
  onResumeAnalysis,
  onDrilldown,
  onOpenOpeningGuide,
  onOpenStudyGuide,
  onPracticeTheme,
  onOpenGameAtPly,
  onOpenInAnalyze,
  onNavigateCoachAction,
  repertoireTarget = null,
  onOpenAccountSettings,
}: OverviewViewProps) {
  const [weeklyBriefOpen, setWeeklyBriefOpen] = useState(false);
  const [localSectionTab, setLocalSectionTab] =
    useState<OverviewSectionTab>("summary");
  const sectionTab = controlledSectionTab ?? localSectionTab;
  const setSectionTab = (next: OverviewSectionTab) => {
    if (onSectionTabChange) {
      onSectionTabChange(next);
    } else {
      setLocalSectionTab(next);
    }
  };
  const [mobileFiltersOpen, setMobileFiltersOpen] = useState(false);

  // Slice-scoped Habits fetching with stale-request isolation & background refresh (P2-3)
  const [habitsData, setHabitsData] = useState<OverviewHabitsResponse | null>(
    null
  );
  const [habitsLoading, setHabitsLoading] = useState(false);
  const [habitsRefreshing, setHabitsRefreshing] = useState(false);
  const [habitsError, setHabitsError] = useState<string | null>(null);
  const [habitsRetryNonce, setHabitsRetryNonce] = useState(0);
  const habitsAbortRef = useRef<AbortController | null>(null);
  const habitsLoadedKeyRef = useRef<string | null>(null);
  const hasHabitsDataRef = useRef(false);

  const activePlatform: PlatformFilter = filters.platform ?? "all";
  const availablePlatforms = data?.available_platforms ?? [];
  const showSourceSelector =
    availablePlatforms.length > 1 || activePlatform !== "all";

  const overviewMatchesFilters =
    data !== null &&
    (data.filters.platform ?? "all") === activePlatform &&
    data.filters.time_class === filters.time_class &&
    data.filters.color === filters.color &&
    data.filters.rated === filters.rated &&
    data.filters.window === filters.window;

  const overallGamesDep = overviewMatchesFilters
    ? data.partition.overall_games
    : 0;
  const overallAnalyzedDep = overviewMatchesFilters
    ? data.partition.overall_analyzed
    : 0;
  const snapshotMaxGameIdDep = overviewMatchesFilters
    ? (data.partition.snapshot_max_game_id ?? null)
    : null;

  const habitsSliceVersionKey = [
    activePlatform,
    filters.time_class,
    filters.color,
    filters.rated,
    filters.window,
    overallGamesDep,
    overallAnalyzedDep,
    snapshotMaxGameIdDep ?? "none",
    habitsRetryNonce,
  ].join("|");

  const loadHabits = useCallback(
    async (
      targetFilters: OverviewFilterSlice,
      targetKey: string,
      hasExistingData: boolean
    ) => {
      habitsAbortRef.current?.abort();
      const controller = new AbortController();
      habitsAbortRef.current = controller;

      if (hasExistingData) {
        setHabitsRefreshing(true);
      } else {
        setHabitsLoading(true);
      }
      setHabitsError(null);

      try {
        const res = await getOverviewHabits(targetFilters, controller.signal);
        if (controller.signal.aborted) return;
        habitsLoadedKeyRef.current = targetKey;
        hasHabitsDataRef.current = true;
        setHabitsData(res);
      } catch (err) {
        if (isAbortError(err) || controller.signal.aborted) return;
        setHabitsError(
          getErrorMessage(err, "Couldn't load habits diagnostics.")
        );
      } finally {
        if (!controller.signal.aborted) {
          setHabitsLoading(false);
          setHabitsRefreshing(false);
        }
      }
    },
    []
  );

  useEffect(() => {
    if (
      sectionTab !== "habits" ||
      !overviewMatchesFilters ||
      !data ||
      data.partition.overall_games === 0
    ) {
      return;
    }
    if (habitsLoadedKeyRef.current === habitsSliceVersionKey) {
      return;
    }
    void loadHabits(filters, habitsSliceVersionKey, hasHabitsDataRef.current);
    return () => {
      habitsAbortRef.current?.abort();
    };
  }, [
    sectionTab,
    overviewMatchesFilters,
    data,
    filters,
    habitsSliceVersionKey,
    loadHabits,
  ]);

  const activeFilterCount = [
    activePlatform !== "all",
    filters.time_class !== "all",
    filters.color !== "both",
    filters.rated !== "rated_only",
    filters.window !== "last_30_games",
  ].filter(Boolean).length;

  const sliceSummaryParts = [
    formatWindowLabel(filters.window),
    activePlatform !== "all"
      ? PLATFORM_OPTIONS.find((o) => o.value === activePlatform)?.label
      : null,
    filters.time_class !== "all"
      ? TIME_CLASS_OPTIONS.find((o) => o.value === filters.time_class)?.label
      : null,
    filters.color !== "both"
      ? COLOR_OPTIONS.find((o) => o.value === filters.color)?.label
      : null,
    filters.rated === "all" ? "All games" : null,
  ].filter(Boolean);

  const compactSliceSummary = sliceSummaryParts.join(" · ");

  function handleTimeClassChange(nextTc: OverviewTimeClassFilter) {
    onFiltersChange({
      ...filters,
      time_class: nextTc,
      rating_time_class: nextTc === "all" ? filters.rating_time_class : null,
    });
  }

  function handleSelectRatingPool(pool: TimeClass) {
    onFiltersChange({
      ...filters,
      rating_time_class: pool,
    });
  }

  const partition = data?.partition ?? null;
  const isCalendarWindow =
    filters.window === "last_30_days" || filters.window === "last_90_days";

  return (
    <WorkspacePageShell ariaLabel="Player overview">
      {/* Unified Editorial Title, Right-Aligned Weekly Brief & Calm Slice Filters */}
      <header className="pb-6 border-b border-[#23201C] space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-baseline gap-3">
              <h1 className="text-[23px] sm:text-[24px] font-semibold tracking-[-0.022em] text-[#EFECE6] leading-tight">
                Overview
              </h1>
              {partition && partition.overall_games > 0 && (
                <span className="text-[13.5px] text-[#8E887E] tabular">
                  {formatNumber(partition.overall_games)}{" "}
                  {filters.rated === "rated_only"
                    ? partition.overall_games === 1
                      ? "rated game"
                      : "rated games"
                    : partition.overall_games === 1
                      ? "matching game"
                      : "matching games"}
                </span>
              )}
              {refreshing && (
                <span
                  aria-live="polite"
                  className="text-[12px] text-[#C89B54]"
                >
                  Updating…
                </span>
              )}
            </div>
            <p className="text-[13px] text-[#8E887E] mt-1 tabular">
              {partition && partition.overall_games > 0
                ? compactSliceSummary
                : account.display_username}
            </p>
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            <button
              type="button"
              aria-expanded={mobileFiltersOpen}
              onClick={() => setMobileFiltersOpen((prev) => !prev)}
              className={`shrink-0 inline-flex items-center gap-1.5 h-8 px-3 rounded-[4px] border text-[12.5px] font-medium transition-colors cursor-pointer ${
                mobileFiltersOpen || activeFilterCount > 0
                  ? "border-[#C89B54]/60 bg-[#C89B54]/10 text-[#EFECE6]"
                  : "border-[#2D2923] bg-[#171613] hover:bg-[#1E1C18] text-[#D6D1C7] hover:border-[#3D3932]"
              }`}
            >
              <SlidersHorizontal className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Filters</span>
              {activeFilterCount > 0 && (
                <span className="text-[11px] font-semibold text-[#C89B54] tabular">
                  ({activeFilterCount})
                </span>
              )}
            </button>

            <button
              type="button"
              onClick={() => setWeeklyBriefOpen(true)}
              className="h-8 px-3 rounded-[4px] border border-[#2D2923] hover:border-[#C89B54]/60 bg-[#171613] hover:bg-[#1E1C18] text-[12.5px] font-medium text-[#D6D1C7] hover:text-[#EFECE6] transition-colors cursor-pointer"
            >
              Weekly brief
            </button>
          </div>
        </div>

        {mobileFiltersOpen && (
          <div
            role="region"
            aria-label="Overview filters"
            className="grid grid-cols-2 sm:flex flex-wrap items-center gap-2 pt-1"
          >
            {showSourceSelector && (
              <>
                <label htmlFor="overview-filter-platform" className="sr-only">
                  Source
                </label>
                <select
                  id="overview-filter-platform"
                  aria-label="Source"
                  value={activePlatform}
                  onChange={(e) =>
                    onFiltersChange({
                      ...filters,
                      platform: e.target.value as PlatformFilter,
                      rating_time_class: null,
                    })
                  }
                  className={FILTER_SELECT_CLASS}
                >
                  {PLATFORM_OPTIONS.filter(
                    (opt) =>
                      opt.value === "all" ||
                      opt.value === activePlatform ||
                      availablePlatforms.length === 0 ||
                      availablePlatforms.includes(opt.value)
                  ).map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </>
            )}

            <label htmlFor="overview-filter-time-class" className="sr-only">
              Time control
            </label>
            <select
              id="overview-filter-time-class"
              aria-label="Time control"
              value={filters.time_class}
              onChange={(e) =>
                handleTimeClassChange(
                  e.target.value as OverviewTimeClassFilter
                )
              }
              className={FILTER_SELECT_CLASS}
            >
              {TIME_CLASS_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>

            <label htmlFor="overview-filter-color" className="sr-only">
              Color
            </label>
            <select
              id="overview-filter-color"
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

            <label htmlFor="overview-filter-rated" className="sr-only">
              Rated scope
            </label>
            <select
              id="overview-filter-rated"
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

            <label htmlFor="overview-filter-window" className="sr-only">
              Comparison window
            </label>
            <select
              id="overview-filter-window"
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
        </header>

        {/* Non-blocking inline refresh/filter error strip when stale data is still visible */}
        {error && data && (
          <div
            role="alert"
            className="mt-4 px-3.5 py-2.5 bg-[#181614] border border-[#2F2724] rounded-[5px] flex flex-wrap items-center justify-between gap-2 text-xs text-[#CA6C6C]"
          >
            <span className="leading-snug">{error}</span>
            <button
              type="button"
              onClick={onRetry}
              className="text-xs font-medium text-[#EFECE6] hover:text-[#C89B54] shrink-0 transition-colors cursor-pointer"
            >
              Retry
            </button>
          </div>
        )}

        {/* Body States */}
        {loading && !data ? (
          <div
            aria-label="Loading player overview"
            className="pt-7 space-y-10 animate-pulse"
          >
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-10">
              <div className="lg:col-span-8 h-72 rounded-[5px] bg-[#161513] border border-[#23201C]" />
              <div className="lg:col-span-4 h-72 rounded-[5px] bg-[#161513] border border-[#23201C]" />
            </div>
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-10">
              <div className="lg:col-span-7 h-56 rounded-[5px] bg-[#161513] border border-[#23201C]" />
              <div className="lg:col-span-5 h-56 rounded-[5px] bg-[#161513] border border-[#23201C]" />
            </div>
          </div>
        ) : error && !data ? (
          <div
            role="alert"
            className="my-12 p-6 bg-[#161513] border border-[#2B2622] rounded-[6px] text-center max-w-md mx-auto"
          >
            <p className="text-sm font-semibold text-[#EFECE6]">
              Couldn&apos;t load overview
            </p>
            <p className="mt-1.5 text-xs text-[#9A948A] leading-relaxed">
              {error}
            </p>
            <button
              type="button"
              onClick={onRetry}
              className="mt-4 h-8 px-3.5 rounded-[5px] bg-[#24211D] hover:bg-[#2E2A25] border border-[#322E28] text-xs font-medium text-[#EFECE6] transition-colors cursor-pointer"
            >
              Retry
            </button>
          </div>
        ) : data && data.partition.total_archive_games === 0 ? (
          <div className="my-12 p-8 bg-[#151412] border border-[#24211D] rounded-[6px] text-center max-w-md mx-auto">
            <h2 className="text-[16px] font-semibold text-[#EFECE6]">
              {isSyncing
                ? "Importing your archive…"
                : "No standard games imported yet"}
            </h2>
            <p className="mt-2 text-[13px] text-[#8E887E] leading-relaxed">
              {isSyncing
                ? "Monthly archives are downloading newest first. Overview trends will appear automatically as games arrive."
                : `Sync your Chess.com archive for ${account.display_username} to unlock rating trajectories, opening trends, and engine analysis.`}
            </p>
            {!isSyncing && (
              <button
                type="button"
                onClick={onSyncNow}
                className="mt-4 px-3.5 py-1.5 rounded-[5px] border border-[#C89B54]/45 bg-[#C89B54]/10 hover:bg-[#C89B54]/18 text-[13px] font-medium text-[#EFECE6] inline-flex items-center gap-1.5 transition-colors"
              >
                <RefreshCw
                  className="w-3.5 h-3.5 text-[#C89B54]"
                  aria-hidden="true"
                />
                <span>Sync games</span>
              </button>
            )}
          </div>
        ) : data && data.partition.overall_games === 0 ? (
          <div className="my-12 p-8 bg-[#151412] border border-[#24211D] rounded-[6px] text-center max-w-md mx-auto">
            <h2 className="text-[16px] font-semibold text-[#EFECE6]">
              {filters.rated === "rated_only" &&
              data.partition.unrated_games_in_slice > 0
                ? "No rated games match this filter"
                : "No games match this filter"}
            </h2>
            <p className="mt-2 text-[13px] text-[#8E887E] leading-relaxed tabular">
              {filters.rated === "rated_only" &&
              data.partition.unrated_games_in_slice > 0
                ? `Found ${formatNumber(data.partition.unrated_games_in_slice)} unrated ${data.partition.unrated_games_in_slice === 1 ? "game" : "games"} in this slice.`
                : "Adjust time control, color, or rated scope to broaden your archive slice."}
            </p>
            <div className="mt-4 flex items-center justify-center gap-2">
              {filters.rated === "rated_only" &&
              data.partition.unrated_games_in_slice > 0 ? (
                <button
                  type="button"
                  onClick={() =>
                    onFiltersChange({ ...filters, rated: "all" })
                  }
                  className="px-3.5 py-1.5 rounded-[5px] border border-[#C89B54]/45 bg-[#C89B54]/10 hover:bg-[#C89B54]/18 text-[13px] font-medium text-[#EFECE6] transition-colors"
                >
                  Include unrated games
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => onFiltersChange(DEFAULT_OVERVIEW_FILTERS)}
                  className="px-3.5 py-1.5 rounded-[5px] bg-[#24211D] hover:bg-[#2E2A25] border border-[#322E28] text-[13px] font-medium text-[#EFECE6] transition-colors"
                >
                  Reset filters
                </button>
              )}
            </div>
          </div>
        ) : data ? (
          <div>
            {/* Quiet section sub-navigation so each Overview lens has breathing room */}
            <nav
              aria-label="Overview sections"
              className="border-b border-[#23201C] pt-3 overflow-x-auto overflow-y-hidden"
            >
              <div
                role="tablist"
                aria-label="Overview sections"
                className="flex items-center gap-4 sm:gap-6"
              >
                {OVERVIEW_SECTION_TABS.map((tab, idx) => {
                  const active = sectionTab === tab.value;
                  return (
                    <button
                      key={tab.value}
                      type="button"
                      role="tab"
                      aria-selected={active}
                      onClick={() => setSectionTab(tab.value)}
                      onKeyDown={(e) => {
                        if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
                          e.preventDefault();
                          const dir = e.key === "ArrowRight" ? 1 : -1;
                          const next =
                            OVERVIEW_SECTION_TABS[
                              (idx + dir + OVERVIEW_SECTION_TABS.length) %
                                OVERVIEW_SECTION_TABS.length
                            ];
                          setSectionTab(next.value);
                        }
                      }}
                      className={`pb-2.5 text-[13.5px] border-b-[2px] whitespace-nowrap transition-colors cursor-pointer ${
                        active
                          ? "border-[#C89B54] text-[#EFECE6] font-semibold"
                          : "border-transparent text-[#8E887E] hover:text-[#D5D0C7]"
                      }`}
                    >
                      {tab.label}
                    </button>
                  );
                })}
              </div>
            </nav>

            {/* Inline calendar inactivity hint */}
            {isCalendarWindow &&
              data.partition.recent_games === 0 &&
              data.partition.baseline_games > 0 && (
                <div className="mt-5 px-4 py-3 bg-[#161513] border border-[#3B3327] rounded-[5px] flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-[13px]">
                  <span className="text-[#BDB7AD]">
                    No games completed in the{" "}
                    {formatWindowLabel(filters.window).toLowerCase()}. Switch to
                    Last 30 games to compare your most recent play regardless of
                    calendar gap.
                  </span>
                  <button
                    type="button"
                    onClick={() =>
                      onFiltersChange({ ...filters, window: "last_30_games" })
                    }
                    className="self-start sm:self-center shrink-0 px-3 py-1 rounded-[5px] border border-[#C89B54]/45 bg-[#C89B54]/10 hover:bg-[#C89B54]/18 text-[12.5px] font-medium text-[#EFECE6] transition-colors cursor-pointer"
                  >
                    Switch to Last 30 games
                  </button>
                </div>
              )}

            {sectionTab === "summary" && (
              <>
                {onNavigateCoachAction && (
                  <CoachNextStepsStrip
                    filters={filters}
                    partition={data.partition}
                    onNavigateAction={onNavigateCoachAction}
                  />
                )}

                {/* ABOVE THE FOLD: Rating & Record Left | Key Takeaways Right */}
                <section className="grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-10 pt-7 pb-6">
                  <div className="lg:col-span-8 min-w-0">
                    <RatingTrajectoryChart
                      trajectory={data.archive.rating_trajectory}
                      record={data.archive.record}
                      colorBreakdown={data.archive.color_breakdown}
                      timeControlBreakdown={data.archive.time_control_breakdown}
                      windowType={filters.window}
                      showPoolSelector={filters.time_class === "all"}
                      showPlatformLabel={availablePlatforms.length > 1}
                      onSelectPool={handleSelectRatingPool}
                      onDrilldown={onDrilldown}
                    />
                  </div>

                  <KeySignalsSection
                    signals={data.key_signals}
                    partition={data.partition}
                    onDrilldown={onDrilldown}
                  />
                </section>
              </>
            )}

            {sectionTab === "openings" && (
              <OpeningsSection
                openings={data.archive.openings}
                colorFilter={filters.color}
                overviewFilters={filters}
                repertoireTarget={repertoireTarget}
                onDrilldown={onDrilldown}
                onOpenOpeningGuide={onOpenOpeningGuide}
                onOpenGameAtPly={onOpenGameAtPly}
                onOpenInAnalyze={onOpenInAnalyze}
              />
            )}

            {sectionTab === "performance" && (
              <div className="space-y-6">
                <EngineTrendsSection
                  engine={data.engine}
                  analysisStatus={analysisStatus}
                  analysisBusy={analysisBusy}
                  analysisError={analysisError}
                  onAnalyzeLatest50={onAnalyzeLatest50}
                  onResumeAnalysis={onResumeAnalysis}
                  onDrilldown={onDrilldown}
                />
                <CollapsibleSection
                  id="overview-terminations-heading"
                  title="How games end"
                  summary={`${formatNumber(data.archive.terminations.wins_total.overall)}W · ${formatNumber(data.archive.terminations.draws_total.overall)}D · ${formatNumber(data.archive.terminations.losses_total.overall)}L`}
                  defaultOpen={false}
                >
                  <ArchiveTrendsSection
                    terminations={data.archive.terminations}
                    embedded
                    onDrilldown={onDrilldown}
                  />
                </CollapsibleSection>
              </div>
            )}

            {sectionTab === "habits" && (
              <HabitsView
                data={habitsData}
                loading={habitsLoading}
                refreshing={habitsRefreshing}
                error={habitsError}
                analysisStatus={analysisStatus}
                analysisBusy={analysisBusy}
                analysisError={analysisError}
                onRetry={() => {
                  habitsLoadedKeyRef.current = null;
                  setHabitsRetryNonce((n) => n + 1);
                }}
                onAnalyzeLatest50={onAnalyzeLatest50}
                onResumeAnalysis={onResumeAnalysis}
                onDrilldown={onDrilldown}
                onOpenStudyGuide={onOpenStudyGuide}
                onPracticeTheme={onPracticeTheme}
              />
            )}

            {sectionTab === "coach" &&
              (coachStatus ? (
                <OverviewCoachBrief
                  filters={filters}
                  partition={data.partition}
                  coachStatus={coachStatus}
                  analysisBusy={analysisBusy}
                  onAnalyzeLatest50={onAnalyzeLatest50}
                  onDrilldown={onDrilldown}
                  onOpenOpeningGuide={onOpenOpeningGuide}
                  onNavigateCoachAction={onNavigateCoachAction}
                />
              ) : (
                <section aria-label="Coach brief" className="pt-7">
                  <CoachSetupPrompt title="Coach brief" />
                </section>
              ))}
          </div>
        ) : null}
      <WeeklyDigestModal
        open={weeklyBriefOpen}
        onOpenChange={setWeeklyBriefOpen}
        authMode={authMode}
        onOpenGame={(gid) => onOpenGameAtPly?.(gid, 0)}
        onStartTraining={(themeKey) => {
          if (themeKey && onPracticeTheme) {
            onPracticeTheme(themeKey);
          } else if (onPracticeTheme) {
            onPracticeTheme("");
          }
        }}
        onOpenAccountSettings={onOpenAccountSettings}
      />
    </WorkspacePageShell>
  );
}
