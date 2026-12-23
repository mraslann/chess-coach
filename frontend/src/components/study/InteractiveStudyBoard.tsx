import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  ChevronsLeft,
  ChevronsRight,
  MessageSquare,
  Pause,
  Play,
  RotateCcw,
} from "lucide-react";
import {
  evaluatePosition,
  getErrorMessage,
  isAbortError,
} from "../../api/client";
import type {
  CoachingBand,
  EvaluatePositionResponse,
  GameDrilldownDescriptor,
  OpeningStudyGuideDetail,
  PhaseStudyGuideDetail,
  PlayerColor,
  StudyGuideType,
  StudyScenarioKind,
  StudyStepVisual,
  VerifiedVariationAttachment,
} from "../../api/types";
import { loadSoundEnabled, playChessMoveSound } from "../../utils/chessAudio";
import { STANDARD_START_FEN } from "../../utils/format";
import {
  applyMove,
  applySanLine,
  getBoardLegalityState,
  isPromotionMove,
  type PromotionPiece,
  uciToSquares,
} from "../../workbench/chessRules";
import {
  ChessBoard,
  type ChessBoardVisualShape,
} from "../board/ChessBoard";
import { PromotionPicker } from "../board/PromotionPicker";

export interface LiveStudyCoachContext {
  guideType: StudyGuideType;
  guideSlug: string;
  guideTitle: string;
  scenarioLabel: string | null;
  rootFen: string;
  movesUci: string[];
  displayedFen: string;
  inCustomLine: boolean;
  playVariationOnStudyBoard: (
    anchorFen: string | null,
    variation: VerifiedVariationAttachment
  ) => void;
}

export interface StudyLineOption {
  id: string;
  label: string;
  kind: StudyScenarioKind;
  rootFen: string;
  orientation: PlayerColor;
  sanMoves: string[];
  hint?: string | null;
  explanation: string;
  keyIdea: string;
  stepVisuals?: StudyStepVisual[];
}

export interface StudyBoardModel {
  guideType: StudyGuideType;
  guideSlug: string;
  title: string;
  subtitle?: string | null;
  eco?: string | null;
  isCurated?: boolean;
  fallbackNote?: string | null;
  goal: string;
  pawnStructure?: string | null;
  pieceSquares?: string | null;
  checklist?: string[];
  pitfall: string;
  activeBand: CoachingBand;
  activeLevelFocus: string;
  lines: StudyLineOption[];
  drilldowns: Array<{ label: string; descriptor: GameDrilldownDescriptor }>;
  practiceThemeKey?: string | null;
}

export function buildOpeningBoardModel(
  guide: OpeningStudyGuideDetail
): StudyBoardModel {
  const lines: StudyLineOption[] = guide.responses.map((resp) => ({
    id: resp.id,
    label: resp.label,
    kind: "good_plan",
    rootFen: STANDARD_START_FEN,
    orientation: guide.default_orientation,
    sanMoves: resp.san_moves,
    hint: resp.opponent_move_hint,
    explanation: resp.plan,
    keyIdea: resp.key_break,
    stepVisuals: resp.step_visuals,
  }));

  if (lines.length === 0) {
    lines.push({
      id: "free-exploration",
      label: "Free board exploration",
      kind: "technique",
      rootFen: STANDARD_START_FEN,
      orientation: guide.default_orientation,
      sanMoves: guide.starter_line_san,
      hint: "Drag or click any legal move to explore ideas with local Stockfish.",
      explanation: guide.goal,
      keyIdea: guide.pawn_structure,
    });
  }

  const drilldowns: Array<{ label: string; descriptor: GameDrilldownDescriptor }> = [];
  if (guide.player_stats.as_white && guide.player_stats.as_white.total_games > 0) {
    drilldowns.push({
      label: `Review ${guide.player_stats.as_white.total_games} as White (${guide.player_stats.as_white.score_pct.toFixed(0)}%)`,
      descriptor: guide.player_stats.as_white.drilldown,
    });
  }
  if (guide.player_stats.as_black && guide.player_stats.as_black.total_games > 0) {
    drilldowns.push({
      label: `Review ${guide.player_stats.as_black.total_games} as Black (${guide.player_stats.as_black.score_pct.toFixed(0)}%)`,
      descriptor: guide.player_stats.as_black.drilldown,
    });
  }

  return {
    guideType: "opening",
    guideSlug: guide.family_key,
    title: guide.name,
    subtitle: guide.description,
    eco: guide.eco,
    isCurated: guide.is_curated,
    fallbackNote: guide.fallback_note,
    goal: guide.goal,
    pawnStructure: guide.pawn_structure,
    pieceSquares: guide.piece_squares,
    pitfall: guide.pitfall,
    activeBand: guide.active_band,
    activeLevelFocus: guide.active_level_focus,
    lines,
    drilldowns,
    practiceThemeKey:
      guide.family_key && guide.family_key !== "unclassified"
        ? `opening:${guide.family_key}`
        : null,
  };
}

export function buildPhaseBoardModel(
  guide: PhaseStudyGuideDetail
): StudyBoardModel {
  const lines: StudyLineOption[] = guide.scenarios.map((sc) => ({
    id: sc.id,
    label: sc.label,
    kind: sc.kind,
    rootFen: sc.fen,
    orientation: sc.orientation,
    sanMoves: sc.san_moves,
    explanation: sc.explanation,
    keyIdea: sc.key_idea,
    stepVisuals: sc.step_visuals,
  }));

  const drilldowns: Array<{ label: string; descriptor: GameDrilldownDescriptor }> = [];
  if (guide.drilldown && guide.matching_games_count > 0) {
    drilldowns.push({
      label: `Review ${guide.drilldown.label}`,
      descriptor: guide.drilldown,
    });
  }

  const practiceThemeKey =
    guide.drilldown?.tactical_motif ??
    guide.drilldown?.strategic_motif ??
    guide.drilldown?.error_nature ??
    (guide.drilldown?.endgame_type
      ? `endgame:${guide.drilldown.endgame_type}`
      : null);

  return {
    guideType: guide.category,
    guideSlug: guide.slug,
    title: guide.title,
    subtitle: guide.subtitle,
    isCurated: true,
    goal: guide.goal,
    pawnStructure: guide.pawn_structure,
    checklist: guide.checklist,
    pitfall: guide.pitfall,
    activeBand: guide.active_band,
    activeLevelFocus: guide.active_level_focus,
    lines,
    drilldowns,
    practiceThemeKey,
  };
}

