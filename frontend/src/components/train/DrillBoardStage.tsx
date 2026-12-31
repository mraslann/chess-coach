import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  dismissDrill,
  getErrorMessage,
  isAbortError,
  submitDrillAttempt,
} from "../../api/client";
import type {
  CoachingBand,
  DrillAttemptResponse,
  TrainingDrillCard,
} from "../../api/types";
import { loadSoundEnabled, playChessMoveSound } from "../../utils/chessAudio";
import { formatLocalDate } from "../../utils/format";
import {
  applyMove,
  getBoardLegalityState,
  isPromotionMove,
  uciToSquares,
  type PromotionPiece,
} from "../../workbench/chessRules";
import {
  ChessBoard,
  type ChessBoardVisualShape,
} from "../board/ChessBoard";
import { PromotionPicker } from "../board/PromotionPicker";
import { SparringOverlay } from "./SparringOverlay";

export interface DrillCoachTarget {
  gameId: number;
  plyNumber: number;
  anchorLabel: string;
}

interface DrillBoardStageProps {
  drill: TrainingDrillCard;
  isActive?: boolean;
  queuePositionLabel: string;
  isMixedMode?: boolean;
  activeBand: CoachingBand;
  activeBandLabel: string;
  onResolved: (res: DrillAttemptResponse) => void;
  onNext: () => void;
  onSkip: () => void;
  onDismissed: (drillId: number) => void;
  onOpenInGames: (gameId: number, plyNumber: number) => void;
  onAskCoach: (target: DrillCoachTarget) => void;
  onOpenStudyGuide?: (slug: string) => void;
  onDrillTheme?: (themeKey: string) => void;
}

const OPPONENT_REPLY_DELAY_MS = 1050;
const FIX_ANIMATION_STEP_MS = 950;

