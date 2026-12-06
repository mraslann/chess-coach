import type {
  ArchiveTrends,
  GameDrilldownDescriptor,
  MetricComparison,
  TerminationCategoryItem,
  TimeClass,
} from "../../api/types";
import {
  formatNumber,
  formatPct,
  formatSignedDelta,
  formatTimeClass,
} from "../../utils/format";
import { RatingTrajectoryChart } from "./RatingTrajectoryChart";

interface ArchiveTrendsSectionProps {
  archive: ArchiveTrends;
  showPoolSelector: boolean;
  onSelectPool: (timeClass: TimeClass) => void;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
}

function DeltaReadout({
  comparison,
  higherIsBetter = true,
  directional = true,
  suffix = " pp",
}: {
  comparison: MetricComparison;
  higherIsBetter?: boolean;
  directional?: boolean;
  suffix?: string;
}) {
  if (comparison.status === "not_applicable") {
    return <span className="text-xs text-[#736D65]">Not applicable</span>;
  }
  if (comparison.status !== "ok" || comparison.delta === null) {
    return (
      <span className="text-xs text-[#736D65] tabular">
        Insufficient data ({formatNumber(comparison.sample_recent)} vs.{" "}
        {formatNumber(comparison.sample_baseline)})
      </span>
    );
  }
  let colorClass = "text-[#9A948A]";
  if (directional) {
    const isGood = higherIsBetter ? comparison.delta > 0 : comparison.delta < 0;
    const isBad = higherIsBetter ? comparison.delta < 0 : comparison.delta > 0;
    colorClass = isGood
      ? "text-[#68A27E]"
      : isBad
        ? "text-[#CA6C6C]"
        : "text-[#9A948A]";
  }
  return (
    <span className={`text-xs font-semibold tabular ${colorClass}`}>
      {formatSignedDelta(comparison.delta, suffix)}
    </span>
  );
}

const DIRECTIONAL_LOSS_CATEGORIES = new Set(["timeout", "abandonment"]);

