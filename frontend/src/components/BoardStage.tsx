import { ArrowLeft, RefreshCw } from "lucide-react";
import type { GameDetail, GameListItem } from "../api/types";
import {
  STANDARD_START_FEN,
  buildMovePairs,
  extractFinalClocks,
  extractFinalPosition,
  formatClockSeconds,
  formatMoveCount,
  formatOutcomeSummary,
  formatResultLabel,
  formatTermination,
  formatTimeClass,
  formatTimeControl,
  formatLocalDate,
} from "../utils/format";
import { ChessBoard } from "./board/ChessBoard";

interface BoardStageProps {
  game: GameListItem | null;
  detail: GameDetail | null;
  detailLoading: boolean;
  detailError: string | null;
  onRetryDetail: () => void;
  onBackToList?: () => void;
  emptyReason?: "empty-archive" | "no-matches" | "unselected";
  className?: string;
}

export function BoardStage({
  game,
  detail,
  detailLoading,
  detailError,
  onRetryDetail,
  onBackToList,
  emptyReason = "unselected",
  className = "",
}: BoardStageProps) {
  if (!game) {
    const emptyHeading =
      emptyReason === "no-matches"
        ? "No games to display"
        : emptyReason === "empty-archive"
          ? "No games to display"
          : "Select a game";
    const emptyBody =
      emptyReason === "no-matches"
        ? "Clear or adjust your filters in the game list to view a board."
        : emptyReason === "empty-archive"
          ? "Once standard chess games are synced, the latest position and scoresheet will appear here."
          : "Choose a game from your archive to inspect its final position and scoresheet.";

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

  const matchedDetail = detail && detail.id === game.id ? detail : null;
  const { fen, lastMove } = matchedDetail
    ? extractFinalPosition(matchedDetail)
    : { fen: game.initial_fen || STANDARD_START_FEN, lastMove: undefined };

  const clocks = matchedDetail
    ? extractFinalClocks(matchedDetail)
    : { whiteClock: null, blackClock: null };

  const movePairs = matchedDetail ? buildMovePairs(matchedDetail.plies) : [];

  const isPlayerWhite = game.player_color === "white";
  const playerUsername = isPlayerWhite
    ? game.white_username
    : game.black_username;
  const playerClock = isPlayerWhite ? clocks.whiteClock : clocks.blackClock;
  const opponentClock = isPlayerWhite ? clocks.blackClock : clocks.whiteClock;

  const outcomeColor =
    game.player_result === "win"
      ? "text-[#68A27E]"
      : game.player_result === "loss"
        ? "text-[#CA6C6C]"
        : "text-[#8E887E]";

  const openingTitle = game.opening_name || "Standard chess";
  const speedPart = `${formatTimeClass(game.time_class)} ${formatTimeControl(game.time_control)}${!game.rated ? " · Unrated" : ""}`;
  const subtitle = [
    speedPart,
    formatLocalDate(game.played_at),
    formatTermination(game.termination),
    formatMoveCount(game.move_count),
  ].join(" · ");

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

      {/* Main stage body: Hero chessboard + side-by-side full-height scoresheet */}
      <div className="flex-1 min-h-0 px-4 sm:px-6 xl:px-8 pb-6 flex flex-col lg:flex-row items-center lg:items-start justify-start lg:justify-center gap-6 xl:gap-8 overflow-y-auto">
        {/* Hero Board Column */}
        <div className="w-full max-w-[480px] xl:max-w-[520px] shrink-0 flex flex-col">
          {/* Opponent Player Bar */}
          <div className="flex items-center justify-between gap-2 mb-2.5">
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
              aria-label="Opponent final clock"
              className="text-[13.5px] font-bold tabular text-[#A8A298] bg-[#1A1916] border border-[#2B2823] px-2.5 py-0.5 rounded-[3px] shrink-0"
            >
              {formatClockSeconds(opponentClock)}
            </span>
          </div>

          {/* 8x8 Isolated Hero Chessboard */}
          <div className="relative aspect-square w-full border border-[#342F28] overflow-hidden shadow-[0_12px_40px_rgba(0,0,0,0.45)]">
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

          {/* Your Player Bar */}
          <div className="flex items-center justify-between gap-2 mt-2.5">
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
              aria-label="Your final clock"
              className="text-[13.5px] font-bold tabular text-[#EFECE6] bg-[#1A1916] border border-[#342F28] px-2.5 py-0.5 rounded-[3px] shrink-0"
            >
              {formatClockSeconds(playerClock)}
            </span>
          </div>
        </div>

        {/* Full-Height Two-Column Proportional Scoresheet Column */}
        <div className="w-full max-w-[480px] lg:w-[248px] xl:w-[296px] shrink-0 flex flex-col lg:self-stretch lg:max-h-[584px] border-t lg:border-t-0 lg:border-l border-[#24211D] pt-5 lg:pt-0 lg:pl-6">
          <div className="flex items-center justify-between pb-2.5 border-b border-[#24211D]">
            <span className="text-xs font-bold text-[#EFECE6]">Scoresheet</span>
            <span className="text-xs text-[#7D776E]">Final position</span>
          </div>

          <div className="flex-1 min-h-[160px] lg:min-h-0 overflow-y-auto py-1">
            {detailError && !matchedDetail ? (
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
            ) : detailLoading && !matchedDetail ? (
              <div className="divide-y divide-[#1C1A17] animate-pulse">
                {Array.from({ length: 8 }).map((_, idx) => (
                  <div
                    key={idx}
                    className="grid grid-cols-[36px_1fr_1fr] items-center py-2 px-1.5 gap-2"
                  >
                    <div className="h-3 w-5 rounded-[2px] bg-[#22201C]" />
                    <div className="h-3 w-12 rounded-[2px] bg-[#25231F]" />
                    <div className="h-3 w-12 rounded-[2px] bg-[#22201C]" />
                  </div>
                ))}
              </div>
            ) : movePairs.length === 0 ? (
              <div className="py-6 text-xs text-[#7D776E] text-center">
                No moves recorded for this game.
              </div>
            ) : (
              <div
                aria-label="Game scoresheet"
                className="divide-y divide-[#1C1A17] text-[13.5px]"
              >
                {movePairs.map((pair) => (
                  <div
                    key={pair.moveNumber}
                    className="grid grid-cols-[36px_1fr_1fr] items-center py-1.5 px-1.5 hover:bg-[#191815] rounded-[3px]"
                  >
                    <span className="tabular text-xs text-[#68635B]">
                      {pair.moveNumber}.
                    </span>
                    <span className="font-semibold text-[#EFECE6]">
                      {pair.white ?? "…"}
                    </span>
                    <span className="font-semibold text-[#BDB7AD]">
                      {pair.black ?? ""}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="pt-3 border-t border-[#24211D] flex items-center justify-between gap-2 text-xs text-[#68635B]">
            <span className="truncate">{formatOutcomeSummary(game)}</span>
            <span className="tabular shrink-0">
              {formatMoveCount(game.move_count)}
            </span>
          </div>
        </div>
      </div>
    </section>
  );
}
