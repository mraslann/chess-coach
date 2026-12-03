import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  ChevronsLeft,
  ChevronsRight,
  RefreshCw,
} from "lucide-react";
import type {
  DepthPreset,
  GameAnalysisSummary,
  GameDetail,
  GameListItem,
  GamePly,
} from "../api/types";
import {
  STANDARD_START_FEN,
  buildMovePairRows,
  extractClocksAtPly,
  extractPositionAtPly,
  formatAccuracy,
  formatClockSeconds,
  formatLocalDate,
  formatMoveCount,
  formatOutcomeSummary,
  formatPvLine,
  formatResultLabel,
  formatTermination,
  formatTimeClass,
  formatTimeControl,
  getClassificationMeta,
  isNoteworthyClassification,
} from "../utils/format";
import { AnalyzeGamePopover } from "./AnalyzeGamePopover";
import { ChessBoard } from "./board/ChessBoard";
import { EvalBar } from "./EvalBar";

type EmptyStageReason = "empty-archive" | "no-matches" | "unselected";

interface BoardStageProps {
  game: GameListItem | null;
  detail: GameDetail | null;
  detailLoading: boolean;
  detailError: string | null;
  isVisible: boolean;
  engineName: string;
  defaultDepth: number;
  minDepth: number;
  maxDepth: number;
  deepDepth: number;
  analysisActionLoading: boolean;
  analysisActionError: string | null;
  onRetryDetail: () => void;
  onRequestAnalyze: (
    gameId: number,
    options?: { target_depth?: number; depth_preset?: DepthPreset; force?: boolean }
  ) => Promise<void>;
  onSaveDefaultDepth: (depth: number) => Promise<void>;
  onBackToList?: () => void;
  emptyReason?: EmptyStageReason;
  className?: string;
}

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

