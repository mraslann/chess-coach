import { useEffect, useMemo, useRef, useState } from "react";
import { MessageSquare, Plus, Send, X } from "lucide-react";
import {
  askGameCoach,
  askOverviewCoach,
  askStudyCoach,
  createGameCoachThread,
  getErrorMessage,
  getOverviewCoachBrief,
  getStudyCoachThreads,
  isAbortError,
  listGameCoachThreads,
} from "../../api/client";
import type {
  CoachingMessageRead,
  CoachingThreadRead,
  CoachNavigationAction,
  CoachStatusResponse,
  GameDetail,
  GameDrilldownDescriptor,
  GameListItem,
  OverviewFilterSlice,
  VerifiedBookLineAttachment,
  VerifiedVariationAttachment,
  WorkspaceTab,
} from "../../api/types";
import { formatWindowLabel } from "../../utils/format";
import { useLiveCoachSnapshot } from "../../utils/liveCoachStore";
import type {
  OverviewSectionTab,
  PracticeModeTab,
} from "../../utils/navigation";
import { CoachSetupPrompt } from "./CoachSetupPrompt";
import { OpeningBookPreviewModal } from "./OpeningBookPreviewModal";
import type { LiveStudyCoachContext } from "../study/InteractiveStudyBoard";

export interface LiveGameCoachContext {
  game: GameListItem;
  detail: GameDetail | null;
  activeMainLinePly: number;
  inVariation: boolean;
  activeVariationBranchUci: string[];
  anchorLabel: string;
  canAskClockPrompt: boolean;
  jumpToPly: (ply: number) => void;
  previewVariation: (variation: VerifiedVariationAttachment) => void;
}

export interface LiveDrillCoachContext {
  gameId: number;
  anchorPly: number;
  anchorLabel: string;
  variationMovesUci?: string[];
}

interface FloatingCoachDrawerProps {
  activeTab: WorkspaceTab;
  practiceMode?: PracticeModeTab;
  hideLauncher?: boolean;
  hasStudyModalOpen?: boolean;
  mobileAboveBottomBar?: boolean;
  overviewSection: OverviewSectionTab;
  overviewFilters: OverviewFilterSlice;
  liveGame?: LiveGameCoachContext | null;
  liveStudy?: LiveStudyCoachContext | null;
  studyOpenRequest?: { nonce: number; context: LiveStudyCoachContext } | null;
  liveDrill?: LiveDrillCoachContext | null;
  drillOpenRequest?: { nonce: number; context: LiveDrillCoachContext } | null;
  onOpenChange?: (open: boolean) => void;
  coachStatus: CoachStatusResponse | null;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
  onNavigateCoachAction?: (action: CoachNavigationAction) => void;
}

function canonicalSliceKey(filters: OverviewFilterSlice): string {
  return `${filters.time_class}|${filters.color}|${filters.rated}|${filters.window}`;
}

function overviewSectionLabel(section: OverviewSectionTab): string {
  switch (section) {
    case "habits":
      return "Habits";
    case "openings":
      return "Openings";
    case "performance":
      return "Performance";
    case "coach":
      return "Coach brief";
    default:
      return "Summary";
  }
}

interface QuickPromptSpec {
  label: string;
  question: string;
}

