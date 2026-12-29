import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, X } from "lucide-react";

const INTRO_STORAGE_PREFIX = "chesscoach_intro_seen_v1:";

export function hasSeenAppIntro(userKey: string): boolean {
  if (typeof window === "undefined") return true;
  try {
    return (
      window.localStorage.getItem(`${INTRO_STORAGE_PREFIX}${userKey}`) === "1"
    );
  } catch {
    return true;
  }
}

export function markAppIntroSeen(userKey: string): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(`${INTRO_STORAGE_PREFIX}${userKey}`, "1");
  } catch {
    // Ignore storage quota or private-mode restrictions
  }
}

interface FloatingTourStep {
  target: string;
  placement: "bottom" | "top";
  title: string;
  body: string;
  tip: string;
}

const TOUR_STEPS: FloatingTourStep[] = [
  {
    target: "tab-overview",
    placement: "bottom",
    title: "Overview",
    body: "Your command center — track rating momentum, recurring habits, your Opening Repertoire Tree, and Coach's Next Steps based on your latest games.",
    tip: "Start here whenever you open Chess Study Room to see where to focus.",
  },
  {
    target: "tab-games",
    placement: "bottom",
    title: "Games",
    body: "Deep move-by-move review with live Stockfish MultiPV lines, 7-piece Syzygy endgame tablebases, and interactive 'what if?' variations.",
    tip: "Drag pieces on any move to test ideas against the engine.",
  },
  {
    target: "tab-study",
    placement: "bottom",
    title: "Study",
    body: "Interactive lessons calibrated to your level — tactics, middlegame plans, endgame playbooks, and opening guides tied to your archive.",
    tip: "Walk through key ideas directly on the study board.",
  },
  {
    target: "tab-train",
    placement: "bottom",
    title: "Train",
    body: "Spaced-repetition mistake drills harvested straight from your own analyzed blunders, plus live tracking to verify real improvement.",
    tip: "You can also drill opening leaks inside Overview → Openings → Repertoire Tree.",
  },
  {
    target: "tab-analyze",
    placement: "bottom",
    title: "Analyze",
    body: "Your scratchboard — visually set up any custom position, paste FEN/PGN lines, inspect Syzygy tablebases, or practice playing out a position vs. Stockfish.",
    tip: "Click Set up position to place pieces visually.",
  },
  {
    target: "ask-coach",
    placement: "top",
    title: "Ask Coach",
    body: "Always one click away on every screen. Ask about the exact board position in front of you, or ask what to work on next for 1-click links into the app.",
    tip: "Reopen this tour anytime from your account menu → App guide.",
  },
];

interface TargetRect {
  top: number;
  left: number;
  width: number;
  height: number;
  right: number;
  bottom: number;
}

export interface AppIntroModalProps {
  open: boolean;
  onClose: () => void;
}

