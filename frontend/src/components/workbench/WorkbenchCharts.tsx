import { useId, useMemo, useRef, useState } from "react";
import type { PlayerColor } from "../../api/types";
import {
  formatClockSeconds,
  formatEvalReadout,
  getClassificationMeta,
  isNoteworthyClassification,
} from "../../utils/format";
import {
  buildClockMovePairs,
  computeClockHighlights,
  computeEvalHighlights,
  formatDurationCompact,
  type ClockChartPoint,
  type ClockChartSeries,
  type EvalChartPoint,
} from "../../workbench/gameMetrics";

export interface WorkbenchChartsProps {
  evalPoints: EvalChartPoint[];
  clockSeries: ClockChartSeries;
  playerColor?: PlayerColor;
  activeMainLinePly: number;
  inVariation: boolean;
  onJumpToPly: (ply: number) => void;
}

type ChartTab = "eval" | "clock";

const SVG_W = 640;
const SVG_H = 194;
const PAD_L = 52;
const PAD_R = 14;
const PAD_T = 18;
const PAD_B = 26;
const PLOT_W = SVG_W - PAD_L - PAD_R;
const PLOT_H = SVG_H - PAD_T - PAD_B;

function pickEvenTickIndices(totalCount: number, maxTicks = 5): number[] {
  if (totalCount <= 1) return [0];
  const last = totalCount - 1;
  if (totalCount <= maxTicks) {
    return Array.from({ length: totalCount }, (_, i) => i);
  }
  const indices: number[] = [];
  for (let t = 0; t < maxTicks; t += 1) {
    const idx = Math.round((t / (maxTicks - 1)) * last);
    if (indices[indices.length - 1] !== idx) {
      indices.push(idx);
    }
  }
  return indices;
}

function getCalloutAnchor(
  x: number
): { anchor: "start" | "middle" | "end"; dx: number } {
  if (x < PAD_L + 72) return { anchor: "start", dx: 4 };
  if (x > SVG_W - PAD_R - 72) return { anchor: "end", dx: -4 };
  return { anchor: "middle", dx: 0 };
}

