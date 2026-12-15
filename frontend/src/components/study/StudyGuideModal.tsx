import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, X } from "lucide-react";
import {
  getErrorMessage,
  getOpeningStudyGuide,
  getStudyGuideDetail,
  isAbortError,
} from "../../api/client";
import type {
  CoachingLevelSetting,
  GameDrilldownDescriptor,
  PlayerColor,
} from "../../api/types";
import {
  buildOpeningBoardModel,
  buildPhaseBoardModel,
  InteractiveStudyBoard,
  type LiveStudyCoachContext,
  type StudyBoardModel,
} from "./InteractiveStudyBoard";

export type StudyModalTarget =
  | { kind: "opening"; familyKey: string; color?: PlayerColor | null }
  | { kind: "guide"; slug: string };

interface StudyGuideModalProps {
  target: StudyModalTarget | null;
  coachingLevel?: CoachingLevelSetting;
  refreshNonce?: number;
  coachDrawerOpen: boolean;
  onClose: () => void;
  onOpenInStudyTab?: (target: StudyModalTarget, category?: string) => void;
  onDrilldown?: (descriptor: GameDrilldownDescriptor) => void;
  onPracticeTheme?: (themeKey: string) => void;
  onAskCoachPosition?: (context: LiveStudyCoachContext) => void;
  onLiveStudyContextChange?: (context: LiveStudyCoachContext | null) => void;
}

export function StudyGuideModal({
  target,
  coachingLevel,
  refreshNonce = 0,
  coachDrawerOpen,
  onClose,
  onOpenInStudyTab,
  onDrilldown,
  onPracticeTheme,
  onAskCoachPosition,
  onLiveStudyContextChange,
}: StudyGuideModalProps) {
  const [model, setModel] = useState<StudyBoardModel | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retryNonce, setRetryNonce] = useState(0);
  const closeButtonRef = useRef<HTMLButtonElement | null>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);

  const isOpen = target !== null;

  // P2-3: Separate focus management keyed strictly on modal open state (not retry/refresh)
  useEffect(() => {
    if (!isOpen) return;
    previousFocusRef.current =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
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
  }, [isOpen]);

  // Fetch / refresh guide payload (also refreshes active_level_focus when coachingLevel changes)
  useEffect(() => {
    if (!target) {
      setModel(null);
      setLoading(false);
      setError(null);
      return;
    }

    const controller = new AbortController();
    setLoading(true);
    setError(null);

    const req =
      target.kind === "opening"
        ? getOpeningStudyGuide(
            target.familyKey,
            target.color ?? null,
            controller.signal
          ).then(buildOpeningBoardModel)
        : getStudyGuideDetail(target.slug, controller.signal).then(
            buildPhaseBoardModel
          );

    req
      .then((loaded) => {
        if (controller.signal.aborted) return;
        setModel(loaded);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (isAbortError(err) || controller.signal.aborted) return;
        setError(getErrorMessage(err, "Couldn't load this study guide."));
        setLoading(false);
      });

    return () => {
      controller.abort();
    };
  }, [target, coachingLevel, refreshNonce, retryNonce]);

  // P1-5: Layered Escape — yield cleanly to FloatingCoachDrawer (z-50) when both are open
  useEffect(() => {
    if (!target) return;
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape" && !coachDrawerOpen) {
        e.preventDefault();
        onClose();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [target, coachDrawerOpen, onClose]);

  if (!target) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={model ? `Study guide: ${model.title}` : "Interactive study guide"}
      data-study-guide-modal="true"
      className="fixed inset-0 z-40 bg-[#0B0A09]/75 flex items-center justify-center p-3 sm:p-5"
      onClick={onClose}
    >
      <div
        className="w-full max-w-[960px] max-h-[92vh] overflow-y-auto bg-[#161513] border border-[#2C2823] rounded-[6px] p-4 sm:p-6 space-y-5"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 pb-3.5 border-b border-[#23201C]">
          <div className="min-w-0">
            <div className="flex flex-wrap items-baseline gap-2">
              {model?.eco && (
                <span className="text-xs font-bold text-[#C89B54] tabular">
                  {model.eco}
                </span>
              )}
              <h3 className="text-[16px] font-semibold text-[#EFECE6] truncate">
                {model?.title ?? "Loading study guide…"}
              </h3>
            </div>
            {model?.subtitle && (
              <p className="text-[12.5px] text-[#8E887E] mt-0.5 leading-snug">
                {model.subtitle}
              </p>
            )}
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {onOpenInStudyTab && model && (
              <button
                type="button"
                onClick={() => onOpenInStudyTab(target, model.guideType)}
                className="hidden sm:inline-flex items-center gap-1 px-2.5 py-1 rounded-[4px] border border-[#2B2823] bg-[#1A1916] hover:bg-[#22201C] text-[12px] text-[#B6B0A6] hover:text-[#EFECE6] transition-colors cursor-pointer"
              >
                <span>Open in Study</span>
                <ArrowUpRight className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
            )}
            <button
              ref={closeButtonRef}
              type="button"
              aria-label="Close study guide"
              onClick={onClose}
              className="p-1.5 rounded-[4px] text-[#8E887E] hover:text-[#EFECE6] hover:bg-[#22201C] transition-colors cursor-pointer"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>
        </div>

        {loading && !model ? (
          <div className="py-16 text-center text-[13px] text-[#8E887E]">
            Loading interactive board…
          </div>
        ) : error ? (
          <div role="alert" className="py-10 text-center space-y-3">
            <p className="text-[13.5px] text-[#CA6C6C]">{error}</p>
            <button
              type="button"
              onClick={() => setRetryNonce((n) => n + 1)}
              className="px-3 py-1.5 rounded-[4px] bg-[#24211D] hover:bg-[#2E2A25] border border-[#322E28] text-xs font-medium text-[#EFECE6] cursor-pointer"
            >
              Retry
            </button>
          </div>
        ) : model ? (
          <InteractiveStudyBoard
            model={model}
            compact
            coachDrawerOpen={coachDrawerOpen}
            onDrilldown={(dd) => {
              onClose();
              onDrilldown?.(dd);
            }}
            onPracticeTheme={
              onPracticeTheme
                ? (themeKey) => {
                    onClose();
                    onPracticeTheme(themeKey);
                  }
                : undefined
            }
            onAskCoachPosition={onAskCoachPosition}
            onLiveStudyContextChange={onLiveStudyContextChange}
          />
        ) : null}
      </div>
    </div>
  );
}