export function AppIntroModal({ open, onClose }: AppIntroModalProps) {
  const [stepIndex, setStepIndex] = useState(0);
  const [targetRect, setTargetRect] = useState<TargetRect | null>(null);
  const [viewport, setViewport] = useState<{ w: number; h: number }>({
    w: typeof window !== "undefined" ? window.innerWidth : 1280,
    h: typeof window !== "undefined" ? window.innerHeight : 800,
  });

  useEffect(() => {
    if (open) {
      setStepIndex(0);
    }
  }, [open]);

  const step = TOUR_STEPS[stepIndex] ?? TOUR_STEPS[0];

  const measureTarget = useCallback(() => {
    if (!open || typeof window === "undefined") return;
    setViewport({ w: window.innerWidth, h: window.innerHeight });
    const el = document.querySelector<HTMLElement>(
      `[data-tour-target="${step.target}"]`
    );
    if (!el) {
      setTargetRect(null);
      return;
    }
    const r = el.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) {
      setTargetRect(null);
      return;
    }
    setTargetRect({
      top: r.top,
      left: r.left,
      width: r.width,
      height: r.height,
      right: r.right,
      bottom: r.bottom,
    });
  }, [open, step.target]);

  useEffect(() => {
    if (!open) return;
    measureTarget();
    const raf = window.requestAnimationFrame(measureTarget);
    window.addEventListener("resize", measureTarget);
    window.addEventListener("scroll", measureTarget, true);
    return () => {
      window.cancelAnimationFrame(raf);
      window.removeEventListener("resize", measureTarget);
      window.removeEventListener("scroll", measureTarget, true);
    };
  }, [open, measureTarget]);

  // Keyboard navigation (Esc, Left, Right)
  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        setStepIndex((i) =>
          i < TOUR_STEPS.length - 1 ? i + 1 : i
        );
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        setStepIndex((i) => Math.max(0, i - 1));
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const isFirst = stepIndex === 0;
  const isLast = stepIndex === TOUR_STEPS.length - 1;

  // Compute clamped floating popover position anchored directly to the highlighted target
  const cardWidth = Math.min(340, Math.max(260, viewport.w - 24));
  const margin = 12;
  const spotlightPad = 4;

  let cardLeft = Math.round((viewport.w - cardWidth) / 2);
  let cardTop: number | undefined = Math.round(viewport.h * 0.24);
  let cardBottom: number | undefined = undefined;
  let caretLeftPx: number | null = null;

  if (targetRect) {
    const centerX = targetRect.left + targetRect.width / 2;
    cardLeft = Math.round(
      Math.max(margin, Math.min(viewport.w - cardWidth - margin, centerX - cardWidth / 2))
    );
    caretLeftPx = Math.round(
      Math.max(18, Math.min(cardWidth - 18, centerX - cardLeft))
    );
    if (step.placement === "bottom") {
      cardTop = Math.round(targetRect.bottom + 14);
      cardBottom = undefined;
    } else {
      cardTop = undefined;
      cardBottom = Math.round(viewport.h - targetRect.top + 14);
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="false"
      aria-label={`App guide: ${step.title}`}
      data-app-intro-modal="true"
      className="fixed inset-0 z-[60] pointer-events-none"
    >
      {/* Clickable backdrop when target is missing; otherwise spotlight ring casts the dark veil */}
      <div
        aria-hidden="true"
        onClick={onClose}
        className={`fixed inset-0 pointer-events-auto transition-opacity duration-200 ${
          targetRect ? "bg-transparent" : "bg-black/60"
        }`}
      />

      {/* Crisp Brass Spotlight Cutout around the real DOM tab / button */}
      {targetRect && (
        <div
          aria-hidden="true"
          className="fixed pointer-events-none rounded-[6px] border-[1.5px] border-[#C89B54] transition-[top,left,width,height] duration-200 ease-out"
          style={{
            top: Math.max(2, targetRect.top - spotlightPad),
            left: Math.max(2, targetRect.left - spotlightPad),
            width: targetRect.width + spotlightPad * 2,
            height: targetRect.height + spotlightPad * 2,
            boxShadow:
              "0 0 0 9999px rgba(10, 9, 8, 0.62), 0 0 22px rgba(200, 155, 84, 0.28)",
          }}
        />
      )}

      {/* Floating Anchored Popover Card */}
      <div
        className="fixed pointer-events-auto rounded-[6px] border border-[#3A342B] bg-[#181714] p-4 text-[#EFECE6] shadow-[0_20px_54px_rgba(0,0,0,0.78)] transition-[top,bottom,left] duration-200 ease-out"
        style={{
          width: cardWidth,
          left: cardLeft,
          ...(cardTop !== undefined ? { top: cardTop } : {}),
          ...(cardBottom !== undefined ? { bottom: cardBottom } : {}),
        }}
      >
        {/* Caret pointing directly at the highlighted element */}
        {targetRect && caretLeftPx !== null && (
          <span
            aria-hidden="true"
            className={`absolute w-2.5 h-2.5 bg-[#181714] rotate-45 ${
              step.placement === "bottom"
                ? "-top-[6px] border-l border-t border-[#3A342B]"
                : "-bottom-[6px] border-r border-b border-[#3A342B]"
            }`}
            style={{ left: caretLeftPx - 5 }}
          />
        )}

        <div className="flex items-start justify-between gap-3">
          <div>
            <div className="text-[10.5px] font-semibold uppercase tracking-[0.08em] text-[#C89B54]">
              Step {stepIndex + 1} of {TOUR_STEPS.length}
            </div>
            <h2 className="mt-0.5 text-[15.5px] font-bold tracking-[-0.015em] text-[#EFECE6]">
              {step.title}
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close app guide"
            className="p-1 -mr-1 -mt-1 rounded-[4px] text-[#8E887E] hover:text-[#EFECE6] hover:bg-[#24221E] cursor-pointer"
          >
            <X className="w-3.5 h-3.5" aria-hidden="true" />
          </button>
        </div>

        <p className="mt-2 text-[13px] leading-relaxed text-[#C9C3B8]">
          {step.body}
        </p>

        <p className="mt-2 text-[11.5px] leading-relaxed text-[#8E887E]">
          {step.tip}
        </p>

        {/* Progress dots + compact navigation */}
        <div className="mt-4 pt-3 border-t border-[#25221E] flex items-center justify-between gap-2">
          <div className="flex items-center gap-1" aria-label="Tour progress">
            {TOUR_STEPS.map((s, idx) => (
              <button
                key={s.target}
                type="button"
                aria-label={`Go to ${s.title}`}
                onClick={() => setStepIndex(idx)}
                className={`h-1.5 rounded-full transition-all cursor-pointer ${
                  idx === stepIndex
                    ? "w-4 bg-[#C89B54]"
                    : "w-1.5 bg-[#36322B] hover:bg-[#524C42]"
                }`}
              />
            ))}
          </div>

          <div className="flex items-center gap-1.5">
            {!isLast && (
              <button
                type="button"
                onClick={onClose}
                className="h-7 px-2 text-[11.5px] text-[#8E887E] hover:text-[#EFECE6] cursor-pointer"
              >
                Skip
              </button>
            )}
            {!isFirst && (
              <button
                type="button"
                onClick={() => setStepIndex((i) => Math.max(0, i - 1))}
                className="h-7 px-2.5 rounded-[4px] border border-[#2F2B25] bg-[#1D1B18] hover:bg-[#25221E] text-[11.5px] font-medium text-[#D6D1C7] inline-flex items-center gap-1 cursor-pointer"
              >
                <ArrowLeft className="w-3 h-3" aria-hidden="true" />
                <span>Back</span>
              </button>
            )}
            {isLast ? (
              <button
                type="button"
                onClick={onClose}
                className="h-7 px-3 rounded-[4px] bg-[#C89B54] hover:bg-[#D5A963] text-[#141311] text-[11.5px] font-semibold cursor-pointer"
              >
                Done
              </button>
            ) : (
              <button
                type="button"
                onClick={() =>
                  setStepIndex((i) => Math.min(TOUR_STEPS.length - 1, i + 1))
                }
                className="h-7 px-2.5 rounded-[4px] bg-[#C89B54] hover:bg-[#D5A963] text-[#141311] text-[11.5px] font-semibold inline-flex items-center gap-1 cursor-pointer"
              >
                <span>Next</span>
                <ArrowRight className="w-3 h-3" aria-hidden="true" />
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
