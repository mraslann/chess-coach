import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Chess } from "chess.js";
import {
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Eye,
  Lightbulb,
  Loader2,
  Play,
  RefreshCw,
  RotateCcw,
  X,
  XCircle,
} from "lucide-react";
import {
  evaluatePosition,
  getErrorMessage,
  getRepertoireDrill,
  getRepertoireTree,
  isAbortError,
  recordRepertoireDrillCompletion,
} from "../../api/client";
import type {
  OverviewFilterSlice,
  PlayerColor,
  RepertoireDrillLine,
  RepertoireDrillMode,
  RepertoireDrillSavedSummary,
  RepertoireDrillStep,
  RepertoireHistoryStep,
  RepertoireLeakItem,
  RepertoireRecencyFilter,
  RepertoireTreeResponse,
} from "../../api/types";
import { loadSoundEnabled, playChessMoveSound } from "../../utils/chessAudio";
import {
  formatNumber,
  formatPct,
  formatPlatformLabel,
  formatShortLocalDate,
  STANDARD_START_FEN,
} from "../../utils/format";
import {
  applyMove,
  getBoardLegalityState,
  uciToSquares,
} from "../../workbench/chessRules";
import { ChessBoard, type ChessBoardVisualShape } from "../board/ChessBoard";

interface RepertoireTreeViewProps {
  color: PlayerColor;
  overviewFilters: OverviewFilterSlice;
  initialMovesUci?: string[];
  autoStartDrillMode?: RepertoireDrillMode | null;
  autoStartDrillNonce?: number;
  onOpenGameAtPly?: (gameId: number, ply: number) => void;
  onOpenInAnalyze?: (movesUci: string[], label?: string) => void;
  onDrillCompleted?: () => void;
}

interface DrillFeedback {
  tone: "good" | "playable" | "leak" | "miss" | "info";
  title: string;
  body: string;
}

interface DrillSessionState {
  mode: RepertoireDrillMode;
  lines: RepertoireDrillLine[];
  lineIndex: number;
  stepIndex: number;
  playedMovesUci: string[];
  hadMistakeOnLine: boolean;
  hintActive: boolean;
  revealed: boolean;
  lineDone: boolean;
  cleanLines: number;
  completedLines: number;
  savedSummary: RepertoireDrillSavedSummary | null;
  feedback: DrillFeedback | null;
  shapes: ChessBoardVisualShape[];
}

const RECENCY_OPTIONS: { value: RepertoireRecencyFilter; label: string }[] = [
  { value: "all", label: "All time" },
  { value: "last_90_days", label: "Last 90 days" },
  { value: "last_30_days", label: "Last 30 days" },
];

function formatEvalPawns(cp: number | null): {
  text: string;
  colorClass: string;
} {
  if (cp === null) return { text: "—", colorClass: "text-[#68635B]" };
  const pawns = cp / 100;
  const sign = pawns > 0.05 ? "+" : pawns < -0.05 ? "−" : "";
  const formatted = `${sign}${Math.abs(pawns).toFixed(1)}`;
  if (pawns >= 0.4) return { text: formatted, colorClass: "text-[#68A27E]" };
  if (pawns <= -0.6) return { text: formatted, colorClass: "text-[#CA6C6C]" };
  return { text: formatted, colorClass: "text-[#B6B0A6]" };
}

function formatMovePathLabel(pathSan: string[]): string {
  const parts: string[] = [];
  for (let i = 0; i < pathSan.length; i += 2) {
    const moveNum = Math.floor(i / 2) + 1;
    const w = pathSan[i];
    const b = pathSan[i + 1];
    parts.push(b ? `${moveNum}. ${w} ${b}` : `${moveNum}. ${w}`);
  }
  return parts.join(" ");
}

function replayLocalPath(movesUci: string[]): {
  fen: string;
  history: RepertoireHistoryStep[];
  turn: PlayerColor;
} {
  const chess = new Chess(STANDARD_START_FEN);
  const history: RepertoireHistoryStep[] = [];
  for (let i = 0; i < movesUci.length; i += 1) {
    const raw = movesUci[i].trim().toLowerCase();
    if (raw.length < 4) break;
    try {
      const moved = chess.move({
        from: raw.slice(0, 2),
        to: raw.slice(2, 4),
        promotion: raw.length >= 5 ? raw.slice(4, 5) : undefined,
      });
      if (!moved) break;
      history.push({ ply: i + 1, san: moved.san, uci: raw });
    } catch {
      break;
    }
  }
  return {
    fen: chess.fen(),
    history,
    turn: chess.turn() === "w" ? "white" : "black",
  };
}

function createInitialSession(
  mode: RepertoireDrillMode,
  lines: RepertoireDrillLine[],
  savedSummary: RepertoireDrillSavedSummary | null = null
): DrillSessionState {
  const firstLine = lines[0];
  return {
    mode,
    lines,
    lineIndex: 0,
    stepIndex: 0,
    playedMovesUci: firstLine ? [...firstLine.setup_moves_uci] : [],
    hadMistakeOnLine: false,
    hintActive: false,
    revealed: false,
    lineDone: false,
    cleanLines: 0,
    completedLines: 0,
    savedSummary,
    feedback: null,
    shapes: [],
  };
}

