import { useEffect, useRef } from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";
import type {
  GameListItem,
  LinkedAccountSummary,
  PlayerResult,
} from "../api/types";
import {
  formatNumber,
  formatShortDateUtc,
  formatTermination,
  formatTimeClass,
  formatTimeControl,
} from "../utils/format";

interface GameLibraryProps {
  account: LinkedAccountSummary;
  games: GameListItem[];
  selectedGameId: number | null;
  onSelectGame: (game: GameListItem) => void;
  total: number;
  page: number;
  pageSize: number;
  totalPages: number;
  loading: boolean;
  refreshing: boolean;
  error: string | null;
  activeFilterCount: number;
  isSyncing: boolean;
  onPageChange: (nextPage: number) => void;
  onResetFilters: () => void;
  onRetryLoad: () => void;
  onSyncNow: () => void;
}

const OUTCOME_BAR: Record<PlayerResult, string> = {
  win: "bg-[#5D9674]",
  loss: "bg-[#B85B5B]",
  draw: "bg-[#6B655D]",
};

const OUTCOME_LETTER_COLOR: Record<PlayerResult, string> = {
  win: "text-[#6BA583]",
  loss: "text-[#C86A6A]",
  draw: "text-[#918B81]",
};

const OUTCOME_LETTER: Record<PlayerResult, string> = {
  win: "W",
  loss: "L",
  draw: "D",
};

const ROW_GRID =
  "grid grid-cols-[22px_minmax(0,1fr)_64px] sm:grid-cols-[24px_minmax(120px,1.1fr)_minmax(140px,1.4fr)_68px] xl:grid-cols-[26px_minmax(140px,1.15fr)_minmax(170px,1.5fr)_74px_52px_68px] items-center gap-3";

