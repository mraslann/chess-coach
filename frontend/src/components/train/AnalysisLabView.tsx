import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as Popover from "@radix-ui/react-popover";
import {
  ChevronLeft,
  ChevronRight,
  ChevronsLeft,
  ChevronsRight,
  MoreHorizontal,
} from "lucide-react";
import {
  evaluatePosition,
  getErrorMessage,
  isAbortError,
} from "../../api/client";
import type {
  CoachingBand,
  EvaluatePositionResponse,
  PlayerColor,
  VerifiedVariationAttachment,
} from "../../api/types";
import { loadSoundEnabled, playChessMoveSound } from "../../utils/chessAudio";
import { STANDARD_START_FEN } from "../../utils/format";
import {
  applyMove,
  applySanLine,
  getBoardLegalityState,
  isPromotionMove,
  uciToSquares,
  type PromotionPiece,
} from "../../workbench/chessRules";
import { buildLabPgn, parseLabInput } from "../../workbench/labPgn";
import { BoardSetupEditor } from "../board/BoardSetupEditor";
import { ChessBoard } from "../board/ChessBoard";
import { PromotionPicker } from "../board/PromotionPicker";
import { EvalBar } from "../EvalBar";
import { PageHeader, WorkspacePageShell } from "../PageHeader";
import type { LiveStudyCoachContext } from "../study/InteractiveStudyBoard";
import { EngineLinesStrip } from "../workbench/EngineLinesStrip";
import { TablebasePanel } from "../workbench/TablebasePanel";
import { SparringOverlay } from "./SparringOverlay";

export interface LabSeedPosition {
  rootFen: string;
  movesUci: string[];
  label?: string;
  nonce: number;
}

interface LabMoveRecord {
  uci: string;
  san: string;
  fen: string;
  sideToMove: PlayerColor;
  moveNumber: number;
}

export interface AnalysisLabViewProps {
  isActive?: boolean;
  seed?: LabSeedPosition | null;
  activeBand: CoachingBand;
  activeBandLabel: string;
  engineName: string;
  onLiveLabContextChange?: (context: LiveStudyCoachContext | null) => void;
  onAskCoachLab?: (context: LiveStudyCoachContext) => void;
}

const EVAL_DEBOUNCE_MS = 100;
const LAB_EVAL_DEPTH = 13;
const LAB_MULTIPV = 3;
const MAX_EVAL_CACHE = 80;

function replayMovesFromRoot(
  rootFen: string,
  movesUci: string[]
): LabMoveRecord[] {
  const records: LabMoveRecord[] = [];
  const applied: string[] = [];
  for (const raw of movesUci) {
    const uci = raw.trim().toLowerCase();
    if (uci.length < 4) break;
    const promo = uci.length >= 5 ? (uci[4] as PromotionPiece) : undefined;
    const res = applyMove(
      rootFen,
      applied,
      uci.slice(0, 2),
      uci.slice(2, 4),
      promo
    );
    if (!res) break;
    applied.push(res.uci);
    records.push({
      uci: res.uci,
      san: res.san,
      fen: res.fen,
      sideToMove: res.sideToMove,
      moveNumber: res.moveNumber,
    });
  }
  return records;
}

function getFenStartMoveNumber(fen: string): number {
  const parts = fen.trim().split(/\s+/);
  const parsed = Number.parseInt(parts[5] ?? "1", 10);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : 1;
}

