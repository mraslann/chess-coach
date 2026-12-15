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
  queuePositionLabel: string;
  activeBand: CoachingBand;
  activeBandLabel: string;
  onResolved: (res: DrillAttemptResponse) => void;
  onNext: () => void;
  onSkip: () => void;
  onDismissed: (drillId: number) => void;
  onOpenInGames: (gameId: number, plyNumber: number) => void;
  onAskCoach: (target: DrillCoachTarget) => void;
  onOpenStudyGuide?: (slug: string) => void;
}

export function DrillBoardStage({
  drill,
  queuePositionLabel,
  activeBand,
  activeBandLabel,
  onResolved,
  onNext,
  onSkip,
  onDismissed,
  onOpenInGames,
  onAskCoach,
  onOpenStudyGuide,
}: DrillBoardStageProps) {
  const [stepIndex, setStepIndex] = useState<0 | 1>(0);
  const [activeFen, setActiveFen] = useState(drill.fen_before);
  const [lastMove, setLastMove] = useState<[string, string] | undefined>(() =>
    drill.last_move_uci ? (uciToSquares(drill.last_move_uci) ?? undefined) : undefined
  );
  const [hintOriginSquare, setHintOriginSquare] = useState<string>(
    drill.hint_origin_square
  );
  const [hintShown, setHintShown] = useState(false);
  const [hintsUsed, setHintsUsed] = useState(0);
  const [attemptNumber, setAttemptNumber] = useState(1);
  const [response, setResponse] = useState<DrillAttemptResponse | null>(null);
  const [pendingPlayableUci, setPendingPlayableUci] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [animatingReply, setAnimatingReply] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pendingPromo, setPendingPromo] = useState<{
    from: string;
    to: string;
  } | null>(null);
  const [syncVersion, setSyncVersion] = useState(0);
  const [sparringMode, setSparringMode] = useState(false);
  const replyTimerRef = useRef<number | null>(null);

  // Reset stage cleanly whenever active drill changes
  useEffect(() => {
    if (replyTimerRef.current !== null) {
      window.clearTimeout(replyTimerRef.current);
      replyTimerRef.current = null;
    }
    setStepIndex(0);
    setActiveFen(drill.fen_before);
    setLastMove(
      drill.last_move_uci ? (uciToSquares(drill.last_move_uci) ?? undefined) : undefined
    );
    setHintOriginSquare(drill.hint_origin_square);
    setHintShown(false);
    setHintsUsed(0);
    setAttemptNumber(1);
    setResponse(null);
    setPendingPlayableUci(null);
    setBusy(false);
    setAnimatingReply(false);
    setError(null);
    setPendingPromo(null);
    setSparringMode(false);
    setSyncVersion((v) => v + 1);
  }, [drill]);

  useEffect(() => {
    return () => {
      if (replyTimerRef.current !== null) {
        window.clearTimeout(replyTimerRef.current);
      }
    };
  }, []);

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

  const runAttempt = useCallback(
    async (
      action: "attempt" | "accept_playable" | "reveal",
      candidateUci?: string | null
    ) => {
      if (busy || animatingReply) return;
      setBusy(true);
      setError(null);

      try {
        const res = await submitDrillAttempt(drill.id, {
          action,
          candidate_uci: candidateUci ?? null,
          step_index: stepIndex,
          attempt_number: attemptNumber,
          hints_used: hintsUsed,
        });

        // 2-move forced tactical drill transition (step 0 -> opponent auto-reply -> step 1)
        if (
          res.needs_next_step &&
          res.next_step_fen &&
          res.auto_opponent_reply_uci &&
          candidateUci
        ) {
          const promo =
            candidateUci.length >= 5
              ? (candidateUci[4] as PromotionPiece)
              : undefined;
          const afterPlayer = applyMove(
            activeFen,
            [],
            candidateUci.slice(0, 2),
            candidateUci.slice(2, 4),
            promo
          );
          if (afterPlayer) {
            setActiveFen(afterPlayer.fen);
            setLastMove(uciToSquares(candidateUci) ?? undefined);
            if (loadSoundEnabled()) {
              playChessMoveSound(afterPlayer.san);
            }
          }
          setResponse(res);
          setAnimatingReply(true);
          replyTimerRef.current = window.setTimeout(() => {
            replyTimerRef.current = null;
            setActiveFen(res.next_step_fen!);
            setLastMove(uciToSquares(res.auto_opponent_reply_uci!) ?? undefined);
            if (loadSoundEnabled()) {
              playChessMoveSound(res.auto_opponent_reply_san);
            }
            setStepIndex(1);
            setAttemptNumber(1);
            setHintShown(false);
            if (res.next_step_hint_origin_square) {
              setHintOriginSquare(res.next_step_hint_origin_square);
            }
            setAnimatingReply(false);
          }, 450);
          return;
        }

        setResponse(res);

        if (res.resolved) {
          setPendingPlayableUci(null);
          if (res.candidate_uci && res.verdict === "solved") {
            const promo =
              res.candidate_uci.length >= 5
                ? (res.candidate_uci[4] as PromotionPiece)
                : undefined;
            const applied = applyMove(
              activeFen,
              [],
              res.candidate_uci.slice(0, 2),
              res.candidate_uci.slice(2, 4),
              promo
            );
            if (applied) {
              setActiveFen(applied.fen);
              setLastMove(uciToSquares(res.candidate_uci) ?? undefined);
              if (loadSoundEnabled()) {
                playChessMoveSound(applied.san);
              }
            }
          } else {
            // Snap back to pre-move board so reveal arrows align cleanly
            setSyncVersion((v) => v + 1);
          }
          onResolved(res);
        } else if (res.verdict === "playable") {
          setPendingPlayableUci(candidateUci ?? null);
          setSyncVersion((v) => v + 1);
        } else {
          // 1st miss -> reset piece cleanly & increment attempt_number
          setAttemptNumber((n) => n + 1);
          setSyncVersion((v) => v + 1);
        }
      } catch (err) {
        if (!isAbortError(err)) {
          setError(getErrorMessage(err, "Could not grade move right now."));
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
      activeFen,
      onResolved,
    ]
  );

  const handleBoardMove = useCallback(
    (from: string, to: string) => {
      if (busy || animatingReply || isResolved || isPlayablePending) return;
      if (isPromotionMove(activeFen, [], from, to)) {
        setPendingPromo({ from, to });
        return;
      }
      void runAttempt("attempt", `${from}${to}`);
    },
    [busy, animatingReply, isResolved, isPlayablePending, activeFen, runAttempt]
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
    setHintShown(true);
    setHintsUsed((h) => Math.min(2, h + 1));
  }, [hintShown, isResolved]);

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

  // Keyboard shortcuts (H = Hint, Enter/Space = Next when resolved), suppressed inside inputs/dialogs
  useEffect(() => {
    if (sparringMode) return;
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
      if ((e.key === "h" || e.key === "H") && !isResolved && !hintShown) {
        e.preventDefault();
        handleShowHint();
      } else if ((e.key === "Enter" || e.key === " ") && isResolved) {
        e.preventDefault();
        onNext();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [sparringMode, isResolved, hintShown, handleShowHint, onNext]);

  // Visual shapes: Level 1 Hint brass ring OR resolved Warm Study Room arrows
  const visualShapes = useMemo<ChessBoardVisualShape[]>(() => {
    if (isResolved && response && response.visual_shapes.length > 0) {
      return response.visual_shapes.map((s) => ({
        from: s.from_square,
        to: s.to_square,
        tone: s.tone,
      }));
    }
    if (!isResolved && hintShown && hintOriginSquare) {
      return [{ from: hintOriginSquare, tone: "plan" }];
    }
    return [];
  }, [isResolved, response, hintShown, hintOriginSquare]);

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
    !legality.isTerminal;

  const sideName = drill.side_to_move === "white" ? "White" : "Black";
  const oppSideName = drill.side_to_move === "white" ? "Black" : "White";

  return (
    <section
      aria-label="Active mistake drill"
      className="grid grid-cols-1 lg:grid-cols-[minmax(0,480px)_minmax(0,1fr)] gap-6 lg:gap-7 items-start"
    >
      {/* Left: Hero Interactive Board */}
      <div className="space-y-2">
        <div className="flex items-center justify-between text-[12.5px] text-[#8E887E] px-0.5 tabular">
          <span>
            <strong className="text-[#EFECE6] font-semibold">
              {drill.opponent_username}
            </strong>
          </span>
          <span>
            {oppSideName}
            {drill.opening_name ? ` · ${drill.opening_name}` : ""}
          </span>
        </div>

        <div className="relative w-full aspect-square rounded-[4px] overflow-hidden border border-[#2D2924]">
          <ChessBoard
            fen={activeFen}
            orientation={drill.side_to_move}
            lastMove={lastMove}
            viewOnly={!canMove}
            turnColor={legality.turnColor}
            dests={canMove ? legality.dests : new Map()}
            inCheck={legality.inCheck}
            visualShapes={visualShapes}
            gameKey={`drill-${drill.id}-${stepIndex}`}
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

        <div className="flex items-center justify-between text-[12.5px] text-[#8E887E] px-0.5">
          <span className="font-semibold text-[#EFECE6]">You ({sideName})</span>
          <span className="text-[11.5px] font-semibold text-[#C89B54] px-2 py-0.5 rounded-[4px] bg-[#1F1C16] border border-[#352D20]">
            {busy
              ? "Checking move…"
              : animatingReply
                ? "Opponent replying…"
                : isResolved
                  ? response?.verdict === "solved"
                    ? `Solved · ${response.candidate_san ?? response.best_move_san ?? ""}`
                    : `Answer · ${response?.best_move_san ?? ""}`
                  : stepIndex === 1
                    ? `${sideName} to finish (move 2 of 2)`
                    : `${sideName} to move`}
          </span>
        </div>
      </div>

      {/* Right: Coaching Prompt, Hint Ladder & Provenance */}
      <div className="bg-[#151412] border border-[#272420] rounded-[6px] p-4 sm:p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 text-[12px] font-semibold text-[#EFECE6] bg-[#1F1D19] border border-[#302C26] px-2.5 py-1 rounded-[4px]">
            <span className="w-1.5 h-1.5 rounded-full bg-[#C89B54]" aria-hidden="true" />
            <span>
              {drill.theme_label} ·{" "}
              {drill.phase.charAt(0).toUpperCase() + drill.phase.slice(1)}
            </span>
          </span>
          <span className="text-[12px] text-[#8E887E] tabular">
            {queuePositionLabel} · {drill.priority_reason}
          </span>
        </div>

        {error && (
          <div
            role="alert"
            className="rounded-[5px] border border-[#422929] bg-[#1E1616] px-3.5 py-2.5 text-[12.5px] text-[#E39A9A]"
          >
            {error}
          </div>
        )}

        {/* Unsolved Prompt / Step 2 Prompt */}
        {!isResolved && !isPlayablePending && (
          <div className="space-y-3">
            <div>
              <h2 className="text-[16px] font-bold text-[#EFECE6] tracking-[-0.015em]">
                {stepIndex === 1
                  ? `Finish the sequence for ${sideName}`
                  : `Find a stronger move for ${sideName}`}
              </h2>
              <p className="mt-1.5 text-[13.5px] text-[#C7C1B8] leading-relaxed">
                {stepIndex === 1 && response?.auto_opponent_reply_san ? (
                  <>
                    Your opponent replied{" "}
                    <strong className="text-[#EFECE6]">
                      {response.auto_opponent_reply_san}
                    </strong>
                    . Play the follow-up move directly on the board.
                  </>
                ) : drill.last_move_san ? (
                  <>
                    {oppSideName} just played{" "}
                    <strong className="text-[#EFECE6]">
                      {drill.last_move_san}
                    </strong>
                    . Play your candidate fix directly on the board — any genuinely strong move passes.
                  </>
                ) : (
                  "Play your candidate fix directly on the board — any genuinely strong move passes."
                )}
              </p>
            </div>

            {isFirstMiss && response && (
              <div className="rounded-[5px] border border-[#422929] bg-[#1E1616] px-3.5 py-2.5 space-y-1">
                <p className="text-[13px] font-bold text-[#DF8E8E]">
                  {response.feedback_title}
                </p>
                <p className="text-[12.5px] text-[#C7C1B8] leading-relaxed">
                  {response.nudge ?? response.feedback_body}
                </p>
              </div>
            )}

            {hintShown && (
              <div className="rounded-[5px] border border-[#3D3323] bg-[#1D1A15] px-3.5 py-2.5 space-y-1">
                <p className="text-[12.5px] font-bold text-[#C89B54]">
                  Hint · Piece highlighted on {hintOriginSquare}
                </p>
                <p className="text-[12.5px] text-[#C7C1B8] leading-relaxed">
                  {drill.theme_cue}
                </p>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-2 pt-1">
              {!hintShown && (
                <button
                  type="button"
                  disabled={busy || animatingReply}
                  onClick={handleShowHint}
                  className="px-3 py-2 rounded-[4px] bg-[#211F1B] hover:bg-[#2A2722] border border-[#322E28] text-[12.5px] font-semibold text-[#EFECE6] transition-colors cursor-pointer disabled:opacity-50"
                >
                  Hint (piece)
                </button>
              )}
              <button
                type="button"
                disabled={busy || animatingReply}
                onClick={() => void runAttempt("reveal")}
                className="px-3 py-2 rounded-[4px] bg-[#211F1B] hover:bg-[#2A2722] border border-[#322E28] text-[12.5px] font-semibold text-[#EFECE6] transition-colors cursor-pointer disabled:opacity-50"
              >
                Reveal answer
              </button>
              <button
                type="button"
                disabled={busy || animatingReply}
                onClick={onSkip}
                className="px-2.5 py-2 rounded-[4px] text-[12.5px] font-semibold text-[#8E887E] hover:text-[#EFECE6] hover:bg-[#1D1B18] transition-colors cursor-pointer"
              >
                Skip for now
              </button>
              <button
                type="button"
                disabled={busy || animatingReply}
                onClick={() => void handleDismiss()}
                className="px-2.5 py-2 rounded-[4px] text-[12px] text-[#78726A] hover:text-[#CA6C6C] transition-colors cursor-pointer ml-auto"
              >
                Dismiss
              </button>
            </div>
          </div>
        )}

        {/* Playable (4-8% tolerance) decision */}
        {isPlayablePending && response && (
          <div className="space-y-3">
            <div className="rounded-[5px] border border-[#3D3323] bg-[#1D1A15] px-3.5 py-3 space-y-1">
              <p className="text-[13px] font-bold text-[#C89B54]">
                {response.feedback_title}
              </p>
              <p className="text-[13px] text-[#C7C1B8] leading-relaxed">
                {response.feedback_body}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  setResponse(null);
                  setPendingPlayableUci(null);
                }}
                className="px-3.5 py-2 rounded-[4px] bg-[#C89B54] hover:bg-[#D5A963] text-[#141311] text-[12.5px] font-semibold cursor-pointer"
              >
                Try for sharper
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  void runAttempt("accept_playable", pendingPlayableUci)
                }
                className="px-3 py-2 rounded-[4px] bg-[#211F1B] hover:bg-[#2A2722] border border-[#322E28] text-[12.5px] font-semibold text-[#EFECE6] cursor-pointer"
              >
                Accept &amp; see best
              </button>
            </div>
          </div>
        )}

        {/* Resolved feedback, visual arrow explanation, sparring & provenance */}
        {isResolved && response && (
          <div className="space-y-3.5">
            <div
              className={`rounded-[5px] border px-3.5 py-3 space-y-1.5 ${
                response.verdict === "solved"
                  ? "border-[#2A3F32] bg-[#151C18]"
                  : response.verdict === "playable"
                    ? "border-[#3D3323] bg-[#1D1A15]"
                    : "border-[#322E28] bg-[#1A1916]"
              }`}
            >
              <p
                className={`text-[13px] font-bold ${
                  response.verdict === "solved"
                    ? "text-[#68A27E]"
                    : response.verdict === "playable"
                      ? "text-[#C89B54]"
                      : "text-[#EFECE6]"
                }`}
              >
                {response.feedback_title}
              </p>
              <p className="text-[13px] text-[#C7C1B8] leading-relaxed">
                {response.feedback_body}
              </p>
              {response.played_game_san && response.best_move_san && (
                <p className="text-[12px] text-[#8E887E] pt-0.5">
                  In your game: {response.played_game_san} (crimson arrow) · Best:{" "}
                  {response.best_move_san} (sage arrow)
                </p>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={onNext}
                className="px-3.5 py-2 rounded-[4px] bg-[#C89B54] hover:bg-[#D5A963] text-[#141311] text-[12.5px] font-semibold transition-colors cursor-pointer"
              >
                Next drill
              </button>
              {response.sparring_start_fen && (
                <button
                  type="button"
                  onClick={() => setSparringMode(true)}
                  className="px-3 py-2 rounded-[4px] bg-[#211F1B] hover:bg-[#2A2722] border border-[#322E28] text-[12.5px] font-semibold text-[#EFECE6] transition-colors cursor-pointer"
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
                className="px-2.5 py-2 rounded-[4px] text-[12.5px] font-semibold text-[#8E887E] hover:text-[#EFECE6] hover:bg-[#1D1B18] transition-colors cursor-pointer"
              >
                Ask coach about this position
              </button>
            </div>

            <div className="h-px bg-[#23201C]" />

            <div className="flex flex-wrap items-center justify-between gap-2 text-[12px] text-[#8E887E] tabular">
              <span>
                From your game vs. {drill.opponent_username} · Move{" "}
                {drill.move_number} · {formatLocalDate(drill.game_played_at)}
              </span>
              <div className="flex items-center gap-3">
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
                  className="font-semibold text-[#C89B54] hover:underline cursor-pointer"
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