export function WorkbenchCharts({
  evalPoints,
  clockSeries,
  playerColor = "white",
  activeMainLinePly,
  inVariation,
  onJumpToPly,
}: WorkbenchChartsProps) {
  const [activeTab, setActiveTab] = useState<ChartTab>("eval");
  const [hoveredEvalIdx, setHoveredEvalIdx] = useState<number | null>(null);
  const [hoveredClockPly, setHoveredClockPly] = useState<number | null>(null);
  const isPointerDraggingRef = useRef(false);
  const clipIdPrefix = useId().replace(/:/g, "");

  const evalHighlights = useMemo(
    () => computeEvalHighlights(evalPoints, playerColor),
    [evalPoints, playerColor]
  );

  const clockPairs = useMemo(
    () =>
      clockSeries.available ? buildClockMovePairs(clockSeries.points) : [],
    [clockSeries]
  );

  const clockHighlights = useMemo(
    () => computeClockHighlights(clockSeries, playerColor),
    [clockSeries, playerColor]
  );

  const clockPointByPly = useMemo(() => {
    const map = new Map<number, ClockChartPoint>();
    for (const pt of clockSeries.points) {
      map.set(pt.plyNumber, pt);
    }
    return map;
  }, [clockSeries.points]);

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
  const activeClockPoint: ClockChartPoint | null = useMemo(() => {
    if (!clockSeries.available || clockSeries.points.length === 0) return null;
    if (hoveredClockPly !== null) {
      const hit = clockPointByPly.get(hoveredClockPly);
      if (hit) return hit;
    }
    const exact = clockPointByPly.get(activeMainLinePly);
    if (exact) return exact;
    return clockSeries.points[
      Math.max(0, Math.min(activeMainLinePly - 1, clockSeries.points.length - 1))
    ];
  }, [clockSeries, hoveredClockPly, clockPointByPly, activeMainLinePly]);

  function formatEvalReadoutLine(pt: EvalChartPoint | null): string {
    if (!pt) return "";
    const score = formatEvalReadout(pt.evalCp, pt.evalMate);
    const cls = isNoteworthyClassification(pt.classification)
      ? getClassificationMeta(pt.classification)?.label
      : null;
    const adv =
      pt.winProbWhite >= 55
        ? "White ahead"
        : pt.winProbWhite <= 45
          ? "Black ahead"
          : "Equal";
    const parts = [pt.label];
    if (score) parts.push(`${score} (${adv})`);
    if (cls) parts.push(cls);
    return parts.join(" · ");
  }

  function formatClockReadoutLine(pt: ClockChartPoint | null): string {
    if (!pt) return "";
    const prefix =
      pt.side === "white" ? `${pt.moveNumber}.` : `${pt.moveNumber}…`;
    const sideLabel = pt.side === "white" ? "White" : "Black";
    const parts = [`${prefix} ${pt.san} (${sideLabel})`];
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
        <div className="h-[172px] rounded-[4px] bg-[#161513] border border-[#23201C] flex items-center justify-center px-4 text-center text-xs text-[#7D776E]">
          Evaluation graph appears once this game is analyzed by Stockfish.
        </div>
      );
    }

    const maxIdx = evalPoints.length - 1;
    const xFor = (i: number) => PAD_L + (i / maxIdx) * PLOT_W;
    const yFor = (wp: number) => PAD_T + (1 - wp / 100) * PLOT_H;
    const midY = yFor(50);

    const pathD = evalPoints
      .map(
        (pt, i) =>
          `${i === 0 ? "M" : "L"} ${xFor(i).toFixed(1)} ${yFor(pt.winProbWhite).toFixed(1)}`
      )
      .join(" ");
    const areaD = `${pathD} L ${xFor(maxIdx).toFixed(1)} ${midY.toFixed(1)} L ${PAD_L.toFixed(1)} ${midY.toFixed(1)} Z`;

    const clampedActive = Math.max(0, Math.min(activeMainLinePly, maxIdx));
    const cursorX = xFor(clampedActive);
    const cursorY = yFor(evalPoints[clampedActive].winProbWhite);
    const tickIndices = pickEvenTickIndices(evalPoints.length, 5);

    const whitePeak = evalHighlights.whitePeak;
    const blackPeak = evalHighlights.blackPeak;
    const whitePeakX = whitePeak ? xFor(whitePeak.plyNumber) : null;
    const blackPeakX = blackPeak ? xFor(blackPeak.plyNumber) : null;
    const whitePeakScore = whitePeak
      ? formatEvalReadout(whitePeak.evalCp, whitePeak.evalMate)
      : null;
    const blackPeakScore = blackPeak
      ? formatEvalReadout(blackPeak.evalCp, blackPeak.evalMate)
      : null;

    const clipWhiteId = `${clipIdPrefix}-eval-white`;
    const clipBlackId = `${clipIdPrefix}-eval-black`;

    function indexFromClientX(svgEl: SVGSVGElement, clientX: number): number {
      const rect = svgEl.getBoundingClientRect();
      if (rect.width <= 0) return 0;
      const relX = ((clientX - rect.left) / rect.width) * SVG_W;
      const t = Math.max(0, Math.min(1, (relX - PAD_L) / PLOT_W));
      return Math.round(t * maxIdx);
    }

    return (
      <div>
        <svg
          role="img"
          aria-label="Game evaluation graph showing White vs Black advantage across all analyzed moves"
          tabIndex={0}
          viewBox={`0 0 ${SVG_W} ${SVG_H}`}
          className="w-full h-auto block select-none cursor-pointer touch-none focus:outline-none focus:ring-1 focus:ring-[#C89B54]/60 rounded-[4px]"
          onPointerDown={(e) => {
            isPointerDraggingRef.current = true;
            e.currentTarget.setPointerCapture(e.pointerId);
            const idx = indexFromClientX(e.currentTarget, e.clientX);
            setHoveredEvalIdx(idx);
            onJumpToPly(evalPoints[idx].plyNumber);
          }}
          onPointerMove={(e) => {
            const idx = indexFromClientX(e.currentTarget, e.clientX);
            setHoveredEvalIdx(idx);
            if (isPointerDraggingRef.current) {
              onJumpToPly(evalPoints[idx].plyNumber);
            }
          }}
          onPointerUp={() => {
            isPointerDraggingRef.current = false;
          }}
          onPointerCancel={() => {
            isPointerDraggingRef.current = false;
          }}
          onMouseLeave={() => {
            if (!isPointerDraggingRef.current) {
              setHoveredEvalIdx(null);
            }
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
          <defs>
            <clipPath id={clipWhiteId}>
              <rect x={PAD_L} y={PAD_T} width={PLOT_W} height={PLOT_H / 2} />
            </clipPath>
            <clipPath id={clipBlackId}>
              <rect x={PAD_L} y={midY} width={PLOT_W} height={PLOT_H / 2} />
            </clipPath>
          </defs>

          {/* Distinct White (top) & Black (bottom) territory canvas */}
          <rect
            x={PAD_L}
            y={PAD_T}
            width={PLOT_W}
            height={PLOT_H}
            fill="#171614"
            stroke="#25221E"
            rx="4"
          />
          <rect
            x={PAD_L}
            y={midY}
            width={PLOT_W}
            height={PLOT_H / 2}
            fill="#11100F"
          />

          {/* 75% / 25% subtle dashed guide lines */}
          <line
            x1={PAD_L}
            y1={yFor(75)}
            x2={SVG_W - PAD_R}
            y2={yFor(75)}
            stroke="#24211D"
            strokeDasharray="2 3"
          />
          <line
            x1={PAD_L}
            y1={yFor(25)}
            x2={SVG_W - PAD_R}
            y2={yFor(25)}
            stroke="#24211D"
            strokeDasharray="2 3"
          />

          {/* Clear 0.0 equilibrium centerline */}
          <line
            x1={PAD_L}
            y1={midY}
            x2={SVG_W - PAD_R}
            y2={midY}
            stroke="#443F38"
            strokeWidth="1.2"
          />

          {/* Explicit Y-axis labels (readable without hovering) */}
          <text
            x={PAD_L - 8}
            y={PAD_T + 10}
            textAnchor="end"
            fill="#DFD5C5"
            fontSize="11"
            fontWeight="600"
          >
            White
          </text>
          <text
            x={PAD_L - 8}
            y={midY + 4}
            textAnchor="end"
            fill="#8E887E"
            fontSize="10.5"
            className="tabular"
          >
            0.0
          </text>
          <text
            x={PAD_L - 8}
            y={PAD_T + PLOT_H - 3}
            textAnchor="end"
            fill="#9A948A"
            fontSize="11"
            fontWeight="600"
          >
            Black
          </text>

          {/* Clipped White-ahead (ivory) & Black-ahead (slate) territory fills */}
          <path
            d={areaD}
            fill="#DFD5C5"
            fillOpacity="0.22"
            clipPath={`url(#${clipWhiteId})`}
          />
          <path
            d={areaD}
            fill="#7A736A"
            fillOpacity="0.26"
            clipPath={`url(#${clipBlackId})`}
          />
          <path
            d={pathD}
            fill="none"
            stroke="#EFECE6"
            strokeOpacity="0.9"
            strokeWidth="1.75"
            strokeLinejoin="round"
          />

          {/* Active move (or branch anchor) vertical cursor */}
          <line
            x1={cursorX.toFixed(1)}
            y1={PAD_T}
            x2={cursorX.toFixed(1)}
            y2={PAD_T + PLOT_H}
            stroke="#C89B54"
            strokeOpacity={inVariation ? "0.65" : "0.9"}
            strokeWidth="1.35"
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
                r="3.4"
                fill="#C89B54"
                stroke="#161513"
                strokeWidth="1"
              />
            ))}

          {/* Active position dot */}
          <circle
            cx={cursorX.toFixed(1)}
            cy={cursorY.toFixed(1)}
            r="4.2"
            fill="#EFECE6"
            stroke="#C89B54"
            strokeWidth="1.8"
          />

          {/* Direct on-chart Peak / Low callout labels */}
          {whitePeak && whitePeakX !== null && whitePeakScore && (
            (() => {
              const { anchor, dx } = getCalloutAnchor(whitePeakX);
              return (
                <text
                  x={(whitePeakX + dx).toFixed(1)}
                  y={PAD_T - 4}
                  textAnchor={anchor}
                  fill="#DFD5C5"
                  fontSize="10.5"
                  fontWeight="600"
                  className="tabular"
                >
                  Peak {whitePeakScore} (M{whitePeak.moveNumber})
                </text>
              );
            })()
          )}

          {blackPeak && blackPeakX !== null && blackPeakScore && (
            (() => {
              const { anchor, dx } = getCalloutAnchor(blackPeakX);
              const labelY = Math.min(
                PAD_T + PLOT_H - 5,
                yFor(blackPeak.winProbWhite) - 6
              );
              return (
                <text
                  x={(blackPeakX + dx).toFixed(1)}
                  y={Math.max(midY + 13, labelY).toFixed(1)}
                  textAnchor={anchor}
                  fill="#C4BEB4"
                  fontSize="10.5"
                  fontWeight="600"
                  className="tabular"
                >
                  Low {blackPeakScore} (M{blackPeak.moveNumber})
                </text>
              );
            })()
          )}

          {/* Evenly spaced X-axis move ticks */}
          {tickIndices.map((idx, tickPos) => {
            const pt = evalPoints[idx];
            const tx = xFor(idx);
            const isFirst = tickPos === 0;
            const isLast = tickPos === tickIndices.length - 1;
            const label = isFirst
              ? "Start"
              : isLast
                ? `Move ${pt.moveNumber}`
                : `M${pt.moveNumber}`;
            return (
              <g key={`etick-${idx}`}>
                <line
                  x1={tx.toFixed(1)}
                  y1={PAD_T + PLOT_H}
                  x2={tx.toFixed(1)}
                  y2={PAD_T + PLOT_H + 4}
                  stroke="#34302A"
                />
                <text
                  x={tx.toFixed(1)}
                  y={SVG_H - 5}
                  textAnchor={isFirst ? "start" : isLast ? "end" : "middle"}
                  fill="#8E887E"
                  fontSize="11"
                  className="tabular"
                >
                  {label}
                </text>
              </g>
            );
          })}
        </svg>

        {/* Always-visible legend & clickable peak/swing summary (mobile-friendly) */}
        <div className="mt-2.5 flex flex-wrap items-center justify-between gap-x-4 gap-y-1.5 text-[11.5px] text-[#8E887E] tabular">
          <div className="flex flex-wrap items-center gap-x-3.5 gap-y-1">
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-[2px] bg-[#DFD5C5]/55 inline-block" />
              White ahead
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-[2px] bg-[#7A736A]/65 inline-block" />
              Black ahead
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2 h-2 rounded-full bg-[#C89B54] inline-block" />
              Key moment
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            {evalHighlights.playerPeak && (
              <button
                type="button"
                onClick={() => onJumpToPly(evalHighlights.playerPeak!.plyNumber)}
                className="text-[#D5D0C7] hover:text-[#C89B54] transition-colors cursor-pointer"
              >
                Best:{" "}
                {formatEvalReadout(
                  evalHighlights.playerPeak.evalCp,
                  evalHighlights.playerPeak.evalMate
                )}{" "}
                (M{evalHighlights.playerPeak.moveNumber})
              </button>
            )}
            {evalHighlights.playerWorst && (
              <button
                type="button"
                onClick={() =>
                  onJumpToPly(evalHighlights.playerWorst!.plyNumber)
                }
                className="text-[#9A948A] hover:text-[#C89B54] transition-colors cursor-pointer"
              >
                Worst:{" "}
                {formatEvalReadout(
                  evalHighlights.playerWorst.evalCp,
                  evalHighlights.playerWorst.evalMate
                )}{" "}
                (M{evalHighlights.playerWorst.moveNumber})
              </button>
            )}
            {evalHighlights.biggestSwing && (
              <button
                type="button"
                onClick={() =>
                  onJumpToPly(evalHighlights.biggestSwing!.point.plyNumber)
                }
                className="text-[#C89B54] hover:underline cursor-pointer"
              >
                Biggest swing: M{evalHighlights.biggestSwing.point.moveNumber}
              </button>
            )}
          </div>
        </div>
      </div>
    );
  }

  function renderClockChart() {
    if (!clockSeries.available || clockPairs.length === 0) {
      const msg =
        clockSeries.reason === "daily"
          ? "Clock usage applies to live clocked games (not Daily games)."
          : "No per-move clock usage recorded for this game.";
      return (
        <div
          data-clock-unavailable={clockSeries.reason ?? "no_clock_data"}
          className="h-[172px] rounded-[4px] bg-[#161513] border border-[#23201C] flex items-center justify-center px-4 text-center text-xs text-[#7D776E]"
        >
          {msg}
        </div>
      );
    }

    const pairCount = clockPairs.length;
    const slotW = PLOT_W / Math.max(pairCount, 1);
    const barW = Math.max(3, Math.min(16, slotW - 3));
    const midY = PAD_T + PLOT_H / 2;
    const halfH = PLOT_H / 2 - 4;
    const maxScale = clockHighlights.niceScaleMaxSec;
    const halfScale = Math.round(maxScale / 2);

    const yTopMax = PAD_T + 4;
    const yBotMax = PAD_T + PLOT_H - 4;
    const yTopHalf = midY - halfH / 2;
    const yBotHalf = midY + halfH / 2;

    const tickIndices = pickEvenTickIndices(pairCount, 5);
    const totalPlies = clockSeries.points.length;

    // Player average reference line Y
    const avgY =
      clockHighlights.playerAvgSec !== null &&
      clockHighlights.playerAvgSec > 0 &&
      clockHighlights.playerAvgSec < maxScale
        ? playerColor === "white"
          ? midY - (clockHighlights.playerAvgSec / maxScale) * halfH
          : midY + (clockHighlights.playerAvgSec / maxScale) * halfH
        : null;

    // Longest player think callout coordinates
    const longestPt =
      clockHighlights.playerLongest ?? clockHighlights.overallLongest;
    const longestPairIdx = longestPt
      ? clockPairs.findIndex(
          (p) =>
            p.white?.plyNumber === longestPt.plyNumber ||
            p.black?.plyNumber === longestPt.plyNumber
        )
      : -1;
    const longestX =
      longestPairIdx >= 0 ? PAD_L + (longestPairIdx + 0.5) * slotW : null;

    function plyFromPointer(
      svgEl: SVGSVGElement,
      clientX: number,
      clientY: number
    ): number {
      const rect = svgEl.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) {
        return clockSeries.points[0].plyNumber;
      }
      const relX = ((clientX - rect.left) / rect.width) * SVG_W;
      const relY = ((clientY - rect.top) / rect.height) * SVG_H;
      const pairIdx = Math.max(
        0,
        Math.min(pairCount - 1, Math.floor((relX - PAD_L) / slotW))
      );
      const pair = clockPairs[pairIdx];
      const upperHalf = relY <= midY;
      if (upperHalf) {
        return (pair.white ?? pair.black)!.plyNumber;
      }
      return (pair.black ?? pair.white)!.plyNumber;
    }

    return (
      <div>
        <svg
          role="img"
          aria-label="Mirrored clock usage chart showing White think time above and Black think time below"
          tabIndex={0}
          viewBox={`0 0 ${SVG_W} ${SVG_H}`}
          className="w-full h-auto block select-none cursor-pointer touch-none focus:outline-none focus:ring-1 focus:ring-[#C89B54]/60 rounded-[4px]"
          onPointerDown={(e) => {
            isPointerDraggingRef.current = true;
            e.currentTarget.setPointerCapture(e.pointerId);
            const ply = plyFromPointer(e.currentTarget, e.clientX, e.clientY);
            setHoveredClockPly(ply);
            onJumpToPly(ply);
          }}
          onPointerMove={(e) => {
            const ply = plyFromPointer(e.currentTarget, e.clientX, e.clientY);
            setHoveredClockPly(ply);
            if (isPointerDraggingRef.current) {
              onJumpToPly(ply);
            }
          }}
          onPointerUp={() => {
            isPointerDraggingRef.current = false;
          }}
          onPointerCancel={() => {
            isPointerDraggingRef.current = false;
          }}
          onMouseLeave={() => {
            if (!isPointerDraggingRef.current) {
              setHoveredClockPly(null);
            }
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
              onJumpToPly(Math.min(totalPlies, activeMainLinePly + 1));
            }
          }}
        >
          <rect
            x={PAD_L}
            y={PAD_T}
            width={PLOT_W}
            height={PLOT_H}
            fill="#171614"
            stroke="#25221E"
            rx="4"
          />

          {/* Time gridlines */}
          <line
            x1={PAD_L}
            y1={yTopMax}
            x2={SVG_W - PAD_R}
            y2={yTopMax}
            stroke="#23201C"
            strokeDasharray="2 3"
          />
          <line
            x1={PAD_L}
            y1={yTopHalf}
            x2={SVG_W - PAD_R}
            y2={yTopHalf}
            stroke="#23201C"
            strokeDasharray="2 3"
          />
          <line
            x1={PAD_L}
            y1={yBotHalf}
            x2={SVG_W - PAD_R}
            y2={yBotHalf}
            stroke="#23201C"
            strokeDasharray="2 3"
          />
          <line
            x1={PAD_L}
            y1={yBotMax}
            x2={SVG_W - PAD_R}
            y2={yBotMax}
            stroke="#23201C"
            strokeDasharray="2 3"
          />

          {/* Center 0s zero axis */}
          <line
            x1={PAD_L}
            y1={midY}
            x2={SVG_W - PAD_R}
            y2={midY}
            stroke="#443F38"
            strokeWidth="1.2"
          />

          {/* Explicit Y-axis time labels (no hover needed!) */}
          <text
            x={PAD_L - 7}
            y={yTopMax + 4}
            textAnchor="end"
            fill="#DFD5C5"
            fontSize="10.5"
            className="tabular"
          >
            {formatDurationCompact(maxScale)}
          </text>
          <text
            x={PAD_L - 7}
            y={yTopHalf + 4}
            textAnchor="end"
            fill="#8E887E"
            fontSize="10"
            className="tabular"
          >
            {formatDurationCompact(halfScale)}
          </text>
          <text
            x={PAD_L - 7}
            y={midY + 3.5}
            textAnchor="end"
            fill="#78726A"
            fontSize="10"
            className="tabular"
          >
            0s
          </text>
          <text
            x={PAD_L - 7}
            y={yBotHalf + 4}
            textAnchor="end"
            fill="#8E887E"
            fontSize="10"
            className="tabular"
          >
            {formatDurationCompact(halfScale)}
          </text>
          <text
            x={PAD_L - 7}
            y={yBotMax + 3}
            textAnchor="end"
            fill="#9A948A"
            fontSize="10.5"
            className="tabular"
          >
            {formatDurationCompact(maxScale)}
          </text>

          {/* Subtle White / Black corner labels inside chart */}
          <text
            x={PAD_L + 8}
            y={PAD_T + 13}
            fill="#DFD5C5"
            fillOpacity="0.72"
            fontSize="10.5"
            fontWeight="600"
          >
            {playerColor === "white" ? "White (You)" : "White"}
          </text>
          <text
            x={PAD_L + 8}
            y={PAD_T + PLOT_H - 5}
            fill="#9A948A"
            fillOpacity="0.82"
            fontSize="10.5"
            fontWeight="600"
          >
            {playerColor === "black" ? "Black (You)" : "Black"}
          </text>

          {/* Subtle Player Average Think-Time Reference Line */}
          {avgY !== null && (
            <line
              x1={PAD_L}
              y1={avgY.toFixed(1)}
              x2={SVG_W - PAD_R}
              y2={avgY.toFixed(1)}
              stroke="#C89B54"
              strokeOpacity="0.45"
              strokeWidth="1"
              strokeDasharray="3 3"
            />
          )}

          {/* Mirrored White (upward) & Black (downward) bars */}
          {clockPairs.map((pair, i) => {
            const cx = PAD_L + (i + 0.5) * slotW;
            const wPt = pair.white;
            const bPt = pair.black;
            const wActive =
              !inVariation && wPt !== null && wPt.plyNumber === activeMainLinePly;
            const bActive =
              !inVariation && bPt !== null && bPt.plyNumber === activeMainLinePly;
            const pairHighlighted =
              wActive ||
              bActive ||
              (hoveredClockPly !== null &&
                (wPt?.plyNumber === hoveredClockPly ||
                  bPt?.plyNumber === hoveredClockPly));

            const wH =
              wPt && wPt.timeSpentSec !== null
                ? Math.max(
                    1.5,
                    Math.min(halfH, (wPt.timeSpentSec / maxScale) * halfH)
                  )
                : 0;
            const bH =
              bPt && bPt.timeSpentSec !== null
                ? Math.max(
                    1.5,
                    Math.min(halfH, (bPt.timeSpentSec / maxScale) * halfH)
                  )
                : 0;

            const wFill = wActive
              ? "#C89B54"
              : wPt?.isTimeTrouble
                ? "#CA6C6C"
                : "#DFD5C5";
            const bFill = bActive
              ? "#C89B54"
              : bPt?.isTimeTrouble
                ? "#CA6C6C"
                : "#78726A";

            return (
              <g key={`cpair-${pair.moveNumber}-${i}`}>
                {pairHighlighted && (
                  <rect
                    x={(cx - slotW / 2).toFixed(1)}
                    y={PAD_T}
                    width={slotW.toFixed(1)}
                    height={PLOT_H}
                    fill="#C89B54"
                    fillOpacity="0.08"
                  />
                )}
                {wPt && wPt.timeSpentSec !== null && (
                  <rect
                    x={(cx - barW / 2).toFixed(1)}
                    y={(midY - wH).toFixed(1)}
                    width={barW.toFixed(1)}
                    height={wH.toFixed(1)}
                    rx="1.2"
                    fill={wFill}
                    fillOpacity={
                      wActive || hoveredClockPly === wPt.plyNumber ? 1 : 0.85
                    }
                  />
                )}
                {bPt && bPt.timeSpentSec !== null && (
                  <rect
                    x={(cx - barW / 2).toFixed(1)}
                    y={(midY + 1).toFixed(1)}
                    width={barW.toFixed(1)}
                    height={bH.toFixed(1)}
                    rx="1.2"
                    fill={bFill}
                    fillOpacity={
                      bActive || hoveredClockPly === bPt.plyNumber ? 1 : 0.85
                    }
                  />
                )}
              </g>
            );
          })}

          {/* Direct on-chart Longest Think Callout */}
          {longestPt &&
            longestPt.timeSpentSec !== null &&
            longestX !== null && (
              (() => {
                const { anchor, dx } = getCalloutAnchor(longestX);
                const label = `Longest ${formatDurationCompact(longestPt.timeSpentSec)} (M${longestPt.moveNumber})`;
                return (
                  <text
                    x={(longestX + dx).toFixed(1)}
                    y={PAD_T - 4}
                    textAnchor={anchor}
                    fill="#DFD5C5"
                    fontSize="10.5"
                    fontWeight="600"
                    className="tabular"
                  >
                    {label}
                  </text>
                );
              })()
            )}

          {/* X-axis move ticks */}
          {tickIndices.map((idx, tickPos) => {
            const pair = clockPairs[idx];
            const cx = PAD_L + (idx + 0.5) * slotW;
            const isFirst = tickPos === 0;
            const isLast = tickPos === tickIndices.length - 1;
            const label =
              isFirst || isLast
                ? `Move ${pair.moveNumber}`
                : `M${pair.moveNumber}`;
            return (
              <text
                key={`ctick-${idx}`}
                x={cx.toFixed(1)}
                y={SVG_H - 5}
                textAnchor={isFirst ? "start" : isLast ? "end" : "middle"}
                fill="#8E887E"
                fontSize="11"
                className="tabular"
              >
                {label}
              </text>
            );
          })}
        </svg>

        {/* Always-visible Clock Legend + Clickable Long-Think Callouts */}
        <div className="mt-2.5 flex flex-wrap items-center justify-between gap-x-4 gap-y-1.5 text-[11.5px] text-[#8E887E] tabular">
          <div className="flex flex-wrap items-center gap-x-3.5 gap-y-1">
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-[2px] bg-[#DFD5C5] inline-block" />
              White
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-[2px] bg-[#78726A] inline-block" />
              Black
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-[2px] bg-[#CA6C6C] inline-block" />
              Low clock
            </span>
            {clockHighlights.playerAvgSec !== null && (
              <span className="inline-flex items-center gap-1.5">
                <span className="w-3 border-t border-dashed border-[#C89B54] inline-block" />
                Avg {formatDurationCompact(clockHighlights.playerAvgSec)}
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            {longestPt && longestPt.timeSpentSec !== null && (
              <button
                type="button"
                onClick={() => onJumpToPly(longestPt.plyNumber)}
                className="text-[#D5D0C7] hover:text-[#C89B54] transition-colors cursor-pointer"
              >
                Longest: M{longestPt.moveNumber} (
                {formatDurationCompact(longestPt.timeSpentSec)})
              </button>
            )}
            {clockHighlights.worstLongThinkError &&
              clockHighlights.worstLongThinkError.timeSpentSec !== null && (
                <button
                  type="button"
                  onClick={() =>
                    onJumpToPly(clockHighlights.worstLongThinkError!.plyNumber)
                  }
                  className="text-[#CA6C6C] hover:underline cursor-pointer"
                >
                  Long think{" "}
                  {clockHighlights.worstLongThinkError.classification ===
                  "blunder"
                    ? "blunder"
                    : "mistake"}{" "}
                  (M{clockHighlights.worstLongThinkError.moveNumber} ·{" "}
                  {formatDurationCompact(
                    clockHighlights.worstLongThinkError.timeSpentSec
                  )}
                  )
                </button>
              )}
          </div>
        </div>
      </div>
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
          <span className="text-xs text-[#D5D0C7] tabular truncate">
            {readoutText}
          </span>
        )}
      </div>

      {activeTab === "eval" ? renderEvalChart() : renderClockChart()}
    </div>
  );
}
