import { memo, useEffect, useId, useMemo, useRef, useState } from "react";
import { Chessground } from "chessground";
import type { Api } from "chessground/api";
import type { Key } from "chessground/types";
import "./chessboard.css";

export type VisualShapeTone = "plan" | "good" | "threat";

export interface ChessBoardVisualShape {
  from: string;
  to?: string | null;
  tone: VisualShapeTone;
}

export interface ChessBoardMoveBadge {
  square: string;
  glyph: string;
  bg: string;
  color: string;
  title?: string;
}

export interface ChessBoardProps {
  fen: string;
  orientation: "white" | "black";
  lastMove?: [string, string];
  viewOnly?: boolean;
  turnColor?: "white" | "black";
  dests?: Map<string, string[]>;
  inCheck?: boolean;
  bestMoveArrow?: [string, string] | null;
  /** Optional study/coaching arrows & square rings drawn in Warm Study Room tones. */
  visualShapes?: ChessBoardVisualShape[];
  moveBadge?: ChessBoardMoveBadge | null;
  /** Changing gameKey snaps board cleanly without gliding pieces across unrelated games. */
  gameKey?: string | number | null;
  /** Increment to force Chessground DOM resync (e.g., after cancelling a pawn promotion). */
  syncVersion?: number;
  onMove?: (from: string, to: string) => void;
  className?: string;
}

const FILES = "abcdefgh";

function squareToCenterCoords(
  square: string,
  orientation: "white" | "black"
): { x: number; y: number } | null {
  if (square.length < 2) return null;
  const fileIdx = FILES.indexOf(square[0].toLowerCase());
  const rankNum = Number.parseInt(square[1], 10);
  if (fileIdx < 0 || !Number.isFinite(rankNum) || rankNum < 1 || rankNum > 8) {
    return null;
  }
  const col = orientation === "white" ? fileIdx : 7 - fileIdx;
  const row = orientation === "white" ? 8 - rankNum : rankNum - 1;
  return {
    x: col * 100 + 50,
    y: row * 100 + 50,
  };
}

function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState(() =>
    typeof window !== "undefined" && window.matchMedia
      ? window.matchMedia("(prefers-reduced-motion: reduce)").matches
      : false
  );

  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    setReduced(mq.matches);
    const handler = (event: MediaQueryListEvent) => setReduced(event.matches);
    mq.addEventListener("change", handler);
    return () => mq.removeEventListener("change", handler);
  }, []);

  return reduced;
}

