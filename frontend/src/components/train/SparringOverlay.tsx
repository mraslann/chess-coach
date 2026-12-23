import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { RotateCcw, Undo2 } from "lucide-react";
import { getErrorMessage, isAbortError, stepSparring } from "../../api/client";
import type {
  CoachingBand,
  PlayerColor,
  SparringDifficulty,
  SparringMode,
  SparringStatus,
} from "../../api/types";
import { loadSoundEnabled, playChessMoveSound } from "../../utils/chessAudio";
import {
  applyMove,
  getBoardLegalityState,
  isPromotionMove,
  uciToSquares,
  type PromotionPiece,
} from "../../workbench/chessRules";
import { ChessBoard } from "../board/ChessBoard";
import { PromotionPicker } from "../board/PromotionPicker";

interface SparringMoveEntry {
  playerSan: string | null;
  engineSan: string | null;
  slipped: boolean;
  betterSan: string | null;
  movesUciBefore: string[];
  fenBefore: string;
  lastMoveBefore: [string, string] | undefined;
  playerMovesBefore: number;
  worstSlipBefore: number | null;
}

export interface SparringOverlayProps {
  drillId?: number | null;
  startingFen: string;
  playerColor: PlayerColor;
  startWpPlayer: number;
  activeBand: CoachingBand;
  activeBandLabel: string;
  mode?: SparringMode;
  allowColorSwitch?: boolean;
  exitLabel?: string;
  onExit: () => void;
  onNextDrill?: () => void;
  onAnalyzePosition?: (startingFen: string, movesUci: string[]) => void;
}

const DEFAULT_DRILL_MAX_MOVES = 8;
const DEFAULT_FREE_PLAY_MAX_MOVES = 60;
const SPARRING_KICKOFF_DELAY_MS = 550;
const SPARRING_MIN_REPLY_BEAT_MS = 850;

