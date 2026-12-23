import { memo, useId, useMemo, useState } from "react";
import type {
  ArchiveRecordSummary,
  ColorBreakdownItem,
  GameDrilldownDescriptor,
  OverviewWindowType,
  RatingTrajectory,
  TimeClass,
  TimeControlBreakdownItem,
} from "../../api/types";
import {
  formatLocalDate,
  formatNumber,
  formatPct,
  formatPlatformLabel,
  formatShortLocalDate,
  formatSignedDelta,
  formatTimeClass,
} from "../../utils/format";

interface RatingTrajectoryChartProps {
  trajectory: RatingTrajectory;
  record: ArchiveRecordSummary;
  colorBreakdown: ColorBreakdownItem[];
  timeControlBreakdown: TimeControlBreakdownItem[];
  windowType: OverviewWindowType;
  showPoolSelector: boolean;
  showPlatformLabel?: boolean;
  onSelectPool: (timeClass: TimeClass) => void;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
}

const CHART_WIDTH = 740;
const CHART_HEIGHT = 215;
const PAD_LEFT = 44;
const PAD_RIGHT = 14;
const PAD_TOP = 16;
const PAD_BOTTOM = 26;
const PLOT_W = CHART_WIDTH - PAD_LEFT - PAD_RIGHT;
const PLOT_H = CHART_HEIGHT - PAD_TOP - PAD_BOTTOM;

function formatSignedRatingChange(change: number | null): {
  text: string;
  colorClass: string;
} {
  if (change === null) {
    return { text: "—", colorClass: "text-[#736D65]" };
  }
  if (change > 0) {
    return { text: `+${formatNumber(change)}`, colorClass: "text-[#68A27E]" };
  }
  if (change < 0) {
    return {
      text: `−${formatNumber(Math.abs(change))}`,
      colorClass: "text-[#CA6C6C]",
    };
  }
  return { text: "0", colorClass: "text-[#9A948A]" };
}

function getWindowShortTag(windowType: OverviewWindowType): string {
  switch (windowType) {
    case "last_30_games":
      return "Last 30";
    case "last_50_games":
      return "Last 50";
    case "last_30_days":
      return "Last 30d";
    case "last_90_days":
      return "Last 90d";
  }
}

function getWindowPhrase(windowType: OverviewWindowType): string {
  switch (windowType) {
    case "last_30_games":
      return "last 30 games";
    case "last_50_games":
      return "last 50 games";
    case "last_30_days":
      return "last 30 days";
    case "last_90_days":
      return "last 90 days";
  }
}

function formatAxisDate(iso: string, includeYear: boolean): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return formatShortLocalDate(iso);
  }
  if (!includeYear) {
    return formatShortLocalDate(iso);
  }
  const month = date.toLocaleDateString(undefined, { month: "short" });
  const shortYear = String(date.getFullYear()).slice(-2);
  return `${month} '${shortYear}`;
}

