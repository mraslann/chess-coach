import { useEffect, useMemo, useRef, useState } from "react";
import { Chessground } from "chessground";
import type { Api } from "chessground/api";
import type { Key } from "chessground/types";
import "./chessboard.css";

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

export function ChessBoard({
  fen,
  orientation,
  lastMove,
  viewOnly = true,
  turnColor = "white",
  dests,
  inCheck = false,
  bestMoveArrow = null,
  moveBadge = null,
  gameKey = null,
  syncVersion = 0,
  onMove,
  className = "",
}: ChessBoardProps) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const boardRef = useRef<HTMLDivElement | null>(null);
  const apiRef = useRef<Api | null>(null);
  const onMoveRef = useRef(onMove);
  const prevGameKeyRef = useRef<string | number | null>(gameKey);
  const prefersReducedMotion = usePrefersReducedMotion();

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

    const observer = new ResizeObserver(() => {
      apiRef.current?.redrawAll();
    });
    observer.observe(hostEl);

    return () => {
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

  const arrowGeometry = useMemo(() => {
    if (!bestMoveArrow) return null;
    const [fromSq, toSq] = bestMoveArrow;
    const p1 = squareToCenterCoords(fromSq, orientation);
    const p2 = squareToCenterCoords(toSq, orientation);
    if (!p1 || !p2) return null;
    const dx = p2.x - p1.x;
    const dy = p2.y - p1.y;
    const dist = Math.hypot(dx, dy);
    if (dist < 1) return null;
    // Trim shaft slightly so arrowhead lands crisply at the center of the destination square
    const headBackoff = 22;
    const startOffset = 14;
    const ux = dx / dist;
    const uy = dy / dist;
    return {
      x1: p1.x + ux * startOffset,
      y1: p1.y + uy * startOffset,
      x2: p2.x - ux * headBackoff,
      y2: p2.y - uy * headBackoff,
      fromSq,
      toSq,
    };
  }, [bestMoveArrow, orientation]);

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

  return (
    <div
      ref={hostRef}
      role="application"
      aria-label={`Interactive chessboard oriented for ${orientation}`}
      className={`cc-board ${className}`.trim()}
    >
      <div ref={boardRef} className="w-full h-full" />

      {arrowGeometry && (
        <svg
          aria-hidden="true"
          data-best-move-arrow={`${arrowGeometry.fromSq}${arrowGeometry.toSq}`}
          viewBox="0 0 800 800"
          className="absolute inset-0 w-full h-full pointer-events-none z-[15]"
        >
          <defs>
            <marker
              id="cc-brass-arrowhead"
              markerWidth="4.2"
              markerHeight="4.2"
              refX="2.4"
              refY="2.1"
              orient="auto"
            >
              <path
                d="M 0.3 0.3 L 3.8 2.1 L 0.3 3.9 Z"
                fill="#C89B54"
                fillOpacity="0.88"
              />
            </marker>
          </defs>
          <line
            x1={arrowGeometry.x1}
            y1={arrowGeometry.y1}
            x2={arrowGeometry.x2}
            y2={arrowGeometry.y2}
            stroke="#C89B54"
            strokeOpacity="0.84"
            strokeWidth="14"
            strokeLinecap="round"
            markerEnd="url(#cc-brass-arrowhead)"
          />
        </svg>
      )}

      {badgeGeometry && (
        <svg
          aria-hidden="true"
          data-move-quality-badge={badgeGeometry.glyph}
          viewBox="0 0 800 800"
          className="absolute inset-0 w-full h-full pointer-events-none z-[18]"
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
}
