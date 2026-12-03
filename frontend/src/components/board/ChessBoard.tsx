import { useEffect, useRef } from "react";
import { Chessground } from "chessground";
import type { Api } from "chessground/api";
import type { Key } from "chessground/types";
import "./chessboard.css";

export interface ChessBoardProps {
  fen: string;
  orientation: "white" | "black";
  lastMove?: [string, string];
  viewOnly?: boolean;
  className?: string;
}

export function ChessBoard({
  fen,
  orientation,
  lastMove,
  viewOnly = true,
  className = "",
}: ChessBoardProps) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const boardRef = useRef<HTMLDivElement | null>(null);
  const apiRef = useRef<Api | null>(null);

  const lastFrom = lastMove?.[0];
  const lastTo = lastMove?.[1];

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
      viewOnly,
      coordinates: true,
      animation: { enabled: false },
      drawable: { enabled: false, visible: false },
      movable: { free: false, color: undefined },
      selectable: { enabled: false },
    });
    apiRef.current = api;

    const observer = new ResizeObserver(() => {
      apiRef.current?.redrawAll();
    });
    observer.observe(hostEl);

    return () => {
      observer.disconnect();
      api.destroy();
      apiRef.current = null;
    };
    // Mount once; subsequent updates flow smoothly through apiRef.current.set(...)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const api = apiRef.current;
    if (!api) {
      return;
    }
    const nextLastMove: Key[] | undefined =
      lastFrom && lastTo ? [lastFrom as Key, lastTo as Key] : undefined;

    api.set({
      fen,
      orientation,
      lastMove: nextLastMove,
      viewOnly,
    });
  }, [fen, orientation, lastFrom, lastTo, viewOnly]);

  return (
    <div
      ref={hostRef}
      role="img"
      aria-label={`Chessboard position oriented for ${orientation}`}
      className={`cc-board ${className}`.trim()}
    >
      <div ref={boardRef} className="w-full h-full" />
    </div>
  );
}
