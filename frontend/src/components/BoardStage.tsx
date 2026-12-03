import { RefreshCw, X } from "lucide-react";
import type { GameDetail, GameListItem } from "../api/types";
import {
  STANDARD_START_FEN,
  buildMovePairs,
  extractFinalClocks,
  extractFinalPosition,
  formatClockSeconds,
  formatMoveCount,
  formatResultLabel,
  formatTermination,
  formatTimeClass,
  formatTimeControl,
  formatUtcDate,
} from "../utils/format";
import { ChessBoard } from "./board/ChessBoard";

interface BoardStageProps {
  game: GameListItem | null;
  detail: GameDetail | null;
  detailLoading: boolean;
  detailError: string | null;
  onRetryDetail: () => void;
  onCloseSheet?: () => void;
  headingAs?: "h1" | "h2";
}

export function BoardStage({
  game,
  detail,
  detailLoading,
  detailError,
  onRetryDetail,
  onCloseSheet,
  headingAs = "h1",
}: BoardStageProps) {
  if (!game) {
    return (
      <div className="h-full bg-[#181714] flex flex-col items-center justify-center px-6 py-10 text-center">
        <p className="text-sm font-semibold text-[#918B81]">
          No game selected
        </p>
        <p className="mt-1 text-xs text-[#6B655D] max-w-[240px] leading-relaxed">
          Select a game from your archive to inspect its final position and
          scoresheet.
        </p>
      </div>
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
      ? "text-[#6BA583]"
      : game.player_result === "loss"
        ? "text-[#C86A6A]"
        : "text-[#918B81]";

  const openingTitle = game.opening_name || "Standard chess game";
  const metaParts = [
    `${formatTimeClass(game.time_class)} ${formatTimeControl(game.time_control)}`,
    !game.rated ? "Unrated" : null,
    formatUtcDate(game.played_at),
    formatTermination(game.termination),
  ].filter(Boolean);

  const HeadingTag = headingAs;

  return (
    <div className="h-full bg-[#181714] flex flex-col overflow-y-auto">
      {/* Opening Header */}
      <div className="px-5 py-3.5 border-b border-[#2C2924] flex items-start justify-between gap-3 shrink-0">
        <div className="min-w-0">
          <div className="flex items-baseline gap-2 min-w-0">
            {game.eco_code && (
              <span className="tabular text-xs font-bold text-[#C49A5C] shrink-0">
                {game.eco_code}
              </span>
            )}
            <HeadingTag
              title={openingTitle}
              className="study-display text-[15px] text-[#EAE6DF] truncate"
            >
              {openingTitle}
            </HeadingTag>
          </div>
          <div className="mt-0.5 text-xs text-[#918B81] tabular">
            {metaParts.join(" · ")}
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0 pt-0.5">
          {game.external_url && (
            <a
              href={game.external_url}
              target="_blank"
              rel="noopener noreferrer"
              className="text-xs font-semibold text-[#918B81] hover:text-[#EAE6DF] transition-colors whitespace-nowrap"
            >
              Chess.com ↗
            </a>
          )}
          {onCloseSheet && (
            <button
              type="button"
              onClick={onCloseSheet}
              aria-label="Close board preview"
              className="p-1 -mr-1 rounded-[3px] text-[#918B81] hover:text-[#EAE6DF] hover:bg-[#25231F] transition-colors"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          )}
        </div>
      </div>

      {/* Board Stage */}
      <div className="px-5 pt-4 pb-3 shrink-0">
        {/* Top player bar (Opponent) */}
        <div className="flex items-center justify-between gap-2 mb-2">
          <div className="flex items-center gap-2 min-w-0">
            <span
              aria-hidden="true"
              className={`w-2.5 h-2.5 rounded-[2px] shrink-0 ${
                isPlayerWhite
                  ? "border border-[#524D45] bg-[#1E1C19]"
                  : "border border-[#918B81] bg-[#EAE6DF]"
              }`}
            />
            <span
              title={game.opponent_username}
              className="text-[13.5px] font-semibold text-[#EAE6DF] truncate"
            >
              {game.opponent_username}
            </span>
            {game.opponent_rating !== null && (
              <span className="tabular text-xs font-semibold text-[#918B81] shrink-0">
                {game.opponent_rating}
              </span>
            )}
          </div>
          <span
            aria-label="Opponent final clock"
            className="tabular text-[13px] font-semibold text-[#918B81] bg-[#141311] border border-[#2C2924] px-2 py-0.5 rounded-[2px] shrink-0"
          >
            {formatClockSeconds(opponentClock)}
          </span>
        </div>

        {/* 8x8 Chessboard (strictly isolated ChessBoard wrapper) */}
        <div className="relative w-full aspect-square border border-[#353029] overflow-hidden">
          <ChessBoard
            fen={fen}
            orientation={game.player_color}
            lastMove={lastMove}
            viewOnly
          />
          {detailLoading && !matchedDetail && (
            <div className="absolute inset-0 bg-[#141311]/35 flex items-center justify-center pointer-events-none">
              <span className="px-2.5 py-1 rounded-[3px] bg-[#181714] border border-[#34302A] text-xs font-semibold text-[#EAE6DF]">
                Loading position…
              </span>
            </div>
          )}
        </div>

        {/* Bottom player bar (Linked user) */}
        <div className="flex items-center justify-between gap-2 mt-2">
          <div className="flex items-center gap-2 min-w-0">
            <span
              aria-hidden="true"
              className={`w-2.5 h-2.5 rounded-[2px] shrink-0 ${
                isPlayerWhite
                  ? "border border-[#918B81] bg-[#EAE6DF]"
                  : "border border-[#524D45] bg-[#1E1C19]"
              }`}
            />
            <span
              title={playerUsername}
              className="text-[13.5px] font-semibold text-[#EAE6DF] truncate"
            >
              {playerUsername}
            </span>
            {game.player_rating !== null && (
              <span className="tabular text-xs font-semibold text-[#918B81] shrink-0">
                {game.player_rating}
              </span>
            )}
            <span className={`text-xs font-bold shrink-0 ${outcomeColor}`}>
              {formatResultLabel(game.player_result)}
            </span>
          </div>
          <span
            aria-label="Your final clock"
            className="tabular text-[13px] font-semibold text-[#EAE6DF] bg-[#141311] border border-[#2C2924] px-2 py-0.5 rounded-[2px] shrink-0"
          >
            {formatClockSeconds(playerClock)}
          </span>
        </div>
      </div>

      {/* Two-column proportional chess scoresheet */}
      <div className="px-5 py-3 border-t border-[#26231F] flex-1 min-h-0 flex flex-col">
        <div className="flex items-center justify-between mb-2">
          <span className="text-xs font-semibold text-[#918B81]">
            Moves ·{" "}
            <span className="tabular text-[#EAE6DF]">
              {formatMoveCount(game.move_count)}
            </span>
          </span>
          <span className="text-xs text-[#6B655D]">Final position</span>
        </div>

        {detailError && !matchedDetail ? (
          <div
            role="alert"
            className="bg-[#141311] border border-[#5A2B2B] rounded-[3px] px-3 py-3 text-xs text-[#E39A9A] space-y-2"
          >
            <p className="leading-snug">{detailError}</p>
            <button
              type="button"
              onClick={onRetryDetail}
              className="inline-flex items-center gap-1.5 font-semibold text-[#EAE6DF] hover:text-[#C49A5C] transition-colors"
            >
              <RefreshCw className="w-3 h-3" aria-hidden="true" />
              <span>Retry</span>
            </button>
          </div>
        ) : detailLoading && !matchedDetail ? (
          <div className="bg-[#141311] border border-[#26231F] rounded-[3px] divide-y divide-[#1E1C19] animate-pulse">
            {Array.from({ length: 5 }).map((_, idx) => (
              <div
                key={idx}
                className="grid grid-cols-[40px_1fr_1fr] items-center px-3 py-1.5 gap-2"
              >
                <div className="h-3 w-5 rounded-[2px] bg-[#22201C]" />
                <div className="h-3 w-12 rounded-[2px] bg-[#25231F]" />
                <div className="h-3 w-12 rounded-[2px] bg-[#22201C]" />
              </div>
            ))}
          </div>
        ) : movePairs.length === 0 ? (
          <div className="bg-[#141311] border border-[#26231F] rounded-[3px] px-3 py-4 text-xs text-[#7C766D] text-center">
            No moves recorded for this game.
          </div>
        ) : (
          <div
            aria-label="Game scoresheet"
            className="bg-[#141311] border border-[#26231F] rounded-[3px] overflow-y-auto max-h-[172px] divide-y divide-[#1E1C19] text-[13px]"
          >
            {movePairs.map((pair) => (
              <div
                key={pair.moveNumber}
                className="grid grid-cols-[40px_1fr_1fr] items-center px-3 py-1 hover:bg-[#1B1A17]"
              >
                <span className="tabular text-xs text-[#6B655D]">
                  {pair.moveNumber}.
                </span>
                <span className="font-semibold text-[#EAE6DF]">
                  {pair.white ?? "…"}
                </span>
                <span className="font-semibold text-[#C8C2B8]">
                  {pair.black ?? "—"}
                </span>
              </div>
            ))}
          </div>
        )}

        <div className="mt-auto pt-4">
          <div className="border-t border-[#26231F] pt-3 flex items-center justify-between text-xs text-[#7C766D]">
            <span>Engine evaluation &amp; AI Coach</span>
            <span className="text-[#918B81]">Coming next</span>
          </div>
        </div>
      </div>
    </div>
  );
}
