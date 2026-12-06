import { Play, Sparkles } from "lucide-react";
import type {
  AnalysisStatus,
  EngineTrends,
  GameDrilldownDescriptor,
  MetricComparison,
} from "../../api/types";
import {
  formatNumber,
  formatPct,
  formatSignedDelta,
} from "../../utils/format";

interface EngineTrendsSectionProps {
  engine: EngineTrends;
  analysisStatus: AnalysisStatus | null;
  analysisBusy: boolean;
  analysisError: string | null;
  onAnalyzeLatest50: () => Promise<void>;
  onResumeAnalysis: () => Promise<void>;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
}

function ComparisonDeltaText({
  comparison,
  higherIsBetter = true,
  suffix = " pp",
  decimals = 1,
}: {
  comparison: MetricComparison;
  higherIsBetter?: boolean;
  suffix?: string;
  decimals?: number;
}) {
  if (comparison.status === "not_applicable") {
    return <span className="text-xs text-[#68635B]">Not applicable</span>;
  }
  if (comparison.status !== "ok" || comparison.delta === null) {
    return (
      <span className="text-xs text-[#68635B] tabular">
        Insufficient data ({formatNumber(comparison.sample_recent)} vs.{" "}
        {formatNumber(comparison.sample_baseline)})
      </span>
    );
  }
  const isGood = higherIsBetter ? comparison.delta > 0 : comparison.delta < 0;
  const isBad = higherIsBetter ? comparison.delta < 0 : comparison.delta > 0;
  const colorClass = isGood
    ? "text-[#68A27E]"
    : isBad
      ? "text-[#CA6C6C]"
      : "text-[#9A948A]";

  return (
    <span className={`text-xs font-semibold tabular ${colorClass}`}>
      {formatSignedDelta(comparison.delta, suffix, decimals)}
    </span>
  );
}

