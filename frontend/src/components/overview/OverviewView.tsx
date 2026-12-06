import { AlertTriangle, RefreshCw } from "lucide-react";
import type {
  AnalysisStatus,
  GameDrilldownDescriptor,
  LinkedAccountSummary,
  OverviewColorFilter,
  OverviewFilterSlice,
  OverviewRatedScope,
  OverviewResponse,
  OverviewTimeClassFilter,
  OverviewWindowType,
  TimeClass,
} from "../../api/types";
import { DEFAULT_OVERVIEW_FILTERS } from "../../api/types";
import {
  formatNumber,
  formatWindowLabel,
} from "../../utils/format";
import { ArchiveTrendsSection } from "./ArchiveTrendsSection";
import { EngineTrendsSection } from "./EngineTrendsSection";
import { KeySignalsSection } from "./KeySignalsSection";
import { OpeningsSection } from "./OpeningsSection";

interface OverviewViewProps {
  account: LinkedAccountSummary;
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
  onRetry: () => void;
  onSyncNow: () => void;
  onAnalyzeLatest50: () => Promise<void>;
  onResumeAnalysis: () => Promise<void>;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
}

const TIME_CLASS_OPTIONS: { value: OverviewTimeClassFilter; label: string }[] = [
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

export function OverviewView({
  account,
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
  onRetry,
  onSyncNow,
  onAnalyzeLatest50,
  onResumeAnalysis,
  onDrilldown,
}: OverviewViewProps) {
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
    <main
      aria-label="Player overview"
      className="flex-1 bg-[#121110]"
    >
      <div className="max-w-[1040px] mx-auto px-4 sm:px-8 py-5 sm:py-7">
        {/* Monograph Header + Slice Filter Bar */}
        <header className="pb-5 border-b border-[#272420] space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-baseline justify-between gap-2">
            <div>
              <h1 className="text-[20px] sm:text-[22px] font-bold tracking-[-0.025em] text-[#EFECE6]">
                Player overview
              </h1>
              <p className="mt-0.5 text-xs text-[#8E887E] tabular">
                {account.display_username}
                {partition && partition.overall_games > 0 && (
                  <>
                    {" "}
                    · {formatNumber(partition.overall_games)}{" "}
                    {partition.overall_games === 1 ? "game" : "games"} ·{" "}
                    {formatWindowLabel(partition.window)} (
                    {formatNumber(partition.recent_games)}) vs. prior baseline (
                    {formatNumber(partition.baseline_games)})
                  </>
                )}
              </p>
            </div>

            {refreshing && (
              <span
                aria-live="polite"
                className="text-[11px] font-semibold text-[#C89B54] shrink-0"
              >
                Updating…
              </span>
            )}
          </div>

          {/* Orthogonal 4-Control Slice Bar */}
          <div
            role="region"
            aria-label="Overview filters"
            className="flex flex-wrap items-center gap-2"
          >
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
              className="h-8 px-2.5 rounded-[4px] bg-[#161513] border border-[#2B2823] text-xs font-semibold text-[#EFECE6] focus:outline-none"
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
              className="h-8 px-2.5 rounded-[4px] bg-[#161513] border border-[#2B2823] text-xs font-semibold text-[#EFECE6] focus:outline-none"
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
              className="h-8 px-2.5 rounded-[4px] bg-[#161513] border border-[#2B2823] text-xs font-semibold text-[#EFECE6] focus:outline-none"
            >
              {RATED_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>

            <label htmlFor="overview-filter-window" className="sr-only">
              Recent window
            </label>
            <select
              id="overview-filter-window"
              aria-label="Recent window"
              value={filters.window}
              onChange={(e) =>
                onFiltersChange({
                  ...filters,
                  window: e.target.value as OverviewWindowType,
                })
              }
              className="h-8 px-2.5 rounded-[4px] bg-[#161513] border border-[#3B3327] text-xs font-semibold text-[#EFECE6] focus:outline-none"
            >
              {WINDOW_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
        </header>

        {/* Non-blocking inline refresh/filter error strip when stale data is still visible */}
        {error && data && (
          <div
            role="alert"
            className="mt-4 px-4 py-2.5 bg-[#281919] border border-[#5A2B2B] rounded-[4px] flex flex-wrap items-center justify-between gap-2 text-xs text-[#E39A9A]"
          >
            <div className="flex items-center gap-2 min-w-0">
              <AlertTriangle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
              <span className="leading-snug">{error}</span>
            </div>
            <button
              type="button"
              onClick={onRetry}
              className="h-6 px-2.5 rounded-[4px] bg-[#1A1916] hover:bg-[#25231F] border border-[#4A2E2E] text-xs font-semibold text-[#EFECE6] inline-flex items-center gap-1.5 shrink-0 transition-colors"
            >
              <RefreshCw className="w-3 h-3" aria-hidden="true" />
              <span>Try again</span>
            </button>
          </div>
        )}

        {/* Body States */}
        {loading && !data ? (
          <div
            aria-label="Loading player overview"
            className="py-8 space-y-6 animate-pulse"
          >
            <div className="h-24 rounded-[4px] bg-[#161513] border border-[#24211D]" />
            <div className="h-48 rounded-[4px] bg-[#161513] border border-[#24211D]" />
            <div className="h-40 rounded-[4px] bg-[#161513] border border-[#24211D]" />
          </div>
        ) : error && !data ? (
          <div
            role="alert"
            className="my-10 p-6 bg-[#1A1916] border border-[#5A2B2B] rounded-[6px] text-center max-w-md mx-auto"
          >
            <AlertTriangle
              className="w-5 h-5 text-[#CA6C6C] mx-auto mb-2"
              aria-hidden="true"
            />
            <p className="text-sm font-semibold text-[#EFECE6]">
              Unable to load player overview
            </p>
            <p className="mt-1 text-xs text-[#9A948A] leading-relaxed">
              {error}
            </p>
            <button
              type="button"
              onClick={onRetry}
              className="mt-4 h-8 px-3.5 rounded-[4px] bg-[#24211D] hover:bg-[#2E2A25] border border-[#322E28] text-xs font-semibold text-[#EFECE6] inline-flex items-center gap-1.5 transition-colors"
            >
              <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Try again</span>
            </button>
          </div>
        ) : data && data.partition.total_archive_games === 0 ? (
          <div className="my-12 p-8 bg-[#151412] border border-[#24211D] rounded-[6px] text-center max-w-md mx-auto">
            <h2 className="text-[16px] font-bold text-[#EFECE6]">
              {isSyncing
                ? "Importing your archive…"
                : "No standard games imported yet"}
            </h2>
            <p className="mt-2 text-xs text-[#8E887E] leading-relaxed">
              {isSyncing
                ? "Monthly archives are downloading newest first. Overview trends will appear automatically as games arrive."
                : `Sync your Chess.com archive for ${account.display_username} to unlock rating trajectories, opening trends, and engine analysis.`}
            </p>
            {!isSyncing && (
              <button
                type="button"
                onClick={onSyncNow}
                className="mt-4 h-8 px-3.5 rounded-[4px] bg-[#231D14] hover:bg-[#2C2418] border border-[#4A3A22] text-xs font-semibold text-[#EFECE6] inline-flex items-center gap-1.5 transition-colors"
              >
                <RefreshCw className="w-3.5 h-3.5 text-[#C89B54]" aria-hidden="true" />
                <span>Sync games</span>
              </button>
            )}
          </div>
        ) : data && data.partition.overall_games === 0 ? (
          <div className="my-12 p-8 bg-[#151412] border border-[#24211D] rounded-[6px] text-center max-w-md mx-auto">
            <h2 className="text-[16px] font-bold text-[#EFECE6]">
              {filters.rated === "rated_only" &&
              data.partition.unrated_games_in_slice > 0
                ? "No rated games match this filter"
                : "No games match this filter"}
            </h2>
            <p className="mt-2 text-xs text-[#8E887E] leading-relaxed">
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
                  className="h-8 px-3.5 rounded-[4px] bg-[#231D14] hover:bg-[#2C2418] border border-[#4A3A22] text-xs font-semibold text-[#EFECE6] transition-colors"
                >
                  Include unrated games
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => onFiltersChange(DEFAULT_OVERVIEW_FILTERS)}
                  className="h-8 px-3.5 rounded-[4px] bg-[#24211D] hover:bg-[#2E2A25] border border-[#322E28] text-xs font-semibold text-[#EFECE6] transition-colors"
                >
                  Reset filters
                </button>
              )}
            </div>
          </div>
        ) : data ? (
          <div>
            {/* Inline calendar inactivity hint */}
            {isCalendarWindow &&
              data.partition.recent_games === 0 &&
              data.partition.baseline_games > 0 && (
                <div className="mt-4 px-4 py-3 bg-[#161513] border border-[#3B3327] rounded-[4px] flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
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
                    className="self-start sm:self-center shrink-0 px-2.5 py-1 rounded-[4px] bg-[#231D14] hover:bg-[#2C2418] border border-[#4A3A22] font-semibold text-[#EFECE6] transition-colors"
                  >
                    Switch to Last 30 games
                  </button>
                </div>
              )}

            {/* 1. Key Signals */}
            <KeySignalsSection
              signals={data.key_signals}
              partition={data.partition}
              onDrilldown={onDrilldown}
            />

            {/* 2. Archive-Wide Trends (Record, Single-Pool Rating Trajectory, Terminations) */}
            <ArchiveTrendsSection
              archive={data.archive}
              showPoolSelector={filters.time_class === "all"}
              onSelectPool={handleSelectRatingPool}
              onDrilldown={onDrilldown}
            />

            {/* 3. Opening Repertoire (White & Black) */}
            <OpeningsSection
              openings={data.archive.openings}
              colorFilter={filters.color}
              onDrilldown={onDrilldown}
            />

            {/* 4. Engine-Backed Trends */}
            <EngineTrendsSection
              engine={data.engine}
              analysisStatus={analysisStatus}
              analysisBusy={analysisBusy}
              analysisError={analysisError}
              onAnalyzeLatest50={onAnalyzeLatest50}
              onResumeAnalysis={onResumeAnalysis}
              onDrilldown={onDrilldown}
            />
          </div>
        ) : null}
      </div>
    </main>
  );
}
