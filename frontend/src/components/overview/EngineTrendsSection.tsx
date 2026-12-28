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
import { CollapsibleSection } from "../CollapsibleSection";

interface EngineTrendsSectionProps {
  engine: EngineTrends;
  analysisStatus: AnalysisStatus | null;
  analysisBusy: boolean;
  analysisError: string | null;
  onAnalyzeLatest50: () => Promise<void>;
  onResumeAnalysis: () => Promise<void>;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
}

function clampPct(value: number | null): number {
  if (value === null || !Number.isFinite(value)) return 0;
  return Math.max(0, Math.min(100, value));
}

function GuardedDelta({
  comparison,
  higherIsBetter = true,
  suffix = "%",
  decimals = 1,
  neutralThreshold = 0,
  insufficientText = "Insufficient data",
}: {
  comparison: MetricComparison;
  higherIsBetter?: boolean;
  suffix?: string;
  decimals?: number;
  neutralThreshold?: number;
  insufficientText?: string;
}) {
  if (comparison.status === "not_applicable") {
    return <span className="text-[12px] text-[#78726A]">Not applicable</span>;
  }
  if (comparison.status !== "ok" || comparison.delta === null) {
    return (
      <span className="text-[12px] text-[#78726A] tabular">
        {insufficientText}
      </span>
    );
  }
  const absDelta = Math.abs(comparison.delta);
  let colorClass = "text-[#8E887E]";
  if (absDelta >= neutralThreshold) {
    const isGood = higherIsBetter
      ? comparison.delta > 0
      : comparison.delta < 0;
    const isBad = higherIsBetter ? comparison.delta < 0 : comparison.delta > 0;
    colorClass = isGood
      ? "text-[#68A27E]"
      : isBad
        ? "text-[#CA6C6C]"
        : "text-[#8E887E]";
  }

  return (
    <span className={`text-[12.5px] font-medium tabular ${colorClass}`}>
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
    : Math.max(
        0,
        coverage.total_matching_games - coverage.analyzed_matching_games
      );
  const backgroundPaused = analysisStatus?.background_paused ?? false;
  const activeQueueCount =
    (analysisStatus?.queued_games ?? 0) + (analysisStatus?.running_games ?? 0);

  const hasAnyAnalyzed = coverage.analyzed_matching_games > 0;

  const phaseRows = [
    {
      key: "overall",
      label: "Overall",
      comparison: overall_accuracy,
      drilldown: overall_accuracy_drilldown,
      isOverall: true,
    },
    {
      key: "opening",
      label: "Opening",
      comparison: phases.opening.accuracy,
      drilldown: phases.opening.drilldown,
      isOverall: false,
    },
    {
      key: "middlegame",
      label: "Middlegame",
      comparison: phases.middlegame.accuracy,
      drilldown: phases.middlegame.drilldown,
      isOverall: false,
    },
    {
      key: "endgame",
      label: "Endgame",
      comparison: phases.endgame.accuracy,
      drilldown: phases.endgame.drilldown,
      isOverall: false,
    },
  ] as const;

  const anyPhaseComparisonEligible = phaseRows.some(
    (row) =>
      row.comparison.status === "ok" &&
      row.comparison.recent !== null &&
      row.comparison.baseline !== null
  );

  const conversionWonPct =
    conversion.overall.winning_games > 0
      ? (conversion.overall.converted / conversion.overall.winning_games) * 100
      : 0;
  const conversionSlippedPct =
    conversion.overall.winning_games > 0
      ? (conversion.overall.unconverted / conversion.overall.winning_games) *
        100
      : 0;

  const defenseSavedPct =
    defense.overall.worse_games > 0
      ? (defense.overall.saved / defense.overall.worse_games) * 100
      : 0;
  const defenseLostPct =
    defense.overall.worse_games > 0
      ? (defense.overall.lost / defense.overall.worse_games) * 100
      : 0;

  const ttPenaltyEligible =
    time_management.overall.within_slice_status === "ok" &&
    time_management.overall.penalty_error_rate_delta !== null;
  const hasSignificantTtPenalty =
    ttPenaltyEligible &&
    (time_management.overall.penalty_error_rate_delta ?? 0) >= 5.0;

  return (
    <section aria-labelledby="overview-engine-heading" className="pt-7">
      {/* Chapter Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 mb-6">
        <div>
          <h2
            id="overview-engine-heading"
            className="text-[16px] font-semibold text-[#EFECE6]"
          >
            Engine analysis
          </h2>
          <p className="text-[13px] text-[#8E887E] mt-0.5 tabular">
            {formatNumber(coverage.analyzed_matching_games)} of{" "}
            {formatNumber(coverage.total_matching_games)} matching games
            analyzed ({formatNumber(coverage.recent_analyzed_games)} recent,{" "}
            {formatNumber(coverage.baseline_analyzed_games)} prior)
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {backgroundPaused && (
            <button
              type="button"
              disabled={analysisBusy}
              onClick={() => {
                void onResumeAnalysis();
              }}
              className="px-3 py-1.5 rounded-[5px] border border-[#2C2924] text-[13px] text-[#D5D0C7] hover:border-[#443F37] hover:text-[#EFECE6] disabled:opacity-45 transition-colors"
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
            className="px-3.5 py-1.5 rounded-[5px] border border-[#C89B54]/45 bg-[#C89B54]/10 hover:bg-[#C89B54]/18 text-[13px] font-medium text-[#EFECE6] disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
          >
            Analyze latest 50
          </button>
        </div>
      </div>

      {/* Inline error feedback for Analyze latest 50 / Resume analysis */}
      {analysisError && (
        <div
          role="alert"
          className="mb-6 px-3.5 py-2.5 bg-[#181614] border border-[#2F2724] rounded-[5px] text-xs text-[#CA6C6C]"
        >
          {analysisError}
        </div>
      )}

      {/* Honest Low/Partial Coverage Notice Panel */}
      {!coverage.has_sufficient_comparison_coverage && (
        <div className="border border-[#272420] bg-[#161513] rounded-[6px] p-6 mb-8">
          <p className="text-[14.5px] font-medium text-[#EFECE6]">
            {coverage.analyzed_matching_games === 0
              ? "No analyzed games in this filter yet."
              : "More analyzed games are needed to compare recent engine trends against your prior baseline."}
          </p>
          <p className="text-[13px] text-[#8E887E] mt-1.5 max-w-[68ch] leading-relaxed tabular">
            Engine comparisons require at least 10 analyzed games in both your
            recent window and prior baseline. Right now{" "}
            {formatNumber(coverage.eligible_player_move_games_recent)} recent{" "}
            {coverage.eligible_player_move_games_recent === 1
              ? "game"
              : "games"}{" "}
            and {formatNumber(coverage.eligible_player_move_games_baseline)}{" "}
            prior{" "}
            {coverage.eligible_player_move_games_baseline === 1
              ? "game"
              : "games"}{" "}
            are analyzed. Use{" "}
            <span className="text-[#EFECE6]">Analyze latest 50</span> above to
            run local Stockfish on your newest 50 games — accuracy, phase
            breakdowns, conversion, and time-trouble stats will appear here
            automatically as games finish.
            {activeQueueCount > 0 &&
              ` ${formatNumber(activeQueueCount)} ${activeQueueCount === 1 ? "game is" : "games are"} currently queued or analyzing.`}
            {backgroundPaused && " Background analysis is currently paused."}
          </p>
        </div>
      )}

      {hasAnyAnalyzed && (
        <div>
          {/* Row A: Accuracy by Phase (Visual Bars with Prior Baseline Tick) + Move Errors Table */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 pb-9 border-b border-[#23201C]">
            {/* Left 6 cols: Accuracy by phase */}
            <div className="lg:col-span-6 min-w-0">
              <div className="flex flex-wrap items-baseline justify-between gap-2 mb-4">
                <h3 className="text-[14px] font-semibold text-[#D5D0C7]">
                  Accuracy by phase
                </h3>
                {anyPhaseComparisonEligible ? (
                  <span className="text-[12px] text-[#78726A] flex items-center gap-3">
                    <span className="inline-flex items-center gap-1.5">
                      <span
                        aria-hidden="true"
                        className="w-3 h-[4px] bg-[#EFECE6]/80 inline-block rounded-full"
                      />
                      Recent
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span
                        aria-hidden="true"
                        className="w-[2px] h-3 bg-[#C89B54] inline-block"
                      />
                      Prior
                    </span>
                  </span>
                ) : (
                  <span className="text-[12px] text-[#78726A]">
                    Overall analyzed slice
                  </span>
                )}
              </div>

              <div className="space-y-4">
                {phaseRows.map((row) => {
                  const cmp = row.comparison;
                  const isComparable =
                    cmp.status === "ok" &&
                    cmp.recent !== null &&
                    cmp.baseline !== null &&
                    cmp.delta !== null;

                  const barValue = isComparable ? cmp.recent : cmp.overall;
                  const barWidth = clampPct(barValue);
                  const priorTickLeft = isComparable
                    ? clampPct(cmp.baseline)
                    : null;

                  let barFillClass = "bg-[#D5D0C7]/70";
                  if (row.isOverall) {
                    barFillClass = "bg-[#EFECE6]/80";
                  } else if (isComparable && cmp.delta !== null) {
                    if (cmp.delta >= 2.0) {
                      barFillClass = "bg-[#68A27E]/80";
                    } else if (cmp.delta <= -2.0) {
                      barFillClass = "bg-[#CA6C6C]/80";
                    }
                  }

                  const deltaColorClass =
                    !isComparable || cmp.delta === null
                      ? "text-[#78726A]"
                      : cmp.delta > 0
                        ? "text-[#68A27E]"
                        : cmp.delta < 0
                          ? "text-[#CA6C6C]"
                          : "text-[#8E887E]";

                  return (
                    <button
                      key={row.key}
                      type="button"
                      disabled={row.drilldown.expected_count === 0}
                      onClick={() => onDrilldown(row.drilldown)}
                      className="w-full text-left group disabled:opacity-55 disabled:cursor-default"
                    >
                      <div className="flex flex-wrap items-baseline justify-between gap-2 text-[13.5px] mb-1.5">
                        <span
                          className={
                            row.isOverall
                              ? "text-[#EFECE6] font-medium"
                              : "text-[#D5D0C7] group-hover:text-[#EFECE6] transition-colors"
                          }
                        >
                          {row.label}
                          <span className="text-[12px] text-[#78726A] font-normal ml-1.5 tabular">
                            {formatNumber(cmp.sample_overall)}{" "}
                            {cmp.sample_overall === 1 ? "game" : "games"}
                          </span>
                        </span>

                        <span className="tabular">
                          {isComparable ? (
                            <>
                              <strong className="text-[#EFECE6] font-semibold">
                                {formatPct(cmp.recent)}
                              </strong>
                              <span className="text-[#78726A] text-[12px] ml-1.5">
                                vs {formatPct(cmp.baseline)}
                              </span>
                              <span
                                className={`text-[12.5px] font-medium ml-2 ${deltaColorClass}`}
                              >
                                {formatSignedDelta(cmp.delta, "%")}
                              </span>
                            </>
                          ) : (
                            <>
                              <strong className="text-[#EFECE6] font-medium">
                                {formatPct(cmp.overall)}
                              </strong>
                              <span className="text-[#78726A] text-[12px] ml-2">
                                Insufficient data
                              </span>
                            </>
                          )}
                        </span>
                      </div>

                      <div className="relative h-[6px] bg-[#1E1C19] rounded-full">
                        <div
                          className={`h-full rounded-full ${barFillClass}`}
                          style={{ width: `${barWidth}%` }}
                        />
                        {priorTickLeft !== null && (
                          <div
                            className="absolute top-[-3px] bottom-[-3px] w-[2px] bg-[#C89B54]"
                            style={{ left: `${priorTickLeft}%` }}
                            title={`Prior baseline: ${formatPct(cmp.baseline)}`}
                          />
                        )}
                      </div>
                    </button>
                  );
                })}
              </div>

              <div className="mt-5 pt-3.5 border-t border-[#1E1C19] flex flex-wrap items-baseline justify-between gap-2 text-[13px] tabular">
                <span className="text-[#8E887E]">
                  Average pawn loss per move
                </span>
                <span>
                  {player_acpl.status === "ok" &&
                  player_acpl.recent !== null &&
                  player_acpl.baseline !== null ? (
                    <>
                      <strong className="text-[#EFECE6] font-medium">
                        {(player_acpl.recent / 100).toFixed(2)} pawns
                      </strong>{" "}
                      <span className="text-[#78726A]">
                        vs {(player_acpl.baseline / 100).toFixed(2)} prior
                      </span>{" "}
                      <span className="ml-2">
                        <GuardedDelta
                          comparison={{
                            ...player_acpl,
                            delta:
                              player_acpl.delta !== null
                                ? player_acpl.delta / 100
                                : null,
                          }}
                          higherIsBetter={false}
                          suffix=""
                          decimals={2}
                        />
                      </span>
                    </>
                  ) : (
                    <>
                      <strong className="text-[#EFECE6] font-medium">
                        {player_acpl.overall !== null
                          ? `${(player_acpl.overall / 100).toFixed(2)} pawns`
                          : "—"}
                      </strong>
                      <span className="text-[#78726A] text-[12px] ml-2">
                        Insufficient data
                      </span>
                    </>
                  )}
                </span>
              </div>
            </div>

            {/* Right 6 cols: Move errors (Clean Table — ZERO colored dots!) */}
            <div className="lg:col-span-6 lg:pl-8 lg:border-l lg:border-[#23201C] min-w-0">
              <div className="flex flex-wrap items-baseline justify-between gap-2 mb-4">
                <h3 className="text-[14px] font-semibold text-[#D5D0C7]">
                  Move errors
                </h3>
                <button
                  type="button"
                  disabled={errors.drilldown.expected_count === 0}
                  onClick={() => onDrilldown(errors.drilldown)}
                  className="text-[12px] text-[#78726A] hover:text-[#EFECE6] disabled:hover:text-[#78726A] transition-colors tabular"
                >
                  {formatNumber(errors.total_player_moves_overall)} moves across{" "}
                  {formatNumber(errors.drilldown.expected_count)}{" "}
                  {errors.drilldown.expected_count === 1 ? "game" : "games"}
                </button>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="text-[12px] text-[#78726A] border-b border-[#23201C]">
                      <th className="py-2 font-normal pr-3">Category</th>
                      <th className="py-2 font-normal text-right pr-4 sm:pr-5">
                        Per game
                      </th>
                      <th className="py-2 font-normal text-right pr-4 sm:pr-5">
                        Per 100
                        <span className="hidden sm:inline"> moves</span>
                      </th>
                      <th className="py-2 font-normal text-right">
                        Recent change
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#1D1B18] text-[13.5px] tabular">
                    {(
                      [
                        [
                          "Blunders",
                          true,
                          errors.blunders_per_game,
                          errors.blunders_per_100,
                        ],
                        [
                          "Mistakes",
                          false,
                          errors.mistakes_per_game,
                          errors.mistakes_per_100,
                        ],
                        [
                          "Inaccuracies",
                          false,
                          errors.inaccuracies_per_game,
                          errors.inaccuracies_per_100,
                        ],
                        [
                          "Missed opportunities",
                          false,
                          errors.missed_opportunities_per_game,
                          errors.missed_opportunities_per_100,
                        ],
                      ] as const
                    ).map(([label, emphasize, perGame, per100]) => (
                      <tr key={label}>
                        <td
                          className={`py-3 pr-3 ${
                            emphasize
                              ? "text-[#EFECE6] font-medium"
                              : "text-[#D5D0C7]"
                          }`}
                        >
                          {label}
                        </td>
                        <td className="py-3 text-right pr-4 sm:pr-5 text-[#9A948A]">
                          {perGame.overall !== null
                            ? perGame.overall.toFixed(2)
                            : "—"}
                        </td>
                        <td
                          className={`py-3 text-right pr-4 sm:pr-5 ${
                            emphasize
                              ? "text-[#EFECE6] font-medium"
                              : "text-[#EFECE6]"
                          }`}
                        >
                          {per100.overall !== null
                            ? per100.overall.toFixed(1)
                            : "—"}
                        </td>
                        <td className="py-3 text-right whitespace-nowrap">
                          <GuardedDelta
                            comparison={per100}
                            higherIsBetter={false}
                            suffix=""
                            neutralThreshold={1.0}
                            insufficientText="—"
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          {/* Row B: Secondary Coaching Diagnostics tucked into one clean disclosure */}
          <CollapsibleSection
            title="Conversion, defense & time trouble"
            summary={`Conversion ${formatPct(conversion.overall.rate_pct)} · Defense ${formatPct(defense.overall.rate_pct)}${
              time_management.status !== "not_applicable" &&
              time_management.overall.clocked_analyzed_games > 0
                ? ` · Time trouble ${formatPct(time_management.overall.time_trouble_game_rate_pct)}`
                : ""
            }`}
            defaultOpen={false}
          >
            <div className="grid grid-cols-1 md:grid-cols-3 gap-8 pt-2">
            {/* Winning Conversion */}
            <div className="space-y-3 min-w-0">
              <div className="flex items-baseline justify-between gap-2">
                <h3 className="text-[14px] font-semibold text-[#D5D0C7]">
                  Winning conversion
                </h3>
                <GuardedDelta
                  comparison={conversion.comparison}
                  higherIsBetter
                />
              </div>

              <div className="flex flex-wrap items-baseline gap-2.5 tabular">
                <span className="text-[28px] font-semibold text-[#EFECE6] tracking-[-0.02em] leading-none">
                  {formatPct(conversion.overall.rate_pct)}
                </span>
                <span className="text-[13px] text-[#8E887E]">
                  {formatNumber(conversion.overall.converted)} of{" "}
                  {formatNumber(conversion.overall.winning_games)} won
                </span>
              </div>

              <div className="h-[6px] rounded-full overflow-hidden flex bg-[#23201C]">
                {conversionWonPct > 0 && (
                  <div
                    className="bg-[#68A27E]/85"
                    style={{ width: `${conversionWonPct}%` }}
                  />
                )}
                {conversionSlippedPct > 0 && (
                  <div
                    className="bg-[#CA6C6C]/85"
                    style={{ width: `${conversionSlippedPct}%` }}
                  />
                )}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 text-[12.5px] pt-0.5 tabular">
                <button
                  type="button"
                  disabled={conversion.unconverted_drilldown.expected_count === 0}
                  onClick={() => onDrilldown(conversion.unconverted_drilldown)}
                  className="text-[#CA6C6C] hover:underline disabled:opacity-45 disabled:no-underline disabled:cursor-default"
                >
                  {formatNumber(conversion.overall.unconverted)} slipped (
                  {formatNumber(conversion.overall.drawn)}D,{" "}
                  {formatNumber(conversion.overall.lost)}L)
                </button>
                <button
                  type="button"
                  disabled={conversion.converted_drilldown.expected_count === 0}
                  onClick={() => onDrilldown(conversion.converted_drilldown)}
                  className="text-[#9A948A] hover:text-[#EFECE6] disabled:opacity-45 disabled:hover:text-[#9A948A] disabled:cursor-default transition-colors"
                >
                  {formatNumber(conversion.overall.converted)} converted
                </button>
              </div>
            </div>

            {/* Defensive Resilience */}
            <div className="md:pl-8 md:border-l md:border-[#23201C] space-y-3 min-w-0">
              <div className="flex items-baseline justify-between gap-2">
                <h3 className="text-[14px] font-semibold text-[#D5D0C7]">
                  Defensive resilience
                </h3>
                <GuardedDelta comparison={defense.comparison} higherIsBetter />
              </div>

              <div className="flex flex-wrap items-baseline gap-2.5 tabular">
                <span className="text-[28px] font-semibold text-[#EFECE6] tracking-[-0.02em] leading-none">
                  {formatPct(defense.overall.rate_pct)}
                </span>
                <span className="text-[13px] text-[#8E887E]">
                  {formatNumber(defense.overall.saved)} of{" "}
                  {formatNumber(defense.overall.worse_games)} saved
                </span>
              </div>

              <div className="h-[6px] rounded-full overflow-hidden flex bg-[#23201C]">
                {defenseSavedPct > 0 && (
                  <div
                    className="bg-[#C89B54]/85"
                    style={{ width: `${defenseSavedPct}%` }}
                  />
                )}
                {defenseLostPct > 0 && (
                  <div
                    className="bg-[#403C36]"
                    style={{ width: `${defenseLostPct}%` }}
                  />
                )}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 text-[12.5px] pt-0.5 tabular">
                <button
                  type="button"
                  disabled={defense.saved_drilldown.expected_count === 0}
                  onClick={() => onDrilldown(defense.saved_drilldown)}
                  className="text-[#C89B54] hover:underline disabled:opacity-45 disabled:no-underline disabled:cursor-default"
                >
                  {formatNumber(defense.overall.saved)} saved (
                  {formatNumber(defense.overall.won)}W,{" "}
                  {formatNumber(defense.overall.drawn)}D)
                </button>
                <button
                  type="button"
                  disabled={defense.lost_drilldown.expected_count === 0}
                  onClick={() => onDrilldown(defense.lost_drilldown)}
                  className="text-[#9A948A] hover:text-[#EFECE6] disabled:opacity-45 disabled:hover:text-[#9A948A] disabled:cursor-default transition-colors"
                >
                  {formatNumber(defense.overall.lost)} lost
                </button>
              </div>
            </div>

            {/* Time Trouble */}
            <div className="md:pl-8 md:border-l md:border-[#23201C] space-y-3 min-w-0">
              <div className="flex items-baseline justify-between gap-2">
                <h3 className="text-[14px] font-semibold text-[#D5D0C7]">
                  Time trouble
                </h3>
                {time_management.status !== "not_applicable" &&
                  time_management.drilldown.expected_count > 0 && (
                    <button
                      type="button"
                      onClick={() => onDrilldown(time_management.drilldown)}
                      className="text-[12.5px] text-[#C89B54] hover:underline tabular"
                    >
                      {formatNumber(time_management.drilldown.expected_count)}{" "}
                      {time_management.drilldown.expected_count === 1
                        ? "game"
                        : "games"}
                    </button>
                  )}
              </div>

              {time_management.status === "not_applicable" ? (
                <p className="text-[13px] text-[#8E887E] leading-relaxed">
                  {time_management.not_applicable_reason ||
                    "Time-trouble metrics apply to live time controls only."}
                </p>
              ) : time_management.overall.clocked_analyzed_games === 0 ? (
                <p className="text-[13px] text-[#8E887E] leading-relaxed">
                  No live clocked analyzed games in this filter yet.
                </p>
              ) : (
                <div className="space-y-3 pt-0.5 text-[13px] tabular">
                  <div className="flex flex-wrap items-baseline justify-between gap-2 text-[12.5px] pb-2 border-b border-[#1E1C19]">
                    <span className="text-[#9A948A]">
                      <strong className="text-[#EFECE6] font-medium">
                        {formatPct(
                          time_management.overall.time_trouble_game_rate_pct
                        )}
                      </strong>{" "}
                      of{" "}
                      {formatNumber(
                        time_management.overall.clocked_analyzed_games
                      )}{" "}
                      live{" "}
                      {time_management.overall.clocked_analyzed_games === 1
                        ? "game"
                        : "games"}
                    </span>
                    <GuardedDelta
                      comparison={time_management.game_rate_comparison}
                      higherIsBetter={false}
                    />
                  </div>

                  <div>
                    <div className="flex items-baseline justify-between gap-2 mb-1">
                      <span className="text-[#C7C1B8]">
                        Low clock{" "}
                        <span className="text-[#78726A] text-[12px]">
                          ({formatNumber(time_management.overall.tt_moves)}{" "}
                          moves)
                        </span>
                      </span>
                      <span
                        className={`font-medium ${
                          hasSignificantTtPenalty
                            ? "text-[#CA6C6C]"
                            : "text-[#EFECE6]"
                        }`}
                      >
                        {time_management.overall.tt_accuracy !== null
                          ? `${formatPct(time_management.overall.tt_accuracy)} acc`
                          : "—"}
                      </span>
                    </div>
                    <div className="h-[5px] bg-[#1E1C19] rounded-full overflow-hidden">
                      <div
                        className={`h-full ${
                          hasSignificantTtPenalty
                            ? "bg-[#CA6C6C]/80"
                            : "bg-[#D5D0C7]/70"
                        }`}
                        style={{
                          width: `${clampPct(time_management.overall.tt_accuracy)}%`,
                        }}
                      />
                    </div>
                    <div className="text-[12px] text-[#78726A] mt-1">
                      {time_management.overall.tt_error_rate_per_100 !== null
                        ? `${time_management.overall.tt_error_rate_per_100.toFixed(1)} blunders + mistakes per 100 moves`
                        : "Insufficient low-clock moves"}
                    </div>
                  </div>

                  <div>
                    <div className="flex items-baseline justify-between gap-2 mb-1">
                      <span className="text-[#C7C1B8]">
                        Normal clock{" "}
                        <span className="text-[#78726A] text-[12px]">
                          ({formatNumber(time_management.overall.normal_moves)}{" "}
                          moves)
                        </span>
                      </span>
                      <span className="text-[#EFECE6] font-medium">
                        {time_management.overall.normal_accuracy !== null
                          ? `${formatPct(time_management.overall.normal_accuracy)} acc`
                          : "—"}
                      </span>
                    </div>
                    <div className="h-[5px] bg-[#1E1C19] rounded-full overflow-hidden">
                      <div
                        className="h-full bg-[#D5D0C7]/75"
                        style={{
                          width: `${clampPct(time_management.overall.normal_accuracy)}%`,
                        }}
                      />
                    </div>
                    <div className="text-[12px] text-[#78726A] mt-1">
                      {time_management.overall.normal_error_rate_per_100 !==
                      null
                        ? `${time_management.overall.normal_error_rate_per_100.toFixed(1)} blunders + mistakes per 100 moves`
                        : "—"}
                    </div>
                  </div>

                  {!ttPenaltyEligible && (
                    <p className="text-[12px] text-[#78726A]">
                      Low-clock penalty comparison needs more time-trouble moves.
                    </p>
                  )}
                </div>
              )}
            </div>
          </div>
          </CollapsibleSection>
        </div>
      )}
    </section>
  );
}