export function EngineTrendsSection({
  engine,
  analysisStatus,
  analysisBusy,
  analysisError,
  onAnalyzeLatest50,
  onResumeAnalysis,
  onDrilldown,
}: EngineTrendsSectionProps) {
  const {
    coverage,
    overall_accuracy,
    overall_accuracy_drilldown,
    player_acpl,
    phases,
    errors,
    conversion,
    defense,
    time_management,
  } = engine;

  const archiveRemainingUnanalyzed = analysisStatus
    ? analysisStatus.pending_games + analysisStatus.failed_games
    : Math.max(0, coverage.total_matching_games - coverage.analyzed_matching_games);
  const backgroundPaused = analysisStatus?.background_paused ?? false;
  const activeQueueCount =
    (analysisStatus?.queued_games ?? 0) + (analysisStatus?.running_games ?? 0);

  const coveragePct =
    coverage.total_matching_games > 0
      ? Math.round(
          (coverage.analyzed_matching_games / coverage.total_matching_games) *
            100
        )
      : 0;

  const hasAnyAnalyzed = coverage.analyzed_matching_games > 0;

  return (
    <section
      aria-labelledby="overview-engine-heading"
      className="py-5 space-y-6"
    >
      {/* Coverage Header & Honest Partial-Coverage Strip (FR-016) */}
      <div className="space-y-3">
        <div className="flex flex-col sm:flex-row sm:items-baseline justify-between gap-2">
          <div>
            <h2
              id="overview-engine-heading"
              className="text-[15px] font-bold tracking-[-0.02em] text-[#EFECE6]"
            >
              Engine-backed analysis
            </h2>
            <p className="mt-0.5 text-xs text-[#8E887E] tabular">
              {formatNumber(coverage.analyzed_matching_games)} of{" "}
              {formatNumber(coverage.total_matching_games)} matching games
              analyzed ({coveragePct}%) · Recent{" "}
              {formatNumber(coverage.recent_analyzed_games)}/
              {formatNumber(coverage.recent_total_games)} · Prior{" "}
              {formatNumber(coverage.baseline_analyzed_games)}/
              {formatNumber(coverage.baseline_total_games)}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {backgroundPaused && (
              <button
                type="button"
                disabled={analysisBusy}
                onClick={() => {
                  void onResumeAnalysis();
                }}
                className="h-7 px-2.5 rounded-[4px] border border-[#3B3429] bg-[#1E1C18] hover:bg-[#27241E] text-xs font-semibold text-[#E2BD7C] inline-flex items-center gap-1.5 disabled:opacity-50 transition-colors"
              >
                <Play className="w-3 h-3" aria-hidden="true" />
                <span>Resume analysis</span>
              </button>
            )}

            <button
              type="button"
              disabled={archiveRemainingUnanalyzed === 0 || analysisBusy}
              onClick={() => {
                void onAnalyzeLatest50();
              }}
              className="h-7 px-3 rounded-[4px] border border-[#4A3A22] bg-[#231D14] hover:bg-[#2C2418] text-xs font-semibold text-[#EFECE6] inline-flex items-center gap-1.5 disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
            >
              <Sparkles
                className="w-3 h-3 text-[#C89B54]"
                aria-hidden="true"
              />
              <span>Analyze latest 50</span>
            </button>
          </div>
        </div>

        {/* Inline error feedback for Analyze latest 50 / Resume analysis */}
        {analysisError && (
          <div
            role="alert"
            className="px-4 py-2.5 bg-[#281919] border border-[#5A2B2B] rounded-[4px] text-xs text-[#E39A9A]"
          >
            {analysisError}
          </div>
        )}

        {/* Honest low/partial coverage callout */}
        {!coverage.has_sufficient_comparison_coverage && (
          <div className="px-4 py-3 bg-[#161513] border border-[#2B2721] rounded-[4px] flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
            <div className="space-y-0.5 leading-relaxed">
              <p className="text-[#D6D1C7] font-semibold">
                {coverage.analyzed_matching_games === 0
                  ? "No analyzed games in this filter yet."
                  : `More analyzed games are needed for Recent vs. Prior Baseline engine comparisons (${formatNumber(coverage.eligible_player_move_games_recent)} recent, ${formatNumber(coverage.eligible_player_move_games_baseline)} prior analyzed).`}
              </p>
              <p className="text-[#8E887E]">
                Engine comparisons require at least 10 analyzed games in both
                Recent and Prior Baseline windows.
                {activeQueueCount > 0 &&
                  ` ${formatNumber(activeQueueCount)} ${activeQueueCount === 1 ? "game is" : "games are"} currently queued or analyzing in the background.`}
                {backgroundPaused && " Background analysis is currently paused."}
              </p>
            </div>
          </div>
        )}
      </div>

      {hasAnyAnalyzed && (
        <>
          {/* Overall Accuracy, ACPL & Phase Accuracies */}
          <div className="border-t border-[#24211D] pt-5 grid grid-cols-1 lg:grid-cols-2 gap-7">
            {/* Precision Ledger */}
            <div>
              <h3 className="text-xs font-bold uppercase tracking-[0.05em] text-[#9A948A] pb-2 border-b border-[#24211D]">
                Accuracy &amp; centipawn loss
              </h3>
              <div className="divide-y divide-[#1E1C18]">
                <button
                  type="button"
                  disabled={overall_accuracy_drilldown.expected_count === 0}
                  onClick={() => onDrilldown(overall_accuracy_drilldown)}
                  className="w-full py-3 px-1 -mx-1 rounded-[3px] flex items-center justify-between gap-3 text-left hover:bg-[#1A1916] disabled:hover:bg-transparent transition-colors"
                >
                  <div>
                    <p className="text-[13px] font-semibold text-[#EFECE6]">
                      Overall accuracy
                    </p>
                    <p className="text-[11px] text-[#736D65] tabular">
                      {formatNumber(overall_accuracy.sample_overall)}{" "}
                      {overall_accuracy.sample_overall === 1 ? "game" : "games"}{" "}
                      · Recent {formatPct(overall_accuracy.recent)} vs. Prior{" "}
                      {formatPct(overall_accuracy.baseline)}
                    </p>
                  </div>
                  <div className="text-right tabular">
                    <p className="text-[16px] font-bold text-[#EFECE6]">
                      {formatPct(overall_accuracy.overall)}
                    </p>
                    <ComparisonDeltaText
                      comparison={overall_accuracy}
                      higherIsBetter
                    />
                  </div>
                </button>

                <div className="py-3 flex items-center justify-between gap-3">
                  <div>
                    <p className="text-[13px] font-semibold text-[#EFECE6]">
                      Average centipawn loss (ACPL)
                    </p>
                    <p className="text-[11px] text-[#736D65] tabular">
                      Lower is stronger · Recent{" "}
                      {player_acpl.recent !== null
                        ? `${player_acpl.recent.toFixed(1)} cp`
                        : "—"}{" "}
                      vs. Prior{" "}
                      {player_acpl.baseline !== null
                        ? `${player_acpl.baseline.toFixed(1)} cp`
                        : "—"}
                    </p>
                  </div>
                  <div className="text-right tabular">
                    <p className="text-[16px] font-bold text-[#EFECE6]">
                      {player_acpl.overall !== null
                        ? `${player_acpl.overall.toFixed(1)} cp`
                        : "—"}
                    </p>
                    <ComparisonDeltaText
                      comparison={player_acpl}
                      higherIsBetter={false}
                      suffix=" cp"
                    />
                  </div>
                </div>
              </div>
            </div>

            {/* Phase Accuracies */}
            <div>
              <h3 className="text-xs font-bold uppercase tracking-[0.05em] text-[#9A948A] pb-2 border-b border-[#24211D]">
                Accuracy by game phase
              </h3>
              <div className="divide-y divide-[#1E1C18]">
                {(
                  [
                    ["Opening", phases.opening],
                    ["Middlegame", phases.middlegame],
                    ["Endgame", phases.endgame],
                  ] as const
                ).map(([label, phase]) => (
                  <button
                    key={label}
                    type="button"
                    disabled={phase.drilldown.expected_count === 0}
                    onClick={() => onDrilldown(phase.drilldown)}
                    className="w-full py-2.5 px-1 -mx-1 rounded-[3px] flex items-center justify-between gap-3 text-left hover:bg-[#1A1916] disabled:opacity-55 disabled:hover:bg-transparent transition-colors group"
                  >
                    <div>
                      <p className="text-[13px] font-semibold text-[#EFECE6] group-hover:text-[#C89B54] transition-colors">
                        {label}
                      </p>
                      <p className="text-[11px] text-[#736D65] tabular">
                        {formatNumber(phase.accuracy.sample_overall)}{" "}
                        {phase.accuracy.sample_overall === 1 ? "game" : "games"}{" "}
                        · Recent {formatPct(phase.accuracy.recent)} vs. Prior{" "}
                        {formatPct(phase.accuracy.baseline)}
                      </p>
                    </div>
                    <div className="text-right tabular">
                      <p className="text-[14px] font-bold text-[#EFECE6]">
                        {formatPct(phase.accuracy.overall)}
                      </p>
                      <ComparisonDeltaText
                        comparison={phase.accuracy}
                        higherIsBetter
                      />
                    </div>
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Error Profile (Per Game & Per 100 Moves) */}
          <div className="border-t border-[#24211D] pt-5">
            <div className="flex flex-wrap items-baseline justify-between gap-2 pb-2 border-b border-[#24211D]">
              <h3 className="text-xs font-bold uppercase tracking-[0.05em] text-[#9A948A]">
                Error profile
              </h3>
              <button
                type="button"
                disabled={errors.drilldown.expected_count === 0}
                onClick={() => onDrilldown(errors.drilldown)}
                className="text-xs text-[#8E887E] hover:text-[#EFECE6] tabular transition-colors"
              >
                {formatNumber(errors.total_player_moves_overall)} moves across{" "}
                {formatNumber(errors.drilldown.expected_count)}{" "}
                {errors.drilldown.expected_count === 1 ? "game" : "games"} →
              </button>
            </div>

            <div className="divide-y divide-[#1E1C18]">
              <div className="py-1.5 grid grid-cols-[minmax(0,1fr)_52px_68px_72px] sm:grid-cols-[minmax(0,1fr)_84px_104px_112px] gap-2 text-[11px] text-[#68635B]">
                <span>Category</span>
                <span className="text-right">Per game</span>
                <span className="text-right">
                  Per 100<span className="hidden sm:inline"> moves</span>
                </span>
                <span className="text-right">Recent Δ</span>
              </div>
              {(
                [
                  [
                    "Blunders",
                    "#CA6C6C",
                    errors.blunders_per_game,
                    errors.blunders_per_100,
                  ],
                  [
                    "Mistakes",
                    "#D48A4B",
                    errors.mistakes_per_game,
                    errors.mistakes_per_100,
                  ],
                  [
                    "Inaccuracies",
                    "#C89B54",
                    errors.inaccuracies_per_game,
                    errors.inaccuracies_per_100,
                  ],
                  [
                    "Missed opportunities",
                    "#C89B54",
                    errors.missed_opportunities_per_game,
                    errors.missed_opportunities_per_100,
                  ],
                ] as const
              ).map(([label, dotColor, perGame, per100]) => (
                <div
                  key={label}
                  className="py-2.5 grid grid-cols-[minmax(0,1fr)_52px_68px_72px] sm:grid-cols-[minmax(0,1fr)_84px_104px_112px] gap-2 items-center tabular text-xs"
                >
                  <span className="flex items-center gap-2 min-w-0 text-[13px] font-semibold text-[#EFECE6]">
                    <span
                      aria-hidden="true"
                      className="w-1.5 h-1.5 rounded-full shrink-0"
                      style={{ backgroundColor: dotColor }}
                    />
                    <span className="truncate">{label}</span>
                  </span>
                  <span className="text-right text-[#BDB7AD]">
                    {perGame.overall !== null
                      ? perGame.overall.toFixed(2)
                      : "—"}
                  </span>
                  <span className="text-right font-semibold text-[#EFECE6]">
                    {per100.overall !== null ? per100.overall.toFixed(1) : "—"}
                  </span>
                  <div className="text-right">
                    <ComparisonDeltaText
                      comparison={per100}
                      higherIsBetter={false}
                      suffix=""
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Winning-Position Conversion & Defensive Resilience */}
          <div className="border-t border-[#24211D] pt-5 grid grid-cols-1 lg:grid-cols-2 gap-7">
            {/* Conversion */}
            <div>
              <div className="flex items-baseline justify-between gap-2 pb-2 border-b border-[#24211D]">
                <h3 className="text-xs font-bold uppercase tracking-[0.05em] text-[#9A948A]">
                  Winning-position conversion
                </h3>
                <ComparisonDeltaText
                  comparison={conversion.comparison}
                  higherIsBetter
                />
              </div>

              <div className="mt-3 flex items-baseline justify-between gap-3">
                <p className="text-[22px] font-bold tracking-[-0.025em] text-[#EFECE6] tabular">
                  {formatPct(conversion.overall.rate_pct)}
                </p>
                <span className="text-xs text-[#8E887E] tabular">
                  {formatNumber(conversion.overall.converted)} of{" "}
                  {formatNumber(conversion.overall.winning_games)} converted
                </span>
              </div>

              <p className="mt-1 text-xs text-[#736D65] tabular">
                Recent {formatPct(conversion.recent.rate_pct)} (
                {formatNumber(conversion.recent.converted)}/
                {formatNumber(conversion.recent.winning_games)}) · Prior{" "}
                {formatPct(conversion.baseline.rate_pct)} (
                {formatNumber(conversion.baseline.converted)}/
                {formatNumber(conversion.baseline.winning_games)})
              </p>

              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={conversion.unconverted_drilldown.expected_count === 0}
                  onClick={() => onDrilldown(conversion.unconverted_drilldown)}
                  className="px-2.5 py-1.5 rounded-[4px] border border-[#3B2626] bg-[#1F1717] hover:bg-[#2A1D1D] text-xs font-semibold text-[#E39A9A] disabled:opacity-45 disabled:cursor-not-allowed transition-colors tabular"
                >
                  {formatNumber(conversion.overall.unconverted)} slipped (
                  {formatNumber(conversion.overall.drawn)}D ·{" "}
                  {formatNumber(conversion.overall.lost)}L) →
                </button>
                <button
                  type="button"
                  disabled={conversion.converted_drilldown.expected_count === 0}
                  onClick={() => onDrilldown(conversion.converted_drilldown)}
                  className="px-2.5 py-1.5 rounded-[4px] border border-[#2A3A30] bg-[#161D18] hover:bg-[#1D2720] text-xs font-semibold text-[#8EC2A1] disabled:opacity-45 disabled:cursor-not-allowed transition-colors tabular"
                >
                  {formatNumber(conversion.overall.converted)} converted →
                </button>
              </div>
            </div>

            {/* Defensive Resilience */}
            <div>
              <div className="flex items-baseline justify-between gap-2 pb-2 border-b border-[#24211D]">
                <h3 className="text-xs font-bold uppercase tracking-[0.05em] text-[#9A948A]">
                  Defensive resilience
                </h3>
                <ComparisonDeltaText
                  comparison={defense.comparison}
                  higherIsBetter
                />
              </div>

              <div className="mt-3 flex items-baseline justify-between gap-3">
                <p className="text-[22px] font-bold tracking-[-0.025em] text-[#EFECE6] tabular">
                  {formatPct(defense.overall.rate_pct)}
                </p>
                <span className="text-xs text-[#8E887E] tabular">
                  {formatNumber(defense.overall.saved)} of{" "}
                  {formatNumber(defense.overall.worse_games)} saved
                </span>
              </div>

              <p className="mt-1 text-xs text-[#736D65] tabular">
                Recent {formatPct(defense.recent.rate_pct)} (
                {formatNumber(defense.recent.saved)}/
                {formatNumber(defense.recent.worse_games)}) · Prior{" "}
                {formatPct(defense.baseline.rate_pct)} (
                {formatNumber(defense.baseline.saved)}/
                {formatNumber(defense.baseline.worse_games)})
              </p>

              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={defense.saved_drilldown.expected_count === 0}
                  onClick={() => onDrilldown(defense.saved_drilldown)}
                  className="px-2.5 py-1.5 rounded-[4px] border border-[#2A3A30] bg-[#161D18] hover:bg-[#1D2720] text-xs font-semibold text-[#8EC2A1] disabled:opacity-45 disabled:cursor-not-allowed transition-colors tabular"
                >
                  {formatNumber(defense.overall.saved)} saved (
                  {formatNumber(defense.overall.won)}W ·{" "}
                  {formatNumber(defense.overall.drawn)}D) →
                </button>
                <button
                  type="button"
                  disabled={defense.lost_drilldown.expected_count === 0}
                  onClick={() => onDrilldown(defense.lost_drilldown)}
                  className="px-2.5 py-1.5 rounded-[4px] border border-[#2B2823] bg-[#191815] hover:bg-[#22201C] text-xs font-semibold text-[#BDB7AD] disabled:opacity-45 disabled:cursor-not-allowed transition-colors tabular"
                >
                  {formatNumber(defense.overall.lost)} lost →
                </button>
              </div>
            </div>
          </div>

          {/* Time Management & Time-Trouble Impact (FR-011) */}
          <div className="border-t border-[#24211D] pt-5">
            <div className="flex flex-wrap items-baseline justify-between gap-2 pb-2 border-b border-[#24211D]">
              <div className="flex flex-wrap items-baseline gap-2.5">
                <h3 className="text-xs font-bold uppercase tracking-[0.05em] text-[#9A948A]">
                  Time management &amp; time trouble
                </h3>
                {time_management.status !== "not_applicable" &&
                  time_management.overall.clocked_analyzed_games > 0 && (
                    <span className="text-xs tabular">
                      {time_management.overall.within_slice_status === "ok" &&
                      time_management.overall.penalty_error_rate_delta !== null ? (
                        <span
                          className={`font-semibold ${
                            time_management.overall.penalty_error_rate_delta >= 5
                              ? "text-[#CA6C6C]"
                              : time_management.overall.penalty_error_rate_delta < 0
                                ? "text-[#68A27E]"
                                : "text-[#9A948A]"
                          }`}
                        >
                          Low-clock penalty{" "}
                          {formatSignedDelta(
                            time_management.overall.penalty_error_rate_delta,
                            " pp"
                          )}
                        </span>
                      ) : (
                        <span className="text-[#736D65]">
                          Low-clock penalty: insufficient data
                        </span>
                      )}
                    </span>
                  )}
              </div>
              {time_management.status !== "not_applicable" &&
                time_management.drilldown.expected_count > 0 && (
                  <button
                    type="button"
                    onClick={() => onDrilldown(time_management.drilldown)}
                    className="text-xs font-semibold text-[#C89B54] hover:text-[#E2BD7C] tabular transition-colors"
                  >
                    Inspect{" "}
                    {formatNumber(time_management.drilldown.expected_count)}{" "}
                    time-trouble{" "}
                    {time_management.drilldown.expected_count === 1
                      ? "game"
                      : "games"}{" "}
                    →
                  </button>
                )}
            </div>

            {time_management.status === "not_applicable" ? (
              <p className="mt-3 text-xs text-[#8E887E]">
                {time_management.not_applicable_reason ||
                  "Time-trouble metrics apply to live time controls only."}
              </p>
            ) : time_management.overall.clocked_analyzed_games === 0 ? (
              <p className="mt-3 text-xs text-[#8E887E]">
                No live clocked analyzed games in this filter yet.
              </p>
            ) : (
              <div className="mt-3 grid grid-cols-1 md:grid-cols-3 divide-y md:divide-y-0 md:divide-x divide-[#24211D]">
                <div className="py-2.5 md:pr-5">
                  <span className="text-xs text-[#8E887E]">
                    Games entering time trouble
                  </span>
                  <p className="mt-1 text-[20px] font-bold text-[#EFECE6] tabular">
                    {formatPct(
                      time_management.overall.time_trouble_game_rate_pct
                    )}
                  </p>
                  <p className="mt-0.5 text-[11px] text-[#736D65] tabular">
                    {formatNumber(
                      time_management.overall.games_with_time_trouble
                    )}{" "}
                    of{" "}
                    {formatNumber(
                      time_management.overall.clocked_analyzed_games
                    )}{" "}
                    live games ·{" "}
                    <ComparisonDeltaText
                      comparison={time_management.game_rate_comparison}
                      higherIsBetter={false}
                    />
                  </p>
                </div>

                <div className="py-2.5 md:px-5">
                  <span className="text-xs text-[#8E887E]">
                    Low-clock moves (time trouble)
                  </span>
                  <p className="mt-1 text-[20px] font-bold text-[#EFECE6] tabular">
                    {formatPct(time_management.overall.tt_accuracy)}{" "}
                    <span className="text-xs font-semibold text-[#9A948A]">
                      acc
                    </span>
                  </p>
                  <p className="mt-0.5 text-[11px] text-[#736D65] tabular">
                    {time_management.overall.tt_error_rate_per_100 !== null
                      ? `${time_management.overall.tt_error_rate_per_100.toFixed(1)} blunders + mistakes / 100 moves`
                      : "—"}{" "}
                    · {formatNumber(time_management.overall.tt_moves)} moves in{" "}
                    {formatNumber(time_management.overall.tt_games)}{" "}
                    {time_management.overall.tt_games === 1 ? "game" : "games"}
                  </p>
                </div>

                <div className="py-2.5 md:pl-5">
                  <span className="text-xs text-[#8E887E]">
                    Normal-clock moves
                  </span>
                  <p className="mt-1 text-[20px] font-bold text-[#EFECE6] tabular">
                    {formatPct(time_management.overall.normal_accuracy)}{" "}
                    <span className="text-xs font-semibold text-[#9A948A]">
                      acc
                    </span>
                  </p>
                  <p className="mt-0.5 text-[11px] text-[#736D65] tabular">
                    {time_management.overall.normal_error_rate_per_100 !== null
                      ? `${time_management.overall.normal_error_rate_per_100.toFixed(1)} blunders + mistakes / 100 moves`
                      : "—"}{" "}
                    · {formatNumber(time_management.overall.normal_moves)} moves
                    in {formatNumber(time_management.overall.normal_games)}{" "}
                    {time_management.overall.normal_games === 1
                      ? "game"
                      : "games"}
                  </p>
                </div>
              </div>
            )}
          </div>
        </>
      )}
    </section>
  );
}