interface BoardStep {
  fen: string;
  uci: string | null;
  san: string | null;
  lastMove: [string, string] | null;
  label: string;
}

interface CustomExplorationState {
  rootFen: string;
  steps: BoardStep[];
  stepIndex: number;
  isCrossScenarioSnap: boolean;
}

interface PendingPromotion {
  from: string;
  to: string;
  color: PlayerColor;
}

interface InteractiveStudyBoardProps {
  model: StudyBoardModel;
  isActive?: boolean;
  compact?: boolean;
  coachDrawerOpen: boolean;
  onDrilldown?: (descriptor: GameDrilldownDescriptor) => void;
  onPracticeTheme?: (themeKey: string) => void;
  onAskCoachPosition?: (context: LiveStudyCoachContext) => void;
  onLiveStudyContextChange?: (context: LiveStudyCoachContext | null) => void;
}

const EVAL_DEBOUNCE_MS = 180;

function fenKey4(fen: string): string {
  return fen.trim().split(/\s+/).slice(0, 4).join(" ");
}

function buildStepsFromSan(rootFen: string, sanMoves: string[]): BoardStep[] {
  const applied = applySanLine(rootFen, [], sanMoves);
  const steps: BoardStep[] = [
    {
      fen: rootFen,
      uci: null,
      san: null,
      lastMove: null,
      label: "Start",
    },
  ];
  for (const m of applied) {
    const prefix =
      m.sideToMove === "white" ? `${m.moveNumber}. ` : `${m.moveNumber}… `;
    steps.push({
      fen: m.fen,
      uci: m.uci,
      san: m.san,
      lastMove: uciToSquares(m.uci),
      label: `${prefix}${m.san}`,
    });
  }
  return steps;
}

function buildStepsFromUci(rootFen: string, uciMoves: string[]): BoardStep[] {
  const steps: BoardStep[] = [
    {
      fen: rootFen,
      uci: null,
      san: null,
      lastMove: null,
      label: "Start",
    },
  ];
  const appliedUci: string[] = [];
  for (const rawUci of uciMoves) {
    const uci = rawUci.trim().toLowerCase();
    if (uci.length < 4) break;
    const from = uci.slice(0, 2);
    const to = uci.slice(2, 4);
    const promo =
      uci.length >= 5 ? (uci.slice(4, 5) as PromotionPiece) : undefined;
    const moved = applyMove(rootFen, appliedUci, from, to, promo);
    if (!moved) break;
    appliedUci.push(moved.uci);
    const prefix =
      moved.sideToMove === "white"
        ? `${moved.moveNumber}. `
        : `${moved.moveNumber}… `;
    steps.push({
      fen: moved.fen,
      uci: moved.uci,
      san: moved.san,
      lastMove: uciToSquares(moved.uci),
      label: `${prefix}${moved.san}`,
    });
  }
  return steps;
}

function formatPlainPawnEval(
  evalRes: EvaluatePositionResponse | null,
  terminalReason: string | null,
  turnColor: PlayerColor
): string | null {
  if (terminalReason === "checkmate") {
    return turnColor === "black" ? "Checkmate (White wins)" : "Checkmate (Black wins)";
  }
  if (terminalReason === "stalemate") return "Stalemate (Draw)";
  if (terminalReason) return "Draw";
  if (!evalRes) return null;
  if (evalRes.eval_mate !== null) {
    const absM = Math.abs(evalRes.eval_mate);
    if (absM === 0) return "Checkmate";
    const side = evalRes.eval_mate > 0 ? "White" : "Black";
    return `Mate in ${absM} (${side})`;
  }
  if (evalRes.eval_cp !== null) {
    const pawns = evalRes.eval_cp / 100;
    if (Math.abs(pawns) < 0.05) return "0.0 (Equal)";
    return pawns > 0 ? `+${pawns.toFixed(1)}` : `−${Math.abs(pawns).toFixed(1)}`;
  }
  return null;
}

function formatBandShortLabel(band: CoachingBand): string {
  switch (band) {
    case "beginner":
      return "Beginner focus";
    case "improver":
      return "Improver focus";
    case "club":
      return "Club focus";
    case "advanced":
      return "Advanced focus";
  }
}

function scenarioKindTone(kind: StudyScenarioKind): string {
  if (kind === "common_mistake") return "text-[#CA6C6C]";
  if (kind === "defense") return "text-[#9A948A]";
  return "text-[#C89B54]";
}

function scenarioKindLabel(kind: StudyScenarioKind): string {
  if (kind === "common_mistake") return "Common mistake";
  if (kind === "defense") return "Defensive technique";
  if (kind === "technique") return "Key technique";
  return "Good plan";
}

function isEditableElement(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
  return target.isContentEditable;
}

