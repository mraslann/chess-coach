import { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import type {
  AnalysisStatus,
  ConfidenceLevel,
  GameDrilldownDescriptor,
  MetricComparison,
  OverviewHabitsResponse,
  ReachableEndgameType,
  SessionDiagnosticComparison,
} from "../../api/types";
import {
  formatNumber,
  formatPct,
  formatSignedDelta,
} from "../../utils/format";
import { CollapsibleSection } from "../CollapsibleSection";

const DEFAULT_VISIBLE_HABIT_ITEMS = 3;

interface HabitsViewProps {
  data: OverviewHabitsResponse | null;
  loading: boolean;
  refreshing: boolean;
  error: string | null;
  analysisStatus: AnalysisStatus | null;
  analysisBusy: boolean;
  analysisError: string | null;
  onRetry: () => void;
  onAnalyzeLatest50: () => Promise<void>;
  onResumeAnalysis: () => Promise<void>;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
  onOpenStudyGuide?: (slug: string) => void;
  onPracticeTheme?: (themeKey: string) => void;
}

const ERROR_BAR_COLORS: Record<string, string> = {
  one_move_tactical_oversight: "bg-[#CA6C6C]/85",
  quiet_positional_leak: "bg-[#C89B54]/85",
  deeper_calculation_error: "bg-[#8E887E]/75",
};

function formatConfidenceLabel(conf: ConfidenceLevel): string {
  if (conf === "high") return "High confidence";
  if (conf === "moderate") return "Moderate confidence";
  if (conf === "low") return "Early pattern";
  return "Insufficient data";
}

function formatSignedRating(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return "—";
  if (value > 0) return `+${formatNumber(value)}`;
  if (value < 0) return `−${formatNumber(Math.abs(value))}`;
  return "0";
}

function GuardedMetricDelta({
  comparison,
  higherIsBetter = true,
  suffix = "%",
  decimals = 1,
}: {
  comparison: MetricComparison;
  higherIsBetter?: boolean;
  suffix?: string;
  decimals?: number;
}) {
  if (comparison.status !== "ok" || comparison.delta === null) {
    return <span className="text-[12px] text-[#78726A]">—</span>;
  }
  const isGood = higherIsBetter
    ? comparison.delta > 0
    : comparison.delta < 0;
  const isBad = higherIsBetter
    ? comparison.delta < 0
    : comparison.delta > 0;
  const colorClass = isGood
    ? "text-[#68A27E]"
    : isBad
      ? "text-[#CA6C6C]"
      : "text-[#8E887E]";

  return (
    <span className={`text-[12.5px] font-medium tabular ${colorClass}`}>
      {formatSignedDelta(comparison.delta, suffix, decimals)}
    </span>
  );
}

function HabitRecentTrend({
  recentGames,
  recentAnalyzed,
  rateComparison,
}: {
  recentGames: number;
  recentAnalyzed: number;
  rateComparison?: MetricComparison | null;
}) {
  if (recentAnalyzed <= 0) {
    return null;
  }

  const hasGuardedDelta =
    rateComparison?.status === "ok" &&
    rateComparison.delta !== null &&
    rateComparison.recent !== null;

  if (hasGuardedDelta && rateComparison) {
    const delta = rateComparison.delta!;
    const toneClass =
      delta <= -0.5
        ? "text-[#68A27E]"
        : delta >= 0.5
          ? "text-[#CA6C6C]"
          : "text-[#8E887E]";
    return (
      <div className="mt-1.5 flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-[11.5px] tabular">
        <span className="text-[#8E887E]">
          Recent: {formatNumber(recentGames)}/{formatNumber(recentAnalyzed)}{" "}
          games ({formatPct(rateComparison.recent)})
        </span>
        <span className={`font-medium ${toneClass}`}>
          {formatSignedDelta(delta, "%")} vs prior
        </span>
      </div>
    );
  }

  if (recentGames === 0 && recentAnalyzed >= 15) {
    return (
      <p className="mt-1.5 text-[11.5px] text-[#68A27E] tabular">
        Recent: 0/{formatNumber(recentAnalyzed)} games · quiet recently
      </p>
    );
  }

  return (
    <p className="mt-1.5 text-[11.5px] text-[#78726A] tabular">
      Recent: {formatNumber(recentGames)}/{formatNumber(recentAnalyzed)} games
    </p>
  );
}

function SessionDiagnosticBlock({
  diagnostic,
  withDivider = false,
  onDrilldown,
}: {
  diagnostic: SessionDiagnosticComparison;
  withDivider?: boolean;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
}) {
  const scoreEligible =
    diagnostic.score_status === "ok" && diagnostic.score_delta_pct !== null;
  const accEligible =
    diagnostic.accuracy_status === "ok" &&
    diagnostic.accuracy_delta_pct !== null;

  const scoreDeltaColor =
    !scoreEligible || diagnostic.score_delta_pct === null
      ? "text-[#78726A]"
      : diagnostic.score_delta_pct <= -3.0
        ? "text-[#CA6C6C]"
        : diagnostic.score_delta_pct >= 3.0
          ? "text-[#68A27E]"
          : "text-[#9A948A]";

  const accDeltaColor =
    !accEligible || diagnostic.accuracy_delta_pct === null
      ? "text-[#78726A]"
      : diagnostic.accuracy_delta_pct <= -2.0
        ? "text-[#CA6C6C]"
        : diagnostic.accuracy_delta_pct >= 2.0
          ? "text-[#68A27E]"
          : "text-[#9A948A]";

  return (
    <div
      className={`min-w-0 space-y-4 ${
        withDivider ? "md:pl-8 md:border-l md:border-[#23201C]" : ""
      }`}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-[14px] font-semibold text-[#EFECE6]">
          {diagnostic.label}
        </h3>
        {scoreEligible && diagnostic.score_delta_pct !== null ? (
          <span className={`text-[12.5px] font-medium tabular ${scoreDeltaColor}`}>
            {formatSignedDelta(diagnostic.score_delta_pct, "%")} score
          </span>
        ) : (
          <span className="text-[12px] text-[#78726A]">
            Needs {diagnostic.min_sample_required}+ games each
          </span>
        )}
      </div>

      {/* Primary Target vs Comparison Grid */}
      <div className="grid grid-cols-2 gap-4 py-3 border-y border-[#1E1C19] tabular">
        <div className="min-w-0">
          <p className="text-[12px] text-[#8E887E] truncate">
            {diagnostic.label}
          </p>
          <p className="mt-1 text-[24px] font-semibold text-[#EFECE6] tracking-[-0.02em] leading-none">
            {formatPct(diagnostic.target.score_pct)}
          </p>
          <p className="mt-1.5 text-[12px] text-[#8E887E]">
            {formatNumber(diagnostic.target.games)}{" "}
            {diagnostic.target.games === 1 ? "game" : "games"} ·{" "}
            {formatNumber(diagnostic.target.wins)}W-
            {formatNumber(diagnostic.target.draws)}D-
            {formatNumber(diagnostic.target.losses)}L
          </p>
          {diagnostic.target.rating_net_change !== null && (
            <p className="mt-1 text-[12px] text-[#9A948A]">
              Rating{" "}
              <span
                className={
                  diagnostic.target.rating_net_change < 0
                    ? "text-[#CA6C6C]"
                    : diagnostic.target.rating_net_change > 0
                      ? "text-[#68A27E]"
                      : "text-[#D5D0C7]"
                }
              >
                {formatSignedRating(diagnostic.target.rating_net_change)}
              </span>
            </p>
          )}
        </div>

        <div className="min-w-0 pl-4 border-l border-[#1E1C19]">
          <p className="text-[12px] text-[#8E887E] truncate">
            {diagnostic.comparison_label}
          </p>
          <p className="mt-1 text-[24px] font-semibold text-[#C7C1B8] tracking-[-0.02em] leading-none">
            {formatPct(diagnostic.baseline.score_pct)}
          </p>
          <p className="mt-1.5 text-[12px] text-[#8E887E]">
            {formatNumber(diagnostic.baseline.games)}{" "}
            {diagnostic.baseline.games === 1 ? "game" : "games"} ·{" "}
            {formatNumber(diagnostic.baseline.wins)}W-
            {formatNumber(diagnostic.baseline.draws)}D-
            {formatNumber(diagnostic.baseline.losses)}L
          </p>
          {diagnostic.baseline.rating_net_change !== null && (
            <p className="mt-1 text-[12px] text-[#9A948A]">
              Rating{" "}
              <span className="text-[#D5D0C7]">
                {formatSignedRating(diagnostic.baseline.rating_net_change)}
              </span>
            </p>
          )}
        </div>
      </div>

      {/* Engine Accuracy Comparison Row */}
      <div className="flex flex-wrap items-baseline justify-between gap-2 text-[12.5px] tabular">
        <span className="text-[#8E887E]">
          Analyzed accuracy{" "}
          <span className="text-[#78726A]">
            ({formatNumber(diagnostic.target.analyzed_games)} vs{" "}
            {formatNumber(diagnostic.baseline.analyzed_games)} analyzed)
          </span>
        </span>
        {accEligible && diagnostic.accuracy_delta_pct !== null ? (
          <span className="text-[#D5D0C7]">
            <strong className="text-[#EFECE6] font-medium">
              {formatPct(diagnostic.target.avg_accuracy)}
            </strong>{" "}
            <span className="text-[#78726A]">
              vs {formatPct(diagnostic.baseline.avg_accuracy)}
            </span>{" "}
            <span className={`ml-1.5 font-medium ${accDeltaColor}`}>
              {formatSignedDelta(diagnostic.accuracy_delta_pct, "%")}
            </span>
          </span>
        ) : (
          <span className="text-[#78726A]">
            {diagnostic.target.avg_accuracy !== null
              ? `${formatPct(diagnostic.target.avg_accuracy)} (needs ${diagnostic.min_sample_required}+ analyzed each)`
              : "Insufficient analyzed games"}
          </span>
        )}
      </div>

      {/* Drill-down actions */}
      <div className="flex flex-wrap items-center justify-between gap-3 pt-1 text-[12.5px] tabular">
        <button
          type="button"
          disabled={diagnostic.drilldown.expected_count === 0}
          onClick={() => onDrilldown(diagnostic.drilldown)}
          className="text-[#C89B54] hover:underline disabled:opacity-45 disabled:no-underline disabled:cursor-default cursor-pointer"
        >
          Review {formatNumber(diagnostic.drilldown.expected_count)}{" "}
          {diagnostic.drilldown.expected_count === 1 ? "game" : "games"}
        </button>
        <button
          type="button"
          disabled={diagnostic.comparison_drilldown.expected_count === 0}
          onClick={() => onDrilldown(diagnostic.comparison_drilldown)}
          className="text-[#8E887E] hover:text-[#EFECE6] disabled:opacity-45 disabled:hover:text-[#8E887E] disabled:cursor-default transition-colors cursor-pointer"
        >
          View {formatNumber(diagnostic.comparison_drilldown.expected_count)}{" "}
          comparison{" "}
          {diagnostic.comparison_drilldown.expected_count === 1
            ? "game"
            : "games"}
        </button>
      </div>
    </div>
  );
}

export function HabitsView({
  data,
  loading,
  refreshing,
  error,
  analysisStatus,
  analysisBusy,
  analysisError,
  onRetry,
  onAnalyzeLatest50,
  onResumeAnalysis,
  onDrilldown,
  onOpenStudyGuide,
  onPracticeTheme,
}: HabitsViewProps) {
  const [expandedPlaybook, setExpandedPlaybook] =
    useState<ReachableEndgameType | null>("Rook");
  const [leakSort, setLeakSort] = useState<"recent" | "all_time">("recent");
  const [showAllTactical, setShowAllTactical] = useState(false);
  const [showAllStrategic, setShowAllStrategic] = useState(false);

  if (loading && !data) {
    return (
      <section aria-label="Loading habits diagnostics" className="pt-7 space-y-8 animate-pulse">
        <div className="h-44 rounded-[5px] bg-[#161513] border border-[#23201C]" />
        <div className="h-56 rounded-[5px] bg-[#161513] border border-[#23201C]" />
        <div className="h-44 rounded-[5px] bg-[#161513] border border-[#23201C]" />
      </section>
    );
  }

  if (error && !data) {
    return (
      <section
        role="alert"
        className="my-10 p-6 bg-[#161513] border border-[#2B2622] rounded-[6px] text-center max-w-md mx-auto"
      >
        <p className="text-sm font-semibold text-[#EFECE6]">
          Couldn&apos;t load habits diagnostics
        </p>
        <p className="mt-1.5 text-xs text-[#9A948A] leading-relaxed">{error}</p>
        <button
          type="button"
          onClick={onRetry}
          className="mt-4 h-8 px-3.5 rounded-[5px] bg-[#24211D] hover:bg-[#2E2A25] border border-[#322E28] text-xs font-medium text-[#EFECE6] transition-colors cursor-pointer"
        >
          Retry
        </button>
      </section>
    );
  }

  if (!data) {
    return null;
  }

  const {
    partition,
    tactical_vs_positional,
    tactical_breakdown,
    strategic_leaks,
    endgame_playbook,
    tilt_and_fatigue,
  } = data;

  const archiveRemainingUnanalyzed = analysisStatus
    ? analysisStatus.pending_games + analysisStatus.failed_games
    : Math.max(0, partition.overall_games - partition.overall_analyzed);
  const backgroundPaused = analysisStatus?.background_paused ?? false;
  const hasAnalyzed = partition.overall_analyzed > 0;

  return (
    <div className="pt-7 space-y-10">
      {error && (
        <div
          role="alert"
          className="px-3.5 py-2.5 bg-[#181614] border border-[#2F2724] rounded-[5px] flex flex-wrap items-center justify-between gap-2 text-xs text-[#CA6C6C]"
        >
          <span>{error}</span>
          <button
            type="button"
            onClick={onRetry}
            className="text-xs font-medium text-[#EFECE6] hover:text-[#C89B54] transition-colors cursor-pointer"
          >
            Retry
          </button>
        </div>
      )}

      {analysisError && (
        <div
          role="alert"
          className="px-3.5 py-2.5 bg-[#181614] border border-[#2F2724] rounded-[5px] text-xs text-[#CA6C6C]"
        >
          {analysisError}
        </div>
      )}

      {/* BAND 1: Error Profile (Tactical vs. Positional) & Recurring Strategic Leaks */}
      <section
        aria-labelledby="habits-leaks-heading"
        className="pb-10 border-b border-[#23201C]"
      >
        <div className="flex flex-wrap items-center justify-between gap-4 mb-6">
          <div>
            <div className="flex flex-wrap items-baseline gap-2.5">
              <h2
                id="habits-leaks-heading"
                className="text-[16px] font-semibold text-[#EFECE6]"
              >
                Mistake profile and recurring habits
              </h2>
              {refreshing && (
                <span className="text-[12px] text-[#C89B54]">Updating…</span>
              )}
            </div>
            <p className="text-[13px] text-[#8E887E] mt-0.5 tabular">
              {formatNumber(partition.overall_analyzed)} of{" "}
              {formatNumber(partition.overall_games)} matching games analyzed
              {tactical_vs_positional.total_classified_errors > 0
                ? ` · ${formatNumber(tactical_vs_positional.total_classified_errors)} classified errors`
                : ""}
            </p>
          </div>

          {!hasAnalyzed && (
            <div className="flex flex-wrap items-center gap-2.5">
              {backgroundPaused && (
                <button
                  type="button"
                  disabled={analysisBusy}
                  onClick={() => {
                    void onResumeAnalysis();
                  }}
                  className="px-3 py-1.5 rounded-[5px] border border-[#2C2924] text-[13px] text-[#D5D0C7] hover:border-[#443F37] hover:text-[#EFECE6] disabled:opacity-45 transition-colors cursor-pointer"
                >
                  Resume analysis
                </button>
              )}
              <button
                type="button"
                disabled={archiveRemainingUnanalyzed === 0 || analysisBusy}
                onClick={() => {
                  void onAnalyzeLatest50();
                }}
                className="px-3.5 py-1.5 rounded-[5px] border border-[#C89B54]/45 bg-[#C89B54]/10 hover:bg-[#C89B54]/18 text-[13px] font-medium text-[#EFECE6] disabled:opacity-45 disabled:cursor-not-allowed transition-colors cursor-pointer"
              >
                Analyze latest 50
              </button>
            </div>
          )}
        </div>

        {!hasAnalyzed ? (
          <div className="border border-[#272420] bg-[#161513] rounded-[6px] p-6">
            <p className="text-[14.5px] font-medium text-[#EFECE6]">
              Analyze games to unlock mistake patterns and endgame diagnostics.
            </p>
            <p className="text-[13px] text-[#8E887E] mt-1.5 max-w-[68ch] leading-relaxed">
              No analyzed games match the current filter slice yet. Run local
              Stockfish on your latest games to separate one-move tactical
              oversights from quiet positional leaks and track recurring habits.
              Archive-wide tilt and session fatigue stats are still available
              below.
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-10">
            {/* Left 6 cols: Tactical Blunder-Check Split */}
            <div className="lg:col-span-6 min-w-0">
              <div className="flex flex-wrap items-baseline justify-between gap-2 mb-3.5">
                <h3 className="text-[14px] font-semibold text-[#D5D0C7]">
                  Checks, captures, threats vs. quiet leaks
                </h3>
                <span className="text-[12px] text-[#78726A] tabular">
                  {formatNumber(tactical_vs_positional.total_classified_errors)}{" "}
                  errors
                </span>
              </div>

              {/* Clean 3-segment proportional bar */}
              <div className="h-[8px] rounded-full overflow-hidden flex bg-[#1E1C19] mb-5">
                {tactical_vs_positional.items.map((item) =>
                  item.share_pct !== null && item.share_pct > 0 ? (
                    <div
                      key={item.key}
                      className={
                        ERROR_BAR_COLORS[item.key] ?? "bg-[#8E887E]/75"
                      }
                      style={{ width: `${item.share_pct}%` }}
                      title={`${item.label}: ${formatPct(item.share_pct)}`}
                    />
                  ) : null
                )}
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="text-[12px] text-[#78726A] border-b border-[#23201C]">
                      <th className="py-2 font-normal pr-3">Error type</th>
                      <th className="py-2 font-normal text-right pr-4">
                        Share
                      </th>
                      <th className="py-2 font-normal text-right pr-4">
                        Per game
                      </th>
                      <th className="py-2 font-normal text-right">Recent</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#1D1B18] text-[13.5px] tabular">
                    {tactical_vs_positional.items.map((item) => (
                      <tr key={item.key}>
                        <td className="py-3 pr-3 align-top">
                          <button
                            type="button"
                            disabled={item.drilldown.expected_count === 0}
                            onClick={() => onDrilldown(item.drilldown)}
                            className="text-left group disabled:opacity-55 disabled:cursor-default cursor-pointer"
                          >
                            <span className="flex items-center gap-2 text-[#EFECE6] font-medium group-hover:text-[#C89B54] transition-colors">
                              <span
                                aria-hidden="true"
                                className={`w-2 h-2 rounded-full shrink-0 ${
                                  ERROR_BAR_COLORS[item.key] ?? "bg-[#8E887E]"
                                }`}
                              />
                              <span>{item.label}</span>
                            </span>
                            <span className="block text-[12px] text-[#8E887E] font-normal mt-0.5 leading-snug">
                              {item.description}
                            </span>
                            <span className="block text-[12px] text-[#78726A] font-normal mt-1">
                              {formatNumber(item.distinct_games)}{" "}
                              {item.distinct_games === 1 ? "game" : "games"} ·{" "}
                              {formatNumber(item.count_overall)}{" "}
                              {item.count_overall === 1 ? "move" : "moves"}
                            </span>
                          </button>
                        </td>
                        <td className="py-3 text-right pr-4 align-top text-[#EFECE6] font-medium whitespace-nowrap">
                          {formatPct(item.share_pct)}
                        </td>
                        <td className="py-3 text-right pr-4 align-top text-[#9A948A] whitespace-nowrap">
                          {item.per_game.overall !== null
                            ? item.per_game.overall.toFixed(2)
                            : "—"}
                        </td>
                        <td className="py-3 text-right align-top whitespace-nowrap">
                          <GuardedMetricDelta
                            comparison={item.per_game}
                            higherIsBetter={false}
                            suffix=""
                            decimals={2}
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Tactical & Checkmate Pattern Breakdown (Spec 007) */}
              {tactical_breakdown && tactical_breakdown.items.length > 0 && (
                <div className="mt-6 pt-5 border-t border-[#23201C] space-y-3">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <h4 className="text-[13.5px] font-semibold text-[#D5D0C7]">
                      Tactical &amp; checkmate breakdown
                    </h4>
                    <span className="text-[12px] text-[#78726A] tabular">
                      {formatNumber(tactical_breakdown.total_tactical_oversights)}{" "}
                      {tactical_breakdown.total_tactical_oversights === 1
                        ? "oversight"
                        : "oversights"}
                    </span>
                  </div>

                  <div className="divide-y divide-[#1E1C19]">
                    {(showAllTactical
                      ? tactical_breakdown.items
                      : tactical_breakdown.items.slice(0, DEFAULT_VISIBLE_HABIT_ITEMS)
                    ).map((motif) => (
                      <div key={motif.motif_key} className="py-3 first:pt-0">
                        <div className="flex flex-wrap items-baseline justify-between gap-2">
                          <span className="text-[13px] font-medium text-[#EFECE6]">
                            {motif.title}
                          </span>
                          <span className="text-[12px] text-[#9A948A] tabular">
                            {formatNumber(motif.distinct_games)}{" "}
                            {motif.distinct_games === 1 ? "game" : "games"} ·{" "}
                            {formatNumber(motif.occurrences)}{" "}
                            {motif.occurrences === 1 ? "time" : "times"}
                          </span>
                        </div>
                        <p className="mt-1 text-[12px] text-[#8E887E] leading-relaxed">
                          {motif.coaching_cue}
                        </p>
                        <HabitRecentTrend
                          recentGames={motif.recent_games}
                          recentAnalyzed={partition.recent_analyzed}
                          rateComparison={motif.rate_comparison}
                        />
                        <div className="mt-2 flex flex-wrap items-center gap-3 text-[12px] tabular">
                          <button
                            type="button"
                            disabled={motif.drilldown.expected_count === 0}
                            onClick={() => onDrilldown(motif.drilldown)}
                            className="text-[#C89B54] hover:underline disabled:opacity-45 disabled:no-underline disabled:cursor-default cursor-pointer"
                          >
                            Review {formatNumber(motif.distinct_games)}{" "}
                            {motif.distinct_games === 1 ? "game" : "games"}
                          </button>
                          {motif.recent_drilldown &&
                            motif.recent_drilldown.expected_count > 0 && (
                              <button
                                type="button"
                                onClick={() =>
                                  onDrilldown(motif.recent_drilldown!)
                                }
                                className="text-[#BDB7AD] hover:text-[#EFECE6] hover:underline cursor-pointer"
                              >
                                Recent {formatNumber(motif.recent_games)}
                              </button>
                            )}
                          {onOpenStudyGuide && (
                            <button
                              type="button"
                              onClick={() =>
                                onOpenStudyGuide(motif.study_guide_slug)
                              }
                              className="text-[#BDB7AD] hover:text-[#EFECE6] hover:underline cursor-pointer"
                            >
                              Study guide
                            </button>
                          )}
                          {onPracticeTheme && (
                            <button
                              type="button"
                              onClick={() => onPracticeTheme(motif.motif_key)}
                              className="text-[#68A27E] hover:underline cursor-pointer"
                            >
                              Practice drills
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                  {tactical_breakdown.items.length > DEFAULT_VISIBLE_HABIT_ITEMS && (
                    <button
                      type="button"
                      onClick={() => setShowAllTactical((prev) => !prev)}
                      className="text-[12px] font-medium text-[#C89B54] hover:underline cursor-pointer"
                    >
                      {showAllTactical
                        ? "Show fewer"
                        : `Show all ${tactical_breakdown.items.length} patterns`}
                    </button>
                  )}
                </div>
              )}
            </div>

            {/* Right 6 cols: Recurring Strategic Leaks (mistakes & blunders only, ranked by recent or all-time impact) */}
            <div className="lg:col-span-6 lg:pl-8 lg:border-l lg:border-[#23201C] min-w-0">
              <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
                <div>
                  <h3 className="text-[14px] font-semibold text-[#D5D0C7]">
                    Recurring strategic leaks
                  </h3>
                  <span className="text-[12px] text-[#78726A] tabular">
                    Mistakes &amp; blunders · {strategic_leaks.min_recurring_games}+ games
                  </span>
                </div>
                {strategic_leaks.items.length > 1 &&
                  partition.recent_analyzed > 0 && (
                    <div
                      role="group"
                      aria-label="Sort recurring strategic leaks"
                      className="inline-flex items-center rounded-[4px] border border-[#26231F] bg-[#151412] p-0.5 text-[11.5px]"
                    >
                      <button
                        type="button"
                        onClick={() => setLeakSort("recent")}
                        className={`px-2 py-0.5 rounded-[3px] transition-colors cursor-pointer ${
                          leakSort === "recent"
                            ? "bg-[#25221E] text-[#EFECE6] font-medium"
                            : "text-[#8E887E] hover:text-[#D5D0C7]"
                        }`}
                      >
                        Recent
                      </button>
                      <button
                        type="button"
                        onClick={() => setLeakSort("all_time")}
                        className={`px-2 py-0.5 rounded-[3px] transition-colors cursor-pointer ${
                          leakSort === "all_time"
                            ? "bg-[#25221E] text-[#EFECE6] font-medium"
                            : "text-[#8E887E] hover:text-[#D5D0C7]"
                        }`}
                      >
                        All-time
                      </button>
                    </div>
                  )}
              </div>

              {strategic_leaks.items.length === 0 ? (
                <div className="border border-[#23201C] bg-[#151412] rounded-[5px] p-5">
                  <p className="text-[13.5px] font-medium text-[#D5D0C7]">
                    No recurring strategic leaks detected yet.
                  </p>
                  <p className="mt-1.5 text-[12.5px] text-[#8E887E] leading-relaxed">
                    Strategic habits are only surfaced after causing serious
                    mistakes or blunders (10%+ win-chance drop) in at least{" "}
                    {strategic_leaks.min_recurring_games} distinct analyzed
                    games, ranked by total impact.
                    {strategic_leaks.below_threshold_count > 0
                      ? ` ${formatNumber(strategic_leaks.below_threshold_count)} isolated ${
                          strategic_leaks.below_threshold_count === 1
                            ? "pattern"
                            : "patterns"
                        } seen in 1–2 games ${
                          strategic_leaks.below_threshold_count === 1
                            ? "is"
                            : "are"
                        } currently withheld.`
                      : ""}
                  </p>
                </div>
              ) : (
                <div className="divide-y divide-[#1E1C19]">
                  {(() => {
                    const sortedLeaks =
                      leakSort === "recent" && partition.recent_analyzed > 0
                        ? [...strategic_leaks.items].sort(
                            (a, b) =>
                              b.recent_games - a.recent_games ||
                              b.total_win_prob_loss - a.total_win_prob_loss ||
                              b.distinct_games - a.distinct_games
                          )
                        : strategic_leaks.items;
                    return showAllStrategic
                      ? sortedLeaks
                      : sortedLeaks.slice(0, DEFAULT_VISIBLE_HABIT_ITEMS);
                  })().map((leak) => {
                    const severityParts: Array<{
                      label: string;
                      tone: string;
                    }> = [];
                    if (leak.blunder_count > 0) {
                      severityParts.push({
                        label: `${formatNumber(leak.blunder_count)} ${
                          leak.blunder_count === 1 ? "blunder" : "blunders"
                        }`,
                        tone: "text-[#CA6C6C]",
                      });
                    }
                    if (leak.mistake_count > 0) {
                      severityParts.push({
                        label: `${formatNumber(leak.mistake_count)} ${
                          leak.mistake_count === 1 ? "mistake" : "mistakes"
                        }`,
                        tone: "text-[#C89B54]",
                      });
                    }
                    if (leak.missed_opportunity_count > 0) {
                      severityParts.push({
                        label: `${formatNumber(leak.missed_opportunity_count)} ${
                          leak.missed_opportunity_count === 1
                            ? "missed win"
                            : "missed wins"
                        }`,
                        tone: "text-[#B5A992]",
                      });
                    }

                    return (
                      <div key={leak.motif_key} className="py-3.5 first:pt-0">
                        <div className="flex flex-wrap items-baseline justify-between gap-2">
                          <h4 className="text-[13.5px] font-medium text-[#EFECE6]">
                            {leak.title}
                          </h4>
                          <span className="text-[12px] text-[#9A948A] tabular">
                            {formatNumber(leak.distinct_games)} games ·{" "}
                            {formatConfidenceLabel(leak.confidence)}
                          </span>
                        </div>
                        <p className="mt-1 text-[12.5px] text-[#9A948A] leading-relaxed">
                          {leak.coaching_cue}
                        </p>
                        <HabitRecentTrend
                          recentGames={leak.recent_games}
                          recentAnalyzed={partition.recent_analyzed}
                          rateComparison={leak.rate_comparison}
                        />
                        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[12px] tabular">
                          <span className="text-[#78726A] flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
                            {severityParts.length > 0 ? (
                              <>
                                {severityParts.map((part, idx) => (
                                  <span
                                    key={part.label}
                                    className="inline-flex items-center gap-1.5"
                                  >
                                    {idx > 0 && (
                                      <span className="text-[#56514B]">·</span>
                                    )}
                                    <span className={part.tone}>
                                      {part.label}
                                    </span>
                                  </span>
                                ))}
                                <span className="text-[#56514B]">·</span>
                              </>
                            ) : (
                              <>
                                <span>
                                  {formatNumber(leak.occurrences)}{" "}
                                  {leak.occurrences === 1 ? "move" : "moves"}
                                </span>
                                <span className="text-[#56514B]">·</span>
                              </>
                            )}
                            <span>
                              avg −{leak.avg_win_prob_loss.toFixed(1)}% win
                              chances
                            </span>
                          </span>
                          <div className="flex flex-wrap items-center gap-3">
                            <button
                              type="button"
                              onClick={() => onDrilldown(leak.drilldown)}
                              className="text-[#C89B54] hover:underline cursor-pointer"
                            >
                              Review {formatNumber(leak.distinct_games)} games
                            </button>
                            {leak.recent_drilldown &&
                              leak.recent_drilldown.expected_count > 0 && (
                                <button
                                  type="button"
                                  onClick={() =>
                                    onDrilldown(leak.recent_drilldown!)
                                  }
                                  className="text-[#BDB7AD] hover:text-[#EFECE6] hover:underline cursor-pointer"
                                >
                                  Recent {formatNumber(leak.recent_games)}
                                </button>
                              )}
                            {onOpenStudyGuide && leak.study_guide_slug && (
                              <button
                                type="button"
                                onClick={() =>
                                  onOpenStudyGuide(leak.study_guide_slug!)
                                }
                                className="text-[#BDB7AD] hover:text-[#EFECE6] hover:underline cursor-pointer"
                              >
                                Study guide
                              </button>
                            )}
                            {onPracticeTheme && (
                              <button
                                type="button"
                                onClick={() => onPracticeTheme(leak.motif_key)}
                                className="text-[#68A27E] hover:underline cursor-pointer"
                              >
                                Practice drills
                              </button>
                            )}
                          </div>
                        </div>
                      </div>
                    );
                  })}
                  {strategic_leaks.items.length > DEFAULT_VISIBLE_HABIT_ITEMS && (
                    <div className="pt-3">
                      <button
                        type="button"
                        onClick={() => setShowAllStrategic((prev) => !prev)}
                        className="text-[12px] font-medium text-[#C89B54] hover:underline cursor-pointer"
                      >
                        {showAllStrategic
                          ? "Show fewer"
                          : `Show all ${strategic_leaks.items.length} strategic leaks`}
                      </button>
                    </div>
                  )}
                  {strategic_leaks.below_threshold_count > 0 && (
                    <p className="pt-3 text-[12px] text-[#78726A]">
                      {formatNumber(strategic_leaks.below_threshold_count)}{" "}
                      additional{" "}
                      {strategic_leaks.below_threshold_count === 1
                        ? "pattern"
                        : "patterns"}{" "}
                      appeared in only 1–2 games and{" "}
                      {strategic_leaks.below_threshold_count === 1
                        ? "is"
                        : "are"}{" "}
                      withheld until recurring.
                    </p>
                  )}
                </div>
              )}
            </div>
          </div>
        )}
      </section>

      {/* BAND 2: Endgame Playbook by Endgame Type (collapsed by default with summary) */}
      <CollapsibleSection
        id="habits-endgame-heading"
        title="Endgame playbook by type"
        summary={
          hasAnalyzed
            ? `${formatNumber(endgame_playbook.total_endgame_games)} endgame games · ${endgame_playbook.items.length} types`
            : `${endgame_playbook.items.length} endgame types`
        }
        defaultOpen={false}
      >

        {/* Desktop / tablet table */}
        <div className="hidden md:block overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="text-[12px] text-[#78726A] border-b border-[#23201C]">
                <th className="py-2 font-normal pr-3">Endgame type</th>
                <th className="py-2 font-normal text-right pr-4">Games</th>
                <th className="py-2 font-normal text-right pr-4">Score</th>
                <th className="py-2 font-normal text-right pr-4">Accuracy</th>
                <th className="py-2 font-normal text-right pr-4">
                  Winning conv.
                </th>
                <th className="py-2 font-normal text-right pr-4">
                  Defensive saves
                </th>
                <th className="py-2 font-normal text-right">Playbook</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1D1B18] text-[13.5px] tabular">
              {endgame_playbook.items.map((row) => {
                const isOpen = expandedPlaybook === row.endgame_type;
                return (
                  <EndgamePlaybookRow
                    key={row.endgame_type}
                    row={row}
                    isOpen={isOpen}
                    onToggle={() =>
                      setExpandedPlaybook(isOpen ? null : row.endgame_type)
                    }
                    onDrilldown={onDrilldown}
                    onOpenStudyGuide={onOpenStudyGuide}
                    onPracticeTheme={onPracticeTheme}
                  />
                );
              })}
            </tbody>
          </table>
        </div>

        {/* Mobile stacked rows — full-width wrapping, zero horizontal clipping */}
        <div className="md:hidden divide-y divide-[#1D1B18] border-t border-[#23201C] text-[13px] tabular">
          {endgame_playbook.items.map((row) => {
            const isOpen = expandedPlaybook === row.endgame_type;
            return (
              <div key={row.endgame_type} className="py-3.5">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <button
                      type="button"
                      disabled={row.drilldown.expected_count === 0}
                      onClick={() => onDrilldown(row.drilldown)}
                      className="text-left text-[13.5px] font-medium text-[#EFECE6] hover:text-[#C89B54] disabled:text-[#9A948A] disabled:cursor-default transition-colors cursor-pointer"
                    >
                      {row.label}
                    </button>
                    <div className="text-[11.5px] text-[#78726A] mt-0.5">
                      {row.games_reached > 0
                        ? `${formatNumber(row.games_reached)} ${row.games_reached === 1 ? "game" : "games"} · ${formatNumber(row.wins)}W-${formatNumber(row.draws)}D-${formatNumber(row.losses)}L`
                        : "No games in this slice"}
                    </div>
                  </div>
                  <div className="flex items-center gap-2.5 shrink-0 pt-0.5">
                    {onPracticeTheme && row.games_reached > 0 && (
                      <button
                        type="button"
                        onClick={() =>
                          onPracticeTheme(`endgame:${row.endgame_type}`)
                        }
                        className="text-[12px] text-[#68A27E] hover:underline cursor-pointer"
                      >
                        Practice
                      </button>
                    )}
                    {onOpenStudyGuide && row.study_guide_slug && (
                      <button
                        type="button"
                        onClick={() => onOpenStudyGuide(row.study_guide_slug!)}
                        className="text-[12px] text-[#C89B54] hover:underline cursor-pointer"
                      >
                        Study
                      </button>
                    )}
                    <button
                      type="button"
                      aria-expanded={isOpen}
                      onClick={() =>
                        setExpandedPlaybook(isOpen ? null : row.endgame_type)
                      }
                      className="inline-flex items-center gap-1 text-[12px] text-[#BDB7AD] hover:text-[#EFECE6] transition-colors cursor-pointer"
                    >
                      <span>Rules</span>
                      {isOpen ? (
                        <ChevronDown className="w-3.5 h-3.5" aria-hidden="true" />
                      ) : (
                        <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
                      )}
                    </button>
                  </div>
                </div>

                {row.games_reached > 0 && (
                  <div className="grid grid-cols-2 gap-x-4 gap-y-2 mt-2.5 text-[12px]">
                    <div className="flex justify-between gap-2">
                      <span className="text-[#78726A]">Score</span>
                      <span className="text-[#EFECE6] font-medium">
                        {formatPct(row.score_pct)}
                      </span>
                    </div>
                    <div className="flex justify-between gap-2">
                      <span className="text-[#78726A]">Accuracy</span>
                      <span className="text-[#D5D0C7] inline-flex items-baseline gap-1.5">
                        <span>{formatPct(row.accuracy.overall)}</span>
                        {row.accuracy.status === "ok" &&
                          row.accuracy.delta !== null && (
                            <GuardedMetricDelta
                              comparison={row.accuracy}
                              higherIsBetter
                            />
                          )}
                      </span>
                    </div>
                    <div className="flex justify-between gap-2">
                      <span className="text-[#78726A]">Winning conv.</span>
                      <span className="text-right">
                        {row.winning_games > 0 ? (
                          <>
                            <span
                              className={
                                row.winning_conversion_status === "ok"
                                  ? "text-[#EFECE6]"
                                  : "text-[#8E887E]"
                              }
                            >
                              {formatPct(row.winning_conversion_pct)}{" "}
                              <span className="text-[11px] text-[#78726A]">
                                ({formatNumber(row.winning_converted)}/
                                {formatNumber(row.winning_games)})
                              </span>
                            </span>
                            {row.winning_unconverted > 0 && (
                              <button
                                type="button"
                                onClick={() =>
                                  onDrilldown(row.unconverted_drilldown)
                                }
                                className="block ml-auto text-[11.5px] text-[#CA6C6C] hover:underline cursor-pointer"
                              >
                                {formatNumber(row.winning_unconverted)} slipped
                              </button>
                            )}
                          </>
                        ) : (
                          <span className="text-[#6F6A62]">—</span>
                        )}
                      </span>
                    </div>
                    <div className="flex justify-between gap-2">
                      <span className="text-[#78726A]">Defensive saves</span>
                      <span
                        className={
                          row.defensive_save_status === "ok"
                            ? "text-[#D5D0C7]"
                            : "text-[#8E887E]"
                        }
                      >
                        {row.worse_games > 0
                          ? `${formatPct(row.defensive_save_pct)} (${formatNumber(row.worse_saved)}/${formatNumber(row.worse_games)})`
                          : "—"}
                      </span>
                    </div>
                  </div>
                )}

                {isOpen && (
                  <div className="mt-3 rounded-[5px] border border-[#23201C] bg-[#161513] p-3.5 space-y-4">
                    <div>
                      <p className="text-[12px] font-medium text-[#C89B54] mb-1.5">
                        Golden rules for {row.label.toLowerCase()}
                      </p>
                      <ul className="space-y-1.5 text-[12.5px] text-[#D5D0C7] leading-relaxed">
                        {row.golden_rules.map((rule) => (
                          <li key={rule} className="flex items-start gap-2">
                            <span
                              aria-hidden="true"
                              className="mt-[7px] w-1 h-1 rounded-full bg-[#C89B54]/70 shrink-0"
                            />
                            <span>{rule}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                    <div className="pt-3 border-t border-[#23201C]">
                      <p className="text-[12px] font-medium text-[#9A948A] mb-1.5">
                        Common pitfalls
                      </p>
                      <ul className="space-y-1.5 text-[12.5px] text-[#9A948A] leading-relaxed">
                        {row.typical_pitfalls.map((pitfall) => (
                          <li key={pitfall} className="flex items-start gap-2">
                            <span
                              aria-hidden="true"
                              className="mt-[7px] w-1 h-1 rounded-full bg-[#CA6C6C]/70 shrink-0"
                            />
                            <span>{pitfall}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </CollapsibleSection>

      {/* BAND 3: Tilt & Session Fatigue (collapsed by default with summary) */}
      <CollapsibleSection
        id="habits-tilt-heading"
        title="Tilt and session fatigue"
        summary={
          tilt_and_fatigue.status === "not_applicable"
            ? "Live games only"
            : `${formatNumber(tilt_and_fatigue.total_sessions)} sessions · ${formatNumber(tilt_and_fatigue.total_live_games)} live games`
        }
        defaultOpen={false}
      >

        {tilt_and_fatigue.status === "not_applicable" ||
        !tilt_and_fatigue.tilt ||
        !tilt_and_fatigue.session_fatigue ? (
          <div className="border border-[#23201C] bg-[#151412] rounded-[5px] p-5">
            <p className="text-[13px] text-[#8E887E] leading-relaxed">
              {tilt_and_fatigue.not_applicable_reason ||
                "Tilt and session fatigue diagnostics apply to live Bullet, Blitz, and Rapid games only."}
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
            <SessionDiagnosticBlock
              diagnostic={tilt_and_fatigue.tilt}
              onDrilldown={onDrilldown}
            />
            <SessionDiagnosticBlock
              diagnostic={tilt_and_fatigue.session_fatigue}
              withDivider
              onDrilldown={onDrilldown}
            />
          </div>
        )}
      </CollapsibleSection>
    </div>
  );
}

function EndgamePlaybookRow({
  row,
  isOpen,
  onToggle,
  onDrilldown,
  onOpenStudyGuide,
  onPracticeTheme,
}: {
  row: OverviewHabitsResponse["endgame_playbook"]["items"][number];
  isOpen: boolean;
  onToggle: () => void;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
  onOpenStudyGuide?: (slug: string) => void;
  onPracticeTheme?: (themeKey: string) => void;
}) {
  return (
    <>
      <tr className="hover:bg-[#161513]/70 transition-colors">
        <td className="py-3 pr-3">
          <button
            type="button"
            disabled={row.drilldown.expected_count === 0}
            onClick={() => onDrilldown(row.drilldown)}
            className="text-left text-[#EFECE6] font-medium hover:text-[#C89B54] disabled:text-[#9A948A] disabled:hover:text-[#9A948A] disabled:cursor-default transition-colors cursor-pointer"
          >
            {row.label}
          </button>
          {row.games_reached > 0 && (
            <span className="block text-[11.5px] text-[#78726A] mt-0.5">
              {formatNumber(row.wins)}W-{formatNumber(row.draws)}D-
              {formatNumber(row.losses)}L
            </span>
          )}
        </td>

        <td className="py-3 text-right pr-4 text-[#D5D0C7] whitespace-nowrap">
          {formatNumber(row.games_reached)}
        </td>

        <td className="py-3 text-right pr-4 text-[#EFECE6] whitespace-nowrap">
          {formatPct(row.score_pct)}
        </td>

        <td className="py-3 text-right pr-4 whitespace-nowrap">
          <span className="text-[#EFECE6] font-medium">
            {formatPct(row.accuracy.overall)}
          </span>
          {row.accuracy.status === "ok" && row.accuracy.delta !== null && (
            <span className="ml-2">
              <GuardedMetricDelta comparison={row.accuracy} higherIsBetter />
            </span>
          )}
        </td>

        <td className="py-3 text-right pr-4 whitespace-nowrap">
          {row.winning_games === 0 ? (
            <span className="text-[#78726A]">—</span>
          ) : (
            <div className="inline-flex flex-col items-end">
              <span
                className={
                  row.winning_conversion_status === "ok"
                    ? "text-[#EFECE6]"
                    : "text-[#8E887E]"
                }
              >
                {formatPct(row.winning_conversion_pct)}{" "}
                <span className="text-[11.5px] text-[#78726A]">
                  ({formatNumber(row.winning_converted)}/
                  {formatNumber(row.winning_games)})
                </span>
              </span>
              {row.winning_unconverted > 0 && (
                <button
                  type="button"
                  onClick={() => onDrilldown(row.unconverted_drilldown)}
                  className="text-[11.5px] text-[#CA6C6C] hover:underline mt-0.5 cursor-pointer"
                >
                  {formatNumber(row.winning_unconverted)} slipped
                </button>
              )}
            </div>
          )}
        </td>

        <td className="py-3 text-right pr-4 whitespace-nowrap">
          {row.worse_games === 0 ? (
            <span className="text-[#78726A]">—</span>
          ) : (
            <span
              className={
                row.defensive_save_status === "ok"
                  ? "text-[#D5D0C7]"
                  : "text-[#8E887E]"
              }
            >
              {formatPct(row.defensive_save_pct)}{" "}
              <span className="text-[11.5px] text-[#78726A]">
                ({formatNumber(row.worse_saved)}/{formatNumber(row.worse_games)}
                )
              </span>
            </span>
          )}
        </td>

        <td className="py-3 text-right whitespace-nowrap">
          <div className="inline-flex items-center justify-end gap-3">
            {onPracticeTheme && row.games_reached > 0 && (
              <button
                type="button"
                onClick={() => onPracticeTheme(`endgame:${row.endgame_type}`)}
                className="text-[12.5px] text-[#68A27E] hover:underline cursor-pointer"
              >
                Practice
              </button>
            )}
            {onOpenStudyGuide && row.study_guide_slug && (
              <button
                type="button"
                onClick={() => onOpenStudyGuide(row.study_guide_slug!)}
                className="text-[12.5px] text-[#C89B54] hover:underline cursor-pointer"
              >
                Study
              </button>
            )}
            <button
              type="button"
              aria-expanded={isOpen}
              onClick={onToggle}
              className="inline-flex items-center gap-1 text-[12.5px] text-[#BDB7AD] hover:text-[#EFECE6] transition-colors cursor-pointer"
            >
              <span>Rules</span>
              {isOpen ? (
                <ChevronDown className="w-3.5 h-3.5" aria-hidden="true" />
              ) : (
                <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
              )}
            </button>
          </div>
        </td>
      </tr>

      {isOpen && (
        <tr className="bg-[#151412]">
          <td colSpan={7} className="px-4 py-4">
            <div className="grid grid-cols-1 md:grid-cols-12 gap-6 text-[13px]">
              <div className="md:col-span-7 space-y-2">
                <p className="text-[12.5px] font-semibold text-[#D5D0C7]">
                  Golden rules for {row.label.toLowerCase()}
                </p>
                <ul className="space-y-1.5 text-[#BDB7AD] list-disc pl-4 leading-relaxed">
                  {row.golden_rules.map((rule) => (
                    <li key={rule}>{rule}</li>
                  ))}
                </ul>
              </div>
              <div className="md:col-span-5 md:pl-6 md:border-l md:border-[#23201C] space-y-2">
                <p className="text-[12.5px] font-semibold text-[#D5D0C7]">
                  Common pitfalls
                </p>
                <ul className="space-y-1.5 text-[#9A948A] list-disc pl-4 leading-relaxed">
                  {row.typical_pitfalls.map((pitfall) => (
                    <li key={pitfall}>{pitfall}</li>
                  ))}
                </ul>
              </div>
            </div>
          </td>
        </tr>
      )}
    </>
  );
}