export function RepertoireTreeView({
  color,
  overviewFilters,
  initialMovesUci = [],
  autoStartDrillMode = null,
  autoStartDrillNonce = 0,
  onOpenGameAtPly,
  onOpenInAnalyze,
  onDrillCompleted,
}: RepertoireTreeViewProps) {
  const [movesUci, setMovesUci] = useState<string[]>(initialMovesUci);
  const [recency, setRecency] = useState<RepertoireRecencyFilter>("last_90_days");
  const [flipped, setFlipped] = useState(false);
  const [data, setData] = useState<RepertoireTreeResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [retryNonce, setRetryNonce] = useState(0);
  const responseCacheRef = useRef<Map<string, RepertoireTreeResponse>>(
    new Map()
  );

  // Spec 016: Active Repertoire Trainer state
  const [drillLoading, setDrillLoading] = useState(false);
  const [drillError, setDrillError] = useState<string | null>(null);
  const [drillGrading, setDrillGrading] = useState(false);
  const [drill, setDrill] = useState<DrillSessionState | null>(null);
  const [boardSyncVersion, setBoardSyncVersion] = useState(0);

  // Sync if caller switches opening side or passes a fresh initial line
  const initialKey = initialMovesUci.join(",");
  useEffect(() => {
    setMovesUci(initialKey ? initialKey.split(",") : []);
    setDrill(null);
    setDrillError(null);
  }, [color, initialKey]);

  const sliceCachePrefix = [
    color,
    overviewFilters.platform ?? "all",
    overviewFilters.time_class,
    overviewFilters.rated,
    recency,
  ].join("|");

  // Clear client-side position cache if any slice filter changes
  useEffect(() => {
    responseCacheRef.current.clear();
    setDrill(null);
  }, [sliceCachePrefix]);

  const handledAutoStartNonceRef = useRef(0);

  const movesKey = movesUci.join(",");
  const fullCacheKey = `${sliceCachePrefix}|${movesKey}`;

  useEffect(() => {
    const cached = responseCacheRef.current.get(fullCacheKey);
    if (cached && retryNonce === 0) {
      setData(cached);
      setLoading(false);
      setError(null);
      return;
    }

    const controller = new AbortController();
    setLoading(true);
    setError(null);
    getRepertoireTree({
      color,
      moves_uci: movesKey ? movesKey.split(",") : [],
      platform: overviewFilters.platform ?? "all",
      time_class: overviewFilters.time_class,
      rated: overviewFilters.rated,
      recency,
      signal: controller.signal,
    })
      .then((res) => {
        if (controller.signal.aborted) return;
        responseCacheRef.current.set(fullCacheKey, res);
        setData(res);
      })
      .catch((err) => {
        if (isAbortError(err) || controller.signal.aborted) return;
        setError(getErrorMessage(err, "Couldn't load your opening tree."));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [
    color,
    fullCacheKey,
    movesKey,
    overviewFilters.platform,
    overviewFilters.time_class,
    overviewFilters.rated,
    recency,
    retryNonce,
  ]);

  // Active drill line & current step
  const activeDrillLine = drill ? drill.lines[drill.lineIndex] ?? null : null;
  const activeDrillStep: RepertoireDrillStep | null =
    drill && activeDrillLine && !drill.lineDone
      ? activeDrillLine.steps[drill.stepIndex] ?? null
      : null;

  // Auto-play opponent moves smoothly during an active drill
  useEffect(() => {
    if (!drill || !activeDrillLine || drill.lineDone) return;
    if (!activeDrillStep || activeDrillStep.actor !== "opponent") return;

    const timer = window.setTimeout(() => {
      if (loadSoundEnabled()) {
        playChessMoveSound(activeDrillStep.move_san);
      }
      setDrill((prev) => {
        if (!prev) return prev;
        const line = prev.lines[prev.lineIndex];
        const step = line?.steps[prev.stepIndex];
        if (!line || !step || step.actor !== "opponent") return prev;
        const nextPlayed = [...prev.playedMovesUci, step.move_uci];
        const nextStepIndex = prev.stepIndex + 1;
        const finished = nextStepIndex >= line.steps.length;
        return {
          ...prev,
          playedMovesUci: nextPlayed,
          stepIndex: nextStepIndex,
          lineDone: finished,
          hintActive: false,
          revealed: false,
          shapes: [],
          feedback: {
            tone: "info",
            title: `Opponent plays ${step.move_san}`,
            body:
              step.note ||
              `Your turn as ${color === "white" ? "White" : "Black"}.`,
          },
        };
      });
    }, 360);

    return () => window.clearTimeout(timer);
  }, [drill, activeDrillLine, activeDrillStep, color]);

  // Start a repertoire drill session (either from current line or focused on recurring leaks)
  const startDrillSession = useCallback(
    async (mode: RepertoireDrillMode, customPrefixUci?: string[]) => {
      if (drillLoading) return;
      setDrillLoading(true);
      setDrillError(null);
      try {
        const res = await getRepertoireDrill({
          color,
          moves_uci: customPrefixUci ?? movesUci,
          mode,
          max_lines: 6,
          platform: overviewFilters.platform ?? "all",
          time_class: overviewFilters.time_class,
          rated: overviewFilters.rated,
          recency,
        });
        if (res.lines.length === 0) {
          setDrillError(
            mode === "leaks"
              ? "No recurring opening leaks with enough analyzed games found in this filter."
              : "Not enough continuation games from this position to build a drill yet. Step back one move and try again."
          );
          return;
        }
        setFlipped(false);
        setDrill(
          createInitialSession(mode, res.lines, res.saved_summary ?? null)
        );
      } catch (err) {
        setDrillError(
          getErrorMessage(err, "Couldn't prepare a repertoire drill right now.")
        );
      } finally {
        setDrillLoading(false);
      }
    },
    [
      color,
      drillLoading,
      movesUci,
      overviewFilters.platform,
      overviewFilters.rated,
      overviewFilters.time_class,
      recency,
    ]
  );

  // Auto-launch an opening leak/line drill when requested by the Today guided plan
  useEffect(() => {
    if (
      !autoStartDrillMode ||
      !autoStartDrillNonce ||
      handledAutoStartNonceRef.current === autoStartDrillNonce
    ) {
      return;
    }
    handledAutoStartNonceRef.current = autoStartDrillNonce;
    void startDrillSession(
      autoStartDrillMode,
      autoStartDrillMode === "leaks" ? [] : initialMovesUci
    );
  }, [autoStartDrillMode, autoStartDrillNonce, initialMovesUci, startDrillSession]);

  // Compute displayed board FEN & breadcrumbs synchronously (0ms UI lag!)
  const displayedMovesUci = drill ? drill.playedMovesUci : movesUci;
  const localReplay = useMemo(
    () => replayLocalPath(displayedMovesUci),
    [displayedMovesUci]
  );
  const currentFen = localReplay.fen;
  const legality = useMemo(
    () => getBoardLegalityState(currentFen, []),
    [currentFen]
  );

  const lastMove = useMemo(() => {
    if (displayedMovesUci.length === 0) return undefined;
    return (
      uciToSquares(displayedMovesUci[displayedMovesUci.length - 1]) ?? undefined
    );
  }, [displayedMovesUci]);

  const orientation: PlayerColor = drill
    ? color
    : flipped
      ? color === "white"
        ? "black"
        : "white"
      : color;

  const persistCompletedLine = useCallback(
    (line: RepertoireDrillLine, mode: RepertoireDrillMode, clean: boolean) => {
      if (!line.line_key) return;
      void recordRepertoireDrillCompletion({
        color,
        mode,
        line_key: line.line_key,
        opening_name: line.opening_name,
        clean,
      })
        .then((saved) => {
          setDrill((prev) => {
            if (!prev) return prev;
            return {
              ...prev,
              savedSummary: saved.saved_summary,
              lines: prev.lines.map((ln) =>
                ln.line_key === saved.line_key
                  ? {
                      ...ln,
                      progress_status: saved.status,
                      attempts_count: saved.attempts_count,
                      clean_completions_count: saved.clean_completions_count,
                      due_at: saved.due_at,
                      last_practiced_at: saved.last_practiced_at,
                    }
                  : ln
              ),
            };
          });
          onDrillCompleted?.();
        })
        .catch(() => {
          // Never interrupt an active board session if background persistence fails
        });
    },
    [color, onDrillCompleted]
  );

  const advanceAfterPlayerSuccess = useCallback(
    (
      playedUci: string,
      playedSan: string,
      tone: "good" | "playable",
      title: string,
      body: string
    ) => {
      if (loadSoundEnabled()) {
        playChessMoveSound(playedSan);
      }
      if (drill && activeDrillLine) {
        const willFinish = drill.stepIndex + 1 >= activeDrillLine.steps.length;
        if (willFinish) {
          const isClean = !drill.hadMistakeOnLine && !drill.revealed;
          persistCompletedLine(activeDrillLine, drill.mode, isClean);
        }
      }
      setDrill((prev) => {
        if (!prev) return prev;
        const line = prev.lines[prev.lineIndex];
        if (!line) return prev;
        const nextPlayed = [...prev.playedMovesUci, playedUci];
        const nextStepIndex = prev.stepIndex + 1;
        const finished = nextStepIndex >= line.steps.length;
        const cleanDelta = finished && !prev.hadMistakeOnLine ? 1 : 0;
        const completedDelta = finished ? 1 : 0;
        const sq = uciToSquares(playedUci);
        return {
          ...prev,
          playedMovesUci: nextPlayed,
          stepIndex: nextStepIndex,
          lineDone: finished,
          hintActive: false,
          revealed: false,
          cleanLines: prev.cleanLines + cleanDelta,
          completedLines: prev.completedLines + completedDelta,
          feedback: { tone, title, body },
          shapes: sq ? [{ from: sq[0], to: sq[1], tone: "good" }] : [],
        };
      });
    },
    [activeDrillLine, drill, persistCompletedLine]
  );

  const handleDrillPlayerMove = useCallback(
    async (from: string, to: string) => {
      if (!drill || !activeDrillStep || activeDrillStep.actor !== "player") {
        return;
      }
      if (drillGrading) return;

      const applied =
        applyMove(currentFen, [], from, to) ??
        applyMove(currentFen, [], from, to, "q");
      if (!applied) {
        setBoardSyncVersion((v) => v + 1);
        return;
      }

      const playedUci = applied.uci;
      const playedSan = applied.san;

      // 1. Caught playing their known recurring opening leak!
      if (activeDrillStep.avoid_uci && playedUci === activeDrillStep.avoid_uci) {
        const targetSq = uciToSquares(activeDrillStep.move_uci);
        const shapes: ChessBoardVisualShape[] = [
          { from, to, tone: "threat" },
        ];
        if (targetSq) {
          shapes.push({ from: targetSq[0], to: targetSq[1], tone: "good" });
        }
        const whyBetter = activeDrillStep.note
          ? ` ${activeDrillStep.note}`
          : ` Try ${activeDrillStep.move_san} instead.`;
        setDrill((prev) =>
          prev
            ? {
                ...prev,
                hadMistakeOnLine: true,
                shapes,
                feedback: {
                  tone: "leak",
                  title: `Known leak · ${playedSan}`,
                  body: `You played ${playedSan} in ${activeDrillStep.avoid_games ?? "several"} recent games.${whyBetter}`,
                },
              }
            : prev
        );
        setBoardSyncVersion((v) => v + 1);
        return;
      }

      // 2. Exact primary target move
      if (playedUci === activeDrillStep.move_uci) {
        advanceAfterPlayerSuccess(
          playedUci,
          playedSan,
          "good",
          `Best move · ${playedSan}`,
          activeDrillStep.note ||
            (activeDrillStep.avoid_san
              ? `Clean upgrade over your old leak (${activeDrillStep.avoid_san}).`
              : "Strong repertoire continuation.")
        );
        return;
      }

      // 3. Another acceptable healthy move from the player's repertoire
      if (activeDrillStep.acceptable_ucis.includes(playedUci)) {
        advanceAfterPlayerSuccess(
          playedUci,
          playedSan,
          "playable",
          `Solid move · ${playedSan}`,
          activeDrillStep.note
            ? `Also solid here. (Main line: ${activeDrillStep.note})`
            : `Also solid here (main target: ${activeDrillStep.move_san}).`
        );
        return;
      }

      // 4. Unlisted move: verify live against Stockfish before rejecting
      setDrillGrading(true);
      try {
        const [baseline, afterMove] = await Promise.all([
          evaluatePosition({
            root_fen: currentFen,
            moves_uci: [],
            depth: 11,
            multipv: 3,
          }),
          evaluatePosition({
            root_fen: currentFen,
            moves_uci: [playedUci],
            depth: 10,
            multipv: 1,
          }),
        ]);
        const bestWpWhite = baseline?.eval_win_prob_white ?? 50;
        const afterWpWhite = afterMove?.eval_win_prob_white ?? bestWpWhite;
        const bestWpPlayer = color === "white" ? bestWpWhite : 100 - bestWpWhite;
        const afterWpPlayer =
          color === "white" ? afterWpWhite : 100 - afterWpWhite;
        const wpDrop = Math.max(0, bestWpPlayer - afterWpPlayer);

        if (wpDrop <= 6.0) {
          advanceAfterPlayerSuccess(
            playedUci,
            playedSan,
            "playable",
            `Solid choice · ${playedSan}`,
            activeDrillStep.note
              ? `Keeps a healthy position. (Your main line prefers ${activeDrillStep.move_san}: ${activeDrillStep.note})`
              : `Keeps a healthy position (your main line uses ${activeDrillStep.move_san}).`
          );
          return;
        }

        const targetSq = uciToSquares(activeDrillStep.move_uci);
        setDrill((prev) =>
          prev
            ? {
                ...prev,
                hadMistakeOnLine: true,
                shapes: [
                  { from, to, tone: "threat" },
                  ...(targetSq
                    ? [
                        {
                          from: targetSq[0],
                          to: targetSq[1],
                          tone: "plan" as const,
                        },
                      ]
                    : []),
                ],
                feedback: {
                  tone: "miss",
                  title: `Not quite · ${playedSan}`,
                  body: activeDrillStep.note
                    ? `${playedSan} gives up control here. Consider ${activeDrillStep.move_san}: ${activeDrillStep.note}`
                    : `Try ${activeDrillStep.move_san} instead, or click Hint / Reveal.`,
                },
              }
            : prev
        );
        setBoardSyncVersion((v) => v + 1);
      } catch {
        setDrill((prev) =>
          prev
            ? {
                ...prev,
                hadMistakeOnLine: true,
                shapes: [{ from, to, tone: "threat" }],
                feedback: {
                  tone: "miss",
                  title: `Not the repertoire move (${playedSan})`,
                  body: `Looking for ${activeDrillStep.acceptable_sans.slice(0, 2).join(" or ")}. Try again or click Hint.`,
                },
              }
            : prev
        );
        setBoardSyncVersion((v) => v + 1);
      } finally {
        setDrillGrading(false);
      }
    },
    [
      activeDrillStep,
      advanceAfterPlayerSuccess,
      color,
      currentFen,
      drill,
      drillGrading,
    ]
  );

  const handleBoardMove = useCallback(
    (from: string, to: string) => {
      if (drill) {
        void handleDrillPlayerMove(from, to);
        return;
      }
      if (movesUci.length >= 24) return;
      const applied =
        applyMove(currentFen, [], from, to) ??
        applyMove(currentFen, [], from, to, "q");
      if (!applied) return;
      setMovesUci((prev) => [...prev, applied.uci]);
    },
    [currentFen, drill, handleDrillPlayerMove, movesUci.length]
  );

  function handleJumpToLeak(leak: RepertoireLeakItem) {
    setDrill(null);
    setMovesUci(leak.path_uci);
  }

  function handleHint() {
    if (!drill || !activeDrillStep || activeDrillStep.actor !== "player") return;
    const sq = uciToSquares(activeDrillStep.move_uci);
    setDrill((prev) =>
      prev
        ? {
            ...prev,
            hintActive: true,
            shapes: sq ? [{ from: sq[0], tone: "plan" }] : [],
            feedback: {
              tone: "info",
              title: "Hint",
              body: sq
                ? `Look for a move with the piece on ${sq[0]}.`
                : "Look for the strongest developing move.",
            },
          }
        : prev
    );
  }

  function handleReveal() {
    if (!drill || !activeDrillStep || activeDrillStep.actor !== "player") return;
    const sq = uciToSquares(activeDrillStep.move_uci);
    setDrill((prev) =>
      prev
        ? {
            ...prev,
            hadMistakeOnLine: true,
            revealed: true,
            shapes: sq ? [{ from: sq[0], to: sq[1], tone: "good" }] : [],
            feedback: {
              tone: "info",
              title: `Target move: ${activeDrillStep.move_san}`,
              body:
                activeDrillStep.note ||
                `Play ${activeDrillStep.move_san} on the board to continue.`,
            },
          }
        : prev
    );
  }

  function handleSelectDrillLine(nextIndex: number) {
    setDrill((prev) => {
      if (!prev) return prev;
      const clamped =
        ((nextIndex % prev.lines.length) + prev.lines.length) %
        prev.lines.length;
      const targetLine = prev.lines[clamped];
      return {
        ...prev,
        lineIndex: clamped,
        stepIndex: 0,
        playedMovesUci: [...targetLine.setup_moves_uci],
        hadMistakeOnLine: false,
        hintActive: false,
        revealed: false,
        lineDone: false,
        feedback: null,
        shapes: [],
      };
    });
    setBoardSyncVersion((v) => v + 1);
  }

  const pos = data?.position ?? null;
  const moves = data?.moves ?? [];
  const leaks = data?.recurring_leaks ?? [];
  const sampleGames = data?.sample_games ?? [];

  const boardViewOnly = drill
    ? drill.lineDone ||
      drillGrading ||
      !activeDrillStep ||
      activeDrillStep.actor !== "player"
    : movesUci.length >= 24 || legality.isTerminal;

  return (
    <div className="space-y-6">
      {/* Compact toolbar: move breadcrumb + recency filter + Drill CTA */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div
          aria-label="Opening move path"
          className="flex flex-wrap items-center gap-1 text-xs min-w-0"
        >
          <button
            type="button"
            disabled={Boolean(drill)}
            onClick={() => setMovesUci([])}
            className={`px-2 py-1 rounded-[4px] transition-colors cursor-pointer disabled:cursor-default ${
              displayedMovesUci.length === 0
                ? "bg-[#24211C] text-[#EFECE6] font-semibold"
                : "text-[#8E887E] hover:text-[#EFECE6] hover:bg-[#1B1A17]"
            }`}
          >
            Start
          </button>
          {localReplay.history.map((step, idx) => {
            const moveNum = Math.floor((step.ply - 1) / 2) + 1;
            const label =
              step.ply % 2 === 1
                ? `${moveNum}. ${step.san}`
                : `${moveNum}... ${step.san}`;
            const isLast = idx === localReplay.history.length - 1;
            return (
              <span
                key={`${step.ply}:${step.uci}`}
                className="inline-flex items-center gap-1"
              >
                <span className="text-[#524D46]" aria-hidden="true">
                  /
                </span>
                <button
                  type="button"
                  disabled={Boolean(drill)}
                  onClick={() => setMovesUci(movesUci.slice(0, idx + 1))}
                  className={`px-1.5 py-0.5 rounded-[3px] tabular transition-colors cursor-pointer disabled:cursor-default ${
                    isLast
                      ? "bg-[#24211C] text-[#EFECE6] font-semibold"
                      : "text-[#9A948A] hover:text-[#EFECE6] hover:bg-[#1B1A17]"
                  }`}
                >
                  {label}
                </button>
              </span>
            );
          })}
          {(loading || drillLoading) && (
            <Loader2
              className="w-3.5 h-3.5 ml-1 text-[#C89B54] motion-safe:animate-spin"
              aria-hidden="true"
            />
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          {!drill ? (
            <>
              <button
                type="button"
                disabled={drillLoading || (data?.total_matching_games ?? 0) === 0}
                onClick={() => void startDrillSession("line")}
                className="h-7 px-2.5 rounded-[4px] bg-[#C89B54] hover:bg-[#D5A963] disabled:bg-[#2A2621] disabled:text-[#6E6961] text-[#141311] text-xs font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer disabled:cursor-not-allowed"
              >
                <Play className="w-3 h-3" aria-hidden="true" />
                <span>Drill this line</span>
              </button>
              {leaks.length > 0 && (
                <button
                  type="button"
                  disabled={drillLoading}
                  onClick={() => void startDrillSession("leaks", [])}
                  className="h-7 px-2.5 rounded-[4px] border border-[#4D3B22] bg-[#211B13] hover:bg-[#2A2218] text-xs font-semibold text-[#E2BD7C] transition-colors cursor-pointer"
                >
                  Drill leaks ({leaks.length})
                </button>
              )}
              <label htmlFor="repertoire-recency" className="sr-only">
                Repertoire time range
              </label>
              <select
                id="repertoire-recency"
                aria-label="Repertoire time range"
                value={recency}
                onChange={(e) =>
                  setRecency(e.target.value as RepertoireRecencyFilter)
                }
                className="bg-[#161513] border border-[#272420] hover:border-[#3D3932] hover:bg-[#181614] rounded-[5px] py-[5px] leading-snug pl-2.5 pr-7 text-xs text-[#D5D0C7] transition-colors cursor-pointer"
              >
                {RECENCY_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </>
          ) : (
            <button
              type="button"
              onClick={() => {
                setDrill(null);
                setDrillError(null);
              }}
              className="h-7 px-2.5 rounded-[4px] border border-[#322E28] bg-[#1B1916] hover:bg-[#24211D] text-xs font-medium text-[#D6D1C7] inline-flex items-center gap-1 cursor-pointer"
            >
              <X className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Exit drill</span>
            </button>
          )}
        </div>
      </div>

      {(error || drillError) && (
        <div
          role="alert"
          className="px-3.5 py-2.5 rounded-[5px] border border-[#3E2626] bg-[#1F1515] flex items-center justify-between gap-2 text-xs text-[#E39A9A]"
        >
          <span>{drillError || error}</span>
          {error ? (
            <button
              type="button"
              onClick={() => setRetryNonce((n) => n + 1)}
              className="font-semibold text-[#EFECE6] hover:text-[#C89B54] inline-flex items-center gap-1 cursor-pointer"
            >
              <RefreshCw className="w-3 h-3" aria-hidden="true" />
              <span>Retry</span>
            </button>
          ) : (
            <button
              type="button"
              onClick={() => setDrillError(null)}
              className="text-[#9A948A] hover:text-[#EFECE6] cursor-pointer"
            >
              Dismiss
            </button>
          )}
        </div>
      )}

      {/* Main 2-column Explorer: Interactive Board Left | Moves / Trainer Right */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-7 items-start">
        {/* Left: Interactive Repertoire Board */}
        <div className="lg:col-span-5 space-y-3">
          {/* Mobile-first prominent Verdict Banner directly above the board during active drills */}
          {drill && activeDrillLine && drill.feedback && (
            <div
              role="status"
              aria-live="polite"
              data-repertoire-verdict-banner="mobile"
              className={`lg:hidden max-w-[440px] mx-auto rounded-[6px] border-l-[3px] border px-3.5 py-2.5 space-y-1.5 ${
                drill.feedback.tone === "good"
                  ? "bg-[#141D17] border-[#2C4636] border-l-[#68A27E] text-[#E2F2E8]"
                  : drill.feedback.tone === "playable"
                    ? "bg-[#1E1A13] border-[#453822] border-l-[#C89B54] text-[#F1DFBA]"
                    : drill.feedback.tone === "leak" ||
                        drill.feedback.tone === "miss"
                      ? "bg-[#221414] border-[#4E2929] border-l-[#CA6C6C] text-[#F5D0D0]"
                      : "bg-[#191714] border-[#2E2A25] border-l-[#8E887E] text-[#D6D1C7]"
              }`}
            >
              <div className="flex items-start gap-2">
                {drill.feedback.tone === "good" ? (
                  <CheckCircle2 className="w-4 h-4 text-[#68A27E] shrink-0 mt-0.5" aria-hidden="true" />
                ) : drill.feedback.tone === "playable" ? (
                  <AlertCircle className="w-4 h-4 text-[#C89B54] shrink-0 mt-0.5" aria-hidden="true" />
                ) : drill.feedback.tone === "leak" || drill.feedback.tone === "miss" ? (
                  <XCircle className="w-4 h-4 text-[#CA6C6C] shrink-0 mt-0.5" aria-hidden="true" />
                ) : null}
                <div className="min-w-0 flex-1 space-y-0.5">
                  <div className="text-[13px] font-bold leading-snug">
                    {drill.feedback.title}
                  </div>
                  <p className="text-[12.5px] opacity-95 leading-snug">
                    {drill.feedback.body}
                  </p>
                </div>
              </div>
              {drill.lineDone && (
                <div className="pt-1 flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => handleSelectDrillLine(drill.lineIndex + 1)}
                    className="h-8 px-3 rounded-[4px] bg-[#C89B54] hover:bg-[#D5A963] text-[#141311] text-[12px] font-semibold inline-flex items-center gap-1 cursor-pointer"
                  >
                    <span>
                      {drill.lineIndex + 1 < drill.lines.length
                        ? "Next line"
                        : "Loop to line 1"}
                    </span>
                    <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
                  </button>
                </div>
              )}
            </div>
          )}

          <div className="w-full max-w-[440px] mx-auto aspect-square ring-1 ring-[#342F28] overflow-hidden shadow-[0_12px_36px_rgba(0,0,0,0.4)]">
            <ChessBoard
              fen={currentFen}
              orientation={orientation}
              lastMove={lastMove}
              turnColor={legality.turnColor}
              dests={legality.dests}
              inCheck={legality.inCheck}
              visualShapes={drill?.shapes}
              viewOnly={boardViewOnly}
              gameKey={
                drill
                  ? `rep-drill-${color}-${drill.lineIndex}`
                  : `rep-${color}`
              }
              syncVersion={boardSyncVersion}
              onMove={handleBoardMove}
            />
          </div>

          {!drill && (
            <>
              <div className="max-w-[440px] mx-auto flex items-center justify-between gap-2 text-xs">
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={movesUci.length === 0}
                    onClick={() => setMovesUci((prev) => prev.slice(0, -1))}
                    className="h-7 px-2.5 rounded-[4px] bg-[#1D1B18] hover:bg-[#26231F] border border-[#2D2A24] text-[#EFECE6] font-semibold inline-flex items-center gap-1 disabled:opacity-40 cursor-pointer"
                  >
                    <ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>Back</span>
                  </button>
                  <button
                    type="button"
                    disabled={movesUci.length === 0}
                    onClick={() => setMovesUci([])}
                    className="h-7 px-2.5 rounded-[4px] bg-[#1D1B18] hover:bg-[#26231F] border border-[#2D2A24] text-[#B6B0A6] hover:text-[#EFECE6] inline-flex items-center gap-1 disabled:opacity-40 cursor-pointer"
                  >
                    <RotateCcw className="w-3 h-3" aria-hidden="true" />
                    <span>Reset</span>
                  </button>
                </div>
                <div className="flex items-center gap-1.5">
                  {onOpenInAnalyze && movesUci.length > 0 && (
                    <button
                      type="button"
                      onClick={() =>
                        onOpenInAnalyze(
                          movesUci,
                          pos?.opening_name || "Repertoire line"
                        )
                      }
                      className="h-7 px-2.5 rounded-[4px] bg-[#1D1B18] hover:bg-[#26231F] border border-[#2D2A24] text-[#C89B54] hover:text-[#E2BD7C] cursor-pointer"
                    >
                      Analyze
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => setFlipped((f) => !f)}
                    className="h-7 px-2.5 rounded-[4px] bg-[#1D1B18] hover:bg-[#26231F] border border-[#2D2A24] text-[#9A948A] hover:text-[#EFECE6] cursor-pointer"
                  >
                    Flip board
                  </button>
                </div>
              </div>

              {/* Position summary footer */}
              {pos && (
                <div className="max-w-[440px] mx-auto px-3 py-2.5 rounded-[5px] border border-[#23201C] bg-[#151412] flex items-center justify-between gap-2 text-xs">
                  <div className="min-w-0">
                    <div className="font-semibold text-[#EFECE6] truncate">
                      {pos.opening_name ||
                        (pos.ply === 0
                          ? "Starting position"
                          : "Custom move sequence")}
                      {pos.eco_code && (
                        <span className="ml-1.5 text-[#78726A] font-normal tabular">
                          {pos.eco_code}
                        </span>
                      )}
                    </div>
                    <div className="text-[11.5px] text-[#8E887E] mt-0.5 tabular">
                      {formatNumber(pos.games_reaching_position)}{" "}
                      {pos.games_reaching_position === 1 ? "game" : "games"}{" "}
                      here ·{" "}
                      {pos.is_player_turn ? "Your move" : "Opponent's move"}
                    </div>
                  </div>
                  {pos.score_pct !== null && (
                    <div className="text-right tabular shrink-0">
                      <div className="font-semibold text-[#EFECE6]">
                        {formatPct(pos.score_pct, 0)}
                      </div>
                      <div className="text-[11px] text-[#78726A]">
                        {pos.wins}W {pos.draws}D {pos.losses}L
                      </div>
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </div>

        {/* Right: Active Repertoire Trainer Panel OR Played Moves Table + Leaks */}
        <div className="lg:col-span-7 space-y-6 min-w-0">
          {drill && activeDrillLine ? (
            <div
              data-repertoire-trainer="true"
              className="space-y-5 border border-[#272420] rounded-[5px] bg-[#151412] p-5"
            >
              {/* Trainer Header */}
              <div className="flex flex-wrap items-baseline justify-between gap-2 pb-3 border-b border-[#23201C]">
                <div>
                  <div className="flex flex-wrap items-center gap-2 text-[11px] uppercase tracking-[0.06em] font-semibold text-[#C89B54]">
                    <span>
                      {drill.mode === "leaks"
                        ? "Opening Leak Trainer"
                        : "Active Repertoire Trainer"}
                    </span>
                    {activeDrillLine.progress_status &&
                      activeDrillLine.progress_status !== "new" && (
                        <span className="normal-case tracking-normal text-[11px] font-medium px-1.5 py-0.5 rounded-[3px] border border-[#2F2B26] bg-[#1C1A17] text-[#B6B0A6]">
                          {activeDrillLine.progress_status === "mastered"
                            ? "Mastered"
                            : `Solved ${activeDrillLine.clean_completions_count ?? 0}×`}
                          {activeDrillLine.last_practiced_at
                            ? ` · Last ${formatShortLocalDate(activeDrillLine.last_practiced_at)}`
                            : ""}
                        </span>
                      )}
                  </div>
                  <h3 className="mt-1 text-[16px] font-semibold text-[#EFECE6]">
                    {activeDrillLine.title}
                  </h3>
                </div>
                <div className="text-right text-xs text-[#9A948A] tabular">
                  <div>
                    Line {drill.lineIndex + 1} of {drill.lines.length}
                    {drill.completedLines > 0 && (
                      <span className="ml-2 text-[#68A27E] font-semibold">
                        · {drill.cleanLines}/{drill.completedLines} clean
                      </span>
                    )}
                  </div>
                  {drill.savedSummary && drill.savedSummary.practiced_lines > 0 && (
                    <div className="text-[11px] text-[#78726A] mt-0.5">
                      Saved: {formatNumber(drill.savedSummary.practiced_lines)}{" "}
                      practiced ·{" "}
                      {formatNumber(drill.savedSummary.mastered_lines)} mastered
                    </div>
                  )}
                </div>
              </div>

              {/* Live Prompt or Feedback (desktop panel; mobile shows verdict banner above board) */}
              {drill.feedback ? (
                <div
                  role="status"
                  data-repertoire-verdict-banner="desktop"
                  className={`hidden lg:flex items-start gap-2.5 px-4 py-3.5 rounded-[6px] border-l-[3px] border text-[13px] ${
                    drill.feedback.tone === "good"
                      ? "bg-[#141D17] border-[#2C4636] border-l-[#68A27E] text-[#E2F2E8]"
                      : drill.feedback.tone === "playable"
                        ? "bg-[#1E1A13] border-[#453822] border-l-[#C89B54] text-[#F1DFBA]"
                        : drill.feedback.tone === "leak" ||
                            drill.feedback.tone === "miss"
                          ? "bg-[#221414] border-[#4E2929] border-l-[#CA6C6C] text-[#F5D0D0]"
                          : "bg-[#1B1916] border-[#2F2B25] border-l-[#8E887E] text-[#D6D1C7]"
                  }`}
                >
                  {drill.feedback.tone === "good" ? (
                    <CheckCircle2 className="w-4 h-4 text-[#68A27E] shrink-0 mt-0.5" aria-hidden="true" />
                  ) : drill.feedback.tone === "playable" ? (
                    <AlertCircle className="w-4 h-4 text-[#C89B54] shrink-0 mt-0.5" aria-hidden="true" />
                  ) : drill.feedback.tone === "leak" || drill.feedback.tone === "miss" ? (
                    <XCircle className="w-4 h-4 text-[#CA6C6C] shrink-0 mt-0.5" aria-hidden="true" />
                  ) : null}
                  <div className="min-w-0 space-y-0.5">
                    <div className="font-bold leading-snug">{drill.feedback.title}</div>
                    <p className="text-[12.5px] opacity-95 leading-relaxed">
                      {drill.feedback.body}
                    </p>
                  </div>
                </div>
              ) : (
                <div className="px-3.5 py-3 rounded-[4px] border border-[#272420] bg-[#191714] text-xs text-[#B6B0A6]">
                  {activeDrillStep?.actor === "opponent"
                    ? "Playing opponent reply…"
                    : `Your turn as ${color === "white" ? "White" : "Black"} — play the strongest continuation on the board.`}
                </div>
              )}

              {drillGrading && (
                <p className="text-xs text-[#9A948A] inline-flex items-center gap-1.5">
                  <Loader2 className="w-3.5 h-3.5 text-[#C89B54] motion-safe:animate-spin" />
                  <span>Checking your move with Stockfish…</span>
                </p>
              )}

              {/* Current Line Controls */}
              <div className="flex flex-wrap items-center gap-2 pt-1">
                {!drill.lineDone ? (
                  <>
                    <button
                      type="button"
                      disabled={
                        drillGrading ||
                        !activeDrillStep ||
                        activeDrillStep.actor !== "player"
                      }
                      onClick={handleHint}
                      className="h-8 px-3 rounded-[4px] border border-[#2F2B25] bg-[#1B1916] hover:bg-[#24211C] text-xs font-medium text-[#D6D1C7] inline-flex items-center gap-1.5 disabled:opacity-40 cursor-pointer"
                    >
                      <Lightbulb className="w-3.5 h-3.5 text-[#C89B54]" />
                      <span>Hint</span>
                    </button>
                    <button
                      type="button"
                      disabled={
                        drillGrading ||
                        !activeDrillStep ||
                        activeDrillStep.actor !== "player"
                      }
                      onClick={handleReveal}
                      className="h-8 px-3 rounded-[4px] border border-[#2F2B25] bg-[#1B1916] hover:bg-[#24211C] text-xs font-medium text-[#D6D1C7] inline-flex items-center gap-1.5 disabled:opacity-40 cursor-pointer"
                    >
                      <Eye className="w-3.5 h-3.5" />
                      <span>Reveal move</span>
                    </button>
                  </>
                ) : (
                  <button
                    type="button"
                    onClick={() => handleSelectDrillLine(drill.lineIndex + 1)}
                    className="h-8 px-3.5 rounded-[4px] bg-[#C89B54] hover:bg-[#D5A963] text-[#141311] text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
                  >
                    <span>
                      {drill.lineIndex + 1 < drill.lines.length
                        ? "Next line"
                        : "Loop back to line 1"}
                    </span>
                    <ArrowRight className="w-3.5 h-3.5" />
                  </button>
                )}

                <button
                  type="button"
                  onClick={() => handleSelectDrillLine(drill.lineIndex)}
                  className="h-8 px-3 rounded-[4px] border border-[#2B2822] bg-transparent hover:bg-[#1E1C18] text-xs text-[#9A948A] hover:text-[#EFECE6] inline-flex items-center gap-1.5 cursor-pointer"
                >
                  <RotateCcw className="w-3 h-3" />
                  <span>Retry line</span>
                </button>

                {onOpenInAnalyze && (
                  <button
                    type="button"
                    onClick={() =>
                      onOpenInAnalyze(
                        drill.playedMovesUci,
                        activeDrillLine.opening_name || activeDrillLine.title
                      )
                    }
                    className="h-8 px-3 rounded-[4px] border border-[#2B2822] bg-transparent hover:bg-[#1E1C18] text-xs text-[#C89B54] hover:text-[#E2BD7C] cursor-pointer"
                  >
                    Open in Analyze
                  </button>
                )}
              </div>

              {/* Line Selector Pills */}
              {drill.lines.length > 1 && (
                <div className="pt-4 border-t border-[#23201C] space-y-2">
                  <div className="text-[11px] uppercase tracking-wider text-[#78726A] font-semibold">
                    Session lines
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {drill.lines.map((ln, idx) => (
                      <button
                        key={ln.id}
                        type="button"
                        onClick={() => handleSelectDrillLine(idx)}
                        className={`px-2.5 py-1 rounded-[4px] border text-[11.5px] transition-colors cursor-pointer ${
                          idx === drill.lineIndex
                            ? "bg-[#26211A] border-[#C89B54] text-[#EFECE6] font-semibold"
                            : "bg-[#171613] border-[#272420] text-[#9A948A] hover:text-[#EFECE6]"
                        }`}
                      >
                        {idx + 1}. {ln.title}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ) : (
            <>
              {/* Moves from current position */}
              <div>
                <div className="flex items-baseline justify-between gap-2 mb-2.5">
                  <h3 className="text-[14px] font-semibold text-[#EFECE6]">
                    {pos?.is_player_turn
                      ? "Moves you played here"
                      : "Opponent replies you faced"}
                  </h3>
                  <span className="text-[11.5px] text-[#78726A]">
                    Click a move or drag on the board
                  </span>
                </div>

                {moves.length === 0 ? (
                  <div className="p-5 rounded-[5px] border border-[#23201C] bg-[#151412] text-xs text-[#8E887E] flex flex-wrap items-center justify-between gap-2">
                    <span>
                      {loading
                        ? "Loading move tree…"
                        : "No games in this time range reached a continuation from this position."}
                    </span>
                    {!loading && recency !== "all" && (
                      <button
                        type="button"
                        onClick={() => setRecency("all")}
                        className="text-[#C89B54] hover:underline font-medium cursor-pointer"
                      >
                        Show all-time games
                      </button>
                    )}
                  </div>
                ) : (
                  <div className="overflow-x-auto border border-[#23201C] rounded-[5px] bg-[#151412]">
                    <table className="w-full text-left border-collapse text-[13px]">
                      <thead>
                        <tr className="text-[11.5px] text-[#78726A] border-b border-[#23201C]">
                          <th className="py-2 pl-3 pr-2 font-normal">Move</th>
                          <th className="py-2 pr-3 font-normal text-right">
                            Games
                          </th>
                          <th className="py-2 pr-3 font-normal w-[96px] hidden sm:table-cell">
                            W / D / L
                          </th>
                          <th className="py-2 pr-3 font-normal text-right">
                            Score
                          </th>
                          <th className="py-2 pr-3 font-normal text-right">
                            Avg eval
                          </th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#1E1C19]">
                        {moves.map((m) => {
                          const total = Math.max(1, m.games);
                          const wPct = (m.wins / total) * 100;
                          const dPct = (m.draws / total) * 100;
                          const lPct = (m.losses / total) * 100;
                          const ev = formatEvalPawns(m.avg_eval_cp_player);
                          return (
                            <tr
                              key={m.uci}
                              onClick={() => {
                                if (movesUci.length < 24) {
                                  setMovesUci((prev) => [...prev, m.uci]);
                                }
                              }}
                              className="hover:bg-[#1D1B18] transition-colors cursor-pointer"
                            >
                              <td className="py-2.5 pl-3 pr-2">
                                <div className="flex items-center gap-2 flex-wrap">
                                  <span className="font-semibold text-[#EFECE6] tabular">
                                    {m.san}
                                  </span>
                                  {m.is_leak && (
                                    <span
                                      title={
                                        m.best_move_san
                                          ? `Recurring opening leak — engine prefers ${m.best_move_san}`
                                          : "Recurring opening leak"
                                      }
                                      className="px-1.5 py-0.5 rounded-[3px] bg-[#2D1B1B] border border-[#5B2E2E] text-[10.5px] font-semibold text-[#E39A9A]"
                                    >
                                      Leak
                                      {m.best_move_san
                                        ? ` · try ${m.best_move_san}`
                                        : ""}
                                    </span>
                                  )}
                                </div>
                              </td>
                              <td className="py-2.5 pr-3 text-right tabular text-[#B6B0A6]">
                                <span>{formatNumber(m.games)}</span>
                                <span className="text-[11px] text-[#6F6961] ml-1">
                                  ({Math.round(m.share_pct)}%)
                                </span>
                              </td>
                              <td className="py-2.5 pr-3 hidden sm:table-cell">
                                <div
                                  className="h-[4px] w-[84px] rounded-full overflow-hidden flex bg-[#23201C]"
                                  title={`${m.wins}W ${m.draws}D ${m.losses}L`}
                                >
                                  {wPct > 0 && (
                                    <div
                                      className="bg-[#68A27E]/85"
                                      style={{ width: `${wPct}%` }}
                                    />
                                  )}
                                  {dPct > 0 && (
                                    <div
                                      className="bg-[#6A655D]"
                                      style={{ width: `${dPct}%` }}
                                    />
                                  )}
                                  {lPct > 0 && (
                                    <div
                                      className="bg-[#CA6C6C]/80"
                                      style={{ width: `${lPct}%` }}
                                    />
                                  )}
                                </div>
                              </td>
                              <td className="py-2.5 pr-3 text-right tabular font-medium text-[#EFECE6]">
                                {formatPct(m.score_pct, 0)}
                              </td>
                              <td
                                className={`py-2.5 pr-3 text-right tabular font-medium ${ev.colorClass}`}
                              >
                                {ev.text}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              {/* Recurring Opening Leaks Scanner */}
              {leaks.length > 0 && (
                <div className="space-y-2.5">
                  <div className="flex items-center gap-2">
                    <AlertTriangle
                      className="w-3.5 h-3.5 text-[#C89B54]"
                      aria-hidden="true"
                    />
                    <h3 className="text-[13.5px] font-semibold text-[#EFECE6]">
                      Top recurring opening leaks (
                      {color === "white" ? "White" : "Black"})
                    </h3>
                  </div>
                  <div className="space-y-2">
                    {leaks.map((leak, idx) => (
                      <div
                        key={`${leak.ply_number}:${leak.played_uci}:${idx}`}
                        className="px-3.5 py-2.5 rounded-[5px] border border-[#2B251F] hover:border-[#C89B54]/60 bg-[#161513] transition-colors flex items-center justify-between gap-3"
                      >
                        <button
                          type="button"
                          onClick={() => handleJumpToLeak(leak)}
                          className="min-w-0 flex-1 text-left cursor-pointer"
                        >
                          <div className="text-xs font-semibold text-[#EFECE6] truncate">
                            You play{" "}
                            <span className="text-[#E39A9A]">
                              {leak.played_san}
                            </span>
                            {leak.recommended_san && (
                              <>
                                {" "}
                                · engine prefers{" "}
                                <span className="text-[#68A27E]">
                                  {leak.recommended_san}
                                </span>
                              </>
                            )}
                          </div>
                          <div className="mt-0.5 text-[11.5px] text-[#8E887E] truncate">
                            {leak.path_san.length > 0
                              ? `After ${formatMovePathLabel(leak.path_san)}`
                              : "Move 1"}
                            {leak.opening_name
                              ? ` · ${leak.opening_name}`
                              : ""}
                          </div>
                        </button>
                        <div className="flex items-center gap-3 shrink-0">
                          <div className="text-right tabular text-[11.5px]">
                            <div className="font-semibold text-[#E39A9A]">
                              −{leak.avg_win_prob_loss.toFixed(1)}% wp
                            </div>
                            <div className="text-[#78726A]">
                              {leak.games} games · {Math.round(leak.score_pct)}%
                            </div>
                          </div>
                          <button
                            type="button"
                            disabled={drillLoading}
                            onClick={() =>
                              void startDrillSession("leaks", leak.path_uci)
                            }
                            className="h-7 px-2.5 rounded-[4px] border border-[#4D3B22] bg-[#211B13] hover:bg-[#2C2318] text-[11.5px] font-semibold text-[#E2BD7C] cursor-pointer"
                          >
                            Drill
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Sample Games reaching this position */}
              {sampleGames.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-[13.5px] font-semibold text-[#EFECE6]">
                    Recent games reaching this position
                  </h3>
                  <div className="divide-y divide-[#1E1C19] border border-[#23201C] rounded-[5px] bg-[#151412]">
                    {sampleGames.map((g) => (
                      <button
                        key={g.game_id}
                        type="button"
                        onClick={() =>
                          onOpenGameAtPly?.(g.game_id, g.ply_at_position)
                        }
                        className="w-full text-left px-3.5 py-2 hover:bg-[#1D1B18] transition-colors flex items-center justify-between gap-2 text-xs cursor-pointer"
                      >
                        <div className="flex items-center gap-2 min-w-0">
                          <span
                            className={`font-bold w-3 shrink-0 ${
                              g.player_result === "win"
                                ? "text-[#68A27E]"
                                : g.player_result === "loss"
                                  ? "text-[#CA6C6C]"
                                  : "text-[#8E887E]"
                            }`}
                          >
                            {g.player_result === "win"
                              ? "W"
                              : g.player_result === "loss"
                                ? "L"
                                : "D"}
                          </span>
                          <span className="font-medium text-[#EFECE6] truncate">
                            vs. {g.opponent_username}
                            {g.opponent_rating ? ` (${g.opponent_rating})` : ""}
                          </span>
                          {g.platform !== "chesscom" && (
                            <span className="text-[11px] text-[#7D776E] shrink-0">
                              · {formatPlatformLabel(g.platform)}
                            </span>
                          )}
                        </div>
                        <span className="text-[#78726A] tabular shrink-0">
                          {formatShortLocalDate(g.played_at)}
                        </span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