export function DrillBoardStage({
  drill,
  isActive = true,
  queuePositionLabel,
  isMixedMode = false,
  activeBand,
  activeBandLabel,
  onResolved,
  onNext,
  onSkip,
  onDismissed,
  onOpenInGames,
  onAskCoach,
  onOpenStudyGuide,
  onDrillTheme,
}: DrillBoardStageProps) {
  const [stepIndex, setStepIndex] = useState<0 | 1>(0);
  // Base pre-move FEN for the active step (never overwritten when inspecting a wrong move)
  const [stepBaseFen, setStepBaseFen] = useState(drill.fen_before);
  const [stepBaseLastMove, setStepBaseLastMove] = useState<
    [string, string] | undefined
  >(() =>
    drill.last_move_uci
      ? (uciToSquares(drill.last_move_uci) ?? undefined)
      : undefined
  );
  // Currently displayed FEN on the board (may show user's wrong move or animated fix!)
  const [activeFen, setActiveFen] = useState(drill.fen_before);
  const [lastMove, setLastMove] = useState<[string, string] | undefined>(() =>
    drill.last_move_uci
      ? (uciToSquares(drill.last_move_uci) ?? undefined)
      : undefined
  );

  const [hintOriginSquare, setHintOriginSquare] = useState<string>(
    drill.hint_origin_square
  );
  const [hintShown, setHintShown] = useState(false);
  const [hintsUsed, setHintsUsed] = useState(0);
  const [attemptNumber, setAttemptNumber] = useState(1);
  const [response, setResponse] = useState<DrillAttemptResponse | null>(null);
  const [pendingPlayableUci, setPendingPlayableUci] = useState<string | null>(
    null
  );
  // Keep user's missed move visible until they explicitly choose to reset & retry
  const [awaitingRetryReset, setAwaitingRetryReset] = useState(false);
  const [lastAttemptedUci, setLastAttemptedUci] = useState<string | null>(null);
  const [lastAttemptedFen, setLastAttemptedFen] = useState<string | null>(null);

  // Resolved inspection view: pre-move arrows | user's attempted move | animated fix
  const [reviewView, setReviewView] = useState<"before" | "my_move" | "fix">(
    "before"
  );
  const [animatingFix, setAnimatingFix] = useState(false);

  const [busy, setBusy] = useState(false);
  const [animatingReply, setAnimatingReply] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pendingPromo, setPendingPromo] = useState<{
    from: string;
    to: string;
  } | null>(null);
  const [syncVersion, setSyncVersion] = useState(0);
  const [sparringMode, setSparringMode] = useState(false);
  const [localRetryCount, setLocalRetryCount] = useState(0);

  const replyTimerRef = useRef<number | null>(null);
  const fixTimerRef = useRef<number | null>(null);

  const clearTimers = useCallback(() => {
    if (replyTimerRef.current !== null) {
      window.clearTimeout(replyTimerRef.current);
      replyTimerRef.current = null;
    }
    if (fixTimerRef.current !== null) {
      window.clearTimeout(fixTimerRef.current);
      fixTimerRef.current = null;
    }
  }, []);

  const resetDrillStage = useCallback(
    (isLocalRetry = false) => {
      clearTimers();
      const baseLast = drill.last_move_uci
        ? (uciToSquares(drill.last_move_uci) ?? undefined)
        : undefined;
      setStepIndex(0);
      setStepBaseFen(drill.fen_before);
      setStepBaseLastMove(baseLast);
      setActiveFen(drill.fen_before);
      setLastMove(baseLast);
      setHintOriginSquare(drill.hint_origin_square);
      setHintShown(false);
      setHintsUsed(0);
      setAttemptNumber(1);
      setResponse(null);
      setPendingPlayableUci(null);
      setAwaitingRetryReset(false);
      setLastAttemptedUci(null);
      setLastAttemptedFen(null);
      setReviewView("before");
      setAnimatingFix(false);
      setBusy(false);
      setAnimatingReply(false);
      setError(null);
      setPendingPromo(null);
      setSparringMode(false);
      if (isLocalRetry) {
        setLocalRetryCount((c) => c + 1);
      } else {
        setLocalRetryCount(0);
      }
      setSyncVersion((v) => v + 1);
    },
    [clearTimers, drill]
  );

  // Reset stage cleanly whenever active drill changes
  useEffect(() => {
    resetDrillStage(false);
  }, [drill, resetDrillStage]);

  useEffect(() => {
    return () => clearTimers();
  }, [clearTimers]);

  const legality = useMemo(
    () => getBoardLegalityState(activeFen, []),
    [activeFen]
  );

  const isResolved = Boolean(response?.resolved);
  const isPlayablePending = Boolean(
    response && !response.resolved && response.verdict === "playable"
  );
  const isFirstMiss = Boolean(
    response && !response.resolved && response.verdict === "missed"
  );

  const handleResetToTryAgain = useCallback(() => {
    clearTimers();
    setAwaitingRetryReset(false);
    setPendingPlayableUci(null);
    setActiveFen(stepBaseFen);
    setLastMove(stepBaseLastMove);
    setSyncVersion((v) => v + 1);
  }, [clearTimers, stepBaseFen, stepBaseLastMove]);

  const handleShowBeforeMove = useCallback(() => {
    clearTimers();
    setAnimatingFix(false);
    setReviewView("before");
    setActiveFen(stepBaseFen);
    setLastMove(stepBaseLastMove);
    setSyncVersion((v) => v + 1);
  }, [clearTimers, stepBaseFen, stepBaseLastMove]);

  const handleShowMyMove = useCallback(() => {
    if (!lastAttemptedFen || !lastAttemptedUci) return;
    clearTimers();
    setAnimatingFix(false);
    setReviewView("my_move");
    setActiveFen(lastAttemptedFen);
    setLastMove(uciToSquares(lastAttemptedUci) ?? stepBaseLastMove);
    setSyncVersion((v) => v + 1);
  }, [clearTimers, lastAttemptedFen, lastAttemptedUci, stepBaseLastMove]);

  const handlePlayFix = useCallback(() => {
    if (!response?.best_move_uci) return;
    clearTimers();
    const uci = response.best_move_uci;
    const promo =
      uci.length >= 5 ? (uci[4] as PromotionPiece) : undefined;
    const afterFix = applyMove(
      stepBaseFen,
      [],
      uci.slice(0, 2),
      uci.slice(2, 4),
      promo
    );
    if (!afterFix) return;

    // Show starting position first, then calmly play the winning move so the player can track it
    setReviewView("fix");
    setAnimatingFix(true);
    setActiveFen(stepBaseFen);
    setLastMove(stepBaseLastMove);
    setSyncVersion((v) => v + 1);

    fixTimerRef.current = window.setTimeout(() => {
      fixTimerRef.current = null;
      setActiveFen(afterFix.fen);
      setLastMove(uciToSquares(uci) ?? undefined);
      if (loadSoundEnabled()) {
        playChessMoveSound(afterFix.san);
      }
      setAnimatingFix(false);
      setSyncVersion((v) => v + 1);
    }, FIX_ANIMATION_STEP_MS);
  }, [clearTimers, response?.best_move_uci, stepBaseFen, stepBaseLastMove]);

  const runAttempt = useCallback(
    async (
      action: "attempt" | "accept_playable" | "reveal",
      candidateUci?: string | null
    ) => {
      if (busy || animatingReply) return;
      setBusy(true);
      setError(null);

      // Compute the post-move FEN immediately so we can keep the user's piece on the board
      // instead of snapping it back in 15ms before they can evaluate why it failed!
      let appliedMove: ReturnType<typeof applyMove> = null;
      if (action === "attempt" && candidateUci && candidateUci.length >= 4) {
        const promo =
          candidateUci.length >= 5
            ? (candidateUci[4] as PromotionPiece)
            : undefined;
        appliedMove = applyMove(
          stepBaseFen,
          [],
          candidateUci.slice(0, 2),
          candidateUci.slice(2, 4),
          promo
        );
        if (appliedMove) {
          setActiveFen(appliedMove.fen);
          setLastMove(uciToSquares(candidateUci) ?? undefined);
          setLastAttemptedUci(candidateUci);
          setLastAttemptedFen(appliedMove.fen);
          if (loadSoundEnabled()) {
            playChessMoveSound(appliedMove.san);
          }
        }
      }

      try {
        const res = await submitDrillAttempt(drill.id, {
          action,
          candidate_uci: candidateUci ?? null,
          step_index: stepIndex,
          attempt_number: attemptNumber,
          hints_used: hintsUsed,
        });

        // 2-move forced tactical drill transition (step 0 -> calm pause -> opponent reply -> step 1)
        if (
          res.needs_next_step &&
          res.next_step_fen &&
          res.auto_opponent_reply_uci &&
          candidateUci
        ) {
          setResponse(res);
          setAnimatingReply(true);
          replyTimerRef.current = window.setTimeout(() => {
            replyTimerRef.current = null;
            const oppLast =
              uciToSquares(res.auto_opponent_reply_uci!) ?? undefined;
            setStepBaseFen(res.next_step_fen!);
            setStepBaseLastMove(oppLast);
            setActiveFen(res.next_step_fen!);
            setLastMove(oppLast);
            if (loadSoundEnabled()) {
              playChessMoveSound(res.auto_opponent_reply_san);
            }
            setStepIndex(1);
            setAttemptNumber(1);
            setHintShown(false);
            setAwaitingRetryReset(false);
            setLastAttemptedUci(null);
            setLastAttemptedFen(null);
            if (res.next_step_hint_origin_square) {
              setHintOriginSquare(res.next_step_hint_origin_square);
            }
            setAnimatingReply(false);
            setSyncVersion((v) => v + 1);
          }, OPPONENT_REPLY_DELAY_MS);
          return;
        }

        setResponse(res);

        if (res.resolved) {
          setPendingPlayableUci(null);
          setAwaitingRetryReset(false);
          if (res.verdict === "solved" && appliedMove) {
            // Keep the winning move visible on the board; user can toggle "Before move" to view arrows
            setReviewView("fix");
            setActiveFen(appliedMove.fen);
            setLastMove(
              candidateUci
                ? (uciToSquares(candidateUci) ?? stepBaseLastMove)
                : stepBaseLastMove
            );
          } else if (action === "attempt" && appliedMove && res.verdict === "missed") {
            // On 2nd miss, keep the player's wrong move visible first so they can inspect WHY it failed,
            // with 1-click "Before move" (arrows) and "Play fix" (slow animation)!
            setReviewView("my_move");
            setActiveFen(appliedMove.fen);
            setLastMove(
              candidateUci
                ? (uciToSquares(candidateUci) ?? stepBaseLastMove)
                : stepBaseLastMove
            );
          } else {
            // Explicit Reveal or Accept Playable -> show pre-move position with visual fix/blunder arrows
            setReviewView("before");
            setActiveFen(stepBaseFen);
            setLastMove(stepBaseLastMove);
          }
          setSyncVersion((v) => v + 1);
          onResolved(res);
        } else if (res.verdict === "playable") {
          // Keep user's playable move on the board while they decide: try sharper or accept
          setPendingPlayableUci(candidateUci ?? null);
          setSyncVersion((v) => v + 1);
        } else {
          // 1st miss -> PAUSE with user's wrong piece visible so they can evaluate why it fails!
          setAttemptNumber((n) => n + 1);
          setAwaitingRetryReset(true);
          setSyncVersion((v) => v + 1);
        }
      } catch (err) {
        if (!isAbortError(err)) {
          setError(getErrorMessage(err, "Could not grade move right now."));
          setActiveFen(stepBaseFen);
          setLastMove(stepBaseLastMove);
          setSyncVersion((v) => v + 1);
        }
      } finally {
        setBusy(false);
      }
    },
    [
      busy,
      animatingReply,
      drill.id,
      stepIndex,
      attemptNumber,
      hintsUsed,
      stepBaseFen,
      stepBaseLastMove,
      onResolved,
    ]
  );

  const handleBoardMove = useCallback(
    (from: string, to: string) => {
      if (
        busy ||
        animatingReply ||
        isResolved ||
        isPlayablePending ||
        awaitingRetryReset
      ) {
        return;
      }
      if (isPromotionMove(stepBaseFen, [], from, to)) {
        setPendingPromo({ from, to });
        return;
      }
      void runAttempt("attempt", `${from}${to}`);
    },
    [
      busy,
      animatingReply,
      isResolved,
      isPlayablePending,
      awaitingRetryReset,
      stepBaseFen,
      runAttempt,
    ]
  );

  const handlePickPromotion = useCallback(
    (piece: PromotionPiece) => {
      if (!pendingPromo) return;
      const { from, to } = pendingPromo;
      setPendingPromo(null);
      void runAttempt("attempt", `${from}${to}${piece}`);
    },
    [pendingPromo, runAttempt]
  );

  const handleShowHint = useCallback(() => {
    if (hintShown || isResolved) return;
    if (awaitingRetryReset) {
      handleResetToTryAgain();
    }
    setHintShown(true);
    setHintsUsed((h) => Math.min(2, h + 1));
  }, [hintShown, isResolved, awaitingRetryReset, handleResetToTryAgain]);

  const handleDismiss = useCallback(async () => {
    if (busy) return;
    setBusy(true);
    try {
      await dismissDrill(drill.id);
      onDismissed(drill.id);
    } catch (err) {
      if (!isAbortError(err)) {
        setError(getErrorMessage(err, "Could not dismiss drill."));
      }
    } finally {
      setBusy(false);
    }
  }, [busy, drill.id, onDismissed]);

  // Keyboard shortcuts (H = Hint, R/Esc = Reset wrong move, Enter = Next when resolved)
  useEffect(() => {
    if (!isActive || sparringMode) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.altKey || e.ctrlKey || e.metaKey) return;
      const el = document.activeElement as HTMLElement | null;
      if (
        el &&
        (el.tagName === "INPUT" ||
          el.tagName === "TEXTAREA" ||
          el.tagName === "SELECT" ||
          el.isContentEditable)
      ) {
        return;
      }
      if (
        document.querySelector('[role="dialog"]') ||
        document.querySelector("[data-radix-popper-content-wrapper]")
      ) {
        return;
      }
      if (
        (e.key === "r" || e.key === "R" || e.key === "Escape") &&
        awaitingRetryReset &&
        !busy
      ) {
        e.preventDefault();
        handleResetToTryAgain();
      } else if (
        (e.key === "h" || e.key === "H") &&
        !isResolved &&
        !hintShown &&
        !busy &&
        !animatingReply
      ) {
        e.preventDefault();
        handleShowHint();
      } else if (e.key === "Enter" && isResolved && !animatingFix) {
        e.preventDefault();
        onNext();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    isActive,
    sparringMode,
    awaitingRetryReset,
    isResolved,
    hintShown,
    busy,
    animatingReply,
    animatingFix,
    handleResetToTryAgain,
    handleShowHint,
    onNext,
  ]);

  // Visual shapes: strictly aligned to whichever board position is currently displayed!
  const visualShapes = useMemo<ChessBoardVisualShape[]>(() => {
    if (isResolved && response) {
      if (reviewView === "before" && response.visual_shapes.length > 0) {
        return response.visual_shapes.map((s) => ({
          from: s.from_square,
          to: s.to_square,
          tone: s.tone,
        }));
      }
      if (reviewView === "my_move" && lastAttemptedUci && lastAttemptedUci.length >= 4) {
        return [
          {
            from: lastAttemptedUci.slice(0, 2),
            to: lastAttemptedUci.slice(2, 4),
            tone: "threat",
          },
        ];
      }
      return [];
    }
    if (awaitingRetryReset && lastAttemptedUci && lastAttemptedUci.length >= 4) {
      return [
        {
          from: lastAttemptedUci.slice(0, 2),
          to: lastAttemptedUci.slice(2, 4),
          tone: "threat",
        },
      ];
    }
    if (!isResolved && !awaitingRetryReset && hintShown && hintOriginSquare) {
      return [{ from: hintOriginSquare, tone: "plan" }];
    }
    return [];
  }, [
    isResolved,
    response,
    reviewView,
    awaitingRetryReset,
    lastAttemptedUci,
    hintShown,
    hintOriginSquare,
  ]);

  // Render bounded Sparring mode in-place when requested after solve/reveal
  if (sparringMode && response?.sparring_start_fen) {
    return (
      <SparringOverlay
        drillId={drill.id}
        startingFen={response.sparring_start_fen}
        playerColor={drill.side_to_move}
        startWpPlayer={response.sparring_start_wp_player ?? 50.0}
        activeBand={activeBand}
        activeBandLabel={activeBandLabel}
        onExit={() => setSparringMode(false)}
        onNextDrill={() => {
          setSparringMode(false);
          onNext();
        }}
      />
    );
  }

  const canMove =
    !busy &&
    !animatingReply &&
    !isResolved &&
    !isPlayablePending &&
    !awaitingRetryReset &&
    !legality.isTerminal;

  const sideName = drill.side_to_move === "white" ? "White" : "Black";
  const oppSideName = drill.side_to_move === "white" ? "Black" : "White";
  const phaseLabel = drill.phase.charAt(0).toUpperCase() + drill.phase.slice(1);
  const wasMissedOrRevealed = Boolean(
    isResolved && response && response.verdict !== "solved"
  );

  return (
    <section
      aria-label="Active mistake drill"
      className="grid grid-cols-1 lg:grid-cols-[minmax(0,480px)_minmax(0,1fr)] gap-7 lg:gap-10 items-start"
    >
      {/* Left: Hero Interactive Board */}
      <div className="space-y-2">
        <div className="flex items-baseline justify-between gap-3 text-[12.5px] text-[#8E887E] tabular">
          <span className="font-semibold text-[#EFECE6] truncate">
            {drill.opponent_username}
          </span>
          <span className="truncate">
            {oppSideName}
            {drill.opening_name ? ` · ${drill.opening_name}` : ""}
          </span>
        </div>

        <div className="relative w-full aspect-square rounded-[4px] overflow-hidden border border-[#2A2622]">
          <ChessBoard
            fen={activeFen}
            orientation={drill.side_to_move}
            lastMove={lastMove}
            viewOnly={!canMove}
            turnColor={legality.turnColor}
            dests={canMove ? legality.dests : new Map()}
            inCheck={legality.inCheck}
            visualShapes={visualShapes}
            gameKey={`drill-${drill.id}-${stepIndex}-${localRetryCount}`}
            syncVersion={syncVersion}
            onMove={handleBoardMove}
          />
          {pendingPromo && (
            <PromotionPicker
              color={drill.side_to_move}
              targetSquare={pendingPromo.to}
              orientation={drill.side_to_move}
              onSelect={handlePickPromotion}
              onCancel={() => {
                setPendingPromo(null);
                setSyncVersion((v) => v + 1);
              }}
            />
          )}
        </div>

        <div className="flex items-baseline justify-between gap-2 text-[12.5px] tabular">
          <span className="font-semibold text-[#EFECE6]">You ({sideName})</span>
          <span className="text-[12px] text-[#C89B54]">
            {busy
              ? "Checking move…"
              : animatingReply
                ? "Opponent replying…"
                : animatingFix
                  ? "Playing fix…"
                  : awaitingRetryReset
                    ? "Inspecting your move"
                    : isResolved
                      ? response?.verdict === "solved"
                        ? `Solved · ${response.candidate_san ?? response.best_move_san ?? ""}`
                        : `Best · ${response?.best_move_san ?? ""}`
                      : stepIndex === 1
                        ? `${sideName} to finish (move 2 of 2)`
                        : `${sideName} to move`}
          </span>
        </div>
      </div>

      {/* Right: Unboxed Editorial Coaching Column (matching Games workbench restraint) */}
      <div className="min-w-0 pt-0.5 space-y-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2 pb-3 border-b border-[#23201C]">
          <span className="text-[13px] font-medium text-[#C89B54]">
            {isMixedMode && !isResolved
              ? `Mixed drill · ${phaseLabel}`
              : `${drill.theme_label} · ${phaseLabel}`}
          </span>
          <span className="text-[12px] text-[#8E887E] tabular">
            {queuePositionLabel}
            {drill.attempts_count > 0
              ? ` · ${
                  (drill.clean_solves_count ?? 0) > 0
                    ? `Review (solved ${drill.clean_solves_count}×)`
                    : `Review (tried ${drill.attempts_count}×)`
                }${
                  drill.last_practiced_at
                    ? ` · Last ${formatLocalDate(drill.last_practiced_at)}`
                    : ""
                }`
              : ` · New · Game ${formatLocalDate(drill.game_played_at)}`}
          </span>
        </div>

        {error && (
          <div
            role="alert"
            className="border-b border-[#422929] pb-3 text-[13px] text-[#E39A9A]"
          >
            {error}
          </div>
        )}

        {/* Unsolved Prompt / Step 2 Prompt */}
        {!isResolved && !isPlayablePending && (
          <div className="space-y-4">
            <div>
              <h2 className="text-[17px] font-semibold text-[#EFECE6] tracking-[-0.015em]">
                {stepIndex === 1
                  ? `Finish the sequence for ${sideName}`
                  : `Find a stronger move for ${sideName}`}
              </h2>
              <p className="mt-1.5 text-[13.5px] text-[#B5AFA5] leading-relaxed max-w-[54ch]">
                {stepIndex === 1 && response?.auto_opponent_reply_san ? (
                  <>
                    Your opponent replied{" "}
                    <strong className="text-[#EFECE6]">
                      {response.auto_opponent_reply_san}
                    </strong>
                    . Play the follow-up move on the board.
                  </>
                ) : drill.last_move_san ? (
                  <>
                    {oppSideName} just played{" "}
                    <strong className="text-[#EFECE6]">
                      {drill.last_move_san}
                    </strong>
                    . Play your fix on the board — any genuinely strong move
                    passes.
                  </>
                ) : (
                  "Play your fix on the board — any genuinely strong move passes."
                )}
              </p>
            </div>

            {isFirstMiss && response && (
              <div className="pt-3 border-t border-[#2E2020] space-y-1.5">
                <p className="text-[13.5px] font-semibold text-[#CA6C6C]">
                  {response.feedback_title}
                </p>
                <p className="text-[13px] text-[#C7C1B8] leading-relaxed max-w-[54ch]">
                  {response.nudge ?? response.feedback_body}
                </p>
                {awaitingRetryReset && (
                  <p className="text-[12px] text-[#8E887E]">
                    Your move is held on the board so you can check what it leaves open.
                  </p>
                )}
              </div>
            )}

            {hintShown && (
              <div className="pt-3 border-t border-[#2E291F] space-y-1">
                <p className="text-[12.5px] font-semibold text-[#C89B54]">
                  Hint · Look at your piece on {hintOriginSquare}
                </p>
                <p className="text-[13px] text-[#B5AFA5] leading-relaxed max-w-[54ch]">
                  {drill.theme_cue}
                </p>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-x-4 gap-y-2 pt-1">
              {awaitingRetryReset ? (
                <button
                  type="button"
                  disabled={busy}
                  onClick={handleResetToTryAgain}
                  className="px-3.5 py-1.5 rounded-[4px] bg-[#C89B54] hover:bg-[#D5A963] text-[#141311] text-[12.5px] font-semibold transition-colors cursor-pointer"
                >
                  Reset &amp; try again
                </button>
              ) : null}
              {!hintShown && (
                <button
                  type="button"
                  disabled={busy || animatingReply}
                  onClick={handleShowHint}
                  className="px-3 py-1.5 rounded-[4px] border border-[#2F2B25] hover:border-[#494339] text-[12.5px] font-medium text-[#EFECE6] transition-colors cursor-pointer disabled:opacity-50"
                >
                  Hint (piece)
                </button>
              )}
              <button
                type="button"
                disabled={busy || animatingReply}
                onClick={() => void runAttempt("reveal")}
                className="text-[12.5px] font-medium text-[#BDB7AD] hover:text-[#EFECE6] transition-colors cursor-pointer disabled:opacity-50"
              >
                Reveal answer
              </button>
              <button
                type="button"
                disabled={busy || animatingReply}
                onClick={onSkip}
                className="text-[12.5px] text-[#8E887E] hover:text-[#EFECE6] transition-colors cursor-pointer"
              >
                Skip
              </button>
              <button
                type="button"
                disabled={busy || animatingReply}
                onClick={() => void handleDismiss()}
                className="text-[12px] text-[#78726A] hover:text-[#CA6C6C] transition-colors cursor-pointer ml-auto"
              >
                Dismiss
              </button>
            </div>
          </div>
        )}

        {/* Playable (4-8% tolerance) decision */}
        {isPlayablePending && response && (
          <div className="space-y-4">
            <div className="space-y-1.5">
              <p className="text-[15px] font-semibold text-[#C89B54]">
                {response.feedback_title}
              </p>
              <p className="text-[13.5px] text-[#C7C1B8] leading-relaxed max-w-[54ch]">
                {response.feedback_body}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  setResponse(null);
                  handleResetToTryAgain();
                }}
                className="px-3.5 py-1.5 rounded-[4px] bg-[#C89B54] hover:bg-[#D5A963] text-[#141311] text-[12.5px] font-semibold cursor-pointer"
              >
                Try for sharper
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  void runAttempt("accept_playable", pendingPlayableUci)
                }
                className="px-3 py-1.5 rounded-[4px] border border-[#2F2B25] hover:border-[#494339] text-[12.5px] font-medium text-[#EFECE6] cursor-pointer"
              >
                Accept &amp; see best
              </button>
            </div>
          </div>
        )}

        {/* Resolved feedback, steppable board view, refocus & provenance */}
        {isResolved && response && (
          <div className="space-y-4">
            <div className="space-y-1.5">
              <p
                className={`text-[15px] font-semibold ${
                  response.verdict === "solved"
                    ? "text-[#68A27E]"
                    : response.verdict === "playable"
                      ? "text-[#C89B54]"
                      : "text-[#EFECE6]"
                }`}
              >
                {response.feedback_title}
              </p>
              <p className="text-[13.5px] text-[#C7C1B8] leading-relaxed max-w-[56ch]">
                {response.feedback_body}
              </p>
              {response.played_game_san && response.best_move_san && (
                <p className="text-[12.5px] text-[#8E887E] pt-0.5 tabular">
                  Game move: {response.played_game_san} · Best:{" "}
                  <span className="text-[#68A27E] font-medium">
                    {response.best_move_san}
                  </span>
                </p>
              )}
              {response.schedule?.requeue_in_session && (
                <p className="text-[12px] text-[#C89B54] pt-0.5">
                  Refocus scheduled — we&apos;ll bring this position back in 2 drills to lock it in.
                </p>
              )}
            </div>

            {/* Post-solve topic reveal: clearly tell the player what chess skill this position trained */}
            <div className="pt-3 border-t border-[#23201C] space-y-2">
              <p className="text-[12px] font-medium text-[#8E887E]">
                What this trained · {phaseLabel}
              </p>
              <div className="space-y-1.5">
                {(drill.training_tags && drill.training_tags.length > 0
                  ? drill.training_tags
                  : [
                      {
                        theme_key: drill.primary_theme,
                        label: drill.theme_label,
                        kind_label:
                          drill.category === "endgames"
                            ? "Endgame technique"
                            : drill.category === "openings"
                              ? "Opening"
                              : drill.category === "strategic"
                                ? "Strategic habit"
                                : "Common tactic",
                        cue: drill.theme_cue,
                      },
                    ]
                ).map((tag) => (
                  <div
                    key={tag.theme_key}
                    className="flex flex-wrap items-baseline justify-between gap-2 text-[12.5px]"
                  >
                    <span className="text-[#C7C1B8]">
                      <span className="text-[#EFECE6] font-medium">
                        {tag.kind_label}
                      </span>
                      <span className="text-[#6F6A62]"> · </span>
                      <span>{tag.label}</span>
                    </span>
                    {onDrillTheme && (
                      <button
                        type="button"
                        onClick={() => onDrillTheme(tag.theme_key)}
                        className="text-[11.5px] text-[#C89B54] hover:underline cursor-pointer shrink-0"
                      >
                        More like this
                      </button>
                    )}
                  </div>
                ))}
              </div>
              {drill.theme_cue && (
                <p className="text-[12px] text-[#8E887E] leading-relaxed pt-0.5">
                  Takeaway: {drill.theme_cue}
                </p>
              )}
            </div>

            {/* Quiet board inspection strip — inspect at your own pace */}
            <div className="flex flex-wrap items-center gap-4 text-[12.5px] border-y border-[#23201C] py-2.5">
              <span className="text-[#78726A]">Board view:</span>
              <button
                type="button"
                onClick={handleShowBeforeMove}
                className={`transition-colors cursor-pointer ${
                  reviewView === "before"
                    ? "text-[#EFECE6] font-medium underline underline-offset-4 decoration-[#C89B54]"
                    : "text-[#8E887E] hover:text-[#EFECE6]"
                }`}
              >
                Before move (arrows)
              </button>
              {lastAttemptedFen && response.verdict !== "solved" && (
                <button
                  type="button"
                  onClick={handleShowMyMove}
                  className={`transition-colors cursor-pointer ${
                    reviewView === "my_move"
                      ? "text-[#EFECE6] font-medium underline underline-offset-4 decoration-[#CA6C6C]"
                      : "text-[#8E887E] hover:text-[#EFECE6]"
                  }`}
                >
                  My move
                </button>
              )}
              {response.best_move_uci && (
                <button
                  type="button"
                  onClick={handlePlayFix}
                  className={`transition-colors cursor-pointer ${
                    reviewView === "fix"
                      ? "text-[#EFECE6] font-medium underline underline-offset-4 decoration-[#68A27E]"
                      : "text-[#8E887E] hover:text-[#EFECE6]"
                  }`}
                >
                  {animatingFix ? "Playing fix…" : "Play fix"}
                </button>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                onClick={onNext}
                className="px-3.5 py-1.5 rounded-[4px] bg-[#C89B54] hover:bg-[#D5A963] text-[#141311] text-[12.5px] font-semibold transition-colors cursor-pointer"
              >
                Next drill
              </button>
              {wasMissedOrRevealed && (
                <button
                  type="button"
                  onClick={() => resetDrillStage(true)}
                  className="px-3 py-1.5 rounded-[4px] border border-[#2F2B25] hover:border-[#494339] text-[12.5px] font-medium text-[#EFECE6] transition-colors cursor-pointer"
                >
                  Retry now
                </button>
              )}
              {response.sparring_start_fen && (
                <button
                  type="button"
                  onClick={() => setSparringMode(true)}
                  className="px-3 py-1.5 rounded-[4px] border border-[#2F2B25] hover:border-[#494339] text-[12.5px] font-medium text-[#EFECE6] transition-colors cursor-pointer"
                >
                  Play it out vs. engine
                </button>
              )}
              <button
                type="button"
                onClick={() =>
                  onAskCoach({
                    gameId: drill.game_id,
                    plyNumber: Math.max(0, drill.ply_number - 1),
                    anchorLabel: `vs. ${drill.opponent_username} · Move ${drill.move_number}`,
                  })
                }
                className="text-[12.5px] font-medium text-[#9A948A] hover:text-[#EFECE6] transition-colors cursor-pointer"
              >
                Ask coach
              </button>
            </div>

            <div className="pt-3 border-t border-[#23201C] flex flex-wrap items-center justify-between gap-2 text-[12px] text-[#8E887E] tabular">
              <span>
                vs. {drill.opponent_username} · Move {drill.move_number} ·{" "}
                {formatLocalDate(drill.game_played_at)}
              </span>
              <div className="flex items-center gap-3.5">
                {onOpenStudyGuide && drill.study_guide_slug && (
                  <button
                    type="button"
                    onClick={() => onOpenStudyGuide(drill.study_guide_slug!)}
                    className="text-[#BDB7AD] hover:text-[#EFECE6] hover:underline cursor-pointer"
                  >
                    Study guide
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => onOpenInGames(drill.game_id, drill.ply_number)}
                  className="font-medium text-[#C89B54] hover:underline cursor-pointer"
                >
                  Open in Games →
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
