import { useState } from "react";
import {
  formatClockSeconds,
  formatEvalReadout,
  getClassificationMeta,
  isNoteworthyClassification,
} from "../../utils/format";
import {
  formatDurationCompact,
  type ClockChartPoint,
  type ClockChartSeries,
  type EvalChartPoint,
} from "../../workbench/gameMetrics";

export interface WorkbenchChartsProps {
  evalPoints: EvalChartPoint[];
  clockSeries: ClockChartSeries;
  activeMainLinePly: number;
  inVariation: boolean;
  onJumpToPly: (ply: number) => void;
}

type ChartTab = "eval" | "clock";

const SVG_W = 600;
const SVG_H = 140;
const PAD_L = 8;
const PAD_R = 8;
const PAD_T = 12;
const PAD_B = 22;
const PLOT_W = SVG_W - PAD_L - PAD_R;
const PLOT_H = SVG_H - PAD_T - PAD_B;

export function WorkbenchCharts({
  evalPoints,
  clockSeries,
  activeMainLinePly,
  inVariation,
  onJumpToPly,
}: WorkbenchChartsProps) {
  const [activeTab, setActiveTab] = useState<ChartTab>("eval");
  const [hoveredEvalIdx, setHoveredEvalIdx] = useState<number | null>(null);
  const [hoveredClockIdx, setHoveredClockIdx] = useState<number | null>(null);

  // Active readout for Evaluation tab
  const activeEvalPoint: EvalChartPoint | null =
    evalPoints.length > 0
      ? evalPoints[
          hoveredEvalIdx !== null
            ? Math.max(0, Math.min(hoveredEvalIdx, evalPoints.length - 1))
            : Math.max(0, Math.min(activeMainLinePly, evalPoints.length - 1))
        ]
      : null;

  // Active readout for Clock tab
  const activeClockPoint: ClockChartPoint | null =
    clockSeries.available && clockSeries.points.length > 0
      ? clockSeries.points[
          hoveredClockIdx !== null
            ? Math.max(0, Math.min(hoveredClockIdx, clockSeries.points.length - 1))
            : Math.max(
                0,
                Math.min(activeMainLinePly - 1, clockSeries.points.length - 1)
              )
        ]
      : null;

  function formatEvalReadoutLine(pt: EvalChartPoint | null): string {
    if (!pt) return "";
    const score = formatEvalReadout(pt.evalCp, pt.evalMate);
    const cls = isNoteworthyClassification(pt.classification)
      ? getClassificationMeta(pt.classification)?.label
      : null;
    const parts = [pt.label];
    if (score) parts.push(score);
    if (cls) parts.push(cls);
    return parts.join(" · ");
  }

  function formatClockReadoutLine(pt: ClockChartPoint | null): string {
    if (!pt) return "";
    const prefix = pt.side === "white" ? `${pt.moveNumber}.` : `${pt.moveNumber}…`;
    const parts = [`${prefix} ${pt.san}`];
    if (pt.timeSpentSec !== null) {
      parts.push(`${formatDurationCompact(pt.timeSpentSec)} spent`);
    } else {
      parts.push("Opening clock");
    }
    if (pt.clockRemainingSec !== null) {
      parts.push(`${formatClockSeconds(pt.clockRemainingSec)} left`);
    }
    if (pt.isTimeTrouble) {
      parts.push("Low clock");
    }
    return parts.join(" · ");
  }

  function renderEvalChart() {
    if (evalPoints.length <= 1) {
      return (
        <div className="h-[138px] rounded-[3px] bg-[#161513] border border-[#23201C] flex items-center justify-center px-4 text-center text-xs text-[#7D776E]">
          Evaluation graph appears once this game is analyzed by Stockfish.
        </div>
      );
    }

    const maxIdx = evalPoints.length - 1;
    const xFor = (i: number) => PAD_L + (i / maxIdx) * PLOT_W;
    const yFor = (wp: number) => PAD_T + (1 - wp / 100) * PLOT_H;
    const midY = yFor(50);

    const pathD = evalPoints
      .map((pt, i) => `${i === 0 ? "M" : "L"} ${xFor(i).toFixed(1)} ${yFor(pt.winProbWhite).toFixed(1)}`)
      .join(" ");
    const areaD = `${pathD} L ${xFor(maxIdx).toFixed(1)} ${midY.toFixed(1)} L ${PAD_L.toFixed(1)} ${midY.toFixed(1)} Z`;

    const clampedActive = Math.max(0, Math.min(activeMainLinePly, maxIdx));
    const cursorX = xFor(clampedActive);
    const totalMovesLabel = `Move ${evalPoints[maxIdx].moveNumber}`;

    function indexFromClientX(svgEl: SVGSVGElement, clientX: number): number {
      const rect = svgEl.getBoundingClientRect();
      if (rect.width <= 0) return 0;
      const relX = ((clientX - rect.left) / rect.width) * SVG_W;
      const t = Math.max(0, Math.min(1, (relX - PAD_L) / PLOT_W));
      return Math.round(t * maxIdx);
    }

    return (
      <svg
        role="img"
        aria-label="Game evaluation graph across all analyzed moves"
        tabIndex={0}
        viewBox={`0 0 ${SVG_W} ${SVG_H}`}
        className="w-full h-auto block select-none cursor-pointer focus:outline-none focus:ring-1 focus:ring-[#C89B54]/60 rounded-[3px]"
        onMouseMove={(e) => {
          setHoveredEvalIdx(indexFromClientX(e.currentTarget, e.clientX));
        }}
        onMouseLeave={() => setHoveredEvalIdx(null)}
        onClick={(e) => {
          const idx = indexFromClientX(e.currentTarget, e.clientX);
          onJumpToPly(evalPoints[idx].plyNumber);
        }}
        onKeyDown={(e) => {
          if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) {
            return;
          }
          if (e.key === "ArrowLeft") {
            e.preventDefault();
            e.stopPropagation();
            onJumpToPly(Math.max(0, clampedActive - 1));
          } else if (e.key === "ArrowRight") {
            e.preventDefault();
            e.stopPropagation();
            onJumpToPly(Math.min(maxIdx, clampedActive + 1));
          }
        }}
      >
        <rect
          x={PAD_L}
          y={PAD_T}
          width={PLOT_W}
          height={PLOT_H}
          fill="#161513"
          rx="3"
        />
        <line
          x1={PAD_L}
          y1={midY}
          x2={SVG_W - PAD_R}
          y2={midY}
          stroke="#2B2823"
          strokeWidth="1"
        />
        <path d={areaD} fill="#EFECE6" fillOpacity="0.09" />
        <path
          d={pathD}
          fill="none"
          stroke="#EFECE6"
          strokeOpacity="0.86"
          strokeWidth="1.6"
          strokeLinejoin="round"
        />
        {/* Active move (or branch anchor) vertical cursor */}
        <line
          x1={cursorX.toFixed(1)}
          y1={PAD_T}
          x2={cursorX.toFixed(1)}
          y2={PAD_T + PLOT_H}
          stroke="#C89B54"
          strokeOpacity={inVariation ? "0.65" : "0.85"}
          strokeWidth="1.3"
          strokeDasharray={inVariation ? "3 2" : undefined}
        />
        {/* Hover hairline */}
        {hoveredEvalIdx !== null && hoveredEvalIdx !== clampedActive && (
          <line
            x1={xFor(hoveredEvalIdx).toFixed(1)}
            y1={PAD_T}
            x2={xFor(hoveredEvalIdx).toFixed(1)}
            y2={PAD_T + PLOT_H}
            stroke="#8E887E"
            strokeOpacity="0.45"
            strokeWidth="1"
          />
        )}
        {/* Critical-moment brass markers (both White & Black) */}
        {evalPoints
          .filter((pt) => pt.isCritical)
          .map((pt) => (
            <circle
              key={`crit-${pt.plyNumber}`}
              cx={xFor(pt.plyNumber).toFixed(1)}
              cy={yFor(pt.winProbWhite).toFixed(1)}
              r="3.2"
              fill="#C89B54"
            />
          ))}
        <text x={PAD_L + 2} y={SVG_H - 4} fill="#736D65" fontSize="11">
          Start
        </text>
        <text
          x={SVG_W - PAD_R - 2}
          y={SVG_H - 4}
          textAnchor="end"
          fill="#736D65"
          fontSize="11"
        >
          {totalMovesLabel}
        </text>
      </svg>
    );
  }

  function renderClockChart() {
    if (!clockSeries.available) {
      const msg =
        clockSeries.reason === "daily"
          ? "Clock usage applies to live clocked games (not Daily games)."
          : "No per-move clock usage recorded for this game.";
      return (
        <div
          data-clock-unavailable={clockSeries.reason ?? "no_clock_data"}
          className="h-[138px] rounded-[3px] bg-[#161513] border border-[#23201C] flex items-center justify-center px-4 text-center text-xs text-[#7D776E]"
        >
          {msg}
        </div>
      );
    }

    const pts = clockSeries.points;
    const count = pts.length;
    const slotW = PLOT_W / Math.max(count, 1);
    const barW = Math.max(2, Math.min(12, slotW - 1.5));
    const maxS = Math.max(clockSeries.maxTimeSpentSec, 1);
    const lastMoveNum = pts[count - 1]?.moveNumber ?? 1;

    function indexFromClientX(svgEl: SVGSVGElement, clientX: number): number {
      const rect = svgEl.getBoundingClientRect();
      if (rect.width <= 0) return 0;
      const relX = ((clientX - rect.left) / rect.width) * SVG_W;
      const idx = Math.floor((relX - PAD_L) / slotW);
      return Math.max(0, Math.min(count - 1, idx));
    }

    return (
      <svg
        role="img"
        aria-label="Clock usage chart showing time spent per move"
        tabIndex={0}
        viewBox={`0 0 ${SVG_W} ${SVG_H}`}
        className="w-full h-auto block select-none cursor-pointer focus:outline-none focus:ring-1 focus:ring-[#C89B54]/60 rounded-[3px]"
        onMouseMove={(e) => {
          setHoveredClockIdx(indexFromClientX(e.currentTarget, e.clientX));
        }}
        onMouseLeave={() => setHoveredClockIdx(null)}
        onClick={(e) => {
          const idx = indexFromClientX(e.currentTarget, e.clientX);
          onJumpToPly(pts[idx].plyNumber);
        }}
        onKeyDown={(e) => {
          if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) {
            return;
          }
          if (e.key === "ArrowLeft") {
            e.preventDefault();
            e.stopPropagation();
            onJumpToPly(Math.max(1, activeMainLinePly - 1));
          } else if (e.key === "ArrowRight") {
            e.preventDefault();
            e.stopPropagation();
            onJumpToPly(Math.min(count, activeMainLinePly + 1));
          }
        }}
      >
        <rect
          x={PAD_L}
          y={PAD_T}
          width={PLOT_W}
          height={PLOT_H}
          fill="#161513"
          rx="3"
        />
        {pts.map((pt, i) => {
          const cx = PAD_L + (i + 0.5) * slotW;
          const isActive = !inVariation && pt.plyNumber === activeMainLinePly;
          const isHovered = hoveredClockIdx === i;

          if (pt.timeSpentSec === null) {
            return null;
          }
          const rawH = (pt.timeSpentSec / maxS) * (PLOT_H - 10);
          const barH = Math.max(1.5, rawH);
          const fill = isActive
            ? "#C89B54"
            : pt.isTimeTrouble
              ? "#CA6C6C"
              : pt.side === "white"
                ? "#D5D0C7"
                : "#6A655D";

          return (
            <rect
              key={`clk-${pt.plyNumber}`}
              x={(cx - barW / 2).toFixed(1)}
              y={(PAD_T + PLOT_H - barH).toFixed(1)}
              width={barW.toFixed(1)}
              height={barH.toFixed(1)}
              rx="1"
              fill={fill}
              fillOpacity={isActive || isHovered ? 1 : 0.78}
            />
          );
        })}
        <text x={PAD_L + 2} y={SVG_H - 4} fill="#736D65" fontSize="11">
          Move 1
        </text>
        <text
          x={SVG_W - PAD_R - 2}
          y={SVG_H - 4}
          textAnchor="end"
          fill="#736D65"
          fontSize="11"
        >
          Move {lastMoveNum} · Peak {formatDurationCompact(clockSeries.maxTimeSpentSec)}
        </text>
      </svg>
    );
  }

  const readoutText =
    activeTab === "eval"
      ? formatEvalReadoutLine(activeEvalPoint)
      : formatClockReadoutLine(activeClockPoint);

  return (
    <div className="min-w-0">
      <div className="flex flex-wrap items-baseline justify-between gap-3 mb-3">
        <div
          role="tablist"
          aria-label="Game timelines"
          className="flex items-center gap-5 border-b border-[#23201C]"
        >
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "eval"}
            onClick={() => setActiveTab("eval")}
            className={`pb-1.5 text-[13px] border-b-[1.5px] transition-colors cursor-pointer ${
              activeTab === "eval"
                ? "text-[#EFECE6] border-[#C89B54] font-semibold"
                : "text-[#8E887E] border-transparent hover:text-[#D5D0C7]"
            }`}
          >
            Evaluation
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "clock"}
            onClick={() => setActiveTab("clock")}
            className={`pb-1.5 text-[13px] border-b-[1.5px] transition-colors cursor-pointer ${
              activeTab === "clock"
                ? "text-[#EFECE6] border-[#C89B54] font-semibold"
                : "text-[#8E887E] border-transparent hover:text-[#D5D0C7]"
            }`}
          >
            Clock usage
          </button>
        </div>

        {readoutText && (
          <span className="text-xs text-[#9A948A] tabular truncate">
            {readoutText}
          </span>
        )}
      </div>

      {activeTab === "eval" ? renderEvalChart() : renderClockChart()}
    </div>
  );
}
