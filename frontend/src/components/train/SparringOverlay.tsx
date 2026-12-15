import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { RotateCcw } from "lucide-react";
import { getErrorMessage, isAbortError, stepSparring } from "../../api/client";
import type {
  CoachingBand,
  PlayerColor,
  SparringDifficulty,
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
}

export interface SparringOverlayProps {
  drillId?: number | null;
  startingFen: string;
  playerColor: PlayerColor;
  startWpPlayer: number;
  activeBand: CoachingBand;
  activeBandLabel: string;
  onExit: () => void;
  onNextDrill?: () => void;
}

const DEFAULT_MAX_MOVES = 8;
const SPARRING_KICKOFF_DELAY_MS = 550;
const SPARRING_MIN_REPLY_BEAT_MS = 850;

export function SparringOverlay({
  drillId = null,
  startingFen,
  playerColor,
  startWpPlayer,
  activeBand,
  activeBandLabel,
  onExit,
  onNextDrill,
}: SparringOverlayProps) {
  const [difficulty, setDifficulty] = useState<SparringDifficulty>("match_level");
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
    return () => {
      if (replyTimerRef.current !== null) {
        window.clearTimeout(replyTimerRef.current);
      }
    };
  }, []);

  const legality = useMemo(
    () => getBoardLegalityState(startingFen, movesUci),
    [startingFen, movesUci]
  );

  // Kick off engine reply if it is the engine's turn on startingFen (e.g., right after drill fix)
  useEffect(() => {
    setMovesUci([]);
    setCurrentFen(startingFen);
    setLastMove(undefined);
    setPlayerMovesPlayed(0);
    setStatus("ongoing");
    setOutcomeHeadline(null);
    setOutcomeSummary(null);
    setWorstSlipMove(null);
    setMoveLog([]);
    setError(null);
    setPendingPromo(null);

    const initialLegality = getBoardLegalityState(startingFen, []);
    if (initialLegality.isTerminal || initialLegality.turnColor === playerColor) {
      setBusy(false);
      return;
    }

    const controller = new AbortController();
    const startedAt = Date.now();
    setBusy(true);
    stepSparring(
      {
        drill_id: drillId,
        starting_fen: startingFen,
        player_color: playerColor,
        start_wp_player: startWpPlayer,
        moves_uci: [],
        player_move_uci: null,
        difficulty,
        max_player_moves: DEFAULT_MAX_MOVES,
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
  }, [drillId, startingFen, playerColor, startWpPlayer, difficulty, restartNonce]);

  const submitMove = useCallback(
    async (uci: string) => {
      if (busy || status !== "ongoing") return;
      setBusy(true);
      setError(null);

      // Beat 1: immediately display the player's own move so it never teleports with the engine reply
      const startedAt = Date.now();
      const promo = uci.length >= 5 ? (uci[4] as PromotionPiece) : undefined;
      const afterPlayer = applyMove(
        startingFen,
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
          starting_fen: startingFen,
          player_color: playerColor,
          start_wp_player: startWpPlayer,
          moves_uci: movesUci,
          player_move_uci: uci,
          difficulty,
          max_player_moves: DEFAULT_MAX_MOVES,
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
          setSyncVersion((v) => v + 1);
        }
        setBusy(false);
      }
    },
    [
      busy,
      status,
      drillId,
      startingFen,
      playerColor,
      startWpPlayer,
      movesUci,
      difficulty,
      worstSlipMove,
    ]
  );

  const handleBoardMove = useCallback(
    (from: string, to: string) => {
      if (busy || status !== "ongoing") return;
      if (isPromotionMove(startingFen, movesUci, from, to)) {
        setPendingPromo({ from, to });
        return;
      }
      void submitMove(`${from}${to}`);
    },
    [busy, status, startingFen, movesUci, submitMove]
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

  const canPlayerMove =
    !busy &&
    status === "ongoing" &&
    !legality.isTerminal &&
    legality.turnColor === playerColor;

  const outcomeTone =
    status === "converted"
      ? "bg-[#151C18] border-[#2A3F32] text-[#68A27E]"
      : status === "held"
        ? "bg-[#1D1A15] border-[#3D3323] text-[#C89B54]"
        : "bg-[#1E1616] border-[#422929] text-[#DF8E8E]";

  const shortBandName = activeBandLabel.split(" ")[0] || activeBand;

  return (
    <section
      aria-label="Play it out vs. engine sparring"
      className="grid grid-cols-1 lg:grid-cols-[minmax(0,480px)_minmax(0,1fr)] gap-6 lg:gap-7 items-start"
    >
      {/* Left: Hero Interactive Sparring Board */}
      <div className="space-y-2">
        <div className="flex items-center justify-between text-[12.5px] text-[#8E887E] px-0.5 tabular">
          <span className="font-semibold text-[#EFECE6]">
            {difficulty === "match_level"
              ? `Local engine · ${shortBandName} level`
              : "Local engine · Full strength"}
          </span>
          <span>
            Move {Math.min(playerMovesPlayed + (status === "ongoing" ? 1 : 0), DEFAULT_MAX_MOVES)} of{" "}
            {DEFAULT_MAX_MOVES}
          </span>
        </div>

        <div className="relative w-full aspect-square rounded-[4px] overflow-hidden border border-[#2D2924]">
          <ChessBoard
            fen={currentFen}
            orientation={playerColor}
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
              color={playerColor}
              targetSquare={pendingPromo.to}
              orientation={playerColor}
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
            You ({playerColor === "white" ? "White" : "Black"})
          </span>
          <span className="text-[11.5px] font-semibold text-[#C89B54]">
            {busy
              ? "Engine thinking…"
              : status === "ongoing"
                ? "Your move"
                : outcomeHeadline ?? "Sparring finished"}
          </span>
        </div>
      </div>

      {/* Right: Unboxed Editorial Sparring Controls, Move Log & Outcome */}
      <div className="min-w-0 pt-0.5 space-y-5">
        <div className="flex flex-wrap items-baseline justify-between gap-3 pb-3 border-b border-[#23201C]">
          <h2 className="text-[16px] font-semibold text-[#EFECE6] tracking-[-0.015em]">
            Play it out vs. engine
          </h2>
          <div
            role="group"
            aria-label="Sparring engine strength"
            className="inline-flex items-center gap-3 text-[12px]"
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

        <p className="text-[12.5px] text-[#8E887E] leading-relaxed tabular">
          {difficulty === "match_level"
            ? `Playing at ${activeBandLabel} strength for up to ${DEFAULT_MAX_MOVES} moves.`
            : `Playing at full local engine strength for up to ${DEFAULT_MAX_MOVES} moves.`}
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
          <button
            type="button"
            onClick={() => setRestartNonce((n) => n + 1)}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-[4px] bg-[#211F1B] hover:bg-[#2A2722] border border-[#322E28] text-[12.5px] font-semibold text-[#EFECE6] transition-colors cursor-pointer"
          >
            <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Retry sparring</span>
          </button>
          <button
            type="button"
            onClick={onExit}
            className="px-2.5 py-2 rounded-[4px] text-[12.5px] font-semibold text-[#8E887E] hover:text-[#EFECE6] hover:bg-[#1D1B18] transition-colors cursor-pointer"
          >
            Back to drill
          </button>
        </div>
      </div>
    </section>
  );
}
