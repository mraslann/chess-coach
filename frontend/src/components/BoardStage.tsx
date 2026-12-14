import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  ChevronsLeft,
  ChevronsRight,
  Volume2,
  VolumeX,
} from "lucide-react";
import {
  evaluatePosition,
  getErrorMessage,
  isAbortError,
} from "../api/client";
import type {
  CoachStatusResponse,
  DepthPreset,
  EvaluatePositionResponse,
  GameAnalysisSummary,
  GameDetail,
  GameDrilldownDescriptor,
  GameListItem,
  GamePly,
  PlayerColor,
  TopPvLine,
  VerifiedVariationAttachment,
} from "../api/types";
import {
  loadSoundEnabled,
  playChessMoveSound,
  saveSoundEnabled,
} from "../utils/chessAudio";
import {
  buildMovePairRows,
  buildPvTokens,
  extractClocksAtPly,
  formatAccuracy,
  formatClockSeconds,
  formatLocalDate,
  formatMoveCount,
  formatOutcomeSummary,
  formatResultLabel,
  formatTermination,
  formatTimeClass,
  formatTimeControl,
  getClassificationMeta,
  isNoteworthyClassification,
} from "../utils/format";
import {
  getBoardLegalityState,
  isPromotionMove,
  type PromotionPiece,
  uciToSquares,
} from "../workbench/chessRules";
import { resolveDeepLinkTarget } from "../workbench/deepLinkTarget";
import {
  buildClockSeries,
  buildEvalSeries,
  buildPhaseBreakdown,
  getCriticalPlies,
  getCriticalStepperState,
} from "../workbench/gameMetrics";
import {
  backToMainLine,
  canStepBackward,
  canStepForward,
  clearAllVariations,
  createInitialVariationState,
  deleteVariation,
  getActiveBoardSnapshot,
  getActiveLineMovesUci,
  getActiveVariationBranchUci,
  getActiveVariationNode,
  getPositionCacheKey,
  hasAnyVariations,
  insertContinuationAtAnchor,
  insertContinuationWithAnchorVariation,
  jumpToEnd,
  jumpToMainLinePly,
  jumpToStart,
  jumpToVariationNode,
  playMoveAtCursor,
  stepBackward,
  stepForward,
  type VariationAnchor,
  type WorkbenchVariationState,
} from "../workbench/variationTree";
import { AnalyzeGamePopover } from "./AnalyzeGamePopover";
import {
  ChessBoard,
  type ChessBoardMoveBadge,
} from "./board/ChessBoard";
import { PromotionPicker } from "./board/PromotionPicker";
import type { LiveGameCoachContext } from "./coach/FloatingCoachDrawer";
import { GameCoachPanel, type CoachSubTab } from "./coach/GameCoachPanel";
import { EvalBar } from "./EvalBar";
import { EngineLinesStrip } from "./workbench/EngineLinesStrip";
import { PhaseBreakdown } from "./workbench/PhaseBreakdown";
import { VariationScoresheet } from "./workbench/VariationScoresheet";
import { WorkbenchCharts } from "./workbench/WorkbenchCharts";

type EmptyStageReason = "empty-archive" | "no-matches" | "unselected";

interface PendingPromotion {
  from: string;
  to: string;
  color: PlayerColor;
}

interface BoardStageProps {
  game: GameListItem | null;
  detail: GameDetail | null;
  detailLoading: boolean;
  detailError: string | null;
  activeDrilldown: GameDrilldownDescriptor | null;
  isVisible: boolean;
  engineName: string;
  defaultDepth: number;
  minDepth: number;
  maxDepth: number;
  deepDepth: number;
  analysisActionLoading: boolean;
  analysisActionError: string | null;
  coachStatus?: CoachStatusResponse | null;
  onRetryDetail: () => void;
  onRequestAnalyze: (
    gameId: number,
    options?: {
      target_depth?: number;
      depth_preset?: DepthPreset;
      force?: boolean;
    }
  ) => Promise<void>;
  onSaveDefaultDepth: (depth: number) => Promise<void>;
  onBackToList?: () => void;
  onLiveCoachContextChange?: (context: LiveGameCoachContext | null) => void;
  onOpenOpeningGuide?: (familyKey: string, color: PlayerColor) => void;
  emptyReason?: EmptyStageReason;
  className?: string;
}

const LIVE_EVAL_DEBOUNCE_MS = 180;
const INTERACTIVE_EVAL_DEPTH = 14;
const INTERACTIVE_MULTIPV = 3;

function getEmptyStageCopy(emptyReason: EmptyStageReason): {
  heading: string;
  body: string;
} {
  switch (emptyReason) {
    case "no-matches":
      return {
        heading: "No games to display",
        body: "Clear or adjust your filters in the game list to view a board.",
      };
    case "empty-archive":
      return {
        heading: "No games to display",
        body: "Once standard chess games are synced, the latest position and scoresheet will appear here.",
      };
    case "unselected":
      return {
        heading: "Select a game",
        body: "Choose a game from your archive to inspect its position and scoresheet.",
      };
  }
}

function getOutcomeColorClass(result: GameListItem["player_result"]): string {
  switch (result) {
    case "win":
      return "text-[#68A27E]";
    case "loss":
      return "text-[#CA6C6C]";
    default:
      return "text-[#8E887E]";
  }
}

function formatActiveAnalysisLabel(
  analysisStatus: string,
  targetDepth: number | null,
  deepDepth: number
): string {
  const isDeepTarget =
    targetDepth !== null && targetDepth > 0 && targetDepth >= deepDepth;
  if (analysisStatus === "running") {
    return isDeepTarget ? `Analyzing (D${targetDepth})…` : "Analyzing…";
  }
  return isDeepTarget ? `Queued (D${targetDepth})` : "Queued";
}

function resolveStoredMainLineEval(
  hasEvaluationData: boolean,
  mainLinePly: number,
  summary: GameAnalysisSummary | null,
  activePly: GamePly | null
): {
  winProbWhite: number | null;
  evalCp: number | null;
  evalMate: number | null;
} {
  if (!hasEvaluationData) {
    return { winProbWhite: null, evalCp: null, evalMate: null };
  }
  if (mainLinePly === 0) {
    return {
      winProbWhite: summary?.initial_eval_win_prob_white ?? null,
      evalCp: summary?.initial_eval_cp ?? null,
      evalMate: summary?.initial_eval_mate ?? null,
    };
  }
  return {
    winProbWhite: activePly?.eval_win_prob_white ?? null,
    evalCp: activePly?.eval_cp ?? null,
    evalMate: activePly?.eval_mate ?? null,
  };
}

function parseFullmoveNumber(fen: string): number {
  const parts = fen.trim().split(/\s+/);
  if (parts.length >= 6) {
    const parsed = Number.parseInt(parts[5], 10);
    if (Number.isFinite(parsed) && parsed >= 1) return parsed;
  }
  return 1;
}

function computeInstantTerminalEval(
  terminalReason: string | null,
  turnColor: PlayerColor
): {
  winProbWhite: number;
  evalCp: number | null;
  evalMate: number | null;
} {
  if (terminalReason === "checkmate") {
    // If it is Black's turn and Black is mated, White delivered checkmate (100.0)
    const wp = turnColor === "black" ? 100.0 : 0.0;
    return { winProbWhite: wp, evalCp: null, evalMate: 0 };
  }
  return { winProbWhite: 50.0, evalCp: 0, evalMate: null };
}