function TerminationColumn({
  title,
  totalOverall,
  items,
  isLossColumn,
  onDrilldown,
}: {
  title: string;
  totalOverall: number;
  items: TerminationCategoryItem[];
  isLossColumn: boolean;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
}) {
  const nonZero = items.filter((item) => item.count_overall > 0);

  return (
    <div className="min-w-0">
      <div className="flex items-baseline justify-between gap-2 pb-2 border-b border-[#24211D]">
        <h3 className="text-xs font-bold uppercase tracking-[0.05em] text-[#9A948A]">
          {title}
        </h3>
        <span className="text-xs text-[#736D65] tabular">
          {formatNumber(totalOverall)} total
        </span>
      </div>
      {nonZero.length === 0 ? (
        <p className="py-3 text-xs text-[#736D65]">None in this filter.</p>
      ) : (
        <div className="divide-y divide-[#1E1C18]">
          {nonZero.map((item) => {
            const isDirectional =
              isLossColumn && DIRECTIONAL_LOSS_CATEGORIES.has(item.category);
            return (
              <button
                key={item.category}
                type="button"
                onClick={() => onDrilldown(item.drilldown)}
                className="w-full py-2 px-1 -mx-1 rounded-[3px] flex items-center justify-between gap-2 text-left hover:bg-[#1A1916] transition-colors group"
              >
                <div className="min-w-0">
                  <span className="text-[13px] text-[#EFECE6] group-hover:text-[#C89B54] transition-colors">
                    {item.label}
                  </span>
                  <span className="ml-2 text-xs text-[#736D65] tabular">
                    {formatNumber(item.count_overall)}
                  </span>
                </div>
                <div className="flex items-baseline gap-2.5 shrink-0 tabular">
                  <span className="text-[13px] font-semibold text-[#D6D1C7]">
                    {formatPct(item.share.overall)}
                  </span>
                  {item.share.status === "ok" && item.share.delta !== null ? (
                    <DeltaReadout
                      comparison={item.share}
                      higherIsBetter={false}
                      directional={isDirectional}
                      suffix=" pp"
                    />
                  ) : (
                    <span className="text-[11px] text-[#736D65]">—</span>
                  )}
                </div>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

export function ArchiveTrendsSection({
  archive,
  showPoolSelector,
  onSelectPool,
  onDrilldown,
}: ArchiveTrendsSectionProps) {
  const { record, color_breakdown, time_control_breakdown, terminations } =
    archive;

  return (
    <div>
      {/* Editorial Record & Score Ledger Strip (zero KPI cards) */}
      <section
        aria-labelledby="overview-record-heading"
        className="py-5 border-b border-[#272420]"
      >
        <div className="flex items-baseline justify-between gap-3">
          <h2
            id="overview-record-heading"
            className="text-[15px] font-bold tracking-[-0.02em] text-[#EFECE6]"
          >
            Results &amp; score
          </h2>
          <DeltaReadout comparison={record.score_comparison} higherIsBetter />
        </div>

        <div className="mt-4 grid grid-cols-1 sm:grid-cols-3 divide-y sm:divide-y-0 sm:divide-x divide-[#24211D] border-t border-b border-[#24211D]">
          {/* Recent */}
          <div className="py-3.5 sm:pr-5">
            <div className="flex items-baseline justify-between gap-2">
              <span className="text-xs font-semibold text-[#C89B54]">
                Recent window
              </span>
              {record.recent.total > 0 && (
                <button
                  type="button"
                  onClick={() => onDrilldown(record.recent_drilldown)}
                  className="text-[11px] font-semibold text-[#8E887E] hover:text-[#EFECE6] tabular transition-colors"
                >
                  {formatNumber(record.recent.total)}{" "}
                  {record.recent.total === 1 ? "game" : "games"} →
                </button>
              )}
            </div>
            <p className="mt-1.5 text-[24px] font-bold tracking-[-0.03em] text-[#EFECE6] tabular">
              {formatPct(record.recent.score_pct)}
            </p>
            <p className="mt-0.5 text-xs text-[#8E887E] tabular">
              <span className="text-[#68A27E] font-semibold">
                {formatNumber(record.recent.wins)}W
              </span>{" "}
              · {formatNumber(record.recent.draws)}D ·{" "}
              <span className="text-[#CA6C6C] font-semibold">
                {formatNumber(record.recent.losses)}L
              </span>
            </p>
          </div>

          {/* Prior Baseline */}
          <div className="py-3.5 sm:px-5">
            <div className="flex items-baseline justify-between gap-2">
              <span className="text-xs font-semibold text-[#9A948A]">
                Prior baseline
              </span>
              <span className="text-[11px] text-[#68635B] tabular">
                {formatNumber(record.baseline.total)}{" "}
                {record.baseline.total === 1 ? "game" : "games"}
              </span>
            </div>
            <p className="mt-1.5 text-[24px] font-bold tracking-[-0.03em] text-[#D6D1C7] tabular">
              {formatPct(record.baseline.score_pct)}
            </p>
            <p className="mt-0.5 text-xs text-[#8E887E] tabular">
              <span className="text-[#68A27E]">
                {formatNumber(record.baseline.wins)}W
              </span>{" "}
              · {formatNumber(record.baseline.draws)}D ·{" "}
              <span className="text-[#CA6C6C]">
                {formatNumber(record.baseline.losses)}L
              </span>
            </p>
          </div>

          {/* Overall */}
          <div className="py-3.5 sm:pl-5">
            <div className="flex items-baseline justify-between gap-2">
              <span className="text-xs font-semibold text-[#9A948A]">
                Overall slice
              </span>
              {record.overall.total > 0 && (
                <button
                  type="button"
                  onClick={() => onDrilldown(record.overall_drilldown)}
                  className="text-[11px] font-semibold text-[#8E887E] hover:text-[#EFECE6] tabular transition-colors"
                >
                  {formatNumber(record.overall.total)}{" "}
                  {record.overall.total === 1 ? "game" : "games"} →
                </button>
              )}
            </div>
            <p className="mt-1.5 text-[24px] font-bold tracking-[-0.03em] text-[#D6D1C7] tabular">
              {formatPct(record.overall.score_pct)}
            </p>
            <p className="mt-0.5 text-xs text-[#8E887E] tabular">
              <span className="text-[#68A27E]">
                {formatNumber(record.overall.wins)}W
              </span>{" "}
              · {formatNumber(record.overall.draws)}D ·{" "}
              <span className="text-[#CA6C6C]">
                {formatNumber(record.overall.losses)}L
              </span>
            </p>
          </div>
        </div>

        {/* Quiet Color & Time-Control Breakdown */}
        {(color_breakdown.length > 1 || time_control_breakdown.length > 1) && (
          <div className="mt-4 grid grid-cols-1 md:grid-cols-2 gap-6">
            {color_breakdown.length > 1 && (
              <div>
                <h3 className="text-[11px] font-bold uppercase tracking-[0.05em] text-[#736D65] mb-1.5">
                  By color
                </h3>
                <div className="divide-y divide-[#1E1C18]">
                  {color_breakdown.map((item) => (
                    <button
                      key={item.color}
                      type="button"
                      disabled={item.overall.total === 0}
                      onClick={() => onDrilldown(item.drilldown)}
                      className="w-full py-2 px-1 -mx-1 rounded-[3px] flex items-center justify-between gap-3 text-left hover:bg-[#1A1916] disabled:opacity-50 disabled:hover:bg-transparent transition-colors"
                    >
                      <div className="flex items-center gap-2">
                        <span
                          aria-hidden="true"
                          className={`w-2.5 h-2.5 rounded-[2px] ${
                            item.color === "white"
                              ? "bg-[#EFECE6] border border-[#9E988E]"
                              : "bg-[#1E1C19] border border-[#524D45]"
                          }`}
                        />
                        <span className="text-[13px] font-semibold text-[#EFECE6]">
                          {item.color === "white" ? "White" : "Black"}
                        </span>
                        <span className="text-xs text-[#736D65] tabular">
                          {formatNumber(item.overall.total)}
                        </span>
                      </div>
                      <div className="flex items-baseline gap-3 tabular text-xs">
                        <span className="font-semibold text-[#EFECE6]">
                          {formatPct(item.overall.score_pct)}
                        </span>
                        <span className="text-[#8E887E]">
                          Recent {formatPct(item.recent.score_pct)}
                        </span>
                      </div>
                    </button>
                  ))}
                </div>
              </div>
            )}

            {time_control_breakdown.length > 1 && (
              <div>
                <h3 className="text-[11px] font-bold uppercase tracking-[0.05em] text-[#736D65] mb-1.5">
                  By time control
                </h3>
                <div className="divide-y divide-[#1E1C18]">
                  {time_control_breakdown.map((item) => (
                    <button
                      key={item.time_class}
                      type="button"
                      onClick={() => onDrilldown(item.drilldown)}
                      className="w-full py-2 px-1 -mx-1 rounded-[3px] flex items-center justify-between gap-3 text-left hover:bg-[#1A1916] transition-colors"
                    >
                      <div className="flex items-baseline gap-2">
                        <span className="text-[13px] font-semibold text-[#EFECE6]">
                          {formatTimeClass(item.time_class)}
                        </span>
                        <span className="text-xs text-[#736D65] tabular">
                          {formatNumber(item.overall.total)}
                        </span>
                      </div>
                      <div className="flex items-baseline gap-3 tabular text-xs">
                        <span className="font-semibold text-[#EFECE6]">
                          {formatPct(item.overall.score_pct)}
                        </span>
                        <span className="text-[#8E887E]">
                          Recent {formatPct(item.recent.score_pct)}
                        </span>
                      </div>
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </section>

      {/* Single-Pool Rating Trajectory */}
      <RatingTrajectoryChart
        trajectory={archive.rating_trajectory}
        showPoolSelector={showPoolSelector}
        onSelectPool={onSelectPool}
      />

      {/* Termination Profile */}
      <section
        aria-labelledby="overview-terminations-heading"
        className="py-5 border-b border-[#272420]"
      >
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2
            id="overview-terminations-heading"
            className="text-[15px] font-bold tracking-[-0.02em] text-[#EFECE6]"
          >
            How games end
          </h2>
          <span className="text-xs text-[#736D65] tabular">
            Draw rate {formatPct(terminations.draw_rate.overall)} overall ·{" "}
            Click any row to inspect games
          </span>
        </div>

        <div className="mt-4 grid grid-cols-1 md:grid-cols-3 gap-6">
          <TerminationColumn
            title="Wins"
            totalOverall={terminations.wins_total.overall}
            items={terminations.win_categories}
            isLossColumn={false}
            onDrilldown={onDrilldown}
          />
          <TerminationColumn
            title="Losses"
            totalOverall={terminations.losses_total.overall}
            items={terminations.loss_categories}
            isLossColumn
            onDrilldown={onDrilldown}
          />
          <TerminationColumn
            title="Draws"
            totalOverall={terminations.draws_total.overall}
            items={terminations.draw_categories}
            isLossColumn={false}
            onDrilldown={onDrilldown}
          />
        </div>
      </section>
    </div>
  );
}