export const ChessBoard = memo(function ChessBoard({
  fen,
  orientation,
  lastMove,
  viewOnly = true,
  turnColor = "white",
  dests,
  inCheck = false,
  bestMoveArrow = null,
  visualShapes,
  moveBadge = null,
  gameKey = null,
  syncVersion = 0,
  onMove,
  className = "",
}: ChessBoardProps) {
  const svgId = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const hostRef = useRef<HTMLDivElement | null>(null);
  const boardRef = useRef<HTMLDivElement | null>(null);
  const apiRef = useRef<Api | null>(null);
  const onMoveRef = useRef(onMove);
  const prevGameKeyRef = useRef<string | number | null>(gameKey);
  const prefersReducedMotion = usePrefersReducedMotion();

  const [overlaySize, setOverlaySize] = useState<{
    width: number;
    height: number;
  } | null>(null);

  onMoveRef.current = onMove;

  const lastFrom = lastMove?.[0];
  const lastTo = lastMove?.[1];

  const cgDests = useMemo(() => {
    const map = new Map<Key, Key[]>();
    if (!dests) return map;
    for (const [orig, targets] of dests.entries()) {
      map.set(orig as Key, targets as Key[]);
    }
    return map;
  }, [dests]);

  useEffect(() => {
    const boardEl = boardRef.current;
    const hostEl = hostRef.current;
    if (!boardEl || !hostEl) {
      return;
    }

    const initialLastMove: Key[] | undefined =
      lastFrom && lastTo ? [lastFrom as Key, lastTo as Key] : undefined;

    const api = Chessground(boardEl, {
      fen,
      orientation,
      lastMove: initialLastMove,
      // Keep viewOnly: false at mount so chessground always binds pointer/drag listeners;
      // interactivity is strictly gated by movable.color, movable.dests, and selectable.enabled.
      viewOnly: false,
      turnColor,
      check: inCheck,
      coordinates: true,
      animation: {
        enabled: !prefersReducedMotion,
        duration: 180,
      },
      drawable: { enabled: false, visible: false },
      movable: {
        free: false,
        color: viewOnly ? undefined : turnColor,
        dests: viewOnly ? new Map() : cgDests,
        showDests: !viewOnly,
        events: {
          after: (orig, dest) => {
            onMoveRef.current?.(orig, dest);
          },
        },
      },
      selectable: { enabled: !viewOnly },
    });
    apiRef.current = api;
    prevGameKeyRef.current = gameKey;

    const syncOverlayToCgBoard = () => {
      const cgBoard = boardEl.querySelector("cg-board") as HTMLElement | null;
      if (!cgBoard) return;
      const w = cgBoard.offsetWidth;
      const h = cgBoard.offsetHeight;
      if (w > 0 && h > 0) {
        setOverlaySize((prev) =>
          prev && prev.width === w && prev.height === h
            ? prev
            : { width: w, height: h }
        );
      }
    };

    syncOverlayToCgBoard();
    const mountRaf = window.requestAnimationFrame(() => {
      apiRef.current?.state.dom.bounds.clear();
      syncOverlayToCgBoard();
    });

    let resizeRaf = 0;
    const observer = new ResizeObserver(() => {
      if (!hostEl.clientWidth) return;
      if (resizeRaf) window.cancelAnimationFrame(resizeRaf);
      resizeRaf = window.requestAnimationFrame(() => {
        resizeRaf = 0;
        apiRef.current?.state.dom.bounds.clear();
        syncOverlayToCgBoard();
      });
    });
    observer.observe(hostEl);

    return () => {
      window.cancelAnimationFrame(mountRaf);
      if (resizeRaf) window.cancelAnimationFrame(resizeRaf);
      observer.disconnect();
      api.destroy();
      apiRef.current = null;
    };
    // Mount once; all subsequent updates flow cleanly via apiRef.current.set(...)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const api = apiRef.current;
    if (!api) {
      return;
    }

    const isGameSwitch = prevGameKeyRef.current !== gameKey;
    prevGameKeyRef.current = gameKey;

    // Always invalidate cached board bounds & cancel any lingering drag when syncing position
    api.cancelMove();
    api.state.dom.bounds.clear();

    const nextLastMove: Key[] | undefined =
      lastFrom && lastTo ? [lastFrom as Key, lastTo as Key] : undefined;

    const shouldAnimate = !isGameSwitch && !prefersReducedMotion;

    api.set({
      fen,
      orientation,
      lastMove: nextLastMove,
      viewOnly: false,
      turnColor,
      check: inCheck,
      animation: {
        enabled: shouldAnimate,
        duration: 180,
      },
      movable: {
        free: false,
        color: viewOnly ? undefined : turnColor,
        dests: viewOnly ? new Map() : cgDests,
        showDests: !viewOnly,
      },
      selectable: { enabled: !viewOnly },
    });

    // Re-arm smooth piece glide for the next in-game move after a clean game-switch snap
    if (isGameSwitch && !prefersReducedMotion) {
      const frame = window.requestAnimationFrame(() => {
        apiRef.current?.set({
          animation: { enabled: true, duration: 180 },
        });
      });
      return () => window.cancelAnimationFrame(frame);
    }
  }, [
    fen,
    orientation,
    lastFrom,
    lastTo,
    viewOnly,
    turnColor,
    cgDests,
    inCheck,
    gameKey,
    syncVersion,
    prefersReducedMotion,
  ]);

  const renderedShapes = useMemo(() => {
    const toneColors: Record<VisualShapeTone, string> = {
      plan: "#C89B54",
      good: "#68A27E",
      threat: "#CA6C6C",
    };
    const highlights: Array<{
      key: string;
      x: number;
      y: number;
      color: string;
      tone: VisualShapeTone;
      sq: string;
    }> = [];
    const arrows: Array<{
      key: string;
      x1: number;
      y1: number;
      x2: number;
      y2: number;
      color: string;
      tone: VisualShapeTone;
      fromSq: string;
      toSq: string;
    }> = [];

    const allShapes: ChessBoardVisualShape[] = [];
    if (visualShapes && visualShapes.length > 0) {
      allShapes.push(...visualShapes);
    }
    if (bestMoveArrow) {
      const [bf, bt] = bestMoveArrow;
      const alreadyHasSameArrow = allShapes.some(
        (s) => s.from === bf && s.to === bt
      );
      if (!alreadyHasSameArrow) {
        allShapes.push({ from: bf, to: bt, tone: "plan" });
      }
    }

    for (let idx = 0; idx < allShapes.length; idx++) {
      const shape = allShapes[idx];
      const color = toneColors[shape.tone] ?? "#C89B54";
      if (!shape.to || shape.to === shape.from) {
        const center = squareToCenterCoords(shape.from, orientation);
        if (!center) continue;
        highlights.push({
          key: `hl-${idx}-${shape.from}-${shape.tone}`,
          x: center.x - 50,
          y: center.y - 50,
          color,
          tone: shape.tone,
          sq: shape.from,
        });
      } else {
        const p1 = squareToCenterCoords(shape.from, orientation);
        const p2 = squareToCenterCoords(shape.to, orientation);
        if (!p1 || !p2) continue;
        const dx = p2.x - p1.x;
        const dy = p2.y - p1.y;
        const dist = Math.hypot(dx, dy);
        if (dist < 1) continue;
        const headBackoff = 22;
        const startOffset = 14;
        const ux = dx / dist;
        const uy = dy / dist;
        arrows.push({
          key: `arr-${idx}-${shape.from}-${shape.to}-${shape.tone}`,
          x1: p1.x + ux * startOffset,
          y1: p1.y + uy * startOffset,
          x2: p2.x - ux * headBackoff,
          y2: p2.y - uy * headBackoff,
          color,
          tone: shape.tone,
          fromSq: shape.from,
          toSq: shape.to,
        });
      }
    }
    return { highlights, arrows };
  }, [visualShapes, bestMoveArrow, orientation]);

  const badgeGeometry = useMemo(() => {
    if (!moveBadge) return null;
    const center = squareToCenterCoords(moveBadge.square, orientation);
    if (!center) return null;
    // Anchor crisp circular badge cleanly at the top-right corner of the destination square
    return {
      cx: Math.min(776, center.x + 34),
      cy: Math.max(24, center.y - 34),
      glyph: moveBadge.glyph,
      bg: moveBadge.bg,
      color: moveBadge.color,
      title: moveBadge.title,
    };
  }, [moveBadge, orientation]);

  const overlayBoxStyle = overlaySize
    ? { width: `${overlaySize.width}px`, height: `${overlaySize.height}px` }
    : undefined;

  return (
    <div
      ref={hostRef}
      role="application"
      aria-label={`Interactive chessboard oriented for ${orientation}`}
      onPointerDownCapture={() => {
        apiRef.current?.state.dom.bounds.clear();
      }}
      onTouchStartCapture={() => {
        apiRef.current?.state.dom.bounds.clear();
      }}
      className={`cc-board ${className}`.trim()}
    >
      <div ref={boardRef} className="w-full h-full" />

      {(renderedShapes.highlights.length > 0 ||
        renderedShapes.arrows.length > 0) && (
        <svg
          aria-hidden="true"
          data-best-move-arrow={
            bestMoveArrow ? `${bestMoveArrow[0]}${bestMoveArrow[1]}` : undefined
          }
          data-visual-shapes-count={
            renderedShapes.highlights.length + renderedShapes.arrows.length
          }
          viewBox="0 0 800 800"
          style={overlayBoxStyle}
          className="absolute inset-0 m-auto w-full h-full pointer-events-none z-[15]"
        >
          <defs>
            {(["plan", "good", "threat"] as const).map((tone) => {
              const fill =
                tone === "good"
                  ? "#68A27E"
                  : tone === "threat"
                    ? "#CA6C6C"
                    : "#C89B54";
              return (
                <marker
                  key={tone}
                  id={`cc-arrowhead-${svgId}-${tone}`}
                  markerWidth="4.2"
                  markerHeight="4.2"
                  refX="2.4"
                  refY="2.1"
                  orient="auto"
                >
                  <path
                    d="M 0.3 0.3 L 3.8 2.1 L 0.3 3.9 Z"
                    fill={fill}
                    fillOpacity="0.9"
                  />
                </marker>
              );
            })}
          </defs>

          {renderedShapes.highlights.map((hl) => (
            <rect
              key={hl.key}
              x={hl.x + 5}
              y={hl.y + 5}
              width="90"
              height="90"
              rx="8"
              fill={hl.color}
              fillOpacity="0.22"
              stroke={hl.color}
              strokeOpacity="0.86"
              strokeWidth="6"
            />
          ))}

          {renderedShapes.arrows.map((arr) => (
            <line
              key={arr.key}
              x1={arr.x1}
              y1={arr.y1}
              x2={arr.x2}
              y2={arr.y2}
              stroke={arr.color}
              strokeOpacity="0.86"
              strokeWidth="13"
              strokeLinecap="round"
              markerEnd={`url(#cc-arrowhead-${svgId}-${arr.tone})`}
            />
          ))}
        </svg>
      )}

      {badgeGeometry && (
        <svg
          aria-hidden="true"
          data-move-quality-badge={badgeGeometry.glyph}
          viewBox="0 0 800 800"
          style={overlayBoxStyle}
          className="absolute inset-0 m-auto w-full h-full pointer-events-none z-[18]"
        >
          <circle
            cx={badgeGeometry.cx}
            cy={badgeGeometry.cy}
            r="20"
            fill={badgeGeometry.bg}
            stroke="#121110"
            strokeWidth="3.5"
          />
          <text
            x={badgeGeometry.cx}
            y={badgeGeometry.cy + 1}
            textAnchor="middle"
            dominantBaseline="central"
            fill={badgeGeometry.color}
            fontSize={badgeGeometry.glyph.length > 1 ? "19" : "22"}
            fontWeight="700"
          >
            {badgeGeometry.glyph}
          </text>
        </svg>
      )}
    </div>
  );
});