function buildQuickPrompts(
  isStudyMode: boolean,
  isGameMode: boolean,
  isDrillMode: boolean,
  overviewSection: OverviewSectionTab,
  liveGame: LiveGameCoachContext | null,
  liveStudy: LiveStudyCoachContext | null
): QuickPromptSpec[] {
  if (isDrillMode) {
    return [
      {
        label: "Why was my move a mistake?",
        question:
          "Explain why my original game move here lost ground and why the best fix works in plain language.",
      },
      {
        label: "How do I spot this in games?",
        question:
          "What practical cue or checklist should I use during a live game to spot this idea before moving?",
      },
      {
        label: "Evaluate this position",
        question:
          "Walk me through material, king safety, piece activity, pawn structure, and concrete threats in this drill position.",
      },
    ];
  }

  if (isStudyMode && liveStudy) {
    if (liveStudy.guideType === "analysis_lab") {
      return [
        {
          label: "Evaluate this position",
          question:
            "Walk me through material, king safety, piece activity, pawn structure, and immediate threats in this Analysis Lab position.",
        },
        {
          label: "Best plan here?",
          question:
            "What is the cleanest strategic plan and candidate move sequence for the side to move here?",
        },
        {
          label: "Check for tactics",
          question:
            "Are there any tactical motifs, forcing checks, captures, or hidden threats I should watch out for in this position?",
        },
      ];
    }
    return [
      {
        label: "Explain this plan",
        question:
          "Explain the core plan and key squares in this exact study position in plain language.",
      },
      {
        label: "What if opponent plays differently?",
        question:
          "What are the most realistic alternative replies for the opponent here, and how should I meet them?",
      },
      {
        label: "Evaluate this position",
        question:
          "Walk me through material, king safety, piece activity, pawn structure, and immediate threats in this exact position.",
      },
      {
        label: "Common mistake here?",
        question:
          "What is the most common mistake players make from this position, and how do I avoid it?",
      },
    ];
  }

  if (isGameMode && liveGame) {
    const prompts: QuickPromptSpec[] = [
      {
        label: "Why was this a mistake?",
        question:
          "Explain why this move was good or a mistake and what the best continuation achieves.",
      },
      {
        label: "Evaluate position",
        question:
          "Walk me through how to evaluate this position: material, king safety, piece activity, pawn structure, and immediate threats, plus the best plan.",
      },
      {
        label: "Opening ideas?",
        question:
          "What are the main strategic ideas and typical plans for both sides in this game's opening, and where did I follow or drift from them?",
      },
    ];
    if (liveGame.canAskClockPrompt) {
      prompts.push({
        label: "Think time?",
        question: "Was my think time on this move justified by the position?",
      });
    }
    return prompts;
  }

  switch (overviewSection) {
    case "habits":
      return [
        {
          label: "Top leak to fix?",
          question:
            "Based on my Habits diagnostics, which recurring strategic leak is costing me the most and how should I fix it in practical games?",
        },
        {
          label: "Endgame training?",
          question:
            "Looking at my Endgame Playbook results, which endgame type hurts me most and what concrete rules should I drill?",
        },
        {
          label: "Tilt & fatigue?",
          question:
            "Do my session and tilt numbers show I lose points after consecutive losses or in long sessions? What stop-loss rule fits my data?",
        },
      ];
    case "openings":
      return [
        {
          label: "Weakest opening?",
          question:
            "Which opening in my current slice is costing me the most points, and what concrete fix or counter-line should I study?",
        },
        {
          label: "Main opening ideas",
          question:
            "Explain the core strategic ideas and typical middlegame plans of my most-played openings so I understand why the moves are played.",
        },
        {
          label: "New opening to try?",
          question:
            "Suggest a style-matched opening I should consider adding to my repertoire based on my stats, with a starter line.",
        },
      ];
    case "performance":
      return [
        {
          label: "Dropping winning games?",
          question:
            "Looking at my conversion and resilience numbers, where am I giving away winning positions and how do I close them out cleanly?",
        },
        {
          label: "Time management?",
          question:
            "How is my time-trouble accuracy compared to normal clock play, and what practical pacing adjustment should I make?",
        },
        {
          label: "Weakest phase?",
          question:
            "Which game phase (opening, middlegame, or endgame) is dragging my score down most in this slice, and why?",
        },
      ];
    default:
      return [
        {
          label: "Focus this week?",
          question:
            "Given my overall overview, openings, and habits in this slice, what are the top two things I should focus on this week?",
        },
        {
          label: "What shifted recently?",
          question:
            "What meaningfully improved or slipped in my recent games compared to my prior baseline?",
        },
        {
          label: "Biggest strength?",
          question:
            "What parts of my play are genuine strengths I should lean into right now?",
        },
      ];
  }
}