export function GameLibrary({
  account,
  games,
  selectedGameId,
  onSelectGame,
  total,
  page,
  pageSize,
  totalPages,
  loading,
  refreshing,
  error,
  activeFilterCount,
  isSyncing,
  onPageChange,
  onResetFilters,
  onRetryLoad,
  onSyncNow,
}: GameLibraryProps) {
  const selectedRowRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    if (selectedGameId !== null && selectedRowRef.current) {
      selectedRowRef.current.scrollIntoView({ block: "nearest" });
    }
  }, [selectedGameId]);

  const effectiveTotalPages = Math.max(1, totalPages);
  const clampedPage = Math.max(1, Math.min(page, effectiveTotalPages));
  const rangeStart = total > 0 ? (clampedPage - 1) * pageSize + 1 : 0;
  const rangeEnd = total > 0 ? Math.min(clampedPage * pageSize, total) : 0;

  let paginationSummary = "0 games";
  if (total > 0) {
    paginationSummary = `${formatNumber(rangeStart)}–${formatNumber(rangeEnd)} of ${formatNumber(total)} ${total === 1 ? "game" : "games"}`;
  } else if (activeFilterCount > 0) {
    paginationSummary = "0 matching games";
  }

  return (
    <div className="flex-1 min-h-0 flex flex-col">
      {/* Column Header */}
      <div
        className={`h-8 shrink-0 px-4 border-b border-[#23211D] bg-[#161512] ${ROW_GRID} text-xs font-semibold text-[#6B655D]`}
      >
        <span />
        <span>Opponent</span>
        <span className="hidden sm:block">Opening</span>
        <span className="text-right">Speed</span>
        <span className="hidden xl:block text-right">Moves</span>
        <span className="hidden xl:block text-right">Date</span>
      </div>

      {/* Main Scrollable Region */}
      {loading && games.length === 0 ? (
        <div
          aria-label="Loading games"
          className="flex-1 overflow-y-auto divide-y divide-[#22201C]"
        >
          {Array.from({ length: 8 }).map((_, idx) => (
            <div
              key={idx}
              className={`px-4 py-3 ${ROW_GRID} animate-pulse`}
            >
              <div className="h-3.5 w-3.5 rounded-[2px] bg-[#25231F]" />
              <div className="space-y-1.5">
                <div className="h-3.5 w-28 max-w-full rounded-[2px] bg-[#25231F]" />
                <div className="h-3 w-20 rounded-[2px] bg-[#1F1E1A]" />
              </div>
              <div className="hidden sm:block space-y-1.5">
                <div className="h-3.5 w-40 max-w-full rounded-[2px] bg-[#25231F]" />
                <div className="h-3 w-20 rounded-[2px] bg-[#1F1E1A]" />
              </div>
              <div className="space-y-1.5 flex flex-col items-end">
                <div className="h-3.5 w-10 rounded-[2px] bg-[#25231F]" />
                <div className="h-3 w-8 rounded-[2px] bg-[#1F1E1A]" />
              </div>
              <div className="hidden xl:flex justify-end">
                <div className="h-3 w-6 rounded-[2px] bg-[#1F1E1A]" />
              </div>
              <div className="hidden xl:flex justify-end">
                <div className="h-3 w-10 rounded-[2px] bg-[#1F1E1A]" />
              </div>
            </div>
          ))}
        </div>
      ) : error ? (
        <div
          role="alert"
          className="flex-1 flex flex-col items-center justify-center p-8 text-center"
        >
          <AlertTriangle
            className="w-5 h-5 text-[#C86A6A] mb-2.5"
            aria-hidden="true"
          />
          <h1 className="study-display text-base text-[#EAE6DF]">
            Unable to load games
          </h1>
          <p className="mt-1 text-xs text-[#918B81] max-w-sm leading-relaxed">
            {error}
          </p>
          <button
            type="button"
            onClick={onRetryLoad}
            className="mt-4 h-8 px-3 rounded-[3px] bg-[#25231F] hover:bg-[#2E2B26] border border-[#35312B] text-xs font-semibold text-[#EAE6DF] inline-flex items-center gap-1.5 transition-colors"
          >
            <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Try again</span>
          </button>
        </div>
      ) : total === 0 && activeFilterCount > 0 ? (
        <div className="flex-1 flex flex-col items-center justify-center p-8 text-center">
          <h1 className="study-display text-base text-[#EAE6DF]">
            No games match these filters
          </h1>
          <p className="mt-1 text-xs text-[#7C766D] max-w-sm leading-relaxed">
            Adjust your search terms, date range, or clear active filters to
            return to your full archive.
          </p>
          <button
            type="button"
            onClick={onResetFilters}
            className="mt-4 h-8 px-3 rounded-[3px] bg-[#25231F] hover:bg-[#2E2B26] border border-[#35312B] text-xs font-semibold text-[#EAE6DF] transition-colors"
          >
            Reset filters
          </button>
        </div>
      ) : total === 0 ? (
        <div className="flex-1 flex flex-col items-center justify-center p-8 text-center">
          <h1 className="study-display text-base text-[#EAE6DF]">
            {isSyncing
              ? "Importing standard games from Chess.com"
              : `No standard chess games imported for ${account.display_username}`}
          </h1>
          <p className="mt-1.5 text-xs text-[#7C766D] max-w-sm leading-relaxed">
            {isSyncing
              ? "Monthly archives are downloading newest to oldest. Your latest games will appear here as soon as the first archive finishes."
              : "This account currently has zero imported standard chess games. Non-standard variants such as Chess960 or Bughouse are skipped."}
          </p>
          {!isSyncing && (
            <button
              type="button"
              onClick={onSyncNow}
              className="mt-4 h-8 px-3.5 rounded-[3px] bg-[#25231F] hover:bg-[#2E2B26] border border-[#35312B] text-xs font-semibold text-[#EAE6DF] inline-flex items-center gap-1.5 transition-colors"
            >
              <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Sync games</span>
            </button>
          )}
        </div>
      ) : (
        <div
          aria-label="Game list"
          className="flex-1 overflow-y-auto divide-y divide-[#22201C]"
        >
          {games.map((game) => {
            const selected = game.id === selectedGameId;
            const isWhite = game.player_color === "white";
            const termination = formatTermination(game.termination);
            const openingTitle = game.opening_name || "Standard opening";
            const ratingsText =
              game.player_rating !== null || game.opponent_rating !== null
                ? `${game.player_rating ?? "—"} vs ${game.opponent_rating ?? "—"}`
                : "Ratings unavailable";

            return (
              <button
                key={game.id}
                ref={selected ? selectedRowRef : undefined}
                type="button"
                onClick={() => onSelectGame(game)}
                aria-pressed={selected}
                className={`relative w-full text-left px-4 py-3 ${ROW_GRID} transition-colors ${
                  selected ? "bg-[#22201C]" : "hover:bg-[#1A1916]"
                }`}
              >
                {/* Thin 2px left edge indicator */}
                <span
                  aria-hidden="true"
                  className={`absolute left-0 top-0 bottom-0 w-[2px] ${
                    selected
                      ? "bg-[#C49A5C]"
                      : `${OUTCOME_BAR[game.player_result]} opacity-60`
                  }`}
                />

                {/* Bold W / L / D */}
                <span
                  className={`tabular text-xs font-bold ${OUTCOME_LETTER_COLOR[game.player_result]}`}
                >
                  {OUTCOME_LETTER[game.player_result]}
                </span>

                {/* Opponent & ratings (+ compact opening on mobile < sm) */}
                <div className="min-w-0">
                  <div className="flex items-center gap-2 min-w-0">
                    <span
                      title={isWhite ? "Played White" : "Played Black"}
                      className={`w-2 h-2 rounded-[1px] inline-block shrink-0 ${
                        isWhite
                          ? "bg-[#EAE6DF] border border-[#918B81]"
                          : "bg-[#1E1C19] border border-[#6B655D]"
                      }`}
                    />
                    <span className="text-[13.5px] font-semibold text-[#EAE6DF] truncate">
                      {game.opponent_username}
                    </span>
                  </div>
                  <div className="mt-0.5 tabular text-xs text-[#7C766D] truncate">
                    {ratingsText}
                    <span className="sm:hidden"> · {termination}</span>
                  </div>
                  <div className="mt-0.5 sm:hidden text-xs text-[#B5AFA5] truncate">
                    {game.eco_code && (
                      <span className="tabular font-semibold text-[#918B81] mr-1">
                        {game.eco_code}
                      </span>
                    )}
                    {openingTitle}
                  </div>
                </div>

                {/* Opening & termination (sm+) */}
                <div className="hidden sm:block min-w-0">
                  <div className="text-[13.5px] text-[#D8D3C9] truncate">
                    {game.eco_code && (
                      <span className="tabular text-xs font-semibold text-[#918B81] mr-1.5">
                        {game.eco_code}
                      </span>
                    )}
                    <span>{openingTitle}</span>
                  </div>
                  <div className="mt-0.5 text-xs text-[#7C766D] truncate">
                    {termination}
                    {!game.rated && " · Unrated"}
                    {game.initial_fen && " · Custom start"}
                  </div>
                </div>

                {/* Speed */}
                <div className="text-right shrink-0">
                  <div className="tabular text-xs font-semibold text-[#D8D3C9]">
                    {formatTimeControl(game.time_control)}
                  </div>
                  <div className="text-xs text-[#6B655D]">
                    {formatTimeClass(game.time_class)}
                  </div>
                </div>

                {/* Moves (xl+) */}
                <div className="hidden xl:block text-right tabular text-xs text-[#918B81]">
                  {formatNumber(game.move_count)}
                </div>

                {/* Short UTC date (xl+) */}
                <div className="hidden xl:block text-right tabular text-xs text-[#7C766D]">
                  {formatShortDateUtc(game.played_at)}
                </div>
              </button>
            );
          })}
        </div>
      )}

      {/* Flush bottom pagination bar */}
      <div className="h-10 shrink-0 px-4 border-t border-[#2C2924] bg-[#161512] flex items-center justify-between gap-2 text-xs text-[#918B81]">
        <div className="flex items-center gap-2 min-w-0">
          <span className="tabular truncate">{paginationSummary}</span>
          {refreshing && (
            <span className="text-[#C49A5C] shrink-0">Updating…</span>
          )}
        </div>

        <div className="flex items-center gap-3 shrink-0">
          <span className="text-[#5B564F] hidden lg:inline">
            Use ↑ ↓ keys
          </span>
          <div className="flex items-center gap-1">
            {effectiveTotalPages > 1 && total > 0 && (
              <span className="tabular text-[#6B655D] mr-1 hidden sm:inline">
                {formatNumber(clampedPage)} / {formatNumber(effectiveTotalPages)}
              </span>
            )}
            <button
              type="button"
              disabled={clampedPage <= 1 || total === 0}
              onClick={() => onPageChange(Math.max(1, clampedPage - 1))}
              className="px-2 py-1 rounded-[3px] font-semibold text-[#EAE6DF] hover:bg-[#25231F] disabled:text-[#5B564F] disabled:hover:bg-transparent disabled:cursor-not-allowed transition-colors"
            >
              Prev
            </button>
            <button
              type="button"
              disabled={clampedPage >= effectiveTotalPages || total === 0}
              onClick={() =>
                onPageChange(Math.min(effectiveTotalPages, clampedPage + 1))
              }
              className="px-2 py-1 rounded-[3px] font-semibold text-[#EAE6DF] hover:bg-[#25231F] disabled:text-[#5B564F] disabled:hover:bg-transparent disabled:cursor-not-allowed transition-colors"
            >
              Next
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