export function BoardStage({
  game,
  detail,
  detailLoading,
  detailError,
  activeDrilldown,
  isVisible,
  engineName,
  defaultDepth,
  minDepth,
  maxDepth,
  deepDepth,
  analysisActionLoading,
  analysisActionError,
  coachStatus = null,
  onRetryDetail,
  onRequestAnalyze,
  onSaveDefaultDepth,
  onBackToList,
  onLiveCoachContextChange,
  onOpenOpeningGuide,
  emptyReason = "unselected",
  className = "",
}: BoardStageProps) {
  const [variationState, setVariationState] = useState<WorkbenchVariationState>(
    () => createInitialVariationState(0, 0)
  );
  const [flipped, setFlipped] = useState(false);
  const [showBestArrow, setShowBestArrow] = useState(true);
  const [liveEngineEnabled, setLiveEngineEnabled] = useState(true);
  const [soundEnabled, setSoundEnabled] = useState<boolean>(() =>
    loadSoundEnabled()
  );
  const prevAudioPosRef = useRef<{ gameId: number | null; posKey: string | null }>({
    gameId: null,
    posKey: null,
  });
  const [pendingPromotion, setPendingPromotion] =
    useState<PendingPromotion | null>(null);
  const [boardSyncVersion, setBoardSyncVersion] = useState(0);
  const [contextHint, setContextHint] = useState<string | null>(null);

  // Per-game live on-demand Stockfish evaluation cache keyed by positionCacheKey
  const [liveEvalCache, setLiveEvalCache] = useState<
    Record<string, EvaluatePositionResponse>
  >({});
  const [liveEvaluatingKey, setLiveEvaluatingKey] = useState<string | null>(
    null
  );
  const [liveEvalError, setLiveEvalError] = useState<string | null>(null);
  const [manualEvalTrigger, setManualEvalTrigger] = useState<{
    key: string;
    nonce: number;
  } | null>(null);
  const [studyTab, setStudyTab] = useState<"moves" | "coach">("moves");
  const [coachSubTab, setCoachSubTab] = useState<CoachSubTab>("review");

  const initializedForGameIdRef = useRef<number | null>(null);
  const scoresheetScrollRef = useRef<HTMLDivElement | null>(null);
  const activeMoveRef = useRef<HTMLButtonElement | null>(null);
  const activePositionKeyRef = useRef<string>("");
  const heroBoardColRef = useRef<HTMLDivElement | null>(null);
  const movesTabRef = useRef<HTMLButtonElement | null>(null);
  const coachTabRef = useRef<HTMLButtonElement | null>(null);

  const gameId = game?.id ?? null;
  const matchedDetail =
    gameId !== null && detail && detail.id === gameId ? detail : null;
  const totalPlies = matchedDetail?.plies.length ?? 0;

  // Reset variation state, orientation, live cache, and apply Overview deep-link
  // ONLY when switching to a different game (never discard active cursor/variations
  // when the SAME game refreshes in place after background analysis completes).
  useEffect(() => {
    if (gameId === null) {
      initializedForGameIdRef.current = null;
      setVariationState(createInitialVariationState(0, 0));
      setFlipped(false);
      setPendingPromotion(null);
      setContextHint(null);
      setLiveEvalCache({});
      setLiveEvaluatingKey(null);
      setLiveEvalError(null);
      setManualEvalTrigger(null);
      return;
    }

    if (matchedDetail) {
      if (initializedForGameIdRef.current !== gameId) {
        initializedForGameIdRef.current = gameId;
        const deepLink = resolveDeepLinkTarget(matchedDetail, activeDrilldown);
        setVariationState(
          createInitialVariationState(
            deepLink.targetPly,
            matchedDetail.plies.length
          )
        );
        setContextHint(deepLink.contextHint);
        setFlipped(false);
        setPendingPromotion(null);
        setLiveEvalCache({});
        setLiveEvaluatingKey(null);
        setLiveEvalError(null);
        setManualEvalTrigger(null);
      } else {
        // Same game refreshed in place: preserve variation tree & cursor cleanly
        setVariationState((prev) => {
          const clampedMain = Math.max(
            0,
            Math.min(prev.cursor.mainLinePly, matchedDetail.plies.length)
          );
          if (clampedMain === prev.cursor.mainLinePly) return prev;
          return {
            ...prev,
            cursor: { ...prev.cursor, mainLinePly: clampedMain },
          };
        });
      }
      return;
    }

    if (
      initializedForGameIdRef.current !== null &&
      initializedForGameIdRef.current !== gameId
    ) {
      initializedForGameIdRef.current = null;
    }
  }, [gameId, matchedDetail, activeDrilldown]);

  // Clear deep-link context hint immediately when drill-down banner is cleared
  useEffect(() => {
    if (!activeDrilldown) {
      setContextHint(null);
    }
  }, [activeDrilldown]);

  const effectiveVariationState = useMemo(() => {
    if (!matchedDetail) {
      return createInitialVariationState(0, 0);
    }
    if (initializedForGameIdRef.current !== matchedDetail.id) {
      const deepLink = resolveDeepLinkTarget(matchedDetail, activeDrilldown);
      return createInitialVariationState(
        deepLink.targetPly,
        matchedDetail.plies.length
      );
    }
    return variationState;
  }, [matchedDetail, variationState, activeDrilldown]);

  const inVariation = effectiveVariationState.cursor.mode === "variation";
  const activeMainLinePly = effectiveVariationState.cursor.mainLinePly;
  const activeVariationNode = getActiveVariationNode(effectiveVariationState);
  const anyVariations = hasAnyVariations(effectiveVariationState);

  const movePairRows = useMemo(
    () =>
      matchedDetail
        ? buildMovePairRows(matchedDetail.plies, matchedDetail.initial_fen)
        : [],
    [matchedDetail]
  );

  const moveNumberByPly = useMemo(() => {
    const map = new Map<number, number>();
    for (const row of movePairRows) {
      if (row.white) map.set(row.white.ply_number, row.moveNumber);
      if (row.black) map.set(row.black.ply_number, row.moveNumber);
    }
    return map;
  }, [movePairRows]);

  const activeMovesUci = useMemo(
    () =>
      matchedDetail
        ? getActiveLineMovesUci(effectiveVariationState, matchedDetail)
        : [],
    [effectiveVariationState, matchedDetail]
  );

  const activePositionKey = useMemo(
    () =>
      matchedDetail
        ? getPositionCacheKey(matchedDetail.initial_fen, activeMovesUci)
        : "",
    [matchedDetail, activeMovesUci]
  );
  activePositionKeyRef.current = activePositionKey;

  const boardSnapshot = useMemo(() => {
    if (!matchedDetail) {
      return {
        fen:
          game?.initial_fen ||
          "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        lastMove: undefined,
      };
    }
    return getActiveBoardSnapshot(effectiveVariationState, matchedDetail);
  }, [matchedDetail, effectiveVariationState, game?.initial_fen]);

  const legality = useMemo(
    () =>
      matchedDetail
        ? getBoardLegalityState(matchedDetail.initial_fen, activeMovesUci)
        : getBoardLegalityState(game?.initial_fen, []),
    [matchedDetail, activeMovesUci, game?.initial_fen]
  );

  const criticalPlies = useMemo(
    () => getCriticalPlies(matchedDetail),
    [matchedDetail]
  );
  const criticalStepper = useMemo(
    () =>
      getCriticalStepperState(criticalPlies, activeMainLinePly, inVariation),
    [criticalPlies, activeMainLinePly, inVariation]
  );

  const evalChartPoints = useMemo(
    () => buildEvalSeries(matchedDetail),
    [matchedDetail]
  );
  const clockChartSeries = useMemo(
    () => buildClockSeries(matchedDetail),
    [matchedDetail]
  );
  const phaseItems = useMemo(
    () => buildPhaseBreakdown(matchedDetail),
    [matchedDetail]
  );

  const analysisStatus = matchedDetail?.analysis_status ?? game?.analysis_status ?? "pending";
  const isAnalyzed = analysisStatus === "analyzed";
  const isQueuedOrRunning =
    analysisStatus === "queued" || analysisStatus === "running";
  const summary = matchedDetail?.analysis_summary ?? null;
  // Preserve prior persisted evaluations & charts during Re-analyze upgrades
  const hasEvaluationData = isAnalyzed || Boolean(summary);

  const cachedLiveEval = activePositionKey
    ? liveEvalCache[activePositionKey] ?? null
    : null;

  // Debounced, cancellable on-demand local Stockfish evaluation:
  // - Auto-triggers inside custom variations when liveEngineEnabled === true
  // - Never auto-fires on analyzed main-line positions (including m === N)
  // - Fires on explicit "Evaluate position" trigger for m === N or unanalyzed positions
  const shouldAutoEvaluate = Boolean(
    matchedDetail &&
      inVariation &&
      liveEngineEnabled &&
      !legality.isTerminal &&
      !cachedLiveEval
  );
  const isManualRequested = Boolean(
    matchedDetail &&
      manualEvalTrigger &&
      manualEvalTrigger.key === activePositionKey &&
      !legality.isTerminal &&
      !cachedLiveEval
  );

  useEffect(() => {
    setLiveEvalError(null);
    if (!matchedDetail || !activePositionKey) {
      setLiveEvaluatingKey(null);
      return;
    }
    if (!shouldAutoEvaluate && !isManualRequested) {
      setLiveEvaluatingKey((prev) =>
        prev === activePositionKey ? null : prev
      );
      return;
    }

    const requestKey = activePositionKey;
    const rootFen = matchedDetail.initial_fen ?? null;
    const movesCopy = [...activeMovesUci];
    const controller = new AbortController();
    const delayMs = isManualRequested ? 0 : LIVE_EVAL_DEBOUNCE_MS;

    const timerId = window.setTimeout(() => {
      setLiveEvaluatingKey(requestKey);
      setLiveEvalError(null);

      evaluatePosition(
        {
          root_fen: rootFen,
          moves_uci: movesCopy,
          depth: INTERACTIVE_EVAL_DEPTH,
          multipv: INTERACTIVE_MULTIPV,
        },
        controller.signal
      )
        .then((result) => {
          if (controller.signal.aborted) return;
          setLiveEvalCache((prev) => ({
            ...prev,
            [requestKey]: result,
          }));
          if (activePositionKeyRef.current === requestKey) {
            setLiveEvalError(null);
          }
        })
        .catch((err) => {
          if (isAbortError(err) || controller.signal.aborted) return;
          if (activePositionKeyRef.current === requestKey) {
            setLiveEvalError(
              getErrorMessage(
                err,
                "Local Stockfish evaluation unavailable."
              )
            );
          }
        })
        .finally(() => {
          if (!controller.signal.aborted) {
            setLiveEvaluatingKey((prev) =>
              prev === requestKey ? null : prev
            );
          }
        });
    }, delayMs);

    return () => {
      window.clearTimeout(timerId);
      controller.abort();
      setLiveEvaluatingKey((prev) => (prev === requestKey ? null : prev));
    };
  }, [
    matchedDetail,
    activePositionKey,
    activeMovesUci,
    shouldAutoEvaluate,
    isManualRequested,
    manualEvalTrigger,
  ]);

  const handleJumpMainLine = useCallback(
    (nextPly: number) => {
      if (!matchedDetail) return;
      initializedForGameIdRef.current = matchedDetail.id;
      setPendingPromotion(null);
      setVariationState((prev) =>
        jumpToMainLinePly(prev, matchedDetail.plies.length, nextPly)
      );
    },
    [matchedDetail]
  );

  const handleJumpVariation = useCallback(
    (nodeId: string) => {
      if (!matchedDetail) return;
      initializedForGameIdRef.current = matchedDetail.id;
      setPendingPromotion(null);
      setVariationState((prev) => jumpToVariationNode(prev, nodeId));
    },
    [matchedDetail]
  );

  const handleDeleteVariation = useCallback(
    (nodeId: string) => {
      if (!matchedDetail) return;
      initializedForGameIdRef.current = matchedDetail.id;
      setPendingPromotion(null);
      setVariationState((prev) => deleteVariation(prev, nodeId));
    },
    [matchedDetail]
  );

  const handleBackToMainLine = useCallback(() => {
    if (!matchedDetail) return;
    initializedForGameIdRef.current = matchedDetail.id;
    setPendingPromotion(null);
    setVariationState((prev) =>
      backToMainLine(prev, matchedDetail.plies.length)
    );
  }, [matchedDetail]);

  const handleClearVariations = useCallback(() => {
    if (!matchedDetail) return;
    initializedForGameIdRef.current = matchedDetail.id;
    setPendingPromotion(null);
    setVariationState((prev) =>
      clearAllVariations(prev, matchedDetail.plies.length)
    );
  }, [matchedDetail]);

  const handleBoardMove = useCallback(
    (from: string, to: string) => {
      if (!matchedDetail) return;
      initializedForGameIdRef.current = matchedDetail.id;
      const baseState = effectiveVariationState;
      const moves = getActiveLineMovesUci(baseState, matchedDetail);

      if (isPromotionMove(matchedDetail.initial_fen, moves, from, to)) {
        setPendingPromotion({
          from,
          to,
          color: legality.turnColor,
        });
        return;
      }

      const nextState = playMoveAtCursor(baseState, matchedDetail, from, to);
      if (nextState === baseState) {
        setBoardSyncVersion((v) => v + 1);
        return;
      }
      setVariationState(nextState);
    },
    [matchedDetail, effectiveVariationState, legality.turnColor]
  );

  const handleSelectPromotion = useCallback(
    (piece: PromotionPiece) => {
      if (!matchedDetail || !pendingPromotion) return;
      initializedForGameIdRef.current = matchedDetail.id;
      const { from, to } = pendingPromotion;
      setPendingPromotion(null);
      setVariationState((prev) =>
        playMoveAtCursor(prev, matchedDetail, from, to, piece)
      );
    },
    [matchedDetail, pendingPromotion]
  );

  const handleCancelPromotion = useCallback(() => {
    setPendingPromotion(null);
    setBoardSyncVersion((v) => v + 1);
  }, []);

  const handlePreviewPvFromCurrent = useCallback(
    (sanLine: string[], landMoveIndex: number) => {
      if (!matchedDetail || sanLine.length === 0) return;
      initializedForGameIdRef.current = matchedDetail.id;
      setPendingPromotion(null);
      setVariationState((prev) => {
        const anchor: VariationAnchor =
          prev.cursor.mode === "variation" && prev.cursor.variationNodeId
            ? { type: "variation", nodeId: prev.cursor.variationNodeId }
            : { type: "main", mainLinePly: prev.cursor.mainLinePly };
        return insertContinuationAtAnchor(
          prev,
          matchedDetail,
          anchor,
          sanLine,
          landMoveIndex
        );
      });
    },
    [matchedDetail]
  );

  const handlePreviewBetterLine = useCallback(
    (preMovePly: number, sanLine: string[], landMoveIndex = 0) => {
      if (!matchedDetail || sanLine.length === 0) return;
      initializedForGameIdRef.current = matchedDetail.id;
      setPendingPromotion(null);
      setVariationState((prev) =>
        insertContinuationAtAnchor(
          prev,
          matchedDetail,
          { type: "main", mainLinePly: Math.max(0, preMovePly) },
          sanLine,
          landMoveIndex
        )
      );
    },
    [matchedDetail]
  );

  const handleEvaluateOnDemand = useCallback(() => {
    if (!activePositionKey) return;
    setLiveEvalError(null);
    setManualEvalTrigger((prev) => ({
      key: activePositionKey,
      nonce: (prev?.nonce ?? 0) + 1,
    }));
  }, [activePositionKey]);

  // Auto-scroll active move into view ONLY inside the scoresheet container
  useEffect(() => {
    const container = scoresheetScrollRef.current;
    const el = activeMoveRef.current;
    if (!container) return;
    if (!inVariation && activeMainLinePly === 0) {
      container.scrollTop = 0;
      return;
    }
    if (!el) return;
    const containerRect = container.getBoundingClientRect();
    const elRect = el.getBoundingClientRect();
    if (elRect.top < containerRect.top) {
      container.scrollTop -= containerRect.top - elRect.top + 8;
    } else if (elRect.bottom > containerRect.bottom) {
      container.scrollTop += elRect.bottom - containerRect.bottom + 8;
    }
  }, [activeMainLinePly, activeVariationNode?.id, inVariation, gameId]);

  // Guarded Games-view keyboard shortcuts:
  // ArrowLeft, ArrowRight, Home, End, F (flip), [ (prev critical), ] (next critical)
  // Strictly ignores Ctrl/Cmd/Alt modifiers, inputs, dialogs, popovers, and PromotionPicker!
  useEffect(() => {
    if (!isVisible || !matchedDetail || pendingPromotion !== null) {
      return;
    }

    const detailId = matchedDetail.id;
    const maxPly = matchedDetail.plies.length;

    function handleKeyDown(event: KeyboardEvent) {
      if (event.ctrlKey || event.metaKey || event.altKey) {
        return;
      }

      const activeEl = document.activeElement as HTMLElement | null;
      if (activeEl) {
        const tag = activeEl.tagName;
        if (
          tag === "INPUT" ||
          tag === "TEXTAREA" ||
          tag === "SELECT" ||
          activeEl.isContentEditable
        ) {
          return;
        }
        // FR-017: Arrow keys on the Moves | Coach tablist switch tabs without stepping the board
        if (
          (event.key === "ArrowLeft" || event.key === "ArrowRight") &&
          (activeEl.getAttribute("role") === "tab" ||
            Boolean(activeEl.closest('[role="tablist"]')))
        ) {
          return;
        }
      }

      if (
        document.querySelector('[role="dialog"]') ||
        document.querySelector("[data-radix-popper-content-wrapper]")
      ) {
        return;
      }

      if (event.key === "f" || event.key === "F") {
        event.preventDefault();
        setFlipped((prev) => !prev);
        return;
      }

      if (event.shiftKey) {
        return;
      }

      if (event.key === "ArrowLeft") {
        event.preventDefault();
        initializedForGameIdRef.current = detailId;
        setVariationState((prev) => stepBackward(prev, maxPly));
      } else if (event.key === "ArrowRight") {
        event.preventDefault();
        initializedForGameIdRef.current = detailId;
        setVariationState((prev) => stepForward(prev, maxPly));
      } else if (event.key === "Home") {
        event.preventDefault();
        initializedForGameIdRef.current = detailId;
        setVariationState((prev) => jumpToStart(prev, maxPly));
      } else if (event.key === "End") {
        event.preventDefault();
        initializedForGameIdRef.current = detailId;
        setVariationState((prev) => jumpToEnd(prev, maxPly));
      } else if (event.key === "[") {
        if (criticalStepper.prevPly !== null) {
          event.preventDefault();
          initializedForGameIdRef.current = detailId;
          setVariationState((prev) =>
            jumpToMainLinePly(prev, maxPly, criticalStepper.prevPly!)
          );
        }
      } else if (event.key === "]") {
        if (criticalStepper.nextPly !== null) {
          event.preventDefault();
          initializedForGameIdRef.current = detailId;
          setVariationState((prev) =>
            jumpToMainLinePly(prev, maxPly, criticalStepper.nextPly!)
          );
        }
      }
    }

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [
    isVisible,
    matchedDetail,
    pendingPromotion,
    criticalStepper.prevPly,
    criticalStepper.nextPly,
  ]);

  const activeMainPlyObj: GamePly | null =
    matchedDetail && activeMainLinePly >= 1
      ? matchedDetail.plies[activeMainLinePly - 1] ?? null
      : null;

  // Play subtle wooden board sound strictly on in-game move navigation / play (silent on load/game-switch)
  const currentMoveSanForAudio = inVariation
    ? activeVariationNode?.san ?? null
    : activeMainPlyObj?.san ?? null;

  useEffect(() => {
    const currentGameId = matchedDetail?.id ?? null;
    const prev = prevAudioPosRef.current;
    prevAudioPosRef.current = {
      gameId: currentGameId,
      posKey: activePositionKey,
    };
    if (
      !soundEnabled ||
      !isVisible ||
      currentGameId === null ||
      prev.gameId !== currentGameId ||
      prev.posKey === activePositionKey ||
      !currentMoveSanForAudio
    ) {
      return;
    }
    playChessMoveSound(currentMoveSanForAudio);
  }, [
    matchedDetail?.id,
    activePositionKey,
    currentMoveSanForAudio,
    soundEnabled,
    isVisible,
  ]);

  const moveBadge: ChessBoardMoveBadge | null = useMemo(() => {
    if (
      inVariation ||
      !hasEvaluationData ||
      !activeMainPlyObj ||
      !boardSnapshot.lastMove
    ) {
      return null;
    }
    const destSquare = boardSnapshot.lastMove[1];
    const cls = activeMainPlyObj.classification;
    if (cls === "blunder") {
      return {
        square: destSquare,
        glyph: "??",
        bg: "#B85353",
        color: "#FAF8F5",
        title: "Blunder",
      };
    }
    if (cls === "mistake") {
      return {
        square: destSquare,
        glyph: "?",
        bg: "#C57E3B",
        color: "#FAF8F5",
        title: "Mistake",
      };
    }
    if (cls === "inaccuracy") {
      return {
        square: destSquare,
        glyph: "?!",
        bg: "#9B8A5E",
        color: "#121110",
        title: "Inaccuracy",
      };
    }
    if (cls === "missed_opportunity") {
      return {
        square: destSquare,
        glyph: "!",
        bg: "#C89B54",
        color: "#121110",
        title: "Missed opportunity",
      };
    }
    if (cls === "best" && activeMainPlyObj.is_critical) {
      return {
        square: destSquare,
        glyph: "★",
        bg: "#4F8A67",
        color: "#FAF8F5",
        title: "Best move",
      };
    }
    return null;
  }, [inVariation, hasEvaluationData, activeMainPlyObj, boardSnapshot.lastMove]);

  const activeMainMoveNumber = activeMainPlyObj
    ? moveNumberByPly.get(activeMainPlyObj.ply_number) ??
      Math.max(1, Math.ceil(activeMainPlyObj.ply_number / 2))
    : null;

  const activeVariationBranchUci = useMemo(
    () => getActiveVariationBranchUci(effectiveVariationState),
    [effectiveVariationState]
  );

  const coachAnchorLabel = useMemo(() => {
    if (activeMainLinePly === 0 && !inVariation) {
      return "Start";
    }
    const baseLabel = activeMainPlyObj
      ? `${activeMainMoveNumber ?? Math.max(1, Math.ceil(activeMainPlyObj.ply_number / 2))}${
          activeMainPlyObj.side_to_move === "white" ? ". " : "… "
        }${activeMainPlyObj.san}`
      : "Start";
    return inVariation ? `Variation from ${baseLabel}` : baseLabel;
  }, [activeMainLinePly, inVariation, activeMainPlyObj, activeMainMoveNumber]);

  const scrollBoardIntoViewOnMobile = useCallback(() => {
    if (typeof window === "undefined" || window.innerWidth >= 900) return;
    const reduced =
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    heroBoardColRef.current?.scrollIntoView({
      behavior: reduced ? "auto" : "smooth",
      block: "nearest",
    });
  }, []);

  const handleCoachJumpToPly = useCallback(
    (ply: number) => {
      handleJumpMainLine(ply);
      scrollBoardIntoViewOnMobile();
    },
    [handleJumpMainLine, scrollBoardIntoViewOnMobile]
  );

  const handleCoachPreviewVariation = useCallback(
    (variation: VerifiedVariationAttachment) => {
      if (!matchedDetail || variation.san_moves.length === 0) return;
      initializedForGameIdRef.current = matchedDetail.id;
      setPendingPromotion(null);
      setVariationState((prev) =>
        insertContinuationWithAnchorVariation(
          prev,
          matchedDetail,
          variation.anchor_ply,
          variation.anchor_variation_uci,
          variation.san_moves,
          0
        )
      );
      scrollBoardIntoViewOnMobile();
    },
    [matchedDetail, scrollBoardIntoViewOnMobile]
  );

  const canAskClockPrompt = Boolean(
    !inVariation &&
      game &&
      game.time_class !== "daily" &&
      activeMainPlyObj &&
      activeMainPlyObj.side_to_move === game.player_color &&
      activeMainPlyObj.time_spent_sec !== null &&
      activeMainPlyObj.time_spent_sec !== undefined
  );

  const coachJumpRef = useRef(handleCoachJumpToPly);
  coachJumpRef.current = handleCoachJumpToPly;
  const coachPreviewVarRef = useRef(handleCoachPreviewVariation);
  coachPreviewVarRef.current = handleCoachPreviewVariation;

  useEffect(() => {
    if (!onLiveCoachContextChange) return;
    if (!game) {
      onLiveCoachContextChange(null);
      return;
    }
    onLiveCoachContextChange({
      game,
      detail: matchedDetail,
      activeMainLinePly,
      inVariation,
      activeVariationBranchUci,
      anchorLabel: coachAnchorLabel,
      canAskClockPrompt,
      jumpToPly: (ply: number) => coachJumpRef.current(ply),
      previewVariation: (v: VerifiedVariationAttachment) =>
        coachPreviewVarRef.current(v),
    });
  }, [
    onLiveCoachContextChange,
    game,
    matchedDetail,
    activeMainLinePly,
    inVariation,
    activeVariationBranchUci,
    coachAnchorLabel,
    canAskClockPrompt,
  ]);

  useEffect(() => {
    return () => {
      onLiveCoachContextChange?.(null);
    };
  }, [onLiveCoachContextChange]);

  if (!game) {
    const { heading: emptyHeading, body: emptyBody } =
      getEmptyStageCopy(emptyReason);

    return (
      <section
        aria-label="Chess study stage"
        className={`flex-1 min-w-0 bg-[#121110] flex flex-col overflow-hidden ${className}`.trim()}
      >
        {onBackToList && (
          <div className="min-[900px]:hidden shrink-0 h-10 px-4 bg-[#151412] border-b border-[#272420] flex items-center">
            <button
              type="button"
              onClick={onBackToList}
              className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#D6D1C7] hover:text-[#EFECE6]"
            >
              <ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Games</span>
            </button>
          </div>
        )}
        <div className="flex-1 flex flex-col items-center justify-center px-6 py-12 text-center">
          <h1 className="text-[16px] font-bold tracking-[-0.02em] text-[#EFECE6]">
            {emptyHeading}
          </h1>
          <p className="mt-1.5 text-xs text-[#7D776E] max-w-[280px] leading-relaxed">
            {emptyBody}
          </p>
        </div>
      </section>
    );
  }

  const orientation: PlayerColor = flipped
    ? game.player_color === "white"
      ? "black"
      : "white"
    : game.player_color;

  const clocks =
    matchedDetail && !inVariation
      ? extractClocksAtPly(matchedDetail, activeMainLinePly)
      : { whiteClock: null, blackClock: null };

  const whiteBar = {
    color: "white" as PlayerColor,
    username: game.white_username,
    rating: game.white_rating,
    clock: clocks.whiteClock,
    isLinkedPlayer: game.player_color === "white",
  };
  const blackBar = {
    color: "black" as PlayerColor,
    username: game.black_username,
    rating: game.black_rating,
    clock: clocks.blackClock,
    isLinkedPlayer: game.player_color === "black",
  };
  const topPlayer = orientation === "white" ? blackBar : whiteBar;
  const bottomPlayer = orientation === "white" ? whiteBar : blackBar;

  // Stored candidate lines FROM the currently displayed main-line position B_m (m < N)
  const storedPvsFromCurrent: TopPvLine[] =
    matchedDetail &&
    hasEvaluationData &&
    !inVariation &&
    activeMainLinePly < matchedDetail.plies.length
      ? (() => {
          const nextPly = matchedDetail.plies[activeMainLinePly];
          if (!nextPly) return [];
          if (nextPly.top_pvs && nextPly.top_pvs.length > 0) {
            return nextPly.top_pvs;
          }
          if (nextPly.best_move_uci && nextPly.best_move_san) {
            return [
              {
                rank: 1,
                move_uci: nextPly.best_move_uci,
                move_san: nextPly.best_move_san,
                san_line: [nextPly.best_move_san],
                eval_cp:
                  activeMainLinePly === 0
                    ? summary?.initial_eval_cp ?? null
                    : activeMainPlyObj?.eval_cp ?? null,
                eval_mate:
                  activeMainLinePly === 0
                    ? summary?.initial_eval_mate ?? null
                    : activeMainPlyObj?.eval_mate ?? null,
                eval_win_prob_white:
                  activeMainLinePly === 0
                    ? summary?.initial_eval_win_prob_white ?? 50
                    : activeMainPlyObj?.eval_win_prob_white ?? 50,
              },
            ];
          }
          return [];
        })()
      : [];

  // Resolve EvalBar + EngineLines + Best-Move Arrow cleanly
  const storedMainEval = resolveStoredMainLineEval(
    hasEvaluationData,
    activeMainLinePly,
    summary,
    activeMainPlyObj
  );

  const isEvaluatingCurrent =
    liveEvaluatingKey !== null && liveEvaluatingKey === activePositionKey;

  let evalSource: "stored" | "live" | "none" = "none";
  let evalWinProbWhite: number | null = null;
  let evalCp: number | null = null;
  let evalMate: number | null = null;
  let activeCandidateLines: TopPvLine[] = [];
  let activeEvalDepth: number | null = null;
  let activeEvalEngine = engineName;

  if (legality.isTerminal) {
    const term = computeInstantTerminalEval(
      legality.terminalReason,
      legality.turnColor
    );
    evalSource = inVariation ? "live" : "stored";
    evalWinProbWhite = term.winProbWhite;
    evalCp = term.evalCp;
    evalMate = term.evalMate;
    activeCandidateLines = [];
    activeEvalDepth = 0;
  } else if (inVariation) {
    if (cachedLiveEval) {
      evalSource = "live";
      evalWinProbWhite = cachedLiveEval.eval_win_prob_white;
      evalCp = cachedLiveEval.eval_cp;
      evalMate = cachedLiveEval.eval_mate;
      activeCandidateLines = cachedLiveEval.top_pvs;
      activeEvalDepth = cachedLiveEval.depth;
      activeEvalEngine = cachedLiveEval.engine_name || engineName;
    }
  } else if (hasEvaluationData) {
    // On analyzed main line: preserve stored evaluation bar (including Depth 20-24 on m === N!)
    evalSource =
      activeMainLinePly === totalPlies && cachedLiveEval ? "live" : "stored";
    evalWinProbWhite = storedMainEval.winProbWhite;
    evalCp = storedMainEval.evalCp;
    evalMate = storedMainEval.evalMate;
    activeEvalDepth =
      summary?.analysis_depth ??
      matchedDetail?.analysis_depth ??
      game.analysis_depth ??
      null;
    activeEvalEngine = summary?.engine_name || engineName;
    if (activeMainLinePly < totalPlies) {
      activeCandidateLines = storedPvsFromCurrent;
    } else if (cachedLiveEval) {
      activeCandidateLines = cachedLiveEval.top_pvs;
      activeEvalDepth = cachedLiveEval.depth;
      activeEvalEngine = cachedLiveEval.engine_name || engineName;
    }
  } else if (cachedLiveEval) {
    evalSource = "live";
    evalWinProbWhite = cachedLiveEval.eval_win_prob_white;
    evalCp = cachedLiveEval.eval_cp;
    evalMate = cachedLiveEval.eval_mate;
    activeCandidateLines = cachedLiveEval.top_pvs;
    activeEvalDepth = cachedLiveEval.depth;
    activeEvalEngine = cachedLiveEval.engine_name || engineName;
  }

  // Best-Move Arrow strictly from the currently displayed position B_m (FR-008)
  const bestMoveArrow: [string, string] | null =
    showBestArrow && !legality.isTerminal && activeCandidateLines.length > 0
      ? uciToSquares(activeCandidateLines[0].move_uci)
      : null;

  const analysisDepth =
    summary?.analysis_depth ??
    matchedDetail?.analysis_depth ??
    game.analysis_depth ??
    null;
  const targetDepth = matchedDetail?.analysis_target_depth ?? null;
  const hasAnalyzedPlies =
    isAnalyzed &&
    (game.ply_count >= 1 || totalPlies >= 1) &&
    analysisDepth !== null &&
    analysisDepth > 0;

  let positionReadout = "Start";
  if (inVariation && activeVariationNode) {
    positionReadout = `Var · ${activeVariationNode.moveNumber}`;
  } else if (totalPlies > 0) {
    if (activeMainLinePly === 0) {
      positionReadout = "Start";
    } else if (activeMainLinePly === totalPlies) {
      positionReadout = "Final";
    } else if (activeMainMoveNumber !== null) {
      positionReadout = `Move ${activeMainMoveNumber}`;
    }
  }

  // "Better:" hint strip (only on analyzed noteworthy error main-line plies when not in variation)
  const showBestMoveHint = Boolean(
    !inVariation &&
      hasEvaluationData &&
      activeMainPlyObj &&
      isNoteworthyClassification(activeMainPlyObj.classification)
  );
  const hintMeta =
    showBestMoveHint && activeMainPlyObj
      ? getClassificationMeta(activeMainPlyObj.classification)
      : null;

  const betterSanMoves: string[] =
    showBestMoveHint && activeMainPlyObj
      ? activeMainPlyObj.top_pvs?.[0]?.san_line?.length
        ? activeMainPlyObj.top_pvs[0].san_line
        : activeMainPlyObj.best_move_san
          ? [activeMainPlyObj.best_move_san]
          : []
      : [];

  const betterPvTokens =
    showBestMoveHint && activeMainPlyObj && betterSanMoves.length > 0
      ? buildPvTokens(
          betterSanMoves,
          activeMainPlyObj.side_to_move,
          activeMainMoveNumber ?? Math.max(1, Math.ceil(activeMainPlyObj.ply_number / 2)),
          5
        )
      : [];

  const hintWinLossPct =
    showBestMoveHint &&
    activeMainPlyObj &&
    activeMainPlyObj.win_prob_loss !== null &&
    activeMainPlyObj.win_prob_loss !== undefined &&
    activeMainPlyObj.win_prob_loss >= 1
      ? Math.round(activeMainPlyObj.win_prob_loss)
      : null;

  const playerAccuracyLabel = hasEvaluationData
    ? formatAccuracy(summary?.player_accuracy ?? game.player_accuracy)
    : null;
  const opponentAccuracyLabel = hasEvaluationData
    ? formatAccuracy(summary?.opponent_accuracy)
    : null;

  const outcomeColor = getOutcomeColorClass(game.player_result);
  const openingTitle = game.opening_name || "Standard chess";
  const speedPart = `${formatTimeClass(game.time_class)} ${formatTimeControl(game.time_control)}${!game.rated ? " · Unrated" : ""}`;
  const subtitle = [
    speedPart,
    formatLocalDate(game.played_at),
    formatTermination(game.termination),
    formatMoveCount(game.move_count),
  ].join(" · ");

  const backDisabled = !canStepBackward(effectiveVariationState);
  const forwardDisabled = !canStepForward(effectiveVariationState, totalPlies);
  const startDisabled = !inVariation && activeMainLinePly <= 0;
  const endDisabled = inVariation
    ? !canStepForward(effectiveVariationState, totalPlies)
    : activeMainLinePly >= totalPlies;

  const canEvaluateOnDemand = Boolean(
    matchedDetail &&
      !legality.isTerminal &&
      !cachedLiveEval &&
      (inVariation
        ? !liveEngineEnabled
        : !hasEvaluationData || activeMainLinePly === totalPlies)
  );

  const startMoveNumForPv = parseFullmoveNumber(boardSnapshot.fen);

  return (
    <section
      aria-label="Chess study stage"
      className={`flex-1 min-w-0 bg-[#121110] flex flex-col overflow-hidden ${className}`.trim()}
    >
      {/* Mobile/tablet back bar (< 900px) */}
      {onBackToList && (
        <div className="min-[900px]:hidden shrink-0 h-10 px-4 bg-[#151412] border-b border-[#272420] flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={onBackToList}
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#D6D1C7] hover:text-[#EFECE6] transition-colors"
          >
            <ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Games</span>
          </button>
          <span className="text-xs text-[#736D65] truncate">
            vs {game.opponent_username}
          </span>
        </div>
      )}

      {/* Scrollable Main Study Canvas (Hero Board Stage above the fold + Charts & Phase Breakdown below) */}
      <div className="flex-1 min-h-0 overflow-y-auto">
        <div className="max-w-[1060px] mx-auto w-full px-4 sm:px-7 pt-4 pb-12">
          {/* Clean Single Game Header + Understated Inline Turning-Point Context Hint */}
          <div className="flex flex-wrap items-baseline justify-between gap-3 pb-3.5">
            <div className="min-w-0">
              <div className="flex items-baseline gap-2.5 min-w-0">
                {game.eco_code && (
                  <span className="text-xs font-bold text-[#C89B54] tabular shrink-0">
                    {game.eco_code}
                  </span>
                )}
                <h1
                  title={openingTitle}
                  className="text-[18px] sm:text-[19px] font-bold tracking-[-0.025em] text-[#EFECE6] truncate"
                >
                  {openingTitle}
                </h1>
                {onOpenOpeningGuide &&
                  game.opening_family_key &&
                  game.opening_family_key !== "unclassified" && (
                    <button
                      type="button"
                      onClick={() =>
                        onOpenOpeningGuide(
                          game.opening_family_key!,
                          game.player_color
                        )
                      }
                      className="shrink-0 text-[12px] font-medium text-[#C89B54] hover:underline whitespace-nowrap cursor-pointer"
                    >
                      Opening guide
                    </button>
                  )}
              </div>
              <p className="mt-0.5 text-xs text-[#8E887E] tabular flex flex-wrap items-baseline gap-x-2">
                <span>{subtitle}</span>
                {contextHint && (
                  <span
                    data-deeplink-hint="true"
                    className="text-[#C89B54] font-medium"
                  >
                    · {contextHint}
                  </span>
                )}
              </p>
            </div>

            {game.external_url && (
              <a
                href={game.external_url}
                target="_blank"
                rel="noopener noreferrer"
                className="shrink-0 text-xs font-semibold text-[#8E887E] hover:text-[#EFECE6] transition-colors whitespace-nowrap"
              >
                Open on Chess.com ↗
              </a>
            )}
          </div>

          {/* HERO STAGE: EvalBar + 8x8 Interactive Board (Left) | Engine Lines + Scoresheet w/ Variations (Right) */}
          <div className="flex flex-col lg:flex-row items-center lg:items-start justify-center gap-6 xl:gap-7 pb-7 border-b border-[#23201C]">
            {/* Left: Hero Board Column (balanced so Evaluation graph peeks comfortably above the fold) */}
            <div
              ref={heroBoardColRef}
              className="w-full max-w-[492px] lg:flex-1 lg:max-w-[464px] xl:max-w-[488px] shrink-0 flex flex-col"
            >
              {/* Top Player Bar (aligned flush with 8x8 board) */}
              <div className="pl-[30px] sm:pl-[32px] flex items-center justify-between gap-2 mb-2">
                <div className="flex items-center gap-2 min-w-0">
                  <span
                    aria-hidden="true"
                    className={`w-3 h-3 rounded-[2px] shrink-0 ${
                      topPlayer.color === "white"
                        ? "border border-[#9E988E] bg-[#EFECE6]"
                        : "border border-[#524D45] bg-[#1E1C19]"
                    }`}
                  />
                  <span
                    title={topPlayer.username}
                    className="text-[14px] font-semibold text-[#EFECE6] truncate"
                  >
                    {topPlayer.username}
                  </span>
                  {topPlayer.rating !== null && (
                    <span className="text-xs font-semibold text-[#8E887E] tabular shrink-0">
                      {topPlayer.rating}
                    </span>
                  )}
                  {topPlayer.isLinkedPlayer && (
                    <span className={`text-xs font-bold shrink-0 ${outcomeColor}`}>
                      {formatResultLabel(game.player_result)}
                    </span>
                  )}
                </div>
                <span
                  aria-label="Top player remaining clock"
                  data-clock-slot="top"
                  className="text-[13px] font-semibold tabular text-[#A8A298] bg-[#1A1916] border border-[#2B2823] px-2.5 py-0.5 rounded-[3px] shrink-0"
                >
                  {inVariation ? "—" : formatClockSeconds(topPlayer.clock)}
                </span>
              </div>

              {/* Slim Warm Study Room Evaluation Bar + 8x8 Isolated Interactive Chessboard */}
              <div className="flex items-stretch gap-2 w-full">
                <EvalBar
                  analyzed={evalSource !== "none"}
                  orientation={orientation}
                  winProbWhite={evalWinProbWhite}
                  evalCp={evalCp}
                  evalMate={evalMate}
                  isLive={inVariation || evalSource === "live"}
                  isEvaluating={isEvaluatingCurrent}
                />

                <div className="relative flex-1 min-w-0 aspect-square border border-[#342F28] overflow-hidden shadow-[0_12px_40px_rgba(0,0,0,0.45)]">
                  <ChessBoard
                    fen={boardSnapshot.fen}
                    orientation={orientation}
                    lastMove={boardSnapshot.lastMove}
                    viewOnly={!matchedDetail || legality.isTerminal}
                    turnColor={legality.turnColor}
                    dests={legality.dests}
                    inCheck={legality.inCheck}
                    bestMoveArrow={bestMoveArrow}
                    moveBadge={moveBadge}
                    gameKey={
                      matchedDetail
                        ? `loaded-${matchedDetail.id}`
                        : `loading-${game.id}`
                    }
                    syncVersion={boardSyncVersion}
                    onMove={handleBoardMove}
                  />

                  {pendingPromotion && (
                    <PromotionPicker
                      color={pendingPromotion.color}
                      targetSquare={pendingPromotion.to}
                      orientation={orientation}
                      onSelect={handleSelectPromotion}
                      onCancel={handleCancelPromotion}
                    />
                  )}

                  {detailLoading && !matchedDetail && (
                    <div className="absolute inset-0 bg-[#121110]/35 flex items-center justify-center pointer-events-none z-20">
                      <span className="px-2.5 py-1 rounded-[4px] bg-[#1A1916] border border-[#322E28] text-xs font-semibold text-[#EFECE6]">
                        Loading position…
                      </span>
                    </div>
                  )}
                </div>
              </div>

              {/* Bottom Player Bar (aligned flush with 8x8 board) */}
              <div className="pl-[30px] sm:pl-[32px] flex items-center justify-between gap-2 mt-2">
                <div className="flex items-center gap-2 min-w-0">
                  <span
                    aria-hidden="true"
                    className={`w-3 h-3 rounded-[2px] shrink-0 ${
                      bottomPlayer.color === "white"
                        ? "border border-[#9E988E] bg-[#EFECE6]"
                        : "border border-[#524D45] bg-[#1E1C19]"
                    }`}
                  />
                  <span
                    title={bottomPlayer.username}
                    className="text-[14px] font-semibold text-[#EFECE6] truncate"
                  >
                    {bottomPlayer.username}
                  </span>
                  {bottomPlayer.rating !== null && (
                    <span className="text-xs font-semibold text-[#8E887E] tabular shrink-0">
                      {bottomPlayer.rating}
                    </span>
                  )}
                  {bottomPlayer.isLinkedPlayer && (
                    <span className={`text-xs font-bold shrink-0 ${outcomeColor}`}>
                      {formatResultLabel(game.player_result)}
                    </span>
                  )}
                </div>
                <span
                  aria-label="Bottom player remaining clock"
                  data-clock-slot="bottom"
                  className="text-[13px] font-semibold tabular text-[#EFECE6] bg-[#1A1916] border border-[#342F28] px-2.5 py-0.5 rounded-[3px] shrink-0"
                >
                  {inVariation ? "—" : formatClockSeconds(bottomPlayer.clock)}
                </span>
              </div>

              {/* Quiet Board Controls + Critical-Moment Stepper (Flush with 8x8 board) */}
              <div className="pl-[30px] sm:pl-[32px] mt-2.5 flex flex-wrap items-center justify-between gap-2">
                <div
                  role="group"
                  aria-label="Board tools"
                  className="flex items-center gap-1.5"
                >
                  <button
                    type="button"
                    aria-pressed={flipped}
                    title="Flip board (F)"
                    onClick={() => setFlipped((prev) => !prev)}
                    className={`text-xs px-2.5 py-1 rounded-[4px] border transition-colors cursor-pointer ${
                      flipped
                        ? "text-[#EFECE6] border-[#C89B54]/55 bg-[#C89B54]/12"
                        : "text-[#A8A298] border-[#272420] bg-[#171614] hover:text-[#EFECE6] hover:border-[#3D3932] hover:bg-[#1E1C19]"
                    }`}
                  >
                    Flip
                  </button>
                  <button
                    type="button"
                    aria-pressed={showBestArrow}
                    title="Toggle brass best-move arrow"
                    onClick={() => setShowBestArrow((prev) => !prev)}
                    className={`text-xs px-2.5 py-1 rounded-[4px] border transition-colors cursor-pointer ${
                      showBestArrow
                        ? "text-[#EFECE6] border-[#C89B54]/55 bg-[#C89B54]/12"
                        : "text-[#A8A298] border-[#272420] bg-[#171614] hover:text-[#EFECE6] hover:border-[#3D3932] hover:bg-[#1E1C19]"
                    }`}
                  >
                    Best arrow
                  </button>
                  <button
                    type="button"
                    aria-pressed={liveEngineEnabled}
                    title="Toggle live Stockfish evaluation for variations"
                    onClick={() => setLiveEngineEnabled((prev) => !prev)}
                    className={`text-xs px-2.5 py-1 rounded-[4px] border transition-colors cursor-pointer ${
                      liveEngineEnabled
                        ? "text-[#EFECE6] border-[#C89B54]/55 bg-[#C89B54]/12"
                        : "text-[#A8A298] border-[#272420] bg-[#171614] hover:text-[#EFECE6] hover:border-[#3D3932] hover:bg-[#1E1C19]"
                    }`}
                  >
                    Live engine
                  </button>
                  <button
                    type="button"
                    aria-pressed={soundEnabled}
                    aria-label={soundEnabled ? "Mute board sounds" : "Enable board sounds"}
                    title={soundEnabled ? "Mute board sounds" : "Enable board sounds"}
                    onClick={() =>
                      setSoundEnabled((prev) => {
                        const next = !prev;
                        saveSoundEnabled(next);
                        return next;
                      })
                    }
                    className={`p-1.5 rounded-[4px] border transition-colors cursor-pointer ${
                      soundEnabled
                        ? "text-[#D5D0C7] border-[#272420] bg-[#171614] hover:text-[#EFECE6] hover:border-[#3D3932]"
                        : "text-[#6F6961] border-[#23201C] bg-[#141311] hover:text-[#A8A298]"
                    }`}
                  >
                    {soundEnabled ? (
                      <Volume2 className="w-3.5 h-3.5" aria-hidden="true" />
                    ) : (
                      <VolumeX className="w-3.5 h-3.5" aria-hidden="true" />
                    )}
                  </button>
                </div>

                {/* Critical-Moment Stepper (FR-011: ALL White+Black is_critical moves) */}
                <div
                  role="group"
                  aria-label="Critical moment stepper"
                  className="flex items-center gap-1.5 text-xs tabular"
                >
                  <span className="text-[#78726A] mr-0.5">Critical</span>
                  <button
                    type="button"
                    aria-label="Previous critical moment"
                    title="Previous critical moment ([)"
                    disabled={criticalStepper.prevPly === null}
                    onClick={() => {
                      if (criticalStepper.prevPly !== null) {
                        handleJumpMainLine(criticalStepper.prevPly);
                      }
                    }}
                    className="px-2 py-1 rounded-[4px] border border-[#272420] bg-[#171614] text-[#A8A298] hover:text-[#EFECE6] hover:border-[#3D3932] hover:bg-[#1E1C19] disabled:opacity-35 disabled:cursor-not-allowed transition-colors cursor-pointer"
                  >
                    Prev
                  </button>
                  <span
                    data-critical-counter="true"
                    className="text-[#EFECE6] font-medium px-1 min-w-[54px] text-center"
                  >
                    {!hasEvaluationData
                      ? "—"
                      : criticalStepper.total === 0
                        ? "0 critical"
                        : criticalStepper.currentIndex !== null
                          ? `${criticalStepper.currentIndex} of ${criticalStepper.total}`
                          : `${criticalStepper.total} critical`}
                  </span>
                  <button
                    type="button"
                    aria-label="Next critical moment"
                    title="Next critical moment (])"
                    disabled={criticalStepper.nextPly === null}
                    onClick={() => {
                      if (criticalStepper.nextPly !== null) {
                        handleJumpMainLine(criticalStepper.nextPly);
                      }
                    }}
                    className="px-2 py-1 rounded-[4px] border border-[#272420] bg-[#171614] text-[#A8A298] hover:text-[#EFECE6] hover:border-[#3D3932] hover:bg-[#1E1C19] disabled:opacity-35 disabled:cursor-not-allowed transition-colors cursor-pointer"
                  >
                    Next
                  </button>
                </div>
              </div>
            </div>

            {/* Right: Quiet Moves | Coach Study Panel */}
            <div className="w-full max-w-[492px] lg:w-[356px] xl:w-[372px] shrink-0 flex flex-col lg:h-[546px] border-t lg:border-t-0 lg:border-l border-[#24211D] pt-4 lg:pt-0 lg:pl-6">
              {/* Quiet Moves | Coach Tablist (FR-012 & FR-017) */}
              <div className="flex items-center justify-between gap-2 border-b border-[#23201C] mb-2.5 shrink-0">
                <div
                  role="tablist"
                  aria-label="Study panel views"
                  className="flex items-center gap-5"
                >
                  <button
                    ref={movesTabRef}
                    type="button"
                    role="tab"
                    id="study-tab-moves"
                    aria-selected={studyTab === "moves"}
                    tabIndex={studyTab === "moves" ? 0 : -1}
                    onClick={() => setStudyTab("moves")}
                    onKeyDown={(e) => {
                      if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
                        e.preventDefault();
                        e.stopPropagation();
                        setStudyTab("coach");
                        coachTabRef.current?.focus();
                      }
                    }}
                    className={`pb-2 pt-0.5 text-[13px] border-b-[1.5px] transition-colors cursor-pointer ${
                      studyTab === "moves"
                        ? "text-[#EFECE6] border-[#C89B54] font-semibold"
                        : "text-[#8E887E] border-transparent hover:text-[#D5D0C7]"
                    }`}
                  >
                    Moves
                  </button>
                  <button
                    ref={coachTabRef}
                    type="button"
                    role="tab"
                    id="study-tab-coach"
                    aria-selected={studyTab === "coach"}
                    tabIndex={studyTab === "coach" ? 0 : -1}
                    onClick={() => setStudyTab("coach")}
                    onKeyDown={(e) => {
                      if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
                        e.preventDefault();
                        e.stopPropagation();
                        setStudyTab("moves");
                        movesTabRef.current?.focus();
                      }
                    }}
                    className={`pb-2 pt-0.5 text-[13px] border-b-[1.5px] transition-colors cursor-pointer ${
                      studyTab === "coach"
                        ? "text-[#EFECE6] border-[#C89B54] font-semibold"
                        : "text-[#8E887E] border-transparent hover:text-[#D5D0C7]"
                    }`}
                  >
                    Coach
                  </button>
                </div>

                {studyTab === "coach" && coachStatus?.configured && (
                  <div className="flex items-center gap-3 pb-1.5 text-[11.5px]">
                    <button
                      type="button"
                      onClick={() => setCoachSubTab("review")}
                      className={`transition-colors cursor-pointer ${
                        coachSubTab === "review"
                          ? "text-[#EFECE6] font-medium"
                          : "text-[#8E887E] hover:text-[#EFECE6]"
                      }`}
                    >
                      Review
                    </button>
                    <button
                      type="button"
                      onClick={() => setCoachSubTab("ask")}
                      className={`transition-colors cursor-pointer ${
                        coachSubTab === "ask"
                          ? "text-[#EFECE6] font-medium"
                          : "text-[#8E887E] hover:text-[#EFECE6]"
                      }`}
                    >
                      Ask coach
                    </button>
                  </div>
                )}
              </div>

              {studyTab === "coach" ? (
                <GameCoachPanel
                  game={game}
                  detail={matchedDetail}
                  coachStatus={coachStatus}
                  subTab={coachSubTab}
                  onSubTabChange={setCoachSubTab}
                  activeMainLinePly={activeMainLinePly}
                  inVariation={inVariation}
                  activeVariationBranchUci={activeVariationBranchUci}
                  anchorLabel={coachAnchorLabel}
                  canAskClockPrompt={canAskClockPrompt}
                  analysisActionLoading={analysisActionLoading}
                  onRequestAnalyze={(gid) => onRequestAnalyze(gid)}
                  onJumpToPly={handleCoachJumpToPly}
                  onPreviewVariation={handleCoachPreviewVariation}
                />
              ) : (
                <>
              {/* Live / Stored Engine Candidate Lines Strip */}
              <EngineLinesStrip
                source={evalSource}
                inVariation={inVariation}
                liveEngineEnabled={liveEngineEnabled}
                isEvaluating={isEvaluatingCurrent}
                evalError={liveEvalError}
                isTerminal={legality.isTerminal}
                terminalReason={legality.terminalReason}
                engineName={activeEvalEngine}
                depth={activeEvalDepth}
                sideToMove={legality.turnColor}
                startMoveNumber={startMoveNumForPv}
                topPvs={activeCandidateLines}
                canEvaluateOnDemand={canEvaluateOnDemand}
                onEvaluateOnDemand={handleEvaluateOnDemand}
                onPreviewPv={handlePreviewPvFromCurrent}
              />

              {/* Scoresheet Header + Variation Actions + Contextual Analysis Control */}
              <div className="flex items-center justify-between gap-2 py-2.5 border-b border-[#24211D]">
                <div className="flex items-baseline gap-2 min-w-0">
                  <span className="text-xs font-semibold text-[#EFECE6] shrink-0">
                    Scoresheet
                  </span>
                  <span
                    data-position-readout="true"
                    className="text-[11px] text-[#7D776E] tabular truncate"
                  >
                    {positionReadout}
                  </span>
                </div>

                <div className="flex items-center gap-2 shrink-0 text-[11px]">
                  {inVariation && (
                    <button
                      type="button"
                      onClick={handleBackToMainLine}
                      className="text-[#C89B54] hover:underline font-medium whitespace-nowrap cursor-pointer"
                    >
                      Back to game
                    </button>
                  )}

                  {anyVariations && (
                    <button
                      type="button"
                      onClick={handleClearVariations}
                      className="text-[#8E887E] hover:text-[#EFECE6] whitespace-nowrap cursor-pointer"
                    >
                      Clear variations
                    </button>
                  )}

                  {!anyVariations && (
                    <>
                      {(analysisStatus === "pending" ||
                        analysisStatus === "failed") && (
                        <AnalyzeGamePopover
                          triggerLabel={
                            analysisStatus === "failed"
                              ? "Retry analysis"
                              : "Analyze"
                          }
                          triggerVariant="button"
                          engineName={engineName}
                          defaultDepth={defaultDepth}
                          minDepth={minDepth}
                          maxDepth={maxDepth}
                          disabled={analysisActionLoading}
                          onConfirm={async (chosenDepth, saveAsDefault) => {
                            if (saveAsDefault) {
                              await onSaveDefaultDepth(chosenDepth);
                            }
                            await onRequestAnalyze(game.id, {
                              target_depth: chosenDepth,
                            });
                          }}
                        />
                      )}

                      {isQueuedOrRunning && (
                        <div className="flex items-center gap-2">
                          <span
                            aria-live="polite"
                            className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-[#C89B54] tabular whitespace-nowrap"
                          >
                            <span
                              className="w-1.5 h-1.5 rounded-full bg-[#C89B54] motion-safe:animate-pulse shrink-0"
                              aria-hidden="true"
                            />
                            <span>
                              {formatActiveAnalysisLabel(
                                analysisStatus,
                                targetDepth,
                                deepDepth
                              )}
                            </span>
                          </span>
                          {analysisStatus === "queued" && (
                            <button
                              type="button"
                              disabled={analysisActionLoading}
                              onClick={() => {
                                void onRequestAnalyze(game.id);
                              }}
                              className="text-[11px] font-semibold text-[#9A948A] hover:text-[#EFECE6] transition-colors disabled:opacity-50 whitespace-nowrap cursor-pointer"
                            >
                              Analyze now
                            </button>
                          )}
                        </div>
                      )}

                      {isAnalyzed && (
                        <div className="flex items-center gap-2">
                          {analysisDepth !== null && analysisDepth > 0 && (
                            <span className="text-[11px] text-[#7D776E] tabular whitespace-nowrap">
                              Depth {analysisDepth}
                            </span>
                          )}
                          {hasAnalyzedPlies && (
                            <AnalyzeGamePopover
                              triggerLabel="Re-analyze"
                              triggerVariant="link"
                              engineName={engineName}
                              defaultDepth={defaultDepth}
                              currentDepth={analysisDepth}
                              minDepth={minDepth}
                              maxDepth={maxDepth}
                              disabled={analysisActionLoading}
                              onConfirm={async (chosenDepth, saveAsDefault) => {
                                if (saveAsDefault) {
                                  await onSaveDefaultDepth(chosenDepth);
                                }
                                await onRequestAnalyze(game.id, {
                                  target_depth: chosenDepth,
                                  force: true,
                                });
                              }}
                            />
                          )}
                        </div>
                      )}
                    </>
                  )}
                </div>
              </div>

              {analysisActionError && (
                <div
                  role="alert"
                  className="mt-2 px-2.5 py-1.5 rounded-[4px] bg-[#181614] border border-[#2F2724] text-[11px] text-[#CA6C6C] leading-snug"
                >
                  {analysisActionError}
                </div>
              )}

              {/* Scrollable Two-Column Scoresheet with Recessed Inline Variations */}
              <div
                ref={scoresheetScrollRef}
                className="flex-1 min-h-[180px] max-h-[300px] lg:max-h-none lg:min-h-0 overflow-y-auto py-1"
              >
                <VariationScoresheet
                  movePairRows={movePairRows}
                  variationState={effectiveVariationState}
                  hasEvaluationData={hasEvaluationData}
                  detailLoading={detailLoading}
                  detailError={detailError}
                  hasMatchedDetail={Boolean(matchedDetail)}
                  activeMoveRef={activeMoveRef}
                  onRetryDetail={onRetryDetail}
                  onJumpMainLine={handleJumpMainLine}
                  onJumpVariation={handleJumpVariation}
                  onDeleteVariation={handleDeleteVariation}
                />
              </div>

              {/* Failed analysis inline note */}
              {analysisStatus === "failed" && matchedDetail?.analysis_error && (
                <div
                  role="alert"
                  className="mt-1.5 px-2.5 py-2 rounded-[4px] bg-[#181614] border border-[#2F2724] text-[11.5px] text-[#CA6C6C] space-y-1.5"
                >
                  <p className="leading-snug">{matchedDetail.analysis_error}</p>
                  <button
                    type="button"
                    disabled={analysisActionLoading}
                    onClick={() => {
                      void onRequestAnalyze(game.id);
                    }}
                    className="font-medium text-[#EFECE6] hover:text-[#C89B54] transition-colors disabled:opacity-50 cursor-pointer"
                  >
                    Retry analysis
                  </button>
                </div>
              )}

              {/* Concise Noteworthy Error / "Better:" Preview Strip (FR-005) */}
              {showBestMoveHint && hintMeta && activeMainPlyObj && (
                <div
                  aria-label="Best move suggestion"
                  className="mt-2 pt-2.5 border-t border-[#23201C] text-xs space-y-1"
                >
                  <div className="flex items-baseline justify-between gap-2">
                    <span className="font-semibold" style={{ color: hintMeta.ink }}>
                      {hintMeta.label}
                      {hintWinLossPct !== null && (
                        <span className="text-[#8E887E] font-normal tabular">
                          {" "}
                          · −{hintWinLossPct}% win chance
                        </span>
                      )}
                    </span>
                    {betterSanMoves.length > 0 && (
                      <button
                        type="button"
                        onClick={() =>
                          handlePreviewBetterLine(
                            activeMainPlyObj.ply_number - 1,
                            betterSanMoves,
                            0
                          )
                        }
                        className="text-[#C89B54] hover:underline font-medium shrink-0 cursor-pointer"
                      >
                        Preview line
                      </button>
                    )}
                  </div>
                  {betterPvTokens.length > 0 && (
                    <div
                      data-better-tokens="true"
                      className="flex flex-wrap items-baseline gap-x-1 gap-y-0.5 text-[12px] leading-snug text-[#9A948A] tabular"
                    >
                      <button
                        type="button"
                        onClick={() =>
                          handlePreviewBetterLine(
                            activeMainPlyObj.ply_number - 1,
                            betterSanMoves,
                            0
                          )
                        }
                        className="text-[#9A948A] hover:text-[#EFECE6] transition-colors cursor-pointer"
                      >
                        Better:
                      </button>
                      {betterPvTokens.map((tok) => (
                        <button
                          key={`better-${tok.moveIndex}`}
                          type="button"
                          onClick={() =>
                            handlePreviewBetterLine(
                              activeMainPlyObj.ply_number - 1,
                              betterSanMoves,
                              tok.moveIndex
                            )
                          }
                          className="font-medium text-[#EFECE6] hover:text-[#C89B54] hover:underline transition-colors cursor-pointer"
                        >
                          {tok.label}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* Quiet Replay Controls Strip (|< < > >|) */}
              <div
                role="group"
                aria-label="Move replay controls"
                className="mt-2.5 pt-2.5 border-t border-[#24211D] grid grid-cols-4 gap-1.5"
              >
                <button
                  type="button"
                  aria-label="First position"
                  title="First position (Home)"
                  disabled={startDisabled}
                  onClick={() => {
                    if (!matchedDetail) return;
                    setPendingPromotion(null);
                    setVariationState((prev) =>
                      jumpToStart(prev, matchedDetail.plies.length)
                    );
                  }}
                  className="h-8 rounded-[3px] bg-[#191815] hover:bg-[#22201C] border border-[#2B2823] text-[#D6D1C7] hover:text-[#EFECE6] disabled:opacity-35 disabled:hover:bg-[#191815] disabled:cursor-not-allowed flex items-center justify-center transition-colors cursor-pointer"
                >
                  <ChevronsLeft className="w-3.5 h-3.5" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  aria-label="Previous move"
                  title="Previous move (Left arrow)"
                  disabled={backDisabled}
                  onClick={() => {
                    if (!matchedDetail) return;
                    setPendingPromotion(null);
                    setVariationState((prev) =>
                      stepBackward(prev, matchedDetail.plies.length)
                    );
                  }}
                  className="h-8 rounded-[3px] bg-[#191815] hover:bg-[#22201C] border border-[#2B2823] text-[#D6D1C7] hover:text-[#EFECE6] disabled:opacity-35 disabled:hover:bg-[#191815] disabled:cursor-not-allowed flex items-center justify-center transition-colors cursor-pointer"
                >
                  <ChevronLeft className="w-3.5 h-3.5" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  aria-label="Next move"
                  title="Next move (Right arrow)"
                  disabled={forwardDisabled}
                  onClick={() => {
                    if (!matchedDetail) return;
                    setPendingPromotion(null);
                    setVariationState((prev) =>
                      stepForward(prev, matchedDetail.plies.length)
                    );
                  }}
                  className="h-8 rounded-[3px] bg-[#191815] hover:bg-[#22201C] border border-[#2B2823] text-[#D6D1C7] hover:text-[#EFECE6] disabled:opacity-35 disabled:hover:bg-[#191815] disabled:cursor-not-allowed flex items-center justify-center transition-colors cursor-pointer"
                >
                  <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  aria-label="Final position"
                  title="Final position (End)"
                  disabled={endDisabled}
                  onClick={() => {
                    if (!matchedDetail) return;
                    setPendingPromotion(null);
                    setVariationState((prev) =>
                      jumpToEnd(prev, matchedDetail.plies.length)
                    );
                  }}
                  className="h-8 rounded-[3px] bg-[#191815] hover:bg-[#22201C] border border-[#2B2823] text-[#D6D1C7] hover:text-[#EFECE6] disabled:opacity-35 disabled:hover:bg-[#191815] disabled:cursor-not-allowed flex items-center justify-center transition-colors cursor-pointer"
                >
                  <ChevronsRight className="w-3.5 h-3.5" aria-hidden="true" />
                </button>
              </div>

              {/* Stage Footer: Compact Accuracy Summary + Outcome & Move Count */}
              <div className="mt-2.5 pt-2.5 border-t border-[#24211D] space-y-1 text-xs">
                {playerAccuracyLabel && (
                  <div className="flex items-center justify-between gap-2 tabular">
                    <span className="text-[#7D776E]">Accuracy</span>
                    <span className="text-[#8E887E]">
                      <span className="font-semibold text-[#EFECE6]">
                        You {playerAccuracyLabel}
                      </span>
                      {opponentAccuracyLabel && (
                        <span> · Opp {opponentAccuracyLabel}</span>
                      )}
                    </span>
                  </div>
                )}
                <div className="flex items-center justify-between gap-2 text-[#68635B]">
                  <span className="truncate">{formatOutcomeSummary(game)}</span>
                  <span className="tabular shrink-0">
                    {formatMoveCount(game.move_count)}
                  </span>
                </div>
              </div>
                </>
              )}
            </div>
          </div>

          {/* BELOW THE FOLD: Evaluation & Clock Charts (Left 7 cols) | Accuracy by Phase (Right 5 cols) */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 pt-6">
            <div className="lg:col-span-7 min-w-0">
              <WorkbenchCharts
                evalPoints={evalChartPoints}
                clockSeries={clockChartSeries}
                playerColor={game.player_color}
                activeMainLinePly={activeMainLinePly}
                inVariation={inVariation}
                onJumpToPly={handleJumpMainLine}
              />
            </div>

            <div className="lg:col-span-5 lg:pl-7 lg:border-l lg:border-[#23201C] min-w-0">
              <PhaseBreakdown
                hasEvaluationData={hasEvaluationData}
                items={phaseItems}
                onJumpToPly={handleJumpMainLine}
              />
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
