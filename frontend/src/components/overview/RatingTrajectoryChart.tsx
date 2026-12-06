import { useId, useMemo, useState } from "react";
import type { RatingTrajectory, TimeClass } from "../../api/types";
import {
  formatLocalDate,
  formatNumber,
  formatShortLocalDate,
  formatTimeClass,
} from "../../utils/format";

interface RatingTrajectoryChartProps {
  trajectory: RatingTrajectory;
  showPoolSelector: boolean;
  onSelectPool: (timeClass: TimeClass) => void;
}

const CHART_WIDTH = 760;
const CHART_HEIGHT = 216;
const PAD_LEFT = 46;
const PAD_RIGHT = 18;
const PAD_TOP = 18;
const PAD_BOTTOM = 28;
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

export function RatingTrajectoryChart({
  trajectory,
  showPoolSelector,
  onSelectPool,
}: RatingTrajectoryChartProps) {
  const [hoveredIndex, setHoveredIndex] = useState<number | null>(null);
  const titleId = useId();

  const points = trajectory.points;
  const activePoolLabel = trajectory.active_time_class
    ? formatTimeClass(trajectory.active_time_class)
    : "Rating";

  const { coords, yTicks, xLabels, boundaryX } = useMemo(() => {
    if (points.length === 0) {
      return {
        coords: [] as { x: number; y: number }[],
        yTicks: [] as { y: number; label: string }[],
        xLabels: [] as { x: number; label: string; align: "start" | "middle" | "end" }[],
        boundaryX: null as number | null,
      };
    }

    const ratings = points.map((p) => p.rating);
    const minVal = Math.min(...ratings);
    const maxVal = Math.max(...ratings);
    const rawSpan = maxVal - minVal;
    const pad = rawSpan < 20 ? 15 : Math.max(10, Math.round(rawSpan * 0.12));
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

    const tickCount = 4;
    const computedYTicks = Array.from({ length: tickCount }, (_, i) => {
      const ratio = i / (tickCount - 1);
      const val = Math.round(yMin + ratio * ySpan);
      return {
        y: yFor(val),
        label: String(val),
      };
    });

    const computedXLabels: {
      x: number;
      label: string;
      align: "start" | "middle" | "end";
    }[] = [];
    if (points.length === 1) {
      computedXLabels.push({
        x: computedCoords[0].x,
        label: formatShortLocalDate(points[0].played_at),
        align: "middle",
      });
    } else {
      computedXLabels.push({
        x: computedCoords[0].x,
        label: formatShortLocalDate(points[0].played_at),
        align: "start",
      });
      if (points.length >= 5) {
        const midIdx = Math.floor(points.length / 2);
        computedXLabels.push({
          x: computedCoords[midIdx].x,
          label: formatShortLocalDate(points[midIdx].played_at),
          align: "middle",
        });
      }
      computedXLabels.push({
        x: computedCoords[points.length - 1].x,
        label: formatShortLocalDate(points[points.length - 1].played_at),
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
      .map((c, idx) => `${idx === 0 ? "M" : "L"}${c.x.toFixed(1)},${c.y.toFixed(1)}`)
      .join(" ");
  }, [coords]);

  const netChange = formatSignedRatingChange(trajectory.recent_net_change);
  const activeHoverIdx =
    hoveredIndex !== null && hoveredIndex < points.length ? hoveredIndex : null;
  const activePoint = activeHoverIdx !== null ? points[activeHoverIdx] : null;
  const activeCoord = activeHoverIdx !== null ? coords[activeHoverIdx] : null;

  return (
    <section
      aria-labelledby={titleId}
      className="py-5 border-b border-[#272420]"
    >
      {/* Header row: title + single-pool switcher + summary stats */}
      <div className="flex flex-col sm:flex-row sm:items-baseline justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <h2
            id={titleId}
            className="text-[15px] font-bold tracking-[-0.02em] text-[#EFECE6]"
          >
            {activePoolLabel} rating trajectory
          </h2>
          {showPoolSelector && trajectory.available_pools.length > 1 && (
            <div
              role="group"
              aria-label="Select rating time control"
              className="inline-flex items-center gap-1 border border-[#272420] rounded-[4px] p-0.5 bg-[#161513]"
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
                    className={`px-2 py-0.5 rounded-[3px] text-[11px] font-semibold transition-colors tabular ${
                      isSelected
                        ? "bg-[#25231E] text-[#EFECE6]"
                        : "text-[#8E887E] hover:text-[#EFECE6]"
                    }`}
                  >
                    {formatTimeClass(pool.time_class)}{" "}
                    <span className="text-[#68635B]">
                      {formatNumber(pool.rated_games_count)}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Single-pool exact archive summary figures */}
        {trajectory.current_rating !== null && (
          <div className="flex flex-wrap items-baseline gap-x-5 gap-y-1 text-xs tabular">
            <div>
              <span className="text-[#736D65] mr-1.5">Current</span>
              <span className="font-bold text-[#EFECE6]">
                {formatNumber(trajectory.current_rating)}
              </span>
            </div>
            <div>
              <span className="text-[#736D65] mr-1.5">Recent</span>
              <span className={`font-bold ${netChange.colorClass}`}>
                {netChange.text}
              </span>
            </div>
            <div>
              <span className="text-[#736D65] mr-1.5">Range</span>
              <span className="text-[#BDB7AD]">
                {trajectory.period_low !== null
                  ? formatNumber(trajectory.period_low)
                  : "—"}{" "}
                –{" "}
                {trajectory.period_high !== null
                  ? formatNumber(trajectory.period_high)
                  : "—"}
              </span>
            </div>
            <span className="text-[#68635B]">
              {formatNumber(trajectory.total_rated_games)}{" "}
              {trajectory.total_rated_games === 1 ? "game" : "games"}
            </span>
          </div>
        )}
      </div>

      {points.length === 0 ? (
        <div className="mt-4 py-8 border border-[#22201C] bg-[#151412] rounded-[4px] text-center">
          <p className="text-xs text-[#8E887E]">
            No recorded ratings available in this time control slice.
          </p>
        </div>
      ) : (
        <div
          className="mt-3 relative rounded-[4px] focus:outline-none"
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
          <svg
            viewBox={`0 0 ${CHART_WIDTH} ${CHART_HEIGHT}`}
            role="img"
            aria-label={`${activePoolLabel} rating trajectory across ${trajectory.total_rated_games} games`}
            className="w-full h-auto block select-none overflow-visible"
            onMouseLeave={() => setHoveredIndex(null)}
          >
            {/* Horizontal grid hairlines & Y labels */}
            {yTicks.map((tick, idx) => (
              <g key={idx}>
                <line
                  x1={PAD_LEFT}
                  x2={CHART_WIDTH - PAD_RIGHT}
                  y1={tick.y}
                  y2={tick.y}
                  stroke="#22201C"
                  strokeWidth="1"
                />
                <text
                  x={PAD_LEFT - 8}
                  y={tick.y + 3.5}
                  textAnchor="end"
                  fill="#68635B"
                  fontSize="10.5"
                  className="tabular"
                >
                  {tick.label}
                </text>
              </g>
            ))}

            {/* Recent window boundary line */}
            {boundaryX !== null && (
              <g>
                <rect
                  x={boundaryX}
                  y={PAD_TOP}
                  width={Math.max(0, CHART_WIDTH - PAD_RIGHT - boundaryX)}
                  height={PLOT_H}
                  fill="#C89B54"
                  fillOpacity="0.045"
                />
                <line
                  x1={boundaryX}
                  x2={boundaryX}
                  y1={PAD_TOP}
                  y2={PAD_TOP + PLOT_H}
                  stroke="#C89B54"
                  strokeOpacity="0.55"
                  strokeWidth="1"
                  strokeDasharray="3 3"
                />
                <text
                  x={Math.min(CHART_WIDTH - PAD_RIGHT - 42, boundaryX + 6)}
                  y={PAD_TOP + 11}
                  fill="#C89B54"
                  fontSize="10"
                  fontWeight="600"
                >
                  Recent
                </text>
              </g>
            )}

            {/* Main trajectory stroke */}
            {coords.length > 1 ? (
              <path
                d={pathData}
                fill="none"
                stroke="#C89B54"
                strokeWidth="1.75"
                strokeLinejoin="round"
                strokeLinecap="round"
              />
            ) : (
              <circle
                cx={coords[0].x}
                cy={coords[0].y}
                r="3.5"
                fill="#C89B54"
              />
            )}

            {/* Hover crosshair & focal dot */}
            {activeCoord && activePoint && (
              <g>
                <line
                  x1={activeCoord.x}
                  x2={activeCoord.x}
                  y1={PAD_TOP}
                  y2={PAD_TOP + PLOT_H}
                  stroke="#4B453D"
                  strokeWidth="1"
                />
                <circle
                  cx={activeCoord.x}
                  cy={activeCoord.y}
                  r="4"
                  fill="#EFECE6"
                  stroke="#C89B54"
                  strokeWidth="2"
                />
              </g>
            )}

            {/* X-axis date anchors */}
            {xLabels.map((lbl, idx) => (
              <text
                key={idx}
                x={lbl.x}
                y={CHART_HEIGHT - 6}
                textAnchor={lbl.align}
                fill="#68635B"
                fontSize="10.5"
                className="tabular"
              >
                {lbl.label}
              </text>
            ))}

            {/* Invisible interactive hover columns */}
            {coords.map((c, idx) => {
              const prevX = idx === 0 ? PAD_LEFT : (coords[idx - 1].x + c.x) / 2;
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
                  onMouseEnter={() => setHoveredIndex(idx)}
                />
              );
            })}
          </svg>

          {/* Crisp hover readout footer (zero overlapping flicker on narrow viewports) */}
          <div className="mt-1.5 min-h-[18px] flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#8E887E] tabular">
            {activePoint ? (
              <span>
                <strong className="text-[#EFECE6] font-semibold">
                  {formatNumber(activePoint.rating)}
                </strong>{" "}
                · {formatLocalDate(activePoint.played_at)} ·{" "}
                {activePoint.partition === "recent" ? "Recent" : "Prior baseline"}
                {activePoint.bucket_games > 1 &&
                  ` (${formatNumber(activePoint.bucket_games)} games in window, ${formatNumber(activePoint.min_rating)}–${formatNumber(activePoint.max_rating)})`}
              </span>
            ) : (
              <span className="text-[#68635B]">
                {trajectory.active_time_class
                  ? `Single-pool ${activePoolLabel} ratings only · Hover chart to inspect points`
                  : "Hover chart to inspect points"}
              </span>
            )}
            {trajectory.bucketed && (
              <span className="text-[#68635B]">
                Condensed view preserving peaks, lows, and Recent boundary
              </span>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
