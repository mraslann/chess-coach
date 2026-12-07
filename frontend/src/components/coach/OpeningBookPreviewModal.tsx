import { useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  ChevronsLeft,
  ChevronsRight,
  X,
} from "lucide-react";
import type { PlayerColor, VerifiedBookLineAttachment } from "../../api/types";
import { STANDARD_START_FEN } from "../../utils/format";
import { applySanLine, uciToSquares } from "../../workbench/chessRules";
import { ChessBoard } from "../board/ChessBoard";

interface OpeningBookPreviewModalProps {
  bookLine: VerifiedBookLineAttachment | null;
  onClose: () => void;
}

interface PreviewStep {
  fen: string;
  lastMove: [string, string] | null;
  san: string | null;
  label: string;
}

export function OpeningBookPreviewModal({
  bookLine,
  onClose,
}: OpeningBookPreviewModalProps) {
  const [stepIndex, setStepIndex] = useState(0);
  const [orientation, setOrientation] = useState<PlayerColor>("white");
  const closeButtonRef = useRef<HTMLButtonElement | null>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);

  const steps = useMemo<PreviewStep[]>(() => {
    if (!bookLine) return [];
    const applied = applySanLine(STANDARD_START_FEN, [], bookLine.san_moves);
    const list: PreviewStep[] = [
      {
        fen: STANDARD_START_FEN,
        lastMove: null,
        san: null,
        label: "Start",
      },
    ];
    for (let i = 0; i < applied.length; i += 1) {
      const m = applied[i];
      const prefix =
        m.sideToMove === "white" ? `${m.moveNumber}. ` : `${m.moveNumber}… `;
      list.push({
        fen: m.fen,
        lastMove: uciToSquares(m.uci),
        san: m.san,
        label: `${prefix}${m.san}`,
      });
    }
    return list;
  }, [bookLine]);

  useEffect(() => {
    if (!bookLine) return;
    previousFocusRef.current =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    setOrientation(bookLine.orientation);
    setStepIndex(steps.length > 1 ? 1 : 0);
    const rafId = window.requestAnimationFrame(() => {
      closeButtonRef.current?.focus();
    });
    return () => {
      window.cancelAnimationFrame(rafId);
      const prev = previousFocusRef.current;
      previousFocusRef.current = null;
      if (prev && prev.isConnected) {
        prev.focus();
      }
    };
  }, [bookLine, steps.length]);

  useEffect(() => {
    if (!bookLine) return;
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        setStepIndex((prev) => Math.max(0, prev - 1));
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        setStepIndex((prev) => Math.min(steps.length - 1, prev + 1));
      } else if (e.key === "Home") {
        e.preventDefault();
        setStepIndex(0);
      } else if (e.key === "End") {
        e.preventDefault();
        setStepIndex(Math.max(0, steps.length - 1));
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [bookLine, onClose, steps.length]);

  if (!bookLine || steps.length === 0) {
    return null;
  }

  const activeStep = steps[Math.min(stepIndex, steps.length - 1)];

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`Opening book preview: ${bookLine.opening_name}`}
      data-book-preview-modal="true"
      className="fixed inset-0 z-50 bg-[#0B0A09]/75 flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-[460px] max-h-[92vh] overflow-y-auto bg-[#161513] border border-[#2C2823] rounded-[6px] p-4 sm:p-5 space-y-4"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 pb-3 border-b border-[#23201C]">
          <div className="min-w-0">
            <div className="flex items-baseline gap-2">
              {bookLine.eco && (
                <span className="text-xs font-bold text-[#C89B54] tabular">
                  {bookLine.eco}
                </span>
              )}
              <h3 className="text-[15px] font-semibold text-[#EFECE6] truncate">
                {bookLine.opening_name}
              </h3>
            </div>
            <p className="text-xs text-[#8E887E] mt-0.5 truncate">
              {bookLine.label}
            </p>
          </div>
          <button
            ref={closeButtonRef}
            type="button"
            aria-label="Close opening preview"
            onClick={onClose}
            className="p-1 rounded-[4px] text-[#8E887E] hover:text-[#EFECE6] hover:bg-[#22201C] transition-colors cursor-pointer"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        {/* Isolated ChessBoard adapter (ADR-006) */}
        <div className="w-full aspect-square max-w-[360px] mx-auto border border-[#342F28] overflow-hidden">
          <ChessBoard
            fen={activeStep.fen}
            orientation={orientation}
            lastMove={activeStep.lastMove ?? undefined}
            viewOnly
            gameKey={`book-${bookLine.opening_name}-${bookLine.san_moves.join("-")}`}
          />
        </div>

        {/* Clickable move chips */}
        <div className="flex flex-wrap items-center gap-1.5 text-[12px] tabular">
          {steps.slice(1).map((step, idx) => {
            const targetIdx = idx + 1;
            const isActive = stepIndex === targetIdx;
            return (
              <button
                key={`${targetIdx}-${step.label}`}
                type="button"
                onClick={() => setStepIndex(targetIdx)}
                className={`px-2 py-0.5 rounded-[4px] border transition-colors cursor-pointer ${
                  isActive
                    ? "bg-[#C89B54]/15 border-[#C89B54]/60 text-[#EFECE6] font-semibold"
                    : "bg-[#1A1916] border-[#272420] text-[#B6B0A6] hover:text-[#EFECE6] hover:border-[#3D3932]"
                }`}
              >
                {step.label}
              </button>
            );
          })}
        </div>

        {/* Core strategic ideas & common pitfall (WHY these moves are played) */}
        {((bookLine.ideas && bookLine.ideas.length > 0) || bookLine.pitfall) && (
          <div className="pt-3 border-t border-[#23201C] space-y-2 text-[12.5px] leading-relaxed">
            {bookLine.ideas && bookLine.ideas.length > 0 && (
              <div className="space-y-1">
                <p className="text-[12px] font-semibold text-[#EFECE6]">
                  Core ideas
                </p>
                <ul className="space-y-1 text-[#B6B0A6]">
                  {bookLine.ideas.map((idea, i) => (
                    <li key={i} className="flex items-start gap-2">
                      <span
                        aria-hidden="true"
                        className="mt-[7px] w-1 h-1 rounded-full bg-[#C89B54] shrink-0"
                      />
                      <span>{idea}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {bookLine.pitfall && (
              <p className="text-[12px] text-[#9A948A] pt-1">
                <span className="font-medium text-[#D5D0C7]">Watch out for: </span>
                {bookLine.pitfall}
              </p>
            )}
          </div>
        )}

        {/* Controls */}
        <div className="flex items-center justify-between gap-2 pt-2 border-t border-[#23201C]">
          <button
            type="button"
            onClick={() =>
              setOrientation((prev) => (prev === "white" ? "black" : "white"))
            }
            className="text-xs px-2.5 py-1.5 rounded-[4px] border border-[#272420] bg-[#1A1916] hover:bg-[#22201C] text-[#D5D0C7] hover:text-[#EFECE6] transition-colors cursor-pointer"
          >
            Flip
          </button>

          <div
            role="group"
            aria-label="Opening preview navigation"
            className="flex items-center gap-1.5"
          >
            <button
              type="button"
              aria-label="First position"
              disabled={stepIndex <= 0}
              onClick={() => setStepIndex(0)}
              className="h-8 w-8 rounded-[4px] bg-[#191815] hover:bg-[#22201C] border border-[#2B2823] text-[#D6D1C7] disabled:opacity-35 flex items-center justify-center cursor-pointer"
            >
              <ChevronsLeft className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
            <button
              type="button"
              aria-label="Previous move"
              disabled={stepIndex <= 0}
              onClick={() => setStepIndex((prev) => Math.max(0, prev - 1))}
              className="h-8 w-8 rounded-[4px] bg-[#191815] hover:bg-[#22201C] border border-[#2B2823] text-[#D6D1C7] disabled:opacity-35 flex items-center justify-center cursor-pointer"
            >
              <ChevronLeft className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
            <button
              type="button"
              aria-label="Next move"
              disabled={stepIndex >= steps.length - 1}
              onClick={() =>
                setStepIndex((prev) => Math.min(steps.length - 1, prev + 1))
              }
              className="h-8 w-8 rounded-[4px] bg-[#191815] hover:bg-[#22201C] border border-[#2B2823] text-[#D6D1C7] disabled:opacity-35 flex items-center justify-center cursor-pointer"
            >
              <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
            <button
              type="button"
              aria-label="Final position"
              disabled={stepIndex >= steps.length - 1}
              onClick={() => setStepIndex(steps.length - 1)}
              className="h-8 w-8 rounded-[4px] bg-[#191815] hover:bg-[#22201C] border border-[#2B2823] text-[#D6D1C7] disabled:opacity-35 flex items-center justify-center cursor-pointer"
            >
              <ChevronsRight className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