export const RatingTrajectoryChart = memo(function RatingTrajectoryChart({
  trajectory,
  record,
  colorBreakdown,
  timeControlBreakdown,
  windowType,
  showPoolSelector,
  showPlatformLabel = false,
  onSelectPool,
  onDrilldown,
}: RatingTrajectoryChartProps) {
  const [hoveredIndex, setHoveredIndex] = useState<number | null>(null);
  const [splitMode, setSplitMode] = useState<"color" | "speed">("color");
  const titleId = useId();

  const canToggleSplit =
    colorBreakdown.length > 1 && timeControlBreakdown.length > 1;
  const effectiveSplit: "color" | "speed" | "baseline" =
    colorBreakdown.length > 1 && (!canToggleSplit || splitMode === "color")
      ? "color"
      : timeControlBreakdown.length > 1
        ? "speed"
        : "baseline";

  const points = trajectory.points;
  const activePoolLabel = trajectory.active_time_class
    ? formatTimeClass(trajectory.active_time_class)
    : "Rating";

  const { coords, yTicks, xLabels, boundaryX } = useMemo(() => {
    if (points.length === 0) {
      return {
        coords: [] as { x: number; y: number }[],
        yTicks: [] as { y: number; label: string }[],
        xLabels: [] as {
          x: number;
          label: string;
          align: "start" | "middle" | "end";
        }[],
        boundaryX: null as number | null,
      };
    }

    const ratings = points.map((p) => p.rating);
    const minVal = Math.min(...ratings);
    const maxVal = Math.max(...ratings);
    const rawSpan = maxVal - minVal;
    const pad = rawSpan < 20 ? 15 : Math.max(12, Math.round(rawSpan * 0.14));
    const yMin = Math.max(0, Math.floor((minVal - pad) / 10) * 10);
    const yMax = Math.ceil((maxVal + pad) / 10) * 10;
    const ySpan = Math.max(10, yMax - yMin);

    const xFor = (idx: number) => {
      if (points.length === 1) {
        return PAD_LEFT + PLOT_W / 2;
      }
      return PAD_LEFT + (idx / (points.length - 1)) * PLOT_W;
    };
    const yFor = (val: number) =>
      PAD_TOP + PLOT_H - ((val - yMin) / ySpan) * PLOT_H;

    const computedCoords = points.map((p, idx) => ({
      x: xFor(idx),
      y: yFor(p.rating),
    }));

    const tickValues = [yMin, Math.round((yMin + yMax) / 2), yMax];
    const computedYTicks = tickValues.map((val) => ({
      y: yFor(val),
      label: formatNumber(val),
    }));

    const firstDate = new Date(points[0].played_at);
    const lastDate = new Date(points[points.length - 1].played_at);
    const spansYears =
      !Number.isNaN(firstDate.getTime()) &&
      !Number.isNaN(lastDate.getTime()) &&
      firstDate.getFullYear() !== lastDate.getFullYear();

    const computedXLabels: {
      x: number;
      label: string;
      align: "start" | "middle" | "end";
    }[] = [];
    if (points.length === 1) {
      computedXLabels.push({
        x: computedCoords[0].x,
        label: formatAxisDate(points[0].played_at, spansYears),
        align: "middle",
      });
    } else {
      computedXLabels.push({
        x: computedCoords[0].x,
        label: formatAxisDate(points[0].played_at, spansYears),
        align: "start",
      });
      if (points.length >= 5) {
        const midIdx = Math.floor(points.length / 2);
        computedXLabels.push({
          x: computedCoords[midIdx].x,
          label: formatAxisDate(points[midIdx].played_at, spansYears),
          align: "middle",
        });
      }
      computedXLabels.push({
        x: computedCoords[points.length - 1].x,
        label: formatAxisDate(points[points.length - 1].played_at, spansYears),
        align: "end",
      });
    }

    let computedBoundaryX: number | null = null;
    if (
      trajectory.recent_boundary_index !== null &&
      trajectory.recent_boundary_index > 0 &&
      trajectory.recent_boundary_index < points.length
    ) {
      const prevX = computedCoords[trajectory.recent_boundary_index - 1].x;
      const currX = computedCoords[trajectory.recent_boundary_index].x;
      computedBoundaryX = (prevX + currX) / 2;
    }

    return {
      coords: computedCoords,
      yTicks: computedYTicks,
      xLabels: computedXLabels,
      boundaryX: computedBoundaryX,
    };
  }, [points, trajectory.recent_boundary_index]);

  const pathData = useMemo(() => {
    if (coords.length === 0) return "";
    return coords
      .map(
        (c, idx) => `${idx === 0 ? "M" : "L"}${c.x.toFixed(1)},${c.y.toFixed(1)}`
      )
      .join(" ");
  }, [coords]);

  const netChange = formatSignedRatingChange(trajectory.recent_net_change);
  const activeHoverIdx =
    hoveredIndex !== null && hoveredIndex < points.length ? hoveredIndex : null;
  const activePoint = activeHoverIdx !== null ? points[activeHoverIdx] : null;
  const activeCoord =
    activeHoverIdx !== null
      ? coords[activeHoverIdx]
      : coords.length > 0
        ? coords[coords.length - 1]
        : null;

  // Score strip proportions (recent if available, else overall)
  const displaySplit =
    record.recent.total > 0 ? record.recent : record.overall;
  const displaySplitTotal = Math.max(1, displaySplit.total);
  const winPct = (displaySplit.wins / displaySplitTotal) * 100;
  const drawPct = (displaySplit.draws / displaySplitTotal) * 100;
  const lossPct = (displaySplit.losses / displaySplitTotal) * 100;

  const scoreComparison = record.score_comparison;
  const hasVerifiedScoreDelta =
    scoreComparison.status === "ok" && scoreComparison.delta !== null;
  const scoreDeltaColor =
    !hasVerifiedScoreDelta
      ? "text-[#78726A]"
      : (scoreComparison.delta ?? 0) > 0
        ? "text-[#68A27E]"
        : (scoreComparison.delta ?? 0) < 0
          ? "text-[#CA6C6C]"
          : "text-[#9A948A]";

  const boundaryLabel = getWindowShortTag(windowType);

  return (
    <div className="flex flex-col justify-between min-w-0">
      <div>
        {/* Pool Selector & Headline Rating */}
        <div className="flex flex-wrap items-baseline justify-between gap-4 mb-4">
          <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
            {trajectory.current_rating !== null ? (
              <>
                <span
                  id={titleId}
                  className="text-[34px] font-bold tracking-[-0.03em] text-[#EFECE6] tabular leading-none"
                >
                  {formatNumber(trajectory.current_rating)}
                </span>
                <span className="text-[14px] text-[#9A948A]">
                  {activePoolLabel}
                  {showPlatformLabel && trajectory.rating_platform
                    ? ` · ${formatPlatformLabel(trajectory.rating_platform)}`
                    : ""}
                </span>
                {trajectory.recent_net_change !== null && (
                  <>
                    <span
                      className={`text-[14px] font-semibold tabular ${netChange.colorClass}`}
                    >
                      {netChange.text}
                    </span>
                    <span className="text-[12.5px] text-[#736D65]">
                      in {getWindowPhrase(windowType)}
                    </span>
                  </>
                )}
              </>
            ) : (
              <h2
                id={titleId}
                className="text-[15px] font-semibold text-[#EFECE6]"
              >
                {activePoolLabel} rating
              </h2>
            )}
          </div>

          {showPoolSelector && trajectory.available_pools.length > 1 && (
            <div
              role="group"
              aria-label="Rating pools"
              className="flex flex-wrap items-center gap-5 border-b border-[#23201C]"
            >
              {trajectory.available_pools.map((pool) => {
                const isSelected =
                  pool.time_class === trajectory.active_time_class;
                return (
                  <button
                    key={pool.time_class}
                    type="button"
                    aria-pressed={isSelected}
                    onClick={() => onSelectPool(pool.time_class)}
                    className={`pt-0.5 pb-1.5 -mb-px border-b-[1.5px] text-[13px] transition-colors tabular ${
                      isSelected
                        ? "border-[#C89B54] text-[#EFECE6] font-semibold"
                        : "border-transparent text-[#8E887E] hover:text-[#D5D0C7]"
                    }`}
                  >
                    {formatTimeClass(pool.time_class)}{" "}
                    <span className="text-[#6F6961] ml-0.5">
                      {formatNumber(pool.rated_games_count)}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Interactive Rating Plot (Clean Architectural SVG — ZERO gradients) */}
        {points.length === 0 ? (
          <div className="py-10 border border-[#22201C] bg-[#151412] rounded-[5px] text-center">
            <p className="text-[13px] text-[#8E887E]">
              No recorded ratings available in this time control slice.
            </p>
          </div>
        ) : (
          <div
            className="relative rounded-[4px] focus:outline-none"
            tabIndex={0}
            role="region"
            aria-label={`${activePoolLabel} rating chart. Use left and right arrow keys to inspect data points.`}
            onFocus={() => {
              if (hoveredIndex === null && points.length > 0) {
                setHoveredIndex(points.length - 1);
              }
            }}
            onBlur={() => setHoveredIndex(null)}
            onKeyDown={(e) => {
              if (points.length === 0) return;
              if (e.key === "ArrowLeft") {
                e.preventDefault();
                setHoveredIndex((prev) =>
                  prev === null ? points.length - 1 : Math.max(0, prev - 1)
                );
              } else if (e.key === "ArrowRight") {
                e.preventDefault();
                setHoveredIndex((prev) =>
                  prev === null ? 0 : Math.min(points.length - 1, prev + 1)
                );
              } else if (e.key === "Home") {
                e.preventDefault();
                setHoveredIndex(0);
              } else if (e.key === "End") {
                e.preventDefault();
                setHoveredIndex(points.length - 1);
              }
            }}
          >
            <div className="flex flex-wrap items-center justify-between gap-2 text-[12px] text-[#78726A] mb-1.5 tabular">
              <span>
                {trajectory.period_low !== null &&
                trajectory.period_high !== null
                  ? `Range ${formatNumber(trajectory.period_low)} – ${formatNumber(trajectory.period_high)}`
                  : `${formatNumber(trajectory.total_rated_games)} ${trajectory.total_rated_games === 1 ? "game" : "games"}`}
              </span>
              <span className="text-[#B6B0A6]">
                {activePoint ? (
                  <>
                    {formatLocalDate(activePoint.played_at)} —{" "}
                    <strong className="text-[#EFECE6] font-medium">
                      {formatNumber(activePoint.rating)}
                    </strong>{" "}
                    {activePoolLabel}
                    {activePoint.bucket_games > 1 &&
                      ` (${formatNumber(activePoint.bucket_games)} games, ${formatNumber(activePoint.min_rating)}–${formatNumber(activePoint.max_rating)})`}
                  </>
                ) : (
                  "Hover chart to inspect games"
                )}
              </span>
            </div>

            <svg
              viewBox={`0 0 ${CHART_WIDTH} ${CHART_HEIGHT}`}
              role="img"
              aria-label={`${activePoolLabel} rating trajectory across ${trajectory.total_rated_games} games`}
              className="w-full h-auto block select-none overflow-visible"
              onMouseLeave={() => setHoveredIndex(null)}
            >
              {/* Calm flat shaded Recent window region (zero decorative gradient) */}
              {boundaryX !== null && (
                <g>
                  <rect
                    x={boundaryX}
                    y={PAD_TOP}
                    width={Math.max(0, CHART_WIDTH - PAD_RIGHT - boundaryX)}
                    height={PLOT_H}
                    fill="#C89B54"
                    fillOpacity="0.055"
                  />
                  <line
                    x1={boundaryX}
                    x2={boundaryX}
                    y1={PAD_TOP}
                    y2={PAD_TOP + PLOT_H}
                    stroke="#C89B54"
                    strokeOpacity="0.32"
                    strokeWidth="1"
                  />
                  <text
                    x={Math.min(CHART_WIDTH - PAD_RIGHT - 48, boundaryX + 8)}
                    y={PAD_TOP + 13}
                    fill="#C89B54"
                    fillOpacity="0.85"
                    fontSize="11.5"
                  >
                    {boundaryLabel}
                  </text>
                </g>
              )}

              {/* Subtle horizontal hairlines & Y labels */}
              {yTicks.map((tick, idx) => (
                <g key={idx}>
                  <line
                    x1={PAD_LEFT}
                    x2={CHART_WIDTH - PAD_RIGHT}
                    y1={tick.y}
                    y2={tick.y}
                    stroke="#201E1A"
                    strokeWidth="1"
                  />
                  <text
                    x={PAD_LEFT - 8}
                    y={tick.y + 4}
                    textAnchor="end"
                    fill="#736D65"
                    fontSize="11.5"
                    className="tabular"
                  >
                    {tick.label}
                  </text>
                </g>
              ))}

              {/* Main rating curve */}
              {coords.length > 1 ? (
                <path
                  d={pathData}
                  fill="none"
                  stroke="#D9B472"
                  strokeWidth="1.8"
                  strokeLinejoin="round"
                  strokeLinecap="round"
                />
              ) : (
                <circle
                  cx={coords[0].x}
                  cy={coords[0].y}
                  r="3.5"
                  fill="#D9B472"
                />
              )}

              {/* Active hover crosshair & point marker */}
              {activeCoord && (
                <g>
                  {activePoint && (
                    <line
                      x1={activeCoord.x}
                      x2={activeCoord.x}
                      y1={PAD_TOP}
                      y2={PAD_TOP + PLOT_H}
                      stroke="#3D3831"
                      strokeWidth="1"
                    />
                  )}
                  <circle
                    cx={activeCoord.x}
                    cy={activeCoord.y}
                    r="3.5"
                    fill="#EFECE6"
                    stroke="#121110"
                    strokeWidth="1.5"
                  />
                </g>
              )}

              {/* X-axis date anchors */}
              {xLabels.map((lbl, idx) => (
                <text
                  key={idx}
                  x={lbl.x}
                  y={CHART_HEIGHT - 4}
                  textAnchor={lbl.align}
                  fill="#736D65"
                  fontSize="11.5"
                  className="tabular"
                >
                  {lbl.label}
                </text>
              ))}

              {/* Invisible hover columns for crisp pointer tracking */}
              {coords.map((c, idx) => {
                const prevX =
                  idx === 0 ? PAD_LEFT : (coords[idx - 1].x + c.x) / 2;
                const nextX =
                  idx === coords.length - 1
                    ? CHART_WIDTH - PAD_RIGHT
                    : (c.x + coords[idx + 1].x) / 2;
                return (
                  <rect
                    key={idx}
                    x={prevX}
                    y={PAD_TOP}
                    width={Math.max(2, nextX - prevX)}
                    height={PLOT_H}
                    fill="transparent"
                    className="cursor-crosshair"
                    onMouseEnter={() => setHoveredIndex(idx)}
                  />
                );
              })}
            </svg>
          </div>
        )}
      </div>

      {/* Integrated Recent vs Prior Score Bar Strip */}
      <div className="mt-7 pt-5 border-t border-[#201E1A] grid grid-cols-1 sm:grid-cols-12 gap-6 items-center">
        <div className="sm:col-span-7 min-w-0">
          <div className="flex flex-wrap items-baseline justify-between gap-2 mb-2">
            <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-0.5">
              <button
                type="button"
                disabled={record.recent.total === 0}
                onClick={() => onDrilldown(record.recent_drilldown)}
                className="text-[22px] font-semibold text-[#EFECE6] hover:text-[#C89B54] disabled:hover:text-[#EFECE6] disabled:cursor-default transition-colors tabular"
              >
                {formatPct(record.recent.score_pct)}
              </button>
              <span className="text-[13px] text-[#8E887E]">recent score</span>
              {hasVerifiedScoreDelta ? (
                <span
                  className={`text-[13px] font-medium tabular ${scoreDeltaColor}`}
                >
                  {formatSignedDelta(scoreComparison.delta, "%")}
                </span>
              ) : (
                <span className="text-[12px] text-[#78726A] tabular">
                  Insufficient data
                </span>
              )}
            </div>
            <span className="text-[12.5px] text-[#7A746C] tabular">
              Prior {formatPct(record.baseline.score_pct)}
            </span>
          </div>

          {/* 3-Segment Proportional W / D / L Bar */}
          <div
            className="h-[5px] w-full rounded-full overflow-hidden flex bg-[#23201C]"
            aria-label={
              record.recent.total > 0
                ? "Recent win draw loss proportion"
                : "Overall win draw loss proportion"
            }
          >
            {winPct > 0 && (
              <div className="bg-[#68A27E]" style={{ width: `${winPct}%` }} />
            )}
            {drawPct > 0 && (
              <div className="bg-[#6A655D]" style={{ width: `${drawPct}%` }} />
            )}
            {lossPct > 0 && (
              <div className="bg-[#CA6C6C]" style={{ width: `${lossPct}%` }} />
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 text-[12px] text-[#8E887E] mt-2 tabular">
            <span>
              <strong className="text-[#EFECE6] font-medium">
                {formatNumber(displaySplit.wins)}
              </strong>{" "}
              {displaySplit.wins === 1 ? "win" : "wins"},{" "}
              <strong className="text-[#EFECE6] font-medium">
                {formatNumber(displaySplit.draws)}
              </strong>{" "}
              {displaySplit.draws === 1 ? "draw" : "draws"},{" "}
              <strong className="text-[#EFECE6] font-medium">
                {formatNumber(displaySplit.losses)}
              </strong>{" "}
              {displaySplit.losses === 1 ? "loss" : "losses"}
            </span>
            <button
              type="button"
              disabled={record.overall.total === 0}
              onClick={() => onDrilldown(record.overall_drilldown)}
              className="text-left hover:text-[#EFECE6] disabled:hover:text-[#8E887E] transition-colors tabular"
            >
              Overall {formatPct(record.overall.score_pct)} (
              {formatNumber(record.overall.wins)}W{" "}
              {formatNumber(record.overall.draws)}D{" "}
              {formatNumber(record.overall.losses)}L)
            </button>
          </div>
        </div>

        {/* Right 5 cols: Color / Speed Split */}
        <div className="sm:col-span-5 sm:pl-6 sm:border-l sm:border-[#201E1A] text-[13px] min-w-0">
          {canToggleSplit && (
            <div
              role="group"
              aria-label="Breakdown dimension"
              className="flex items-center gap-4 border-b border-[#201E1A] mb-2.5"
            >
              {(
                [
                  ["color", "By color"],
                  ["speed", "By speed"],
                ] as const
              ).map(([mode, label]) => {
                const isSelected = splitMode === mode;
                return (
                  <button
                    key={mode}
                    type="button"
                    aria-pressed={isSelected}
                    onClick={() => setSplitMode(mode)}
                    className={`pb-1 -mb-px border-b-[1.5px] text-[12px] transition-colors ${
                      isSelected
                        ? "border-[#C89B54] text-[#EFECE6] font-semibold"
                        : "border-transparent text-[#8E887E] hover:text-[#D5D0C7]"
                    }`}
                  >
                    {label}
                  </button>
                );
              })}
            </div>
          )}

          <div className="space-y-2.5">
            {effectiveSplit === "color" ? (
              colorBreakdown.map((item) => {
                const barPct = Math.max(
                  0,
                  Math.min(100, item.overall.score_pct ?? 0)
                );
                return (
                  <button
                    key={item.color}
                    type="button"
                    disabled={item.overall.total === 0}
                    onClick={() => onDrilldown(item.drilldown)}
                    className="w-full text-left group disabled:opacity-50"
                  >
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <span className="flex items-center gap-2 text-[#D5D0C7] group-hover:text-[#EFECE6] transition-colors">
                        <span
                          aria-hidden="true"
                          className={`w-2.5 h-2.5 rounded-[2px] inline-block ${
                            item.color === "white"
                              ? "bg-[#DFD5C5]"
                              : "bg-[#2D2A26] border border-[#6E6860]"
                          }`}
                        />
                        <span>
                          {item.color === "white" ? "White" : "Black"}
                        </span>
                        <span className="text-[#78726A] text-[12px] tabular">
                          {formatNumber(item.overall.total)}
                        </span>
                      </span>
                      <span className="tabular text-[#EFECE6] font-medium">
                        {formatPct(item.overall.score_pct)}
                        {item.recent.total > 0 && (
                          <span className="text-[#78726A] font-normal ml-1.5">
                            recent {formatPct(item.recent.score_pct)}
                          </span>
                        )}
                      </span>
                    </div>
                    <div className="h-[3px] bg-[#23201C] rounded-full overflow-hidden">
                      <div
                        className={`h-full ${
                          item.color === "white"
                            ? "bg-[#DFD5C5]/75"
                            : "bg-[#8E887E]"
                        }`}
                        style={{ width: `${barPct}%` }}
                      />
                    </div>
                  </button>
                );
              })
            ) : effectiveSplit === "speed" ? (
              timeControlBreakdown.map((item) => {
                const barPct = Math.max(
                  0,
                  Math.min(100, item.overall.score_pct ?? 0)
                );
                return (
                  <button
                    key={item.time_class}
                    type="button"
                    onClick={() => onDrilldown(item.drilldown)}
                    className="w-full text-left group"
                  >
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <span className="text-[#D5D0C7] group-hover:text-[#EFECE6] transition-colors">
                        {formatTimeClass(item.time_class)}{" "}
                        <span className="text-[#78726A] text-[12px] tabular ml-0.5">
                          {formatNumber(item.overall.total)}
                        </span>
                      </span>
                      <span className="tabular text-[#EFECE6] font-medium">
                        {formatPct(item.overall.score_pct)}
                        {item.recent.total > 0 && (
                          <span className="text-[#78726A] font-normal ml-1.5">
                            recent {formatPct(item.recent.score_pct)}
                          </span>
                        )}
                      </span>
                    </div>
                    <div className="h-[3px] bg-[#23201C] rounded-full overflow-hidden">
                      <div
                        className="h-full bg-[#C89B54]/70"
                        style={{ width: `${barPct}%` }}
                      />
                    </div>
                  </button>
                );
              })
            ) : (
              <div className="space-y-1 text-[12.5px] text-[#8E887E] tabular">
                <div className="flex items-baseline justify-between">
                  <span>Prior baseline</span>
                  <span className="text-[#EFECE6] font-medium">
                    {formatPct(record.baseline.score_pct)}
                  </span>
                </div>
                <p className="text-[12px] text-[#78726A]">
                  {formatNumber(record.baseline.wins)}W ·{" "}
                  {formatNumber(record.baseline.draws)}D ·{" "}
                  {formatNumber(record.baseline.losses)}L across{" "}
                  {formatNumber(record.baseline.total)}{" "}
                  {record.baseline.total === 1 ? "game" : "games"}
                </p>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
});