export function AnalysisLabView({
  isActive = true,
  seed = null,
  activeBand,
  activeBandLabel,
  engineName,
  onLiveLabContextChange,
  onAskCoachLab,
}: AnalysisLabViewProps) {
  const [rootFen, setRootFen] = useState<string>(
    seed?.rootFen?.trim() || STANDARD_START_FEN
  );
  const [moves, setMoves] = useState<LabMoveRecord[]>(() =>
    seed ? replayMovesFromRoot(seed.rootFen, seed.movesUci) : []
  );
  const [plyIndex, setPlyIndex] = useState<number>(() =>
    seed ? replayMovesFromRoot(seed.rootFen, seed.movesUci).length : 0
  );
  const [positionLabel, setPositionLabel] = useState<string>(
    seed?.label || "Scratchboard"
  );
  const [orientation, setOrientation] = useState<PlayerColor>("white");
  const [engineEnabled, setEngineEnabled] = useState<boolean>(true);
  const [evalResult, setEvalResult] = useState<EvaluatePositionResponse | null>(
    null
  );
  const [evalLoading, setEvalLoading] = useState<boolean>(false);
  const [evalError, setEvalError] = useState<string | null>(null);
  const [evalNonce, setEvalNonce] = useState<number>(0);

  const [loaderOpen, setLoaderOpen] = useState<boolean>(false);
  const [editorOpen, setEditorOpen] = useState<boolean>(false);
  const [loaderText, setLoaderText] = useState<string>("");
  const [loaderError, setLoaderError] = useState<string | null>(null);
  const [moreOpen, setMoreOpen] = useState<boolean>(false);
  const [copyStatus, setCopyStatus] = useState<string | null>(null);

  const [pendingPromo, setPendingPromo] = useState<{
    from: string;
    to: string;
    color: PlayerColor;
  } | null>(null);
  const [syncVersion, setSyncVersion] = useState<number>(0);
  const [sparringActive, setSparringActive] = useState<boolean>(false);

  const evalCacheRef = useRef<Map<string, EvaluatePositionResponse>>(new Map());
  const appliedSeedNonceRef = useRef<number | null>(seed?.nonce ?? null);

  useEffect(() => {
    if (!seed || seed.nonce === appliedSeedNonceRef.current) return;
    appliedSeedNonceRef.current = seed.nonce;
    const nextRoot = seed.rootFen.trim() || STANDARD_START_FEN;
    const nextRecords = replayMovesFromRoot(nextRoot, seed.movesUci);
    setRootFen(nextRoot);
    setMoves(nextRecords);
    setPlyIndex(nextRecords.length);
    setPositionLabel(seed.label || "Loaded position");
    setSparringActive(false);
    setLoaderError(null);
    setSyncVersion((v) => v + 1);
  }, [seed]);

  const activeMovesUci = useMemo(
    () => moves.slice(0, plyIndex).map((m) => m.uci),
    [moves, plyIndex]
  );

  const activeFen = plyIndex > 0 ? moves[plyIndex - 1].fen : rootFen;
  const lastMove = useMemo<[string, string] | undefined>(() => {
    if (plyIndex <= 0) return undefined;
    return uciToSquares(moves[plyIndex - 1].uci) ?? undefined;
  }, [moves, plyIndex]);

  const legality = useMemo(
    () => getBoardLegalityState(rootFen, activeMovesUci),
    [rootFen, activeMovesUci]
  );

  const currentMoveNumber = useMemo(
    () => getFenStartMoveNumber(activeFen),
    [activeFen]
  );

  const cacheKey = `${rootFen}|${activeMovesUci.join(",")}`;

  useEffect(() => {
    if (!isActive || sparringActive || !engineEnabled) {
      setEvalLoading(false);
      return;
    }

    const cached = evalCacheRef.current.get(cacheKey);
    if (cached) {
      setEvalResult(cached);
      setEvalError(null);
      setEvalLoading(false);
      return;
    }

    const controller = new AbortController();
    setEvalLoading(true);
    setEvalError(null);

    const timer = window.setTimeout(() => {
      evaluatePosition(
        {
          root_fen: rootFen,
          moves_uci: activeMovesUci,
          depth: LAB_EVAL_DEPTH,
          multipv: LAB_MULTIPV,
        },
        controller.signal
      )
        .then((res) => {
          if (controller.signal.aborted) return;
          const cache = evalCacheRef.current;
          if (cache.size >= MAX_EVAL_CACHE) {
            const firstKey = cache.keys().next().value;
            if (firstKey) cache.delete(firstKey);
          }
          cache.set(cacheKey, res);
          setEvalResult(res);
          setEvalError(null);
        })
        .catch((err) => {
          if (isAbortError(err)) return;
          setEvalError(
            getErrorMessage(err, "Local Stockfish evaluation unavailable.")
          );
        })
        .finally(() => {
          if (!controller.signal.aborted) {
            setEvalLoading(false);
          }
        });
    }, EVAL_DEBOUNCE_MS);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [isActive, rootFen, activeMovesUci, cacheKey, engineEnabled, sparringActive, evalNonce]);

  const commitMove = useCallback(
    (from: string, to: string, promotion?: PromotionPiece) => {
      const applied = applyMove(rootFen, activeMovesUci, from, to, promotion);
      if (!applied) {
        setSyncVersion((v) => v + 1);
        return;
      }
      if (loadSoundEnabled()) {
        playChessMoveSound(applied.san);
      }
      const nextExisting = moves[plyIndex];
      if (nextExisting && nextExisting.uci === applied.uci) {
        setPlyIndex(plyIndex + 1);
        return;
      }
      const nextList = [
        ...moves.slice(0, plyIndex),
        {
          uci: applied.uci,
          san: applied.san,
          fen: applied.fen,
          sideToMove: applied.sideToMove,
          moveNumber: applied.moveNumber,
        },
      ];
      setMoves(nextList);
      setPlyIndex(nextList.length);
    },
    [rootFen, activeMovesUci, moves, plyIndex]
  );

  const handleBoardMove = useCallback(
    (from: string, to: string) => {
      if (isPromotionMove(rootFen, activeMovesUci, from, to)) {
        setPendingPromo({ from, to, color: legality.turnColor });
        return;
      }
      commitMove(from, to);
    },
    [rootFen, activeMovesUci, legality.turnColor, commitMove]
  );

  const handlePickPromotion = useCallback(
    (piece: PromotionPiece) => {
      if (!pendingPromo) return;
      const { from, to } = pendingPromo;
      setPendingPromo(null);
      commitMove(from, to, piece);
    },
    [pendingPromo, commitMove]
  );

  const handlePreviewPv = useCallback(
    (sanLine: string[], landMoveIndex: number) => {
      const slice = sanLine.slice(0, landMoveIndex + 1);
      const applied = applySanLine(rootFen, activeMovesUci, slice);
      if (applied.length === 0) return;
      const nextList: LabMoveRecord[] = [
        ...moves.slice(0, plyIndex),
        ...applied.map((m) => ({
          uci: m.uci,
          san: m.san,
          fen: m.fen,
          sideToMove: m.sideToMove,
          moveNumber: m.moveNumber,
        })),
      ];
      setMoves(nextList);
      setPlyIndex(nextList.length);
      if (loadSoundEnabled()) {
        playChessMoveSound(applied[applied.length - 1].san);
      }
    },
    [rootFen, activeMovesUci, moves, plyIndex]
  );

  const playCoachVariation = useCallback(
    (anchorFen: string | null, variation: VerifiedVariationAttachment) => {
      const baseFen = anchorFen?.trim() || activeFen;
      const applied = applySanLine(baseFen, [], variation.san_moves);
      if (applied.length === 0) return;
      if (baseFen === activeFen) {
        const nextList: LabMoveRecord[] = [
          ...moves.slice(0, plyIndex),
          ...applied.map((m) => ({
            uci: m.uci,
            san: m.san,
            fen: m.fen,
            sideToMove: m.sideToMove,
            moveNumber: m.moveNumber,
          })),
        ];
        setMoves(nextList);
        setPlyIndex(nextList.length);
      } else {
        setRootFen(baseFen);
        const nextList: LabMoveRecord[] = applied.map((m) => ({
          uci: m.uci,
          san: m.san,
          fen: m.fen,
          sideToMove: m.sideToMove,
          moveNumber: m.moveNumber,
        }));
        setMoves(nextList);
        setPlyIndex(nextList.length);
      }
      setSyncVersion((v) => v + 1);
    },
    [activeFen, moves, plyIndex]
  );

  const liveCoachContext = useMemo<LiveStudyCoachContext>(
    () => ({
      guideType: "analysis_lab",
      guideSlug: "workbench",
      guideTitle: "Analyze",
      scenarioLabel: positionLabel,
      rootFen,
      movesUci: activeMovesUci,
      displayedFen: activeFen,
      inCustomLine: activeMovesUci.length > 0 || rootFen !== STANDARD_START_FEN,
      playVariationOnStudyBoard: playCoachVariation,
    }),
    [positionLabel, rootFen, activeMovesUci, activeFen, playCoachVariation]
  );

  useEffect(() => {
    onLiveLabContextChange?.(liveCoachContext);
  }, [liveCoachContext, onLiveLabContextChange]);

  useEffect(() => {
    return () => {
      onLiveLabContextChange?.(null);
    };
  }, [onLiveLabContextChange]);

  useEffect(() => {
    if (!isActive || sparringActive || pendingPromo) return;
    function handleKeyDown(event: KeyboardEvent) {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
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
      }
      if (
        document.querySelector('[role="dialog"]') ||
        document.querySelector("[data-radix-popper-content-wrapper]")
      ) {
        return;
      }
      if (event.key === "f" || event.key === "F") {
        event.preventDefault();
        setOrientation((o) => (o === "white" ? "black" : "white"));
      } else if (event.key === "ArrowLeft") {
        event.preventDefault();
        setPlyIndex((p) => Math.max(0, p - 1));
      } else if (event.key === "ArrowRight") {
        event.preventDefault();
        setPlyIndex((p) => Math.min(moves.length, p + 1));
      } else if (event.key === "Home") {
        event.preventDefault();
        setPlyIndex(0);
      } else if (event.key === "End") {
        event.preventDefault();
        setPlyIndex(moves.length);
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isActive, sparringActive, pendingPromo, moves.length]);

  const flashCopyStatus = useCallback((msg: string) => {
    setCopyStatus(msg);
    window.setTimeout(() => {
      setCopyStatus((curr) => (curr === msg ? null : curr));
    }, 1800);
  }, []);

  const handleLoadInput = useCallback(() => {
    const parsed = parseLabInput(loaderText);
    if (!parsed.ok) {
      setLoaderError(parsed.error);
      return;
    }
    const records = replayMovesFromRoot(parsed.rootFen, parsed.movesUci);
    setRootFen(parsed.rootFen);
    setMoves(records);
    setPlyIndex(records.length);
    setPositionLabel(parsed.label);
    setLoaderError(null);
    setLoaderOpen(false);
    setSyncVersion((v) => v + 1);
  }, [loaderText]);

  const handleResetStart = useCallback(() => {
    setRootFen(STANDARD_START_FEN);
    setMoves([]);
    setPlyIndex(0);
    setPositionLabel("Scratchboard");
    setLoaderError(null);
    setSyncVersion((v) => v + 1);
  }, []);

  const handleCopyFen = useCallback(async () => {
    try {
      await navigator.clipboard.writeText(activeFen);
      flashCopyStatus("FEN copied");
    } catch {
      flashCopyStatus("Copy unavailable");
    }
  }, [activeFen, flashCopyStatus]);

  const handleCopyPgn = useCallback(async () => {
    try {
      const pgn = buildLabPgn(rootFen, activeMovesUci, positionLabel);
      await navigator.clipboard.writeText(pgn);
      flashCopyStatus("PGN copied");
    } catch {
      flashCopyStatus("Copy unavailable");
    }
  }, [rootFen, activeMovesUci, positionLabel, flashCopyStatus]);

  const handleDownloadPgn = useCallback(() => {
    const pgn = buildLabPgn(rootFen, activeMovesUci, positionLabel);
    const blob = new Blob([pgn], {
      type: "application/x-chess-pgn;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "chesscoach-analysis.pgn";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }, [rootFen, activeMovesUci, positionLabel]);

  const sparringStartWpPlayer = useMemo(() => {
    const wpWhite = evalResult?.eval_win_prob_white ?? 50;
    return legality.turnColor === "white" ? wpWhite : 100 - wpWhite;
  }, [evalResult, legality.turnColor]);

  const moveRows = useMemo(() => {
    const rows: Array<{
      moveNumber: number;
      white?: { idx: number; san: string };
      black?: { idx: number; san: string };
    }> = [];
    for (let i = 0; i < moves.length; i += 1) {
      const rec = moves[i];
      const ply = i + 1;
      if (rec.sideToMove === "white") {
        rows.push({
          moveNumber: rec.moveNumber,
          white: { idx: ply, san: rec.san },
        });
      } else {
        const last = rows[rows.length - 1];
        if (last && last.moveNumber === rec.moveNumber && !last.black) {
          last.black = { idx: ply, san: rec.san };
        } else {
          rows.push({
            moveNumber: rec.moveNumber,
            black: { idx: ply, san: rec.san },
          });
        }
      }
    }
    return rows;
  }, [moves]);

  return (
    <WorkspacePageShell ariaLabel="Analysis studio">
      <PageHeader
        title="Analyze"
        meta={
          <span className="text-[13px] text-[#8E887E] tabular">
            {positionLabel} ·{" "}
            {legality.isTerminal
              ? "Game over"
              : `${legality.turnColor === "white" ? "White" : "Black"} to move`}
          </span>
        }
        subtitle="Explore any position with live Stockfish MultiPV, ask the coach, or play it out against the engine."
        actions={
          !sparringActive ? (
            <>
              {copyStatus && (
                <span className="text-[12px] text-[#68A27E] font-medium">
                  {copyStatus}
                </span>
              )}
              <button
                type="button"
                onClick={() => {
                  setEditorOpen((v) => !v);
                  setLoaderOpen(false);
                }}
                className={`h-8 px-3 rounded-[4px] border text-[12.5px] font-medium transition-colors cursor-pointer ${
                  editorOpen
                    ? "border-[#C89B54]/60 bg-[#211C15] text-[#EFECE6]"
                    : "border-[#2D2923] hover:border-[#423C34] bg-[#171613] hover:bg-[#1E1C18] text-[#D6D1C7] hover:text-[#EFECE6]"
                }`}
              >
                {editorOpen ? "Close editor" : "Set up position"}
              </button>
              <button
                type="button"
                onClick={() => {
                  setLoaderOpen((v) => !v);
                  setEditorOpen(false);
                }}
                className={`h-8 px-3 rounded-[4px] border text-[12.5px] font-medium transition-colors cursor-pointer ${
                  loaderOpen
                    ? "border-[#C89B54]/60 bg-[#211C15] text-[#EFECE6]"
                    : "border-[#2D2923] hover:border-[#423C34] bg-[#171613] hover:bg-[#1E1C18] text-[#D6D1C7] hover:text-[#EFECE6]"
                }`}
              >
                {loaderOpen ? "Close loader" : "Load FEN / PGN"}
              </button>

              <Popover.Root open={moreOpen} onOpenChange={setMoreOpen}>
                <Popover.Trigger asChild>
                  <button
                    type="button"
                    aria-label="Analysis export and board options"
                    className="h-8 px-2.5 rounded-[4px] border border-[#2D2923] hover:border-[#423C34] bg-[#171613] hover:bg-[#201E1A] text-[12.5px] font-medium text-[#D6D1C7] hover:text-[#EFECE6] inline-flex items-center gap-1.5 transition-colors cursor-pointer"
                  >
                    <MoreHorizontal className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>Export</span>
                  </button>
                </Popover.Trigger>
                <Popover.Portal>
                  <Popover.Content
                    align="end"
                    sideOffset={6}
                    className="z-50 w-48 rounded-[6px] border border-[#2D2924] bg-[#1A1916] p-1.5 shadow-[0_16px_40px_rgba(0,0,0,0.65)] text-xs text-[#EFECE6]"
                  >
                    <button
                      type="button"
                      onClick={() => {
                        setMoreOpen(false);
                        void handleCopyFen();
                      }}
                      className="w-full text-left px-2.5 py-2 rounded-[4px] hover:bg-[#24221E] transition-colors cursor-pointer"
                    >
                      Copy FEN
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setMoreOpen(false);
                        void handleCopyPgn();
                      }}
                      className="w-full text-left px-2.5 py-2 rounded-[4px] hover:bg-[#24221E] transition-colors cursor-pointer"
                    >
                      Copy PGN
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setMoreOpen(false);
                        handleDownloadPgn();
                      }}
                      className="w-full text-left px-2.5 py-2 rounded-[4px] hover:bg-[#24221E] transition-colors cursor-pointer"
                    >
                      Download PGN
                    </button>
                    <div className="my-1 border-t border-[#272420]" />
                    <button
                      type="button"
                      onClick={() => {
                        setMoreOpen(false);
                        handleResetStart();
                      }}
                      className="w-full text-left px-2.5 py-2 rounded-[4px] hover:bg-[#24221E] text-[#A8A298] hover:text-[#EFECE6] transition-colors cursor-pointer"
                    >
                      Reset to start
                    </button>
                  </Popover.Content>
                </Popover.Portal>
              </Popover.Root>
            </>
          ) : undefined
        }
      />

      {/* Collapsible FEN / PGN Loader Drawer */}
      {!sparringActive && loaderOpen && (
        <div className="py-5 border-b border-[#23201C] space-y-3 max-w-[720px]">
          <label
            htmlFor="lab-fen-pgn-input"
            className="block text-[12.5px] font-medium text-[#D6D1C7]"
          >
            Paste a FEN position or PGN move list
          </label>
          <textarea
            id="lab-fen-pgn-input"
            rows={3}
            value={loaderText}
            onChange={(e) => {
              setLoaderText(e.target.value);
              if (loaderError) setLoaderError(null);
            }}
            placeholder="e.g. 4k3/8/8/8/8/8/4P3/4K3 w - - 0 1  or  1. e4 e5 2. Nf3 Nc6 3. Bb5"
            className="w-full rounded-[4px] border border-[#2D2924] bg-[#161513] px-3 py-2.5 text-[12.5px] text-[#EFECE6] placeholder-[#6B655D] font-mono focus:outline-none focus:border-[#C89B54]/70"
          />
          {loaderError && (
            <p role="alert" className="text-[12px] text-[#E39A9A]">
              {loaderError}
            </p>
          )}
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={handleLoadInput}
              className="h-8 px-3.5 rounded-[4px] bg-[#C89B54] hover:bg-[#D5A963] text-[#141311] text-[12.5px] font-semibold transition-colors cursor-pointer"
            >
              Load position
            </button>
            <button
              type="button"
              onClick={() => {
                setLoaderText("");
                setLoaderError(null);
                setLoaderOpen(false);
              }}
              className="h-8 px-2.5 text-[12.5px] text-[#8E887E] hover:text-[#EFECE6] transition-colors cursor-pointer"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {/* Main Studio Stage */}
      <div className="pt-7">
        {sparringActive ? (
          <SparringOverlay
            drillId={null}
            startingFen={activeFen}
            playerColor={legality.turnColor}
            startWpPlayer={sparringStartWpPlayer}
            activeBand={activeBand}
            activeBandLabel={activeBandLabel}
            mode="free_play"
            allowColorSwitch
            exitLabel="Back to Analyze"
            onExit={() => setSparringActive(false)}
            onAnalyzePosition={(sparRootFen, sparMovesUci) => {
              const records = replayMovesFromRoot(sparRootFen, sparMovesUci);
              setRootFen(sparRootFen);
              setMoves(records);
              setPlyIndex(records.length);
              setPositionLabel("Sparring line");
              setSparringActive(false);
              setSyncVersion((v) => v + 1);
            }}
          />
        ) : editorOpen ? (
          <BoardSetupEditor
            initialFen={activeFen}
            orientation={orientation}
            onApply={(customFen) => {
              setRootFen(customFen);
              setMoves([]);
              setPlyIndex(0);
              setPositionLabel("Custom position");
              setEditorOpen(false);
              setSyncVersion((v) => v + 1);
            }}
            onCancel={() => setEditorOpen(false)}
          />
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,540px)_minmax(0,1fr)] gap-8 xl:gap-11 items-start">
            {/* Left: Calm Hero Board + Eval Bar + Quiet Transport */}
            <div className="space-y-3">
              <div className="flex items-stretch gap-2.5">
                <EvalBar
                  analyzed={engineEnabled && Boolean(evalResult)}
                  orientation={orientation}
                  winProbWhite={evalResult?.eval_win_prob_white ?? null}
                  evalCp={evalResult?.eval_cp ?? null}
                  evalMate={evalResult?.eval_mate ?? null}
                  isLive
                  isEvaluating={evalLoading}
                />
                <div className="relative flex-1 aspect-square rounded-[4px] overflow-hidden border border-[#2D2924]">
                  <ChessBoard
                    fen={activeFen}
                    orientation={orientation}
                    lastMove={lastMove}
                    viewOnly={legality.isTerminal}
                    turnColor={legality.turnColor}
                    dests={legality.isTerminal ? new Map() : legality.dests}
                    inCheck={legality.inCheck}
                    syncVersion={syncVersion}
                    onMove={handleBoardMove}
                  />
                  {pendingPromo && (
                    <PromotionPicker
                      color={pendingPromo.color}
                      targetSquare={pendingPromo.to}
                      orientation={orientation}
                      onSelect={handlePickPromotion}
                      onCancel={() => {
                        setPendingPromo(null);
                        setSyncVersion((v) => v + 1);
                      }}
                    />
                  )}
                </div>
              </div>

              <div className="pl-[32px] sm:pl-[34px] flex items-center justify-between gap-3">
                <div
                  role="group"
                  aria-label="Board move navigation"
                  className="inline-flex items-center gap-1"
                >
                  <button
                    type="button"
                    disabled={plyIndex === 0}
                    onClick={() => setPlyIndex(0)}
                    aria-label="Jump to start"
                    title="Start (Home)"
                    className="min-h-[40px] min-w-[40px] sm:min-h-[32px] sm:min-w-[32px] inline-flex items-center justify-center rounded-[4px] border border-[#272420] bg-[#171614] hover:bg-[#22201C] text-[#D6D1C7] disabled:opacity-35 disabled:cursor-not-allowed transition-colors cursor-pointer"
                  >
                    <ChevronsLeft className="w-4 h-4" aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    disabled={plyIndex === 0}
                    onClick={() => setPlyIndex((p) => Math.max(0, p - 1))}
                    aria-label="Previous move"
                    title="Previous move (←)"
                    className="min-h-[40px] min-w-[40px] sm:min-h-[32px] sm:min-w-[32px] inline-flex items-center justify-center rounded-[4px] border border-[#272420] bg-[#171614] hover:bg-[#22201C] text-[#D6D1C7] disabled:opacity-35 disabled:cursor-not-allowed transition-colors cursor-pointer"
                  >
                    <ChevronLeft className="w-4 h-4" aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    disabled={plyIndex >= moves.length}
                    onClick={() =>
                      setPlyIndex((p) => Math.min(moves.length, p + 1))
                    }
                    aria-label="Next move"
                    title="Next move (→)"
                    className="min-h-[40px] min-w-[40px] sm:min-h-[32px] sm:min-w-[32px] inline-flex items-center justify-center rounded-[4px] border border-[#272420] bg-[#171614] hover:bg-[#22201C] text-[#D6D1C7] disabled:opacity-35 disabled:cursor-not-allowed transition-colors cursor-pointer"
                  >
                    <ChevronRight className="w-4 h-4" aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    disabled={plyIndex >= moves.length}
                    onClick={() => setPlyIndex(moves.length)}
                    aria-label="Jump to end"
                    title="End (End)"
                    className="min-h-[40px] min-w-[40px] sm:min-h-[32px] sm:min-w-[32px] inline-flex items-center justify-center rounded-[4px] border border-[#272420] bg-[#171614] hover:bg-[#22201C] text-[#D6D1C7] disabled:opacity-35 disabled:cursor-not-allowed transition-colors cursor-pointer"
                  >
                    <ChevronsRight className="w-4 h-4" aria-hidden="true" />
                  </button>
                </div>

                <div className="flex items-center gap-3 text-[12.5px] text-[#8E887E]">
                  <button
                    type="button"
                    onClick={() =>
                      setOrientation((o) => (o === "white" ? "black" : "white"))
                    }
                    title="Flip board (F)"
                    className="hover:text-[#EFECE6] transition-colors cursor-pointer"
                  >
                    Flip
                  </button>
                  <button
                    type="button"
                    onClick={handleResetStart}
                    className="hover:text-[#EFECE6] transition-colors cursor-pointer"
                  >
                    Reset
                  </button>
                </div>
              </div>
            </div>

            {/* Right: Spacious Editorial Engine + Moves + Practice CTA */}
            <div className="min-w-0 space-y-6">
              {/* Engine Lines + Subtle Toggle */}
              <div className="space-y-2">
                <div className="flex items-center justify-end">
                  <button
                    type="button"
                    onClick={() => setEngineEnabled((v) => !v)}
                    className="text-[12px] text-[#8E887E] hover:text-[#EFECE6] transition-colors cursor-pointer"
                  >
                    {engineEnabled ? "Pause engine" : "Resume engine"}
                  </button>
                </div>
                <EngineLinesStrip
                  source={engineEnabled && evalResult ? "live" : "none"}
                  inVariation={false}
                  liveEngineEnabled={engineEnabled}
                  isEvaluating={evalLoading}
                  evalError={evalError}
                  isTerminal={legality.isTerminal}
                  terminalReason={legality.terminalReason}
                  engineName={evalResult?.engine_name || engineName}
                  depth={evalResult?.depth ?? null}
                  sideToMove={legality.turnColor}
                  startMoveNumber={currentMoveNumber}
                  topPvs={engineEnabled ? (evalResult?.top_pvs ?? []) : []}
                  canEvaluateOnDemand={!engineEnabled && !legality.isTerminal}
                  onEvaluateOnDemand={() => {
                    setEngineEnabled(true);
                    setEvalNonce((n) => n + 1);
                  }}
                  onPreviewPv={handlePreviewPv}
                />
                <TablebasePanel
                  fen={activeFen}
                  sideToMove={legality.turnColor}
                  onPlayMove={(_uci, san) => handlePreviewPv([san], 0)}
                />
              </div>

              {/* Clean Move List */}
              <div className="space-y-2.5">
                <div className="flex items-baseline justify-between">
                  <h2 className="text-[13px] font-semibold text-[#EFECE6]">
                    Moves
                  </h2>
                  {moves.length > 0 && (
                    <button
                      type="button"
                      onClick={() => {
                        setMoves([]);
                        setPlyIndex(0);
                        setSyncVersion((v) => v + 1);
                      }}
                      className="text-[12px] text-[#8E887E] hover:text-[#EFECE6] transition-colors cursor-pointer"
                    >
                      Clear moves
                    </button>
                  )}
                </div>

                {moveRows.length === 0 ? (
                  <p className="text-[13px] text-[#78726A] leading-relaxed py-2">
                    Play moves on the board, click any engine line above, or use{" "}
                    <span className="text-[#C7C1B8]">Load FEN / PGN</span> to
                    import a position.
                  </p>
                ) : (
                  <div className="max-h-[300px] overflow-y-auto divide-y divide-[#1E1C19] text-[13px] tabular">
                    {moveRows.map((row) => (
                      <div
                        key={`${row.moveNumber}-${row.white?.idx ?? "x"}-${row.black?.idx ?? "x"}`}
                        className="grid grid-cols-[44px_1fr_1fr] items-center py-1.5"
                      >
                        <span className="text-[#6F6960]">
                          {row.moveNumber}.
                        </span>
                        {row.white ? (
                          <button
                            type="button"
                            onClick={() => setPlyIndex(row.white!.idx)}
                            className={`text-left px-2 py-0.5 rounded-[3px] transition-colors cursor-pointer ${
                              plyIndex === row.white.idx
                                ? "bg-[#2B241A] text-[#EFECE6] font-semibold"
                                : "text-[#D6D1C7] hover:bg-[#1E1C19]"
                            }`}
                          >
                            {row.white.san}
                          </button>
                        ) : (
                          <span className="px-2 text-[#524E47]">…</span>
                        )}
                        {row.black ? (
                          <button
                            type="button"
                            onClick={() => setPlyIndex(row.black!.idx)}
                            className={`text-left px-2 py-0.5 rounded-[3px] transition-colors cursor-pointer ${
                              plyIndex === row.black.idx
                                ? "bg-[#2B241A] text-[#EFECE6] font-semibold"
                                : "text-[#D6D1C7] hover:bg-[#1E1C19]"
                            }`}
                          >
                            {row.black.san}
                          </button>
                        ) : (
                          <span />
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Clean Studio Action Bar */}
              <div className="pt-5 border-t border-[#23201C] flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  disabled={legality.isTerminal}
                  onClick={() => setSparringActive(true)}
                  className="h-9 px-4 rounded-[4px] bg-[#C89B54] hover:bg-[#D5A963] text-[#141311] text-[13px] font-semibold disabled:opacity-40 disabled:cursor-not-allowed transition-colors cursor-pointer"
                >
                  Practice vs. Stockfish
                </button>
                {onAskCoachLab && (
                  <button
                    type="button"
                    onClick={() => onAskCoachLab(liveCoachContext)}
                    className="h-9 px-3.5 rounded-[4px] border border-[#2D2923] hover:border-[#423C34] bg-[#171613] hover:bg-[#1F1D19] text-[13px] font-medium text-[#EFECE6] transition-colors cursor-pointer"
                  >
                    Ask coach about position
                  </button>
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    </WorkspacePageShell>
  );
}