function resolveActiveEval(
  hasEvaluationData: boolean,
  matchedDetail: GameDetail | null,
  activePlyIndex: number,
  summary: GameAnalysisSummary | null,
  activePly: GamePly | null
): {
  winProbWhite: number | null;
  evalCp: number | null;
  evalMate: number | null;
} {
  if (!hasEvaluationData || !matchedDetail) {
    return { winProbWhite: null, evalCp: null, evalMate: null };
  }
  if (activePlyIndex === 0) {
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
  const isDeepTarget = targetDepth !== null && targetDepth > 0 && targetDepth >= deepDepth;
  if (analysisStatus === "running") {
    return isDeepTarget ? `Analyzing (D${targetDepth})…` : "Analyzing…";
  }
  return isDeepTarget ? `Queued (D${targetDepth})` : "Queued";
}

export function BoardStage({
  game,
  detail,
  detailLoading,
  detailError,
  isVisible,
  engineName,
  defaultDepth,
  minDepth,
  maxDepth,
  deepDepth,
  analysisActionLoading,
  analysisActionError,
  onRetryDetail,
  onRequestAnalyze,
  onSaveDefaultDepth,
  onBackToList,
  emptyReason = "unselected",
  className = "",
}: BoardStageProps) {
  const [selectedPly, setSelectedPly] = useState(0);
  const initializedForGameIdRef = useRef<number | null>(null);
  const scoresheetScrollRef = useRef<HTMLDivElement | null>(null);
  const activeMoveRef = useRef<HTMLButtonElement | null>(null);

  const gameId = game?.id ?? null;
  const matchedDetail =
    gameId !== null && detail && detail.id === gameId ? detail : null;
  const totalPlies = matchedDetail?.plies.length ?? 0;

  // Reset selectedPly ONLY when switching to a different game (or when its
  // initial detail payload first arrives). Preserve selectedPly whenever the
  // SAME game's detail refreshes (e.g., live analysis completion).
  useEffect(() => {
    if (gameId === null) {
      initializedForGameIdRef.current = null;
      setSelectedPly(0);
      return;
    }

    if (matchedDetail) {
      if (initializedForGameIdRef.current !== gameId) {
        initializedForGameIdRef.current = gameId;
        setSelectedPly(matchedDetail.plies.length);
      } else {
        setSelectedPly((prev) =>
          Math.max(0, Math.min(prev, matchedDetail.plies.length))
        );
      }
      return;
    }

    if (
      initializedForGameIdRef.current !== null &&
      initializedForGameIdRef.current !== gameId
    ) {
      initializedForGameIdRef.current = null;
    }
  }, [gameId, matchedDetail]);

  let activePlyIndex = 0;
  if (matchedDetail) {
    if (initializedForGameIdRef.current !== matchedDetail.id) {
      activePlyIndex = totalPlies;
    } else {
      activePlyIndex = Math.max(0, Math.min(selectedPly, totalPlies));
    }
  }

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

  function jumpToPly(nextPly: number): void {
    if (!matchedDetail) return;
    initializedForGameIdRef.current = matchedDetail.id;
    setSelectedPly(Math.max(0, Math.min(nextPly, matchedDetail.plies.length)));
  }

  // Auto-scroll active move into view ONLY inside the scoresheet container
  useEffect(() => {
    const container = scoresheetScrollRef.current;
    const el = activeMoveRef.current;
    if (!container) {
      return;
    }
    if (activePlyIndex === 0) {
      container.scrollTop = 0;
      return;
    }
    if (!el) {
      return;
    }
    const containerRect = container.getBoundingClientRect();
    const elRect = el.getBoundingClientRect();
    if (elRect.top < containerRect.top) {
      container.scrollTop -= containerRect.top - elRect.top + 8;
    } else if (elRect.bottom > containerRect.bottom) {
      container.scrollTop += elRect.bottom - containerRect.bottom + 8;
    }
  }, [activePlyIndex, gameId]);

  // Guarded keyboard replay navigation (ArrowLeft, ArrowRight, Home, End)
  useEffect(() => {
    if (!isVisible || !matchedDetail || totalPlies === 0) {
      return;
    }

    const currentDetailId = matchedDetail.id;
    const maxPly = totalPlies;

    function handleKeyDown(event: KeyboardEvent) {
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) {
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
      }

      if (
        document.querySelector('[role="dialog"]') ||
        document.querySelector("[data-radix-popper-content-wrapper]")
      ) {
        return;
      }

      if (event.key === "ArrowLeft") {
        event.preventDefault();
        initializedForGameIdRef.current = currentDetailId;
        setSelectedPly((prev) => Math.max(0, prev - 1));
      } else if (event.key === "ArrowRight") {
        event.preventDefault();
        initializedForGameIdRef.current = currentDetailId;
        setSelectedPly((prev) => Math.min(maxPly, prev + 1));
      } else if (event.key === "Home") {
        event.preventDefault();
        initializedForGameIdRef.current = currentDetailId;
        setSelectedPly(0);
      } else if (event.key === "End") {
        event.preventDefault();
        initializedForGameIdRef.current = currentDetailId;
        setSelectedPly(maxPly);
      }
    }

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isVisible, matchedDetail, totalPlies]);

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

  const activePly: GamePly | null =
    matchedDetail && activePlyIndex >= 1
      ? matchedDetail.plies[activePlyIndex - 1] ?? null
      : null;

  const { fen, lastMove } = matchedDetail
    ? extractPositionAtPly(matchedDetail, activePlyIndex)
    : { fen: game.initial_fen || STANDARD_START_FEN, lastMove: undefined };

  const clocks = matchedDetail
    ? extractClocksAtPly(matchedDetail, activePlyIndex)
    : { whiteClock: null, blackClock: null };

  const isPlayerWhite = game.player_color === "white";
  const playerUsername = isPlayerWhite
    ? game.white_username
    : game.black_username;
  const playerClock = isPlayerWhite ? clocks.whiteClock : clocks.blackClock;
  const opponentClock = isPlayerWhite ? clocks.blackClock : clocks.whiteClock;

  const analysisStatus = matchedDetail?.analysis_status ?? game.analysis_status;
  const isAnalyzed = analysisStatus === "analyzed";
  const isQueuedOrRunning =
    analysisStatus === "queued" || analysisStatus === "running";
  const summary = matchedDetail?.analysis_summary ?? null;
  // Preserve prior evaluation visuals during Standard -> Deep re-analysis (FR-004)
  const hasEvaluationData = isAnalyzed || Boolean(summary);

  const {
    winProbWhite: evalWinProbWhite,
    evalCp,
    evalMate,
  } = resolveActiveEval(
    hasEvaluationData,
    matchedDetail,
    activePlyIndex,
    summary,
    activePly
  );

  const analysisDepth =
    summary?.analysis_depth ?? matchedDetail?.analysis_depth ?? game.analysis_depth ?? null;
  const targetDepth = matchedDetail?.analysis_target_depth ?? null;
  const hasAnalyzedPlies =
    isAnalyzed &&
    (game.ply_count >= 1 || totalPlies >= 1) &&
    analysisDepth !== null &&
    analysisDepth > 0;

  const activeMoveNumber = activePly
    ? moveNumberByPly.get(activePly.ply_number) ??
      Math.max(1, Math.ceil(activePly.ply_number / 2))
    : null;

  let positionReadout = "Start";
  if (totalPlies > 0) {
    if (activePlyIndex === 0) {
      positionReadout = "Start";
    } else if (activePlyIndex === totalPlies) {
      positionReadout = "Final";
    } else if (activePly && activeMoveNumber !== null) {
      positionReadout = `Move ${activeMoveNumber}`;
    }
  }

  // Best-move hint for noteworthy imperfect plies on analyzed games
  const showBestMoveHint = Boolean(
    hasEvaluationData &&
      activePly &&
      isNoteworthyClassification(activePly.classification)
  );
  const hintMeta =
    showBestMoveHint && activePly
      ? getClassificationMeta(activePly.classification)
      : null;

  let hintLine = "";
  if (showBestMoveHint && activePly) {
    const pv0 = activePly.top_pvs?.[0];
    if (pv0 && pv0.san_line && pv0.san_line.length > 0) {
      hintLine = formatPvLine(
        pv0.san_line,
        activePly.ply_number,
        activePly.side_to_move,
        activeMoveNumber ?? undefined,
        5
      );
    } else if (activePly.best_move_san) {
      hintLine = formatPvLine(
        [activePly.best_move_san],
        activePly.ply_number,
        activePly.side_to_move,
        activeMoveNumber ?? undefined,
        1
      );
    }
  }

  const hintWinLossPct =
    showBestMoveHint &&
    activePly &&
    activePly.win_prob_loss !== null &&
    activePly.win_prob_loss !== undefined &&
    activePly.win_prob_loss >= 1
      ? Math.round(activePly.win_prob_loss)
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

  const atStart = activePlyIndex <= 0 || totalPlies === 0;
  const atEnd = activePlyIndex >= totalPlies || totalPlies === 0;

  function renderMoveCell(ply: GamePly | null, isWhiteCell: boolean) {
    if (!ply) {
      return (
        <span className="px-1.5 py-1 text-[#5A554E] select-none">
          {isWhiteCell ? "…" : ""}
        </span>
      );
    }

    const isActive = activePlyIndex === ply.ply_number;
    const clsMeta =
      hasEvaluationData && isNoteworthyClassification(ply.classification)
        ? getClassificationMeta(ply.classification)
        : null;
    const isCritical = Boolean(hasEvaluationData && ply.is_critical);

    let moveToneClass: string;
    if (isActive) {
      moveToneClass = "bg-[#27241F] text-[#EFECE6]";
    } else if (isWhiteCell) {
      moveToneClass = "text-[#EFECE6] hover:bg-[#1B1A17]";
    } else {
      moveToneClass = "text-[#BDB7AD] hover:bg-[#1B1A17] hover:text-[#EFECE6]";
    }

    return (
      <button
        type="button"
        ref={isActive ? activeMoveRef : undefined}
        onClick={() => jumpToPly(ply.ply_number)}
        aria-current={isActive ? "step" : undefined}
        className={`relative w-full text-left px-1.5 py-1 rounded-[3px] font-semibold transition-colors flex items-baseline gap-0.5 min-w-0 ${moveToneClass}`}
      >
        {isCritical && (
          <span
            aria-hidden="true"
            title="Critical moment"
            className="absolute left-0 top-1 bottom-1 w-[2px] rounded-full bg-[#C89B54]/85"
          />
        )}
        <span className="truncate">{ply.san}</span>
        {clsMeta && clsMeta.symbol && (
          <span
            title={clsMeta.label}
            style={{ color: clsMeta.ink }}
            className="text-[11px] font-bold shrink-0 leading-none"
          >
            {clsMeta.symbol}
          </span>
        )}
      </button>
    );
  }

  function renderScoresheetBody() {
    if (detailError && !matchedDetail) {
      return (
        <div
          role="alert"
          className="mt-2 bg-[#1A1916] border border-[#5A2B2B] rounded-[4px] px-3 py-3 text-xs text-[#E39A9A] space-y-2"
        >
          <p className="leading-snug">{detailError}</p>
          <button
            type="button"
            onClick={onRetryDetail}
            className="inline-flex items-center gap-1.5 font-semibold text-[#EFECE6] hover:text-[#C89B54] transition-colors"
          >
            <RefreshCw className="w-3 h-3" aria-hidden="true" />
            <span>Retry</span>
          </button>
        </div>
      );
    }

    if (detailLoading && !matchedDetail) {
      return (
        <div className="divide-y divide-[#1C1A17] animate-pulse">
          {Array.from({ length: 8 }).map((_, idx) => (
            <div
              key={idx}
              className="grid grid-cols-[34px_1fr_1fr] items-center py-2 px-1 gap-1.5"
            >
              <div className="h-3 w-5 rounded-[2px] bg-[#22201C]" />
              <div className="h-3 w-12 rounded-[2px] bg-[#25231F]" />
              <div className="h-3 w-12 rounded-[2px] bg-[#22201C]" />
            </div>
          ))}
        </div>
      );
    }

    if (movePairRows.length === 0) {
      return (
        <div className="py-6 text-xs text-[#7D776E] text-center">
          No moves recorded for this game.
        </div>
      );
    }

    return (
      <div
        aria-label="Game scoresheet"
        className="divide-y divide-[#1C1A17] text-[13px]"
      >
        {movePairRows.map((row) => (
          <div
            key={row.moveNumber}
            className="grid grid-cols-[34px_1fr_1fr] items-center py-0.5 gap-1"
          >
            <span className="tabular text-xs text-[#68635B] pl-1 select-none">
              {row.moveNumber}.
            </span>
            {renderMoveCell(row.white, true)}
            {renderMoveCell(row.black, false)}
          </div>
        ))}
      </div>
    );
  }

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

      {/* Clean single game header */}
      <div className="shrink-0 px-5 sm:px-7 pt-4 sm:pt-5 pb-3.5 sm:pb-4 flex items-baseline justify-between gap-4">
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
          </div>
          <p className="mt-0.5 text-xs text-[#8E887E] tabular">{subtitle}</p>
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

      {/* Main stage body: Hero chessboard + EvalBar + side-by-side full-height scoresheet */}
      <div className="flex-1 min-h-0 px-4 sm:px-6 xl:px-8 pb-6 flex flex-col lg:flex-row items-center lg:items-start justify-start lg:justify-center gap-6 xl:gap-8 overflow-y-auto">
        {/* Hero Board Column */}
        <div className="w-full max-w-[508px] lg:flex-1 lg:max-w-[460px] xl:max-w-[548px] shrink-0 flex flex-col">
          {/* Opponent Player Bar (aligned flush with 8x8 board) */}
          <div className="pl-[30px] sm:pl-[32px] flex items-center justify-between gap-2 mb-2.5">
            <div className="flex items-center gap-2.5 min-w-0">
              <span
                aria-hidden="true"
                className={`w-3 h-3 rounded-[2px] shrink-0 ${
                  isPlayerWhite
                    ? "border border-[#524D45] bg-[#1E1C19]"
                    : "border border-[#9E988E] bg-[#EFECE6]"
                }`}
              />
              <span
                title={game.opponent_username}
                className="text-[14.5px] font-semibold text-[#EFECE6] truncate"
              >
                {game.opponent_username}
              </span>
              {game.opponent_rating !== null && (
                <span className="text-xs font-semibold text-[#8E887E] tabular shrink-0">
                  {game.opponent_rating}
                </span>
              )}
            </div>
            <span
              aria-label="Opponent remaining clock"
              className="text-[13.5px] font-bold tabular text-[#A8A298] bg-[#1A1916] border border-[#2B2823] px-2.5 py-0.5 rounded-[3px] shrink-0"
            >
              {formatClockSeconds(opponentClock)}
            </span>
          </div>

          {/* Slim Warm Study Room Evaluation Bar + 8x8 Isolated Hero Chessboard */}
          <div className="flex items-stretch gap-2 w-full">
            <EvalBar
              analyzed={hasEvaluationData}
              orientation={game.player_color}
              winProbWhite={evalWinProbWhite}
              evalCp={evalCp}
              evalMate={evalMate}
            />

            <div className="relative flex-1 min-w-0 aspect-square border border-[#342F28] overflow-hidden shadow-[0_12px_40px_rgba(0,0,0,0.45)]">
              <ChessBoard
                fen={fen}
                orientation={game.player_color}
                lastMove={lastMove}
                viewOnly
              />
              {detailLoading && !matchedDetail && (
                <div className="absolute inset-0 bg-[#121110]/35 flex items-center justify-center pointer-events-none">
                  <span className="px-2.5 py-1 rounded-[4px] bg-[#1A1916] border border-[#322E28] text-xs font-semibold text-[#EFECE6]">
                    Loading position…
                  </span>
                </div>
              )}
            </div>
          </div>

          {/* Your Player Bar (aligned flush with 8x8 board) */}
          <div className="pl-[30px] sm:pl-[32px] flex items-center justify-between gap-2 mt-2.5">
            <div className="flex items-center gap-2.5 min-w-0">
              <span
                aria-hidden="true"
                className={`w-3 h-3 rounded-[2px] shrink-0 ${
                  isPlayerWhite
                    ? "border border-[#9E988E] bg-[#EFECE6]"
                    : "border border-[#524D45] bg-[#1E1C19]"
                }`}
              />
              <span
                title={playerUsername}
                className="text-[14.5px] font-semibold text-[#EFECE6] truncate"
              >
                {playerUsername}
              </span>
              {game.player_rating !== null && (
                <span className="text-xs font-semibold text-[#8E887E] tabular shrink-0">
                  {game.player_rating}
                </span>
              )}
              <span className={`text-xs font-bold shrink-0 ${outcomeColor}`}>
                {formatResultLabel(game.player_result)}
              </span>
            </div>
            <span
              aria-label="Your remaining clock"
              className="text-[13.5px] font-bold tabular text-[#EFECE6] bg-[#1A1916] border border-[#342F28] px-2.5 py-0.5 rounded-[3px] shrink-0"
            >
              {formatClockSeconds(playerClock)}
            </span>
          </div>
        </div>

        {/* Full-Height Two-Column Proportional Scoresheet Column */}
        <div className="w-full max-w-[508px] lg:w-[260px] xl:w-[300px] shrink-0 flex flex-col lg:self-stretch lg:max-h-[584px] border-t lg:border-t-0 lg:border-l border-[#24211D] pt-5 lg:pt-0 lg:pl-6">
          {/* Scoresheet Header + Contextual Analysis Control */}
          <div className="flex items-center justify-between gap-2 pb-2.5 border-b border-[#24211D]">
            <div className="flex items-baseline gap-2 min-w-0">
              <span className="text-xs font-bold text-[#EFECE6] shrink-0">
                Scoresheet
              </span>
              <span className="text-[11px] text-[#7D776E] tabular truncate">
                {positionReadout}
              </span>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              {(analysisStatus === "pending" || analysisStatus === "failed") && (
                <AnalyzeGamePopover
                  triggerLabel={
                    analysisStatus === "failed" ? "Retry analysis" : "Analyze"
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
                      className="text-[11px] font-semibold text-[#9A948A] hover:text-[#EFECE6] transition-colors disabled:opacity-50 disabled:cursor-not-allowed whitespace-nowrap"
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
            </div>
          </div>

          {analysisActionError && (
            <div
              role="alert"
              className="mt-2 px-2.5 py-1.5 rounded-[3px] bg-[#281919] border border-[#5A2B2B] text-[11px] text-[#E39A9A] leading-snug"
            >
              {analysisActionError}
            </div>
          )}

          {/* Scrollable Two-Column Scoresheet */}
          <div
            ref={scoresheetScrollRef}
            className="flex-1 min-h-[160px] max-h-[300px] lg:max-h-none lg:min-h-0 overflow-y-auto py-1"
          >
            {renderScoresheetBody()}
          </div>

          {/* Failed analysis inline note */}
          {analysisStatus === "failed" && matchedDetail?.analysis_error && (
            <div
              role="alert"
              className="mt-1.5 px-2.5 py-2 rounded-[3px] bg-[#1A1916] border border-[#5A2B2B] text-[11.5px] text-[#E39A9A] space-y-1.5"
            >
              <p className="leading-snug">{matchedDetail.analysis_error}</p>
              <button
                type="button"
                disabled={analysisActionLoading}
                onClick={() => {
                  void onRequestAnalyze(game.id);
                }}
                className="inline-flex items-center gap-1.5 font-semibold text-[#EFECE6] hover:text-[#C89B54] transition-colors disabled:opacity-50"
              >
                <RefreshCw className="w-3 h-3" aria-hidden="true" />
                <span>Retry analysis</span>
              </button>
            </div>
          )}

          {/* Concise Best-Move Hint Strip (only on analyzed noteworthy error plies) */}
          {showBestMoveHint && hintMeta && (
            <div
              aria-label="Best move suggestion"
              className="mt-1 px-2.5 py-2 rounded-[3px] bg-[#171613] border border-[#272420] text-xs space-y-1"
            >
              <div className="flex items-center justify-between gap-2">
                <span
                  className="font-bold"
                  style={{ color: hintMeta.ink }}
                >
                  {hintMeta.label}
                </span>
                {hintWinLossPct !== null && (
                  <span className="text-[11px] text-[#8E887E] tabular">
                    −{hintWinLossPct}% win chance
                  </span>
                )}
              </div>
              {hintLine && (
                <p className="text-[12px] leading-snug text-[#D6D1C7] tabular">
                  <span className="text-[#7D776E] font-semibold">Better: </span>
                  <span className="font-semibold text-[#EFECE6]">
                    {hintLine}
                  </span>
                </p>
              )}
            </div>
          )}

          {/* Quiet Replay Controls Strip (|< < > >|) */}
          <div
            role="group"
            aria-label="Move replay controls"
            className="mt-2 pt-2 border-t border-[#24211D] grid grid-cols-4 gap-1.5"
          >
            <button
              type="button"
              aria-label="First position"
              title="First position (Home)"
              disabled={atStart}
              onClick={() => jumpToPly(0)}
              className="h-8 rounded-[3px] bg-[#191815] hover:bg-[#22201C] border border-[#2B2823] text-[#D6D1C7] hover:text-[#EFECE6] disabled:opacity-35 disabled:hover:bg-[#191815] disabled:cursor-not-allowed flex items-center justify-center transition-colors"
            >
              <ChevronsLeft className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
            <button
              type="button"
              aria-label="Previous move"
              title="Previous move (Left arrow)"
              disabled={atStart}
              onClick={() => jumpToPly(activePlyIndex - 1)}
              className="h-8 rounded-[3px] bg-[#191815] hover:bg-[#22201C] border border-[#2B2823] text-[#D6D1C7] hover:text-[#EFECE6] disabled:opacity-35 disabled:hover:bg-[#191815] disabled:cursor-not-allowed flex items-center justify-center transition-colors"
            >
              <ChevronLeft className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
            <button
              type="button"
              aria-label="Next move"
              title="Next move (Right arrow)"
              disabled={atEnd}
              onClick={() => jumpToPly(activePlyIndex + 1)}
              className="h-8 rounded-[3px] bg-[#191815] hover:bg-[#22201C] border border-[#2B2823] text-[#D6D1C7] hover:text-[#EFECE6] disabled:opacity-35 disabled:hover:bg-[#191815] disabled:cursor-not-allowed flex items-center justify-center transition-colors"
            >
              <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
            <button
              type="button"
              aria-label="Final position"
              title="Final position (End)"
              disabled={atEnd}
              onClick={() => jumpToPly(totalPlies)}
              className="h-8 rounded-[3px] bg-[#191815] hover:bg-[#22201C] border border-[#2B2823] text-[#D6D1C7] hover:text-[#EFECE6] disabled:opacity-35 disabled:hover:bg-[#191815] disabled:cursor-not-allowed flex items-center justify-center transition-colors"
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
        </div>
      </div>
    </section>
  );
}