export function SparringOverlay({
  drillId = null,
  startingFen,
  playerColor,
  startWpPlayer,
  activeBand,
  activeBandLabel,
  mode = "drill",
  allowColorSwitch = false,
  exitLabel,
  onExit,
  onNextDrill,
  onAnalyzePosition,
}: SparringOverlayProps) {
  const isFreePlay = mode === "free_play";
  const maxPlayerMoves = isFreePlay
    ? DEFAULT_FREE_PLAY_MAX_MOVES
    : DEFAULT_DRILL_MAX_MOVES;

  const [activeColor, setActiveColor] = useState<PlayerColor>(playerColor);
  const [difficulty, setDifficulty] = useState<SparringDifficulty>("match_level");
  const [sessionRootFen, setSessionRootFen] = useState(startingFen);
  const [movesUci, setMovesUci] = useState<string[]>([]);
  const [currentFen, setCurrentFen] = useState(startingFen);
  const [lastMove, setLastMove] = useState<[string, string] | undefined>(undefined);
  const [playerMovesPlayed, setPlayerMovesPlayed] = useState(0);
  const [status, setStatus] = useState<SparringStatus>("ongoing");
  const [outcomeHeadline, setOutcomeHeadline] = useState<string | null>(null);
  const [outcomeSummary, setOutcomeSummary] = useState<string | null>(null);
  const [worstSlipMove, setWorstSlipMove] = useState<number | null>(null);
  const [moveLog, setMoveLog] = useState<SparringMoveEntry[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pendingPromo, setPendingPromo] = useState<{
    from: string;
    to: string;
  } | null>(null);
  const [syncVersion, setSyncVersion] = useState(0);
  const [restartNonce, setRestartNonce] = useState(0);
  const replyTimerRef = useRef<number | null>(null);

  useEffect(() => {
    setActiveColor(playerColor);
  }, [playerColor, startingFen]);

  useEffect(() => {
    setSessionRootFen(startingFen);
  }, [startingFen]);

  useEffect(() => {
    return () => {
      if (replyTimerRef.current !== null) {
        window.clearTimeout(replyTimerRef.current);
      }
    };
  }, []);

  const legality = useMemo(
    () => getBoardLegalityState(sessionRootFen, movesUci),
    [sessionRootFen, movesUci]
  );

  // Kick off engine reply if it is the engine's turn on sessionRootFen
  useEffect(() => {
    setMovesUci([]);
    setCurrentFen(sessionRootFen);
    setLastMove(undefined);
    setPlayerMovesPlayed(0);
    setStatus("ongoing");
    setOutcomeHeadline(null);
    setOutcomeSummary(null);
    setWorstSlipMove(null);
    setMoveLog([]);
    setError(null);
    setPendingPromo(null);

    const initialLegality = getBoardLegalityState(sessionRootFen, []);
    if (initialLegality.isTerminal || initialLegality.turnColor === activeColor) {
      setBusy(false);
      return;
    }

    const controller = new AbortController();
    const startedAt = Date.now();
    setBusy(true);
    stepSparring(
      {
        drill_id: drillId,
        starting_fen: sessionRootFen,
        player_color: activeColor,
        start_wp_player: startWpPlayer,
        moves_uci: [],
        player_move_uci: null,
        difficulty,
        mode,
        max_player_moves: maxPlayerMoves,
        prior_worst_slip_move: null,
      },
      controller.signal
    )
      .then((res) => {
        if (controller.signal.aborted) return;
        const remaining = Math.max(
          0,
          SPARRING_KICKOFF_DELAY_MS - (Date.now() - startedAt)
        );
        replyTimerRef.current = window.setTimeout(() => {
          replyTimerRef.current = null;
          if (controller.signal.aborted) return;
          setMovesUci(res.moves_uci_after);
          setCurrentFen(res.fen_after);
          if (res.engine_move_uci) {
            setLastMove(uciToSquares(res.engine_move_uci) ?? undefined);
            if (loadSoundEnabled()) {
              playChessMoveSound(res.engine_move_san);
            }
          }
          setPlayerMovesPlayed(res.player_moves_played);
          setStatus(res.status);
          setOutcomeHeadline(res.outcome_headline);
          setOutcomeSummary(res.outcome_summary);
          setWorstSlipMove(res.worst_slip_move_number);
          if (res.engine_move_san) {
            setMoveLog([
              {
                playerSan: null,
                engineSan: res.engine_move_san,
                slipped: false,
                betterSan: null,
                movesUciBefore: [],
                fenBefore: sessionRootFen,
                lastMoveBefore: undefined,
                playerMovesBefore: 0,
                worstSlipBefore: null,
              },
            ]);
          }
          setBusy(false);
        }, remaining);
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        setError(getErrorMessage(err, "Local engine could not reply right now."));
        setBusy(false);
      });

    return () => {
      controller.abort();
      if (replyTimerRef.current !== null) {
        window.clearTimeout(replyTimerRef.current);
        replyTimerRef.current = null;
      }
    };
  }, [
    drillId,
    sessionRootFen,
    activeColor,
    startWpPlayer,
    difficulty,
    mode,
    maxPlayerMoves,
    restartNonce,
  ]);

  const submitMove = useCallback(
    async (uci: string) => {
      if (busy || status !== "ongoing") return;
      setBusy(true);
      setError(null);

      const snapshotMovesBefore = [...movesUci];
      const snapshotFenBefore = currentFen;
      const snapshotLastMoveBefore = lastMove;
      const snapshotPlayerMovesBefore = playerMovesPlayed;
      const snapshotWorstSlipBefore = worstSlipMove;

      // Beat 1: immediately display the player's own move so it never teleports with the engine reply
      const startedAt = Date.now();
      const promo = uci.length >= 5 ? (uci[4] as PromotionPiece) : undefined;
      const afterPlayer = applyMove(
        sessionRootFen,
        movesUci,
        uci.slice(0, 2),
        uci.slice(2, 4),
        promo
      );
      if (afterPlayer) {
        setCurrentFen(afterPlayer.fen);
        setLastMove(uciToSquares(uci) ?? undefined);
        if (loadSoundEnabled()) {
          playChessMoveSound(afterPlayer.san);
        }
      }

      try {
        const res = await stepSparring({
          drill_id: drillId,
          starting_fen: sessionRootFen,
          player_color: activeColor,
          start_wp_player: startWpPlayer,
          moves_uci: movesUci,
          player_move_uci: uci,
          difficulty,
          mode,
          max_player_moves: maxPlayerMoves,
          prior_worst_slip_move: worstSlipMove,
        });

        // Beat 2: wait until at least SPARRING_MIN_REPLY_BEAT_MS has elapsed before playing engine reply
        const applyReply = () => {
          setMovesUci(res.moves_uci_after);
          setCurrentFen(res.fen_after);
          const lastUci = res.engine_move_uci ?? uci;
          setLastMove(uciToSquares(lastUci) ?? undefined);
          if (res.engine_move_san && loadSoundEnabled()) {
            playChessMoveSound(res.engine_move_san);
          }
          setPlayerMovesPlayed(res.player_moves_played);
          setStatus(res.status);
          setOutcomeHeadline(res.outcome_headline);
          setOutcomeSummary(res.outcome_summary);
          setWorstSlipMove(res.worst_slip_move_number);
          setMoveLog((prev) => [
            ...prev,
            {
              playerSan: res.player_move_san,
              engineSan: res.engine_move_san,
              slipped: res.player_move_slipped,
              betterSan: res.better_move_san,
              movesUciBefore: snapshotMovesBefore,
              fenBefore: snapshotFenBefore,
              lastMoveBefore: snapshotLastMoveBefore,
              playerMovesBefore: snapshotPlayerMovesBefore,
              worstSlipBefore: snapshotWorstSlipBefore,
            },
          ]);
          setBusy(false);
        };

        const remaining = res.engine_move_uci
          ? Math.max(0, SPARRING_MIN_REPLY_BEAT_MS - (Date.now() - startedAt))
          : 0;
        if (remaining > 0) {
          replyTimerRef.current = window.setTimeout(() => {
            replyTimerRef.current = null;
            applyReply();
          }, remaining);
        } else {
          applyReply();
        }
      } catch (err) {
        if (!isAbortError(err)) {
          setError(getErrorMessage(err, "Could not evaluate sparring move."));
          setCurrentFen(snapshotFenBefore);
          setLastMove(snapshotLastMoveBefore);
          setSyncVersion((v) => v + 1);
        }
        setBusy(false);
      }
    },
    [
      busy,
      status,
      drillId,
      sessionRootFen,
      activeColor,
      startWpPlayer,
      movesUci,
      currentFen,
      lastMove,
      playerMovesPlayed,
      difficulty,
      mode,
      maxPlayerMoves,
      worstSlipMove,
    ]
  );

  const handleBoardMove = useCallback(
    (from: string, to: string) => {
      if (busy || status !== "ongoing") return;
      if (isPromotionMove(sessionRootFen, movesUci, from, to)) {
        setPendingPromo({ from, to });
        return;
      }
      void submitMove(`${from}${to}`);
    },
    [busy, status, sessionRootFen, movesUci, submitMove]
  );

  const handlePickPromotion = useCallback(
    (piece: PromotionPiece) => {
      if (!pendingPromo) return;
      const { from, to } = pendingPromo;
      setPendingPromo(null);
      void submitMove(`${from}${to}${piece}`);
    },
    [pendingPromo, submitMove]
  );

  const canTakeBack =
    isFreePlay &&
    !busy &&
    moveLog.some((entry) => entry.playerSan !== null);

  const handleTakeBack = useCallback(() => {
    if (!canTakeBack) return;
    const lastPlayerIdx = [...moveLog]
      .reverse()
      .findIndex((entry) => entry.playerSan !== null);
    if (lastPlayerIdx < 0) return;
    const targetIdx = moveLog.length - 1 - lastPlayerIdx;
    const target = moveLog[targetIdx];
    setMoveLog((prev) => prev.slice(0, targetIdx));
    setMovesUci(target.movesUciBefore);
    setCurrentFen(target.fenBefore);
    setLastMove(target.lastMoveBefore);
    setPlayerMovesPlayed(target.playerMovesBefore);
    setWorstSlipMove(target.worstSlipBefore);
    setStatus("ongoing");
    setOutcomeHeadline(null);
    setOutcomeSummary(null);
    setError(null);
    setSyncVersion((v) => v + 1);
  }, [canTakeBack, moveLog]);

  const handleContinueFreePlay = useCallback(() => {
    if (!isFreePlay || legality.isTerminal) return;
    setSessionRootFen(currentFen);
    setRestartNonce((n) => n + 1);
  }, [isFreePlay, legality.isTerminal, currentFen]);

  const canPlayerMove =
    !busy &&
    status === "ongoing" &&
    !legality.isTerminal &&
    legality.turnColor === activeColor;

  const outcomeTone =
    status === "converted"
      ? "bg-[#151C18] border-[#2A3F32] text-[#68A27E]"
      : status === "held"
        ? "bg-[#1D1A15] border-[#3D3323] text-[#C89B54]"
        : "bg-[#1E1616] border-[#422929] text-[#DF8E8E]";

  const shortBandName = activeBandLabel.split(" ")[0] || activeBand;
  const resolvedExitLabel =
    exitLabel ?? (isFreePlay ? "Stop practicing" : "Back to drill");

  return (
    <section
      aria-label={
        isFreePlay
          ? "Practice position vs. Stockfish"
          : "Play it out vs. engine sparring"
      }
      className="grid grid-cols-1 lg:grid-cols-[minmax(0,480px)_minmax(0,1fr)] gap-6 lg:gap-7 items-start"
    >
      {/* Left: Hero Interactive Sparring Board */}
      <div className="space-y-2">
        <div className="flex items-center justify-between text-[12.5px] text-[#8E887E] px-0.5 tabular">
          <span className="font-semibold text-[#EFECE6]">
            {difficulty === "match_level"
              ? `Stockfish · ${shortBandName} level`
              : "Stockfish · Full strength"}
          </span>
          <span>
            {isFreePlay
              ? `${playerMovesPlayed} ${playerMovesPlayed === 1 ? "move" : "moves"} played`
              : `Move ${Math.min(playerMovesPlayed + (status === "ongoing" ? 1 : 0), maxPlayerMoves)} of ${maxPlayerMoves}`}
          </span>
        </div>

        <div className="relative w-full aspect-square rounded-[4px] overflow-hidden border border-[#2D2924]">
          <ChessBoard
            fen={currentFen}
            orientation={activeColor}
            lastMove={lastMove}
            viewOnly={!canPlayerMove}
            turnColor={legality.turnColor}
            dests={canPlayerMove ? legality.dests : new Map()}
            inCheck={legality.inCheck}
            syncVersion={syncVersion}
            onMove={handleBoardMove}
          />
          {pendingPromo && (
            <PromotionPicker
              color={activeColor}
              targetSquare={pendingPromo.to}
              orientation={activeColor}
              onSelect={handlePickPromotion}
              onCancel={() => {
                setPendingPromo(null);
                setSyncVersion((v) => v + 1);
              }}
            />
          )}
        </div>

        <div className="flex items-center justify-between text-[12.5px] text-[#8E887E] px-0.5">
          <span className="font-semibold text-[#EFECE6]">
            You ({activeColor === "white" ? "White" : "Black"})
          </span>
          <span className="text-[11.5px] font-semibold text-[#C89B54]">
            {busy
              ? "Engine thinking…"
              : status === "ongoing"
                ? "Your move"
                : outcomeHeadline ?? "Practice finished"}
          </span>
        </div>
      </div>

      {/* Right: Unboxed Editorial Sparring Controls, Move Log & Outcome */}
      <div className="min-w-0 pt-0.5 space-y-5">
        <div className="flex flex-wrap items-baseline justify-between gap-3 pb-3 border-b border-[#23201C]">
          <h2 className="text-[16px] font-semibold text-[#EFECE6] tracking-[-0.015em]">
            {isFreePlay ? "Practice vs. Stockfish" : "Play it out vs. engine"}
          </h2>
          <div className="flex flex-wrap items-center gap-4 text-[12px]">
            {allowColorSwitch && (
              <div
                role="group"
                aria-label="Play as color"
                className="inline-flex items-center gap-2.5 pr-3 border-r border-[#272420]"
              >
                <span className="text-[#78726A]">Play as</span>
                {(["white", "black"] as const).map((color) => (
                  <button
                    key={color}
                    type="button"
                    onClick={() => {
                      if (activeColor !== color) {
                        setSessionRootFen(startingFen);
                        setActiveColor(color);
                      }
                    }}
                    className={`transition-colors cursor-pointer ${
                      activeColor === color
                        ? "text-[#EFECE6] font-medium underline underline-offset-4 decoration-[#C89B54]"
                        : "text-[#8E887E] hover:text-[#EFECE6]"
                    }`}
                  >
                    {color === "white" ? "White" : "Black"}
                  </button>
                ))}
              </div>
            )}
            <div
              role="group"
              aria-label="Sparring engine strength"
              className="inline-flex items-center gap-3"
            >
              <button
                type="button"
                onClick={() => setDifficulty("match_level")}
                className={`transition-colors cursor-pointer ${
                  difficulty === "match_level"
                    ? "text-[#EFECE6] font-medium underline underline-offset-4 decoration-[#C89B54]"
                    : "text-[#8E887E] hover:text-[#EFECE6]"
                }`}
              >
                Match my level · {shortBandName}
              </button>
              <button
                type="button"
                onClick={() => setDifficulty("full")}
                className={`transition-colors cursor-pointer ${
                  difficulty === "full"
                    ? "text-[#EFECE6] font-medium underline underline-offset-4 decoration-[#C89B54]"
                    : "text-[#8E887E] hover:text-[#EFECE6]"
                }`}
              >
                Full strength
              </button>
            </div>
          </div>
        </div>

        <p className="text-[12.5px] text-[#8E887E] leading-relaxed tabular">
          {isFreePlay
            ? difficulty === "match_level"
              ? `Free play at ${activeBandLabel} strength — play until checkmate, draw, or stop anytime. Slips are flagged live.`
              : "Free play at full local Stockfish strength — play until checkmate, draw, or stop anytime. Slips are flagged live."
            : difficulty === "match_level"
              ? `Playing at ${activeBandLabel} strength for up to ${maxPlayerMoves} moves.`
              : `Playing at full local engine strength for up to ${maxPlayerMoves} moves.`}
        </p>

        {moveLog.length > 0 && (
          <div className="flex flex-wrap gap-1.5 text-[12.5px] tabular">
            {moveLog.map((entry, idx) => (
              <span
                key={idx}
                className={`px-2 py-0.5 rounded-[4px] border ${
                  entry.slipped
                    ? "bg-[#1E1616] border-[#543232] text-[#E39A9A]"
                    : "bg-[#1E1C19] border-[#272420] text-[#EFECE6]"
                }`}
              >
                {entry.playerSan ?? "…"}
                {entry.engineSan ? ` ${entry.engineSan}` : ""}
                {entry.slipped && entry.betterSan
                  ? ` (slipped — ${entry.betterSan} was sharper)`
                  : entry.slipped
                    ? " (slipped)"
                    : ""}
              </span>
            ))}
          </div>
        )}

        {error && (
          <div
            role="alert"
            className="rounded-[5px] border border-[#422929] bg-[#1E1616] px-3.5 py-2.5 text-[12.5px] text-[#E39A9A]"
          >
            {error}
          </div>
        )}

        {status !== "ongoing" && outcomeHeadline && (
          <div className={`rounded-[5px] border px-3.5 py-3 space-y-1 ${outcomeTone}`}>
            <p className="text-[13px] font-bold">{outcomeHeadline}</p>
            {outcomeSummary && (
              <p className="text-[12.5px] text-[#C7C1B8] leading-relaxed">
                {outcomeSummary}
              </p>
            )}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2 pt-1">
          {status !== "ongoing" && onNextDrill && (
            <button
              type="button"
              onClick={onNextDrill}
              className="px-3.5 py-2 rounded-[4px] bg-[#C89B54] hover:bg-[#D5A963] text-[#141311] text-[12.5px] font-semibold transition-colors cursor-pointer"
            >
              Next drill
            </button>
          )}
          {isFreePlay && status !== "ongoing" && !legality.isTerminal && (
            <button
              type="button"
              onClick={handleContinueFreePlay}
              className="px-3.5 py-2 rounded-[4px] bg-[#C89B54] hover:bg-[#D5A963] text-[#141311] text-[12.5px] font-semibold transition-colors cursor-pointer"
            >
              Continue playing
            </button>
          )}
          {isFreePlay && (
            <button
              type="button"
              disabled={!canTakeBack}
              onClick={handleTakeBack}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-[4px] bg-[#211F1B] hover:bg-[#2A2722] border border-[#322E28] text-[12.5px] font-semibold text-[#EFECE6] disabled:opacity-40 disabled:cursor-not-allowed transition-colors cursor-pointer"
            >
              <Undo2 className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Take back</span>
            </button>
          )}
          <button
            type="button"
            onClick={() => {
              setSessionRootFen(startingFen);
              setRestartNonce((n) => n + 1);
            }}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-[4px] bg-[#211F1B] hover:bg-[#2A2722] border border-[#322E28] text-[12.5px] font-semibold text-[#EFECE6] transition-colors cursor-pointer"
          >
            <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
            <span>{isFreePlay ? "Restart position" : "Retry sparring"}</span>
          </button>
          {onAnalyzePosition && (
            <button
              type="button"
              onClick={() => onAnalyzePosition(sessionRootFen, movesUci)}
              className="px-3 py-2 rounded-[4px] border border-[#322E28] text-[12.5px] font-semibold text-[#C89B54] hover:text-[#EFECE6] hover:bg-[#1D1B18] transition-colors cursor-pointer"
            >
              Open in Lab
            </button>
          )}
          <button
            type="button"
            onClick={onExit}
            className="px-2.5 py-2 rounded-[4px] text-[12.5px] font-semibold text-[#8E887E] hover:text-[#EFECE6] hover:bg-[#1D1B18] transition-colors cursor-pointer"
          >
            {resolvedExitLabel}
          </button>
        </div>
      </div>
    </section>
  );
}