export function InteractiveStudyBoard({
  model,
  isActive = true,
  compact = false,
  coachDrawerOpen,
  onDrilldown,
  onPracticeTheme,
  onAskCoachPosition,
  onLiveStudyContextChange,
}: InteractiveStudyBoardProps) {
  const [activeLineIdx, setActiveLineIdx] = useState(0);
  const [curatedStepIndex, setCuratedStepIndex] = useState(0);
  const [orientation, setOrientation] = useState<PlayerColor>(
    model.lines[0]?.orientation ?? "white"
  );
  const [customState, setCustomState] =
    useState<CustomExplorationState | null>(null);
  const [pendingPromotion, setPendingPromotion] =
    useState<PendingPromotion | null>(null);
  const [syncVersion, setSyncVersion] = useState(0);
  const [showBestArrow, setShowBestArrow] = useState(true);
  const [isPlaying, setIsPlaying] = useState(false);
  const [playPace, setPlayPace] = useState<"normal" | "slow">("normal");
  const [liveEvalEnabled, setLiveEvalEnabled] = useState(true);
  const [liveEval, setLiveEval] = useState<EvaluatePositionResponse | null>(
    null
  );
  const [liveEvalLoading, setLiveEvalLoading] = useState(false);
  const [liveEvalError, setLiveEvalError] = useState<string | null>(null);
  const [evalNonce, setEvalNonce] = useState(0);

  const evalAbortRef = useRef<AbortController | null>(null);

  const activeLine = model.lines[Math.min(activeLineIdx, model.lines.length - 1)];

  const curatedSteps = useMemo<BoardStep[]>(() => {
    if (!activeLine) return [];
    return buildStepsFromSan(activeLine.rootFen, activeLine.sanMoves);
  }, [activeLine]);

  const linesRef = useRef(model.lines);
  linesRef.current = model.lines;
  const lineIdsSignature = useMemo(
    () => model.lines.map((l) => l.id).join("|"),
    [model.lines]
  );

  // Reset board cleanly ONLY when the guide or its line set actually changes (never on object ref refresh, P1-2)
  useEffect(() => {
    const firstLine = linesRef.current[0];
    setActiveLineIdx(0);
    setCuratedStepIndex(firstLine && firstLine.sanMoves.length > 0 ? 1 : 0);
    setOrientation(firstLine?.orientation ?? "white");
    setCustomState(null);
    setPendingPromotion(null);
    setIsPlaying(false);
    setLiveEval(null);
    setLiveEvalError(null);
    setSyncVersion((v) => v + 1);
  }, [model.guideType, model.guideSlug, lineIdsSignature]);

  const handleSelectLine = useCallback(
    (idx: number) => {
      const next = model.lines[idx];
      if (!next) return;
      setActiveLineIdx(idx);
      setCuratedStepIndex(next.sanMoves.length > 0 ? 1 : 0);
      setOrientation(next.orientation);
      setCustomState(null);
      setPendingPromotion(null);
      setIsPlaying(false);
      setLiveEval(null);
      setLiveEvalError(null);
      setSyncVersion((v) => v + 1);
    },
    [model.lines]
  );

  const activeRootFen = customState
    ? customState.rootFen
    : activeLine?.rootFen ?? STANDARD_START_FEN;

  const activeSteps = customState ? customState.steps : curatedSteps;
  const activeStepIndex = customState ? customState.stepIndex : curatedStepIndex;
  const activeStep =
    activeSteps[Math.min(activeStepIndex, Math.max(0, activeSteps.length - 1))] ?? {
      fen: activeRootFen,
      uci: null,
      san: null,
      lastMove: null,
      label: "Start",
    };

  const activeMovesUci = useMemo(() => {
    const out: string[] = [];
    for (let i = 1; i <= activeStepIndex && i < activeSteps.length; i += 1) {
      const u = activeSteps[i]?.uci;
      if (u) out.push(u);
    }
    return out;
  }, [activeSteps, activeStepIndex]);

  const legality = useMemo(
    () => getBoardLegalityState(activeRootFen, activeMovesUci),
    [activeRootFen, activeMovesUci]
  );

  // Debounced Stockfish evaluation when exploring custom moves (non-terminal positions)
  useEffect(() => {
    evalAbortRef.current?.abort();
    if (!customState || !liveEvalEnabled || legality.isTerminal) {
      setLiveEvalLoading(false);
      setLiveEvalError(null);
      if (!customState || legality.isTerminal) {
        setLiveEval(null);
      }
      return;
    }

    const controller = new AbortController();
    evalAbortRef.current = controller;
    setLiveEvalLoading(true);
    setLiveEvalError(null);

    const timer = window.setTimeout(() => {
      evaluatePosition(
        {
          root_fen: activeRootFen,
          moves_uci: activeMovesUci,
          depth: 14,
          multipv: 2,
        },
        controller.signal
      )
        .then((res) => {
          if (controller.signal.aborted) return;
          setLiveEval(res);
          setLiveEvalLoading(false);
        })
        .catch((err: unknown) => {
          if (isAbortError(err) || controller.signal.aborted) return;
          setLiveEvalLoading(false);
          setLiveEvalError(
            getErrorMessage(err, "Local Stockfish is temporarily busy.")
          );
        });
    }, EVAL_DEBOUNCE_MS);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [
    customState,
    liveEvalEnabled,
    legality.isTerminal,
    activeRootFen,
    activeMovesUci,
    evalNonce,
  ]);

  const commitBoardMove = useCallback(
    (from: string, to: string, promotion?: PromotionPiece) => {
      setIsPlaying(false);
      const moved = applyMove(activeRootFen, activeMovesUci, from, to, promotion);
      if (!moved) {
        setSyncVersion((v) => v + 1);
        return;
      }

      // If on curated line and user played the exact next curated move, advance cleanly
      if (!customState) {
        const nextCurated = curatedSteps[curatedStepIndex + 1];
        if (nextCurated && nextCurated.uci === moved.uci) {
          setCuratedStepIndex((prev) => prev + 1);
          return;
        }
      }

      const prefixSteps = activeSteps.slice(0, activeStepIndex + 1);
      const prefixLabel =
        moved.sideToMove === "white"
          ? `${moved.moveNumber}. `
          : `${moved.moveNumber}… `;
      const nextStep: BoardStep = {
        fen: moved.fen,
        uci: moved.uci,
        san: moved.san,
        lastMove: uciToSquares(moved.uci),
        label: `${prefixLabel}${moved.san}`,
      };
      const nextSteps = [...prefixSteps, nextStep];
      setCustomState({
        rootFen: activeRootFen,
        steps: nextSteps,
        stepIndex: nextSteps.length - 1,
        isCrossScenarioSnap: customState?.isCrossScenarioSnap ?? false,
      });
    },
    [
      activeRootFen,
      activeMovesUci,
      customState,
      curatedSteps,
      curatedStepIndex,
      activeSteps,
      activeStepIndex,
    ]
  );

  const handleBoardMove = useCallback(
    (from: string, to: string) => {
      if (isPromotionMove(activeRootFen, activeMovesUci, from, to)) {
        setPendingPromotion({ from, to, color: legality.turnColor });
        return;
      }
      commitBoardMove(from, to);
    },
    [activeRootFen, activeMovesUci, legality.turnColor, commitBoardMove]
  );

  const handleSelectPromotion = useCallback(
    (piece: PromotionPiece) => {
      if (!pendingPromotion) return;
      const { from, to } = pendingPromotion;
      setPendingPromotion(null);
      commitBoardMove(from, to, piece);
    },
    [pendingPromotion, commitBoardMove]
  );

  const handleCancelPromotion = useCallback(() => {
    setPendingPromotion(null);
    setSyncVersion((v) => v + 1);
  }, []);

  const stepToIndex = useCallback(
    (nextIdx: number) => {
      setIsPlaying(false);
      const clamped = Math.max(0, Math.min(activeSteps.length - 1, nextIdx));
      if (customState) {
        setCustomState((prev) => (prev ? { ...prev, stepIndex: clamped } : null));
      } else {
        setCuratedStepIndex(clamped);
      }
    },
    [activeSteps.length, customState]
  );

  const handleResetToGuide = useCallback(() => {
    setCustomState(null);
    setPendingPromotion(null);
    setLiveEval(null);
    setLiveEvalError(null);
    setSyncVersion((v) => v + 1);
  }, []);

  // P0-4: Cross-scenario safe Coach variation playback
  const playVariationOnStudyBoard = useCallback(
    (anchorFen: string | null, variation: VerifiedVariationAttachment) => {
      const targetAnchorFen = anchorFen || variation.anchor_fen || null;
      const lineRoot = activeLine?.rootFen ?? STANDARD_START_FEN;

      // Try extending from active scenario's rootFen when anchor_variation_uci reaches targetAnchorFen
      if (targetAnchorFen) {
        const prefixSteps = buildStepsFromUci(
          lineRoot,
          variation.anchor_variation_uci ?? []
        );
        const endPrefix = prefixSteps[prefixSteps.length - 1];
        if (endPrefix && fenKey4(endPrefix.fen) === fenKey4(targetAnchorFen)) {
          const appliedTail = applySanLine(
            lineRoot,
            variation.anchor_variation_uci ?? [],
            variation.san_moves
          );
          if (appliedTail.length > 0) {
            const fullSteps: BoardStep[] = [
              ...prefixSteps,
              ...appliedTail.map((m) => ({
                fen: m.fen,
                uci: m.uci,
                san: m.san,
                lastMove: uciToSquares(m.uci),
                label: `${m.sideToMove === "white" ? `${m.moveNumber}. ` : `${m.moveNumber}… `}${m.san}`,
              })),
            ];
            setCustomState({
              rootFen: lineRoot,
              steps: fullSteps,
              stepIndex: Math.min(prefixSteps.length, fullSteps.length - 1),
              isCrossScenarioSnap: false,
            });
            setPendingPromotion(null);
            setIsPlaying(appliedTail.length > 1);
            setSyncVersion((v) => v + 1);
            return;
          }
        }

        // Cross-scenario snap: user switched scenarios since asking -> snap cleanly to anchorFen
        const snappedSteps = buildStepsFromSan(targetAnchorFen, variation.san_moves);
        if (snappedSteps.length > 1) {
          setCustomState({
            rootFen: targetAnchorFen,
            steps: snappedSteps,
            stepIndex: 1,
            isCrossScenarioSnap: true,
          });
          setPendingPromotion(null);
          setIsPlaying(snappedSteps.length > 2);
          setSyncVersion((v) => v + 1);
          return;
        }
      }

      // Fallback: apply SAN directly from current displayed board
      const applied = applySanLine(
        activeRootFen,
        activeMovesUci,
        variation.san_moves
      );
      if (applied.length === 0) return;
      const prefixSteps = activeSteps.slice(0, activeStepIndex + 1);
      const nextSteps: BoardStep[] = [
        ...prefixSteps,
        ...applied.map((m) => ({
          fen: m.fen,
          uci: m.uci,
          san: m.san,
          lastMove: uciToSquares(m.uci),
          label: `${m.sideToMove === "white" ? `${m.moveNumber}. ` : `${m.moveNumber}… `}${m.san}`,
        })),
      ];
      setCustomState({
        rootFen: activeRootFen,
        steps: nextSteps,
        stepIndex: Math.min(prefixSteps.length, nextSteps.length - 1),
        isCrossScenarioSnap: customState?.isCrossScenarioSnap ?? false,
      });
      setPendingPromotion(null);
      setSyncVersion((v) => v + 1);
    },
    [
      activeLine,
      activeRootFen,
      activeMovesUci,
      activeSteps,
      activeStepIndex,
      customState?.isCrossScenarioSnap,
    ]
  );

  // Build live study coach context for FloatingCoachDrawer
  const liveContext = useMemo<LiveStudyCoachContext>(
    () => ({
      guideType: model.guideType,
      guideSlug: model.guideSlug,
      guideTitle: model.title,
      scenarioLabel: customState?.isCrossScenarioSnap
        ? "Coach line preview"
        : activeLine?.label ?? null,
      rootFen: activeRootFen,
      movesUci: activeMovesUci,
      displayedFen: activeStep.fen,
      inCustomLine: Boolean(customState),
      playVariationOnStudyBoard,
    }),
    [
      model.guideType,
      model.guideSlug,
      model.title,
      activeLine?.label,
      activeRootFen,
      activeMovesUci,
      activeStep.fen,
      customState,
      playVariationOnStudyBoard,
    ]
  );

  useEffect(() => {
    onLiveStudyContextChange?.(liveContext);
    return () => {
      onLiveStudyContextChange?.(null);
    };
  }, [liveContext, onLiveStudyContextChange]);

  // P1-5 & P2-5: Keyboard shortcuts suppressed when hidden, editable input focused, PromotionPicker open, FloatingCoachDrawer open, or Radix popover/alertdialog open
  useEffect(() => {
    if (!isActive) return;
    function onKeyDown(e: KeyboardEvent) {
      if (
        coachDrawerOpen ||
        pendingPromotion !== null ||
        isEditableElement(e.target) ||
        document.querySelector("[data-radix-popper-content-wrapper]") !== null ||
        document.querySelector('[role="alertdialog"]') !== null
      ) {
        return;
      }
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        stepToIndex(activeStepIndex - 1);
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        stepToIndex(activeStepIndex + 1);
      } else if (e.key === "Home") {
        e.preventDefault();
        stepToIndex(0);
      } else if (e.key === "End") {
        e.preventDefault();
        stepToIndex(activeSteps.length - 1);
      } else if (e.key === "f" || e.key === "F") {
        e.preventDefault();
        setOrientation((prev) => (prev === "white" ? "black" : "white"));
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    isActive,
    coachDrawerOpen,
    pendingPromotion,
    stepToIndex,
    activeStepIndex,
    activeSteps.length,
  ]);

  const topPv = liveEval?.top_pvs?.[0] ?? null;

  // Animated Play / Pause timer stepping cleanly through moves with optional move sound
  useEffect(() => {
    if (!isPlaying) return;
    const maxIdx = activeSteps.length - 1;
    if (maxIdx <= 0 || activeStepIndex >= maxIdx) {
      setIsPlaying(false);
      return;
    }
    const delayMs = playPace === "slow" ? 2100 : 1350;
    const timer = window.setTimeout(() => {
      const nextIdx = activeStepIndex + 1;
      const nextStep = activeSteps[nextIdx];
      if (customState) {
        setCustomState((prev) =>
          prev
            ? { ...prev, stepIndex: Math.min(prev.steps.length - 1, nextIdx) }
            : prev
        );
      } else {
        setCuratedStepIndex(Math.min(maxIdx, nextIdx));
      }
      if (nextStep?.san && loadSoundEnabled()) {
        const isCapture = nextStep.san.includes("x");
        const isCheck =
          nextStep.san.includes("+") || nextStep.san.includes("#");
        const isCastle = nextStep.san.startsWith("O-O");
        playChessMoveSound(
          isCheck ? "check" : isCapture ? "capture" : isCastle ? "castle" : "move"
        );
      }
      if (nextIdx >= maxIdx) {
        setIsPlaying(false);
      }
    }, delayMs);
    return () => window.clearTimeout(timer);
  }, [isPlaying, playPace, activeStepIndex, activeSteps, customState]);

  const handleTogglePlay = useCallback(() => {
    const maxIdx = activeSteps.length - 1;
    if (maxIdx <= 0) return;
    if (isPlaying) {
      setIsPlaying(false);
      return;
    }
    // If already at the final step, replay smoothly from the starting position!
    if (activeStepIndex >= maxIdx) {
      if (customState) {
        setCustomState((prev) => (prev ? { ...prev, stepIndex: 0 } : prev));
      } else {
        setCuratedStepIndex(0);
      }
    }
    setIsPlaying(true);
  }, [activeSteps.length, activeStepIndex, customState, isPlaying]);

  const activeStepVisual = useMemo<StudyStepVisual | null>(() => {
    if (customState || !activeLine?.stepVisuals || activeLine.stepVisuals.length === 0) {
      return null;
    }
    return (
      activeLine.stepVisuals.find((s) => s.step_index === activeStepIndex) ??
      activeLine.stepVisuals[
        Math.min(activeStepIndex, activeLine.stepVisuals.length - 1)
      ] ??
      null
    );
  }, [customState, activeLine?.stepVisuals, activeStepIndex]);

  const visualShapes = useMemo<ChessBoardVisualShape[]>(() => {
    if (!showBestArrow || customState || !activeStepVisual) return [];
    return activeStepVisual.shapes.map((sh) => ({
      from: sh.from_square,
      to: sh.to_square ?? undefined,
      tone: sh.tone,
    }));
  }, [showBestArrow, customState, activeStepVisual]);

  const bestArrow = useMemo<[string, string] | null>(() => {
    if (!showBestArrow) return null;
    if (customState) {
      if (!topPv?.move_uci) return null;
      return uciToSquares(topPv.move_uci);
    }
    // When curated step visuals already draw arrows/highlights, let those speak clearly;
    // only fall back to the next-move brass arrow when step visuals have no shapes.
    if (visualShapes.length > 0) return null;
    const nextCurated = curatedSteps[curatedStepIndex + 1];
    if (!nextCurated?.uci) return null;
    return uciToSquares(nextCurated.uci);
  }, [
    showBestArrow,
    customState,
    topPv?.move_uci,
    visualShapes.length,
    curatedSteps,
    curatedStepIndex,
  ]);

  const evalDisplay = formatPlainPawnEval(
    liveEval,
    legality.terminalReason,
    legality.turnColor
  );

  const handlePlayTopReply = useCallback(() => {
    if (!topPv?.move_uci) return;
    const uci = topPv.move_uci.trim().toLowerCase();
    if (uci.length < 4) return;
    const from = uci.slice(0, 2);
    const to = uci.slice(2, 4);
    const promo =
      uci.length >= 5 ? (uci.slice(4, 5) as PromotionPiece) : undefined;
    commitBoardMove(from, to, promo);
  }, [topPv?.move_uci, commitBoardMove]);

  return (
    <div className="space-y-5">
      {/* Response / Scenario Tabs */}
      {model.lines.length > 1 && (
        <div
          role="tablist"
          aria-label={
            model.guideType === "opening"
              ? "Opponent responses"
              : "Interactive study scenarios"
          }
          className="flex flex-wrap items-center gap-1.5 pb-3 border-b border-[#23201C]"
        >
          {model.lines.map((line, idx) => {
            const isSelected = idx === activeLineIdx;
            return (
              <button
                key={line.id}
                role="tab"
                type="button"
                aria-selected={isSelected}
                onClick={() => handleSelectLine(idx)}
                className={`px-3 py-1.5 rounded-[5px] text-[12.5px] border transition-colors cursor-pointer ${
                  isSelected
                    ? "bg-[#C89B54]/14 border-[#C89B54]/60 text-[#EFECE6] font-semibold"
                    : "bg-[#181714] border-[#272420] text-[#9A948A] hover:text-[#EFECE6] hover:border-[#3A352E]"
                }`}
              >
                {line.label}
              </button>
            );
          })}
        </div>
      )}

      {/* Main Two-Column Board + Notes Stage */}
      <div
        className={`grid grid-cols-1 ${
          compact ? "lg:grid-cols-12 gap-5" : "lg:grid-cols-12 gap-7"
        } items-start`}
      >
        {/* Left: Interactive ChessBoard + Move Chips + Free-Move Controls */}
        <div className="lg:col-span-6 min-w-0 space-y-3">
          <div className="relative w-full aspect-square max-w-[460px] mx-auto lg:mx-0 border border-[#342F28] overflow-hidden">
            <ChessBoard
              fen={activeStep.fen}
              orientation={orientation}
              lastMove={activeStep.lastMove ?? undefined}
              viewOnly={false}
              turnColor={legality.turnColor}
              dests={legality.dests}
              inCheck={legality.inCheck}
              bestMoveArrow={bestArrow}
              visualShapes={visualShapes}
              gameKey={`study-${model.guideSlug}-${activeLine?.id ?? "base"}-${customState?.isCrossScenarioSnap ? "snap" : "main"}`}
              syncVersion={syncVersion}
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
          </div>

          {/* Custom Exploration / Stockfish Readout Strip */}
          {customState ? (
            <div className="max-w-[460px] mx-auto lg:mx-0 px-3 py-2.5 rounded-[5px] bg-[#181714] border border-[#2C2822] space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2 text-[12px]">
                <span className="font-medium text-[#C89B54]">
                  {customState.isCrossScenarioSnap
                    ? "Previewing coach line"
                    : "Exploring custom line"}
                </span>
                <button
                  type="button"
                  onClick={handleResetToGuide}
                  className="inline-flex items-center gap-1 text-[12px] text-[#D5D0C7] hover:text-[#EFECE6] cursor-pointer"
                >
                  <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Back to guide</span>
                </button>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 text-[12px] tabular">
                <div className="flex flex-wrap items-center gap-2 min-w-0">
                  {liveEvalLoading ? (
                    <span className="text-[#8E887E]">Evaluating position…</span>
                  ) : liveEvalError ? (
                    <span className="text-[#CA6C6C] flex items-center gap-2">
                      <span>{liveEvalError}</span>
                      <button
                        type="button"
                        onClick={() => setEvalNonce((n) => n + 1)}
                        className="text-[#EFECE6] underline cursor-pointer"
                      >
                        Retry
                      </button>
                    </span>
                  ) : evalDisplay ? (
                    <>
                      <span className="px-1.5 py-0.5 rounded-[3px] bg-[#22201C] text-[#EFECE6] font-semibold">
                        {evalDisplay}
                      </span>
                      {topPv && !legality.isTerminal && (
                        <button
                          type="button"
                          onClick={handlePlayTopReply}
                          className="text-[#C89B54] hover:underline cursor-pointer"
                        >
                          Best reply: {topPv.move_san}
                        </button>
                      )}
                    </>
                  ) : (
                    <span className="text-[#8E887E]">
                      Local engine paused
                    </span>
                  )}
                </div>
                <button
                  type="button"
                  aria-pressed={liveEvalEnabled}
                  onClick={() => setLiveEvalEnabled((prev) => !prev)}
                  className="text-[11.5px] text-[#8E887E] hover:text-[#EFECE6] cursor-pointer"
                >
                  {liveEvalEnabled ? "Engine on" : "Engine off"}
                </button>
              </div>
            </div>
          ) : (
            <div
              data-study-step-narration="true"
              className="max-w-[460px] mx-auto lg:mx-0 px-3.5 py-2.5 rounded-[5px] bg-[#181714] border border-[#2B2722] space-y-2"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  {activeSteps.length > 1 && (
                    <button
                      type="button"
                      onClick={handleTogglePlay}
                      data-study-play-toggle="true"
                      className="h-7 px-2.5 rounded-[4px] bg-[#C89B54]/16 hover:bg-[#C89B54]/24 border border-[#C89B54]/55 text-[12px] font-semibold text-[#EFECE6] inline-flex items-center gap-1.5 transition-colors cursor-pointer"
                    >
                      {isPlaying ? (
                        <>
                          <Pause className="w-3.5 h-3.5 text-[#C89B54]" aria-hidden="true" />
                          <span>Pause</span>
                        </>
                      ) : (
                        <>
                          <Play className="w-3.5 h-3.5 text-[#C89B54]" aria-hidden="true" />
                          <span>
                            {activeStepIndex >= activeSteps.length - 1
                              ? "Replay"
                              : "Animate"}
                          </span>
                        </>
                      )}
                    </button>
                  )}
                  {activeSteps.length > 1 && (
                    <button
                      type="button"
                      onClick={() =>
                        setPlayPace((prev) =>
                          prev === "normal" ? "slow" : "normal"
                        )
                      }
                      title="Animation speed"
                      className="h-7 px-2 rounded-[4px] bg-[#141311] border border-[#272420] text-[11.5px] text-[#9A948A] hover:text-[#EFECE6] transition-colors cursor-pointer"
                    >
                      {playPace === "slow" ? "Slow" : "Normal"}
                    </button>
                  )}
                </div>

                <span className="text-[11.5px] text-[#8E887E] tabular">
                  {activeSteps.length > 1
                    ? `Step ${activeStepIndex} of ${activeSteps.length - 1}`
                    : "Interactive board"}
                </span>
              </div>

              <p
                data-study-step-caption="true"
                className="text-[12.5px] text-[#E3DFD6] leading-relaxed"
              >
                {activeStepVisual?.caption ??
                  "Press Animate to watch this plan unfold step by step, or drag any legal piece to test an alternative."}
              </p>

              {showBestArrow && visualShapes.length > 0 && (
                <div className="flex flex-wrap items-center gap-3 pt-0.5 text-[11px] text-[#8E887E]">
                  {visualShapes.some((s) => s.tone === "plan") && (
                    <span className="inline-flex items-center gap-1.5">
                      <span className="w-2 h-2 rounded-full bg-[#C89B54]" aria-hidden="true" />
                      <span>Plan / key break</span>
                    </span>
                  )}
                  {visualShapes.some((s) => s.tone === "good") && (
                    <span className="inline-flex items-center gap-1.5">
                      <span className="w-2 h-2 rounded-full bg-[#68A27E]" aria-hidden="true" />
                      <span>Active / safe</span>
                    </span>
                  )}
                  {visualShapes.some((s) => s.tone === "threat") && (
                    <span className="inline-flex items-center gap-1.5">
                      <span className="w-2 h-2 rounded-full bg-[#CA6C6C]" aria-hidden="true" />
                      <span>Threat / target</span>
                    </span>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Clickable Move Chips */}
          {activeSteps.length > 1 && (
            <div className="max-w-[460px] mx-auto lg:mx-0 flex flex-wrap items-center gap-1.5 text-[12px] tabular">
              {activeSteps.slice(1).map((step, idx) => {
                const targetIdx = idx + 1;
                const isCurrent = activeStepIndex === targetIdx;
                return (
                  <button
                    key={`${targetIdx}-${step.label}`}
                    type="button"
                    onClick={() => stepToIndex(targetIdx)}
                    className={`px-2 py-0.5 rounded-[4px] border transition-colors cursor-pointer ${
                      isCurrent
                        ? "bg-[#C89B54]/15 border-[#C89B54]/60 text-[#EFECE6] font-semibold"
                        : "bg-[#1A1916] border-[#272420] text-[#B6B0A6] hover:text-[#EFECE6] hover:border-[#3D3932]"
                    }`}
                  >
                    {step.label}
                  </button>
                );
              })}
            </div>
          )}

          {/* Board Controls Bar */}
          <div className="max-w-[460px] mx-auto lg:mx-0 flex flex-wrap items-center justify-between gap-2 pt-1">
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() =>
                  setOrientation((prev) => (prev === "white" ? "black" : "white"))
                }
                title="Flip board (F)"
                className="text-xs px-2.5 py-1.5 rounded-[4px] border border-[#272420] bg-[#181714] hover:bg-[#22201C] text-[#D5D0C7] hover:text-[#EFECE6] transition-colors cursor-pointer"
              >
                Flip
              </button>
              <button
                type="button"
                aria-pressed={showBestArrow}
                onClick={() => setShowBestArrow((prev) => !prev)}
                className={`text-xs px-2.5 py-1.5 rounded-[4px] border transition-colors cursor-pointer ${
                  showBestArrow
                    ? "border-[#C89B54]/50 bg-[#C89B54]/12 text-[#EFECE6]"
                    : "border-[#272420] bg-[#181714] text-[#9A948A] hover:text-[#EFECE6]"
                }`}
              >
                Visuals
              </button>
            </div>

            <div
              role="group"
              aria-label="Study move navigation"
              className="flex items-center gap-1.5"
            >
              <button
                type="button"
                aria-label="First position"
                disabled={activeStepIndex <= 0}
                onClick={() => stepToIndex(0)}
                className="h-8 w-8 rounded-[4px] bg-[#191815] hover:bg-[#22201C] border border-[#2B2823] text-[#D6D1C7] disabled:opacity-35 flex items-center justify-center cursor-pointer disabled:cursor-default"
              >
                <ChevronsLeft className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
              <button
                type="button"
                aria-label="Previous move"
                disabled={activeStepIndex <= 0}
                onClick={() => stepToIndex(activeStepIndex - 1)}
                className="h-8 w-8 rounded-[4px] bg-[#191815] hover:bg-[#22201C] border border-[#2B2823] text-[#D6D1C7] disabled:opacity-35 flex items-center justify-center cursor-pointer disabled:cursor-default"
              >
                <ChevronLeft className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
              <button
                type="button"
                aria-label="Next move"
                disabled={activeStepIndex >= activeSteps.length - 1}
                onClick={() => stepToIndex(activeStepIndex + 1)}
                className="h-8 w-8 rounded-[4px] bg-[#191815] hover:bg-[#22201C] border border-[#2B2823] text-[#D6D1C7] disabled:opacity-35 flex items-center justify-center cursor-pointer disabled:cursor-default"
              >
                <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
              <button
                type="button"
                aria-label="Final position"
                disabled={activeStepIndex >= activeSteps.length - 1}
                onClick={() => stepToIndex(activeSteps.length - 1)}
                className="h-8 w-8 rounded-[4px] bg-[#191815] hover:bg-[#22201C] border border-[#2B2823] text-[#D6D1C7] disabled:opacity-35 flex items-center justify-center cursor-pointer disabled:cursor-default"
              >
                <ChevronsRight className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
            </div>
          </div>
        </div>

        {/* Right: Structured Instructional Takeaways & Actions */}
        <div className="lg:col-span-6 min-w-0 space-y-4 text-[13px] leading-relaxed">
          {model.fallbackNote && (
            <div className="p-3 rounded-[5px] bg-[#181714] border border-[#2B2823] text-[12.5px] text-[#B6B0A6]">
              {model.fallbackNote}
            </div>
          )}

          {/* Active Scenario / Response Explanation */}
          {activeLine && (
            <div className="p-3.5 rounded-[5px] bg-[#161513] border border-[#25221E] space-y-2">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h4 className="text-[13.5px] font-semibold text-[#EFECE6]">
                  {activeLine.label}
                </h4>
                {model.guideType !== "opening" && (
                  <span
                    className={`text-[11.5px] font-medium ${scenarioKindTone(activeLine.kind)}`}
                  >
                    {scenarioKindLabel(activeLine.kind)}
                  </span>
                )}
              </div>
              {activeLine.hint && (
                <p className="text-[12px] text-[#8E887E]">{activeLine.hint}</p>
              )}
              <p className="text-[#D5D0C7]">{activeLine.explanation}</p>
              {activeLine.keyIdea && (
                <p className="text-[12.5px] text-[#9A948A] pt-1 border-t border-[#221F1B]">
                  <span className="font-medium text-[#C89B54]">
                    {model.guideType === "opening" ? "Key break: " : "Key idea: "}
                  </span>
                  {activeLine.keyIdea}
                </p>
              )}
            </div>
          )}

          {/* Active Level-Calibrated Focus */}
          <div className="space-y-1">
            <p className="text-[12px] font-semibold text-[#C89B54]">
              {formatBandShortLabel(model.activeBand)}
            </p>
            <p className="text-[#D5D0C7]">{model.activeLevelFocus}</p>
          </div>

          {/* Goal */}
          <div className="space-y-1 pt-2 border-t border-[#201E1A]">
            <p className="text-[12px] font-semibold text-[#EFECE6]">
              What you&apos;re aiming for
            </p>
            <p className="text-[#B6B0A6]">{model.goal}</p>
          </div>

          {/* Pawn Structure / Piece Squares (Openings & Middlegame/Endgame) */}
          {model.pawnStructure && (
            <div className="space-y-1">
              <p className="text-[12px] font-semibold text-[#EFECE6]">
                Pawn structure &amp; breaks
              </p>
              <p className="text-[#B6B0A6]">{model.pawnStructure}</p>
            </div>
          )}

          {model.pieceSquares && (
            <div className="space-y-1">
              <p className="text-[12px] font-semibold text-[#EFECE6]">
                Ideal piece placement
              </p>
              <p className="text-[#B6B0A6]">{model.pieceSquares}</p>
            </div>
          )}

          {/* Practical Checklist (Tactics, Middlegame & Endgames) */}
          {model.checklist && model.checklist.length > 0 && (
            <div className="space-y-1.5">
              <p className="text-[12px] font-semibold text-[#EFECE6]">
                Practical checklist
              </p>
              <ul className="space-y-1 text-[#B6B0A6]">
                {model.checklist.map((item, idx) => (
                  <li key={idx} className="flex items-start gap-2">
                    <span
                      aria-hidden="true"
                      className="mt-[8px] w-1 h-1 rounded-full bg-[#C89B54] shrink-0"
                    />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Common Pitfall */}
          {model.pitfall && (
            <div className="space-y-1">
              <p className="text-[12px] font-semibold text-[#EFECE6]">
                Watch out for
              </p>
              <p className="text-[#9A948A]">{model.pitfall}</p>
            </div>
          )}

          {/* Action Row: Ask Coach + Archive Drilldowns */}
          <div className="pt-3 border-t border-[#23201C] flex flex-wrap items-center gap-2.5">
            {onAskCoachPosition && (
              <button
                type="button"
                onClick={() => onAskCoachPosition(liveContext)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[5px] border border-[#C89B54]/55 bg-[#C89B54]/12 hover:bg-[#C89B54]/20 text-[12.5px] font-medium text-[#EFECE6] transition-colors cursor-pointer"
              >
                <MessageSquare
                  className="w-3.5 h-3.5 text-[#C89B54]"
                  aria-hidden="true"
                />
                <span>
                  {model.guideType === "opening" && !model.isCurated
                    ? "Ask coach about this opening"
                    : "Ask coach about this position"}
                </span>
              </button>
            )}

            {onPracticeTheme && model.practiceThemeKey && (
              <button
                type="button"
                onClick={() => onPracticeTheme(model.practiceThemeKey!)}
                className="px-3 py-1.5 rounded-[5px] border border-[#68A27E]/45 bg-[#68A27E]/10 hover:bg-[#68A27E]/18 text-[12.5px] font-medium text-[#EFECE6] transition-colors cursor-pointer"
              >
                Practice from your games
              </button>
            )}

            {onDrilldown &&
              model.drilldowns.map((dd) => (
                <button
                  key={dd.label}
                  type="button"
                  onClick={() => onDrilldown(dd.descriptor)}
                  className="px-3 py-1.5 rounded-[5px] border border-[#2D2924] bg-[#181714] hover:border-[#C89B54]/50 hover:text-[#EFECE6] text-[12.5px] text-[#C89B54] transition-colors cursor-pointer tabular"
                >
                  {dd.label}
                </button>
              ))}
          </div>
        </div>
      </div>
    </div>
  );
}