export function FloatingCoachDrawer({
  activeTab,
  practiceMode = "drills",
  hideLauncher = false,
  hasStudyModalOpen = false,
  mobileAboveBottomBar = false,
  overviewSection,
  overviewFilters,
  liveGame: liveGameProp,
  liveStudy: liveStudyProp,
  studyOpenRequest = null,
  liveDrill: liveDrillProp,
  drillOpenRequest = null,
  onOpenChange,
  coachStatus,
  onDrilldown,
  onNavigateCoachAction,
}: FloatingCoachDrawerProps) {
  const storeSnap = useLiveCoachSnapshot();
  const liveGame =
    liveGameProp !== undefined
      ? liveGameProp
      : activeTab === "games"
        ? storeSnap.game
        : null;
  const liveStudy =
    liveStudyProp !== undefined
      ? liveStudyProp
      : hasStudyModalOpen
        ? storeSnap.modalStudy
        : activeTab === "practice" && practiceMode === "guides"
          ? storeSnap.tabStudy
          : activeTab === "practice" && practiceMode === "board"
            ? storeSnap.lab
            : null;
  const liveDrill =
    liveDrillProp !== undefined
      ? liveDrillProp
      : activeTab === "practice" && practiceMode === "drills"
        ? storeSnap.drill
        : null;
  const [open, setOpen] = useState(false);
  const [threads, setThreads] = useState<CoachingThreadRead[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<number | null>(null);
  const [loadingThreads, setLoadingThreads] = useState(false);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastFailedQuestion, setLastFailedQuestion] = useState<string | null>(
    null
  );
  const [previewBookLine, setPreviewBookLine] =
    useState<VerifiedBookLineAttachment | null>(null);

  const configured = Boolean(coachStatus?.configured);
  const activeStudy = liveStudy ?? null;
  const isStudyMode = activeStudy !== null;
  const activeDrill =
    activeTab === "practice" && practiceMode === "drills"
      ? (liveDrill ?? null)
      : null;
  const isDrillMode = !isStudyMode && activeDrill !== null;
  const isGameMode =
    !isStudyMode && !isDrillMode && activeTab === "games" && liveGame !== null;
  const sliceKey = canonicalSliceKey(overviewFilters);
  const scopeKey = isStudyMode
    ? `study:${activeStudy.guideType}:${activeStudy.guideSlug}`
    : isDrillMode
      ? `game:${activeDrill.gameId}`
      : isGameMode
        ? `game:${liveGame.game.id}`
        : `overview:${sliceKey}`;

  // Sync drawer open state outward (for layered Escape and keyboard guards)
  useEffect(() => {
    onOpenChange?.(open);
  }, [open, onOpenChange]);

  // Open drawer when an explicit "Ask coach about this position" button is clicked
  const lastStudyNonceRef = useRef<number | null>(null);
  useEffect(() => {
    if (
      studyOpenRequest &&
      studyOpenRequest.nonce !== lastStudyNonceRef.current
    ) {
      lastStudyNonceRef.current = studyOpenRequest.nonce;
      setOpen(true);
    }
  }, [studyOpenRequest]);

  const lastDrillNonceRef = useRef<number | null>(null);
  useEffect(() => {
    if (
      drillOpenRequest &&
      drillOpenRequest.nonce !== lastDrillNonceRef.current
    ) {
      lastDrillNonceRef.current = drillOpenRequest.nonce;
      setOpen(true);
    }
  }, [drillOpenRequest]);

  const activeScopeRef = useRef<string>(scopeKey);
  activeScopeRef.current = scopeKey;
  const askAbortRef = useRef<AbortController | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const activeThread = useMemo(() => {
    if (activeThreadId !== null) {
      return threads.find((t) => t.id === activeThreadId) ?? threads[0] ?? null;
    }
    return threads[0] ?? null;
  }, [threads, activeThreadId]);

  const quickPrompts = useMemo(
    () =>
      buildQuickPrompts(
        isStudyMode,
        isGameMode,
        isDrillMode,
        overviewSection,
        liveGame,
        activeStudy
      ),
    [isStudyMode, isGameMode, isDrillMode, overviewSection, liveGame, activeStudy]
  );

  // Close drawer cleanly on Escape
  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape" && !previewBookLine) {
        setOpen(false);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, previewBookLine]);

  // Focus input gently when drawer opens
  useEffect(() => {
    if (open && configured) {
      const id = window.setTimeout(() => {
        inputRef.current?.focus();
      }, 40);
      return () => window.clearTimeout(id);
    }
  }, [open, configured]);

  // Hydrate persisted threads for the current page scope whenever drawer is open
  useEffect(() => {
    askAbortRef.current?.abort();
    setBusy(false);
    setError(null);
    setLastFailedQuestion(null);
    setThreads([]);
    setActiveThreadId(null);

    if (!open || !configured) {
      setLoadingThreads(false);
      return;
    }

    const targetScope = scopeKey;
    const controller = new AbortController();
    setLoadingThreads(true);

    const loadPromise = isStudyMode
      ? getStudyCoachThreads(
          activeStudy.guideType,
          activeStudy.guideSlug,
          controller.signal
        ).then((res) => res.threads)
      : isDrillMode && activeDrill
        ? listGameCoachThreads(activeDrill.gameId, controller.signal).then(
            (res) => res.threads
          )
        : isGameMode
          ? listGameCoachThreads(liveGame.game.id, controller.signal).then(
              (res) => res.threads
            )
          : getOverviewCoachBrief(overviewFilters, controller.signal).then(
              (res) => res.threads
            );

    loadPromise
      .then((loaded) => {
        if (activeScopeRef.current !== targetScope) return;
        setThreads(loaded);
        setActiveThreadId(loaded[0]?.id ?? null);
      })
      .catch((err: unknown) => {
        if (isAbortError(err) || activeScopeRef.current !== targetScope) return;
        setError(getErrorMessage(err, "Couldn't load previous coach messages."));
      })
      .finally(() => {
        if (activeScopeRef.current === targetScope) {
          setLoadingThreads(false);
        }
      });

    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, configured, scopeKey]);

  // Keep latest message visible
  useEffect(() => {
    if (!open) return;
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [open, activeThread?.messages.length, busy]);

  async function handleNewChat() {
    if (!configured || busy) return;
    const targetGameId =
      isDrillMode && activeDrill
        ? activeDrill.gameId
        : isGameMode && liveGame
          ? liveGame.game.id
          : null;
    if (targetGameId !== null) {
      const targetScope = scopeKey;
      setError(null);
      try {
        const created = await createGameCoachThread(targetGameId);
        if (activeScopeRef.current !== targetScope) return;
        setThreads((prev) => [created, ...prev]);
        setActiveThreadId(created.id);
        setDraft("");
      } catch (err: unknown) {
        if (activeScopeRef.current !== targetScope) return;
        setError(getErrorMessage(err, "Couldn't start a new chat."));
      }
      return;
    }
    // Overview mode: clearing activeThreadId starts a fresh server thread on next send
    setActiveThreadId(-1);
    setDraft("");
    setError(null);
  }

  async function submitQuestion(rawQuestion?: string) {
    const q = (rawQuestion ?? draft).trim();
    if (!q || busy || !configured) return;

    const targetScope = scopeKey;
    askAbortRef.current?.abort();
    const controller = new AbortController();
    askAbortRef.current = controller;
    setBusy(true);
    setError(null);
    setLastFailedQuestion(null);

    try {
      if (isStudyMode && activeStudy) {
        const res = await askStudyCoach(
          {
            thread_id:
              activeThreadId === -1
                ? null
                : activeThreadId ?? activeThread?.id ?? null,
            question: q,
            guide_type: activeStudy.guideType,
            guide_slug: activeStudy.guideSlug,
            guide_title: activeStudy.guideTitle,
            scenario_label: activeStudy.scenarioLabel,
            root_fen: activeStudy.rootFen,
            moves_uci: activeStudy.movesUci,
          },
          controller.signal
        );
        if (activeScopeRef.current !== targetScope) return;
        setDraft("");
        setThreads((prev) => {
          const others = prev.filter((t) => t.id !== res.thread.id);
          return [res.thread, ...others];
        });
        setActiveThreadId(res.thread.id);
      } else if (isDrillMode && activeDrill) {
        const res = await askGameCoach(
          activeDrill.gameId,
          {
            thread_id:
              activeThreadId && activeThreadId > 0
                ? activeThreadId
                : activeThread?.id ?? null,
            question: q,
            anchor_ply: activeDrill.anchorPly,
            variation_moves_uci: activeDrill.variationMovesUci ?? [],
          },
          controller.signal
        );
        if (activeScopeRef.current !== targetScope) return;
        setDraft("");
        setThreads((prev) => {
          const others = prev.filter((t) => t.id !== res.thread.id);
          return [res.thread, ...others];
        });
        setActiveThreadId(res.thread.id);
      } else if (isGameMode && liveGame) {
        const res = await askGameCoach(
          liveGame.game.id,
          {
            thread_id:
              activeThreadId && activeThreadId > 0
                ? activeThreadId
                : activeThread?.id ?? null,
            question: q,
            anchor_ply: liveGame.activeMainLinePly,
            variation_moves_uci: liveGame.inVariation
              ? liveGame.activeVariationBranchUci
              : [],
          },
          controller.signal
        );
        if (activeScopeRef.current !== targetScope) return;
        setDraft("");
        setThreads((prev) => {
          const others = prev.filter((t) => t.id !== res.thread.id);
          return [res.thread, ...others];
        });
        setActiveThreadId(res.thread.id);
      } else {
        const res = await askOverviewCoach(
          overviewFilters,
          {
            thread_id:
              activeThreadId === -1
                ? null
                : activeThreadId ?? activeThread?.id ?? null,
            question: q,
            page_context: overviewSection,
          },
          controller.signal
        );
        if (activeScopeRef.current !== targetScope) return;
        setDraft("");
        setThreads((prev) => {
          const others = prev.filter((t) => t.id !== res.thread.id);
          return [res.thread, ...others];
        });
        setActiveThreadId(res.thread.id);
      }
    } catch (err: unknown) {
      if (isAbortError(err) || activeScopeRef.current !== targetScope) return;
      setLastFailedQuestion(q);
      setError(getErrorMessage(err, "Couldn't reach the coach right now."));
    } finally {
      if (activeScopeRef.current === targetScope) {
        setBusy(false);
      }
    }
  }

  const launcherContextTag = isStudyMode
    ? activeStudy.inCustomLine
      ? "Exploring"
      : activeStudy.guideTitle
    : isDrillMode && activeDrill
      ? activeDrill.anchorLabel
      : isGameMode
        ? liveGame.inVariation
          ? "Variation"
          : liveGame.anchorLabel
        : activeTab === "practice"
          ? practiceMode === "openings"
            ? "Opening Trainer"
            : practiceMode === "guides"
              ? "Study Guides"
              : practiceMode === "board"
                ? "Free Board"
                : "Mistake Drills"
          : activeTab === "coach"
            ? "Coach"
            : overviewSectionLabel(overviewSection);

  const headerContextLine = isStudyMode
    ? `${activeStudy.guideTitle}${
        activeStudy.scenarioLabel ? ` · ${activeStudy.scenarioLabel}` : ""
      }${activeStudy.inCustomLine ? " · Custom line" : ""}`
    : isDrillMode && activeDrill
      ? `Drill · ${activeDrill.anchorLabel}`
      : isGameMode
        ? `${liveGame.game.opening_name || "Current game"} · ${liveGame.anchorLabel}`
        : `${overviewSectionLabel(overviewSection)} · ${formatWindowLabel(
            overviewFilters.window
          )}`;

  const visibleMessages: CoachingMessageRead[] =
    activeThreadId === -1 ? [] : activeThread?.messages ?? [];

  return (
    <>
      {!open ? (
        hideLauncher ? null : (
        <button
          type="button"
          onClick={() => setOpen(true)}
          aria-label="Open floating Ask coach drawer"
          data-floating-coach-launcher="true"
          data-tour-target="ask-coach"
          className={`fixed ${
            mobileAboveBottomBar
              ? "bottom-[calc(3.5rem+env(safe-area-inset-bottom,0px))] min-[900px]:bottom-[calc(1.25rem+env(safe-area-inset-bottom,0px))]"
              : "bottom-[calc(0.75rem+env(safe-area-inset-bottom,0px))] sm:bottom-[calc(1.25rem+env(safe-area-inset-bottom,0px))]"
          } right-[calc(0.75rem+env(safe-area-inset-right,0px))] sm:right-[calc(1.25rem+env(safe-area-inset-right,0px))] z-[45] w-11 h-11 sm:w-auto sm:h-11 px-0 sm:px-4 rounded-full bg-[#191714] hover:bg-[#23201C] border border-[#C89B54]/50 hover:border-[#C89B54]/80 text-[#EFECE6] shadow-[0_10px_28px_rgba(0,0,0,0.6)] inline-flex items-center justify-center sm:justify-start gap-2.5 text-[13px] font-medium transition-colors cursor-pointer`}
        >
          <MessageSquare
            className="w-4 h-4 text-[#C89B54] shrink-0"
            aria-hidden="true"
          />
          <span className="hidden sm:inline">Ask coach</span>
          <span className="hidden sm:inline-flex items-center gap-1.5 text-[11.5px] font-normal text-[#9A948A] pl-2 border-l border-[#2F2B25] max-w-[140px] truncate tabular">
            {launcherContextTag}
          </span>
        </button>
        )
      ) : (
        <aside
          role="dialog"
          aria-label="Ask coach"
          data-floating-coach-drawer="true"
          className="fixed bottom-[calc(0.75rem+env(safe-area-inset-bottom,0px))] right-[calc(0.75rem+env(safe-area-inset-right,0px))] sm:bottom-[calc(1.25rem+env(safe-area-inset-bottom,0px))] sm:right-[calc(1.25rem+env(safe-area-inset-right,0px))] z-50 w-[min(420px,calc(100vw-24px))] h-[min(560px,calc(100dvh-84px-env(safe-area-inset-top,0px)-env(safe-area-inset-bottom,0px)))] bg-[#161513] border border-[#2D2924] rounded-[8px] shadow-[0_20px_54px_rgba(0,0,0,0.72)] flex flex-col overflow-hidden"
        >
          {/* Drawer Header */}
          <div className="shrink-0 px-4 py-3 border-b border-[#24211D] bg-[#191714] flex items-center justify-between gap-2">
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <MessageSquare
                  className="w-3.5 h-3.5 text-[#C89B54] shrink-0"
                  aria-hidden="true"
                />
                <h2 className="text-[13.5px] font-semibold text-[#EFECE6]">
                  Ask coach
                </h2>
              </div>
              <p
                data-floating-coach-context="true"
                className="mt-0.5 text-[11.5px] text-[#9A948A] truncate tabular"
              >
                {headerContextLine}
              </p>
            </div>

            <div className="flex items-center gap-1 shrink-0">
              {configured && visibleMessages.length > 0 && (
                <button
                  type="button"
                  onClick={() => {
                    void handleNewChat();
                  }}
                  disabled={busy}
                  title="Start a new chat"
                  className="h-7 px-2 rounded-[4px] text-[11.5px] text-[#9A948A] hover:text-[#EFECE6] hover:bg-[#23201C] inline-flex items-center gap-1 transition-colors disabled:opacity-45 cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>New</span>
                </button>
              )}
              <button
                type="button"
                aria-label="Close Ask coach"
                onClick={() => setOpen(false)}
                className="w-7 h-7 rounded-[4px] text-[#8E887E] hover:text-[#EFECE6] hover:bg-[#23201C] inline-flex items-center justify-center transition-colors cursor-pointer"
              >
                <X className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>
          </div>

          {/* Drawer Body */}
          {!configured ? (
            <div className="flex-1 overflow-y-auto p-4">
              <CoachSetupPrompt
                title="AI Coach"
                setupHint={coachStatus?.setup_hint ?? null}
                compact
              />
            </div>
          ) : (
            <>
              <div className="flex-1 min-h-0 overflow-y-auto px-4 py-3.5 space-y-3">
                {loadingThreads ? (
                  <p className="text-[12.5px] text-[#8E887E]">
                    Loading conversation…
                  </p>
                ) : visibleMessages.length === 0 ? (
                  <div className="space-y-3 pt-1">
                    <p className="text-[12.5px] text-[#9A948A] leading-relaxed">
                      {isStudyMode
                        ? "Ask about this study position, alternative opponent replies, or your custom moves. Every line is verified with Stockfish."
                        : isGameMode
                          ? "Ask about the exact board position, candidate lines, or opening ideas. Every answer is checked with Stockfish."
                          : `Ask about what you're viewing in ${overviewSectionLabel(
                              overviewSection
                            )}. Every answer is grounded in your real archive stats.`}
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      {quickPrompts.map((p) => (
                        <button
                          key={p.label}
                          type="button"
                          disabled={busy}
                          onClick={() => {
                            void submitQuestion(p.question);
                          }}
                          className="px-2.5 py-1.5 rounded-[5px] bg-[#1E1C19] hover:bg-[#272420] border border-[#2D2924] text-[12px] text-[#D8D3C9] hover:text-[#EFECE6] transition-colors disabled:opacity-50 cursor-pointer text-left"
                        >
                          {p.label}
                        </button>
                      ))}
                    </div>
                  </div>
                ) : (
                  <>
                    {visibleMessages.map((msg) => {
                      const isUser = msg.role === "user";
                      const citations = msg.attachments?.move_citations ?? [];
                      const variations = msg.attachments?.variations ?? [];
                      const drilldowns = msg.attachments?.drilldowns ?? [];
                      const bookLines = msg.attachments?.book_lines ?? [];
                      const navActions =
                        msg.attachments?.navigation_actions ?? [];

                      return (
                        <div
                          key={msg.id}
                          className={`rounded-[6px] px-3 py-2.5 text-[12.5px] leading-relaxed ${
                            isUser
                              ? "bg-[#201D18] border border-[#322C22] text-[#EFECE6] ml-6"
                              : "bg-[#121110] border border-[#23201C] text-[#D8D3C9] mr-2"
                          }`}
                        >
                          {isUser && msg.anchor_label && (
                            <div className="text-[10.5px] text-[#C89B54] mb-1 tabular">
                              {msg.anchor_label}
                            </div>
                          )}
                          <p className="whitespace-pre-wrap break-words">
                            {msg.content}
                          </p>

                          {!isUser &&
                            (citations.length > 0 ||
                              variations.length > 0 ||
                              drilldowns.length > 0 ||
                              bookLines.length > 0 ||
                              navActions.length > 0) && (
                              <div className="mt-2.5 pt-2 border-t border-[#221F1B] flex flex-wrap gap-1.5">
                                {isGameMode &&
                                  liveGame &&
                                  citations.map((cit, idx) => (
                                    <button
                                      key={`cit-${msg.id}-${idx}`}
                                      type="button"
                                      onClick={() => liveGame.jumpToPly(cit.ply)}
                                      className="px-2 py-0.5 rounded-[4px] bg-[#1D1B18] hover:bg-[#272420] border border-[#332E28] text-[11.5px] text-[#C89B54] tabular transition-colors cursor-pointer"
                                    >
                                      {cit.label}
                                    </button>
                                  ))}
                                {isStudyMode &&
                                  activeStudy &&
                                  variations.map((v, idx) => (
                                    <button
                                      key={`svar-${msg.id}-${idx}`}
                                      type="button"
                                      onClick={() =>
                                        activeStudy.playVariationOnStudyBoard(
                                          msg.anchor_fen ??
                                            v.anchor_fen ??
                                            null,
                                          v
                                        )
                                      }
                                      className="px-2 py-0.5 rounded-[4px] bg-[#1E1C18] hover:bg-[#28241E] border border-[#C89B54]/40 text-[11.5px] text-[#EFECE6] transition-colors cursor-pointer"
                                    >
                                      Play on board: {v.label}
                                    </button>
                                  ))}
                                {isGameMode &&
                                  liveGame &&
                                  variations.map((v, idx) => (
                                    <button
                                      key={`var-${msg.id}-${idx}`}
                                      type="button"
                                      onClick={() =>
                                        liveGame.previewVariation(v)
                                      }
                                      className="px-2 py-0.5 rounded-[4px] bg-[#1E1C18] hover:bg-[#28241E] border border-[#C89B54]/40 text-[11.5px] text-[#EFECE6] transition-colors cursor-pointer"
                                    >
                                      Play: {v.label}
                                    </button>
                                  ))}
                                {navActions.map((nav, idx) =>
                                  onNavigateCoachAction ? (
                                    <button
                                      key={`nav-${msg.id}-${idx}`}
                                      type="button"
                                      onClick={() => {
                                        onNavigateCoachAction(nav);
                                        setOpen(false);
                                      }}
                                      className="px-2 py-0.5 rounded-[4px] bg-[#241E15] hover:bg-[#2F261A] border border-[#C89B54]/55 text-[11.5px] font-medium text-[#EFECE6] transition-colors cursor-pointer"
                                    >
                                      {nav.label} →
                                    </button>
                                  ) : null
                                )}
                                {drilldowns.map((dd, idx) => (
                                  <button
                                    key={`dd-${msg.id}-${idx}`}
                                    type="button"
                                    onClick={() => {
                                      onDrilldown(dd);
                                    }}
                                    className="px-2 py-0.5 rounded-[4px] bg-[#1D1B18] hover:bg-[#272420] border border-[#C89B54]/40 text-[11.5px] text-[#C89B54] transition-colors cursor-pointer"
                                  >
                                    {dd.label}
                                  </button>
                                ))}
                                {bookLines.map((bl, idx) => (
                                  <button
                                    key={`bl-${msg.id}-${idx}`}
                                    type="button"
                                    onClick={() => setPreviewBookLine(bl)}
                                    className="px-2 py-0.5 rounded-[4px] bg-[#1D1B18] hover:bg-[#272420] border border-[#332E28] text-[11.5px] text-[#EFECE6] transition-colors cursor-pointer"
                                  >
                                    Preview: {bl.opening_name}
                                  </button>
                                ))}
                              </div>
                            )}
                        </div>
                      );
                    })}

                    {/* Compact follow-up quick prompts after conversation starts */}
                    {!busy && (
                      <div className="pt-1 flex flex-wrap gap-1.5">
                        {quickPrompts.slice(0, 3).map((p) => (
                          <button
                            key={`fu-${p.label}`}
                            type="button"
                            onClick={() => {
                              void submitQuestion(p.question);
                            }}
                            className="px-2 py-1 rounded-[4px] bg-[#1A1815] hover:bg-[#23201C] border border-[#282520] text-[11px] text-[#9A948A] hover:text-[#EFECE6] transition-colors cursor-pointer"
                          >
                            {p.label}
                          </button>
                        ))}
                      </div>
                    )}
                  </>
                )}

                {busy && (
                  <div className="rounded-[6px] px-3 py-2 bg-[#121110] border border-[#23201C] text-[12px] text-[#C89B54] mr-2">
                    Checking position and stats…
                  </div>
                )}

                {error && (
                  <div
                    role="alert"
                    className="px-3 py-2 rounded-[5px] bg-[#181614] border border-[#2F2724] text-[12px] text-[#CA6C6C] flex items-center justify-between gap-2"
                  >
                    <span className="leading-snug">{error}</span>
                    {lastFailedQuestion && (
                      <button
                        type="button"
                        onClick={() => {
                          void submitQuestion(lastFailedQuestion);
                        }}
                        className="text-[#EFECE6] hover:text-[#C89B54] font-medium shrink-0 cursor-pointer"
                      >
                        Retry
                      </button>
                    )}
                  </div>
                )}

                <div ref={messagesEndRef} />
              </div>

              {/* Input Footer */}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void submitQuestion();
                }}
                className="shrink-0 p-3 pb-[calc(0.75rem+env(safe-area-inset-bottom,0px))] border-t border-[#24211D] bg-[#141311] flex items-center gap-2"
              >
                <input
                  ref={inputRef}
                  type="text"
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  disabled={busy}
                  placeholder={
                    isStudyMode
                      ? `Ask about ${activeStudy.guideTitle}…`
                      : isGameMode
                        ? `Ask about ${liveGame.anchorLabel}…`
                        : `Ask about ${overviewSectionLabel(
                            overviewSection
                          ).toLowerCase()}…`
                  }
                  className="flex-1 min-w-0 h-9 px-3 rounded-[5px] bg-[#1B1916] border border-[#2D2924] focus:border-[#C89B54]/70 focus:outline-none text-[12.5px] text-[#EFECE6] placeholder:text-[#6E6961] disabled:opacity-50"
                />
                <button
                  type="submit"
                  disabled={busy || !draft.trim()}
                  aria-label="Send question"
                  className="h-9 px-3 rounded-[5px] bg-[#C89B54] hover:bg-[#D4A962] disabled:bg-[#2A2621] disabled:text-[#6E6961] text-[#141311] text-[12.5px] font-semibold inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer disabled:cursor-not-allowed shrink-0"
                >
                  <Send className="w-3.5 h-3.5" aria-hidden="true" />
                </button>
              </form>
            </>
          )}
        </aside>
      )}

      {previewBookLine && (
        <OpeningBookPreviewModal
          bookLine={previewBookLine}
          onClose={() => setPreviewBookLine(null)}
        />
      )}
    </>
  );
}
