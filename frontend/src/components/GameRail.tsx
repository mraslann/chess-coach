import { memo, useEffect, useRef, useState } from "react";
import { AlertTriangle, RefreshCw, Upload, X } from "lucide-react";
import type {
  GameDrilldownDescriptor,
  GameFiltersState,
  GameListItem,
  LinkedAccountSummary,
  PlayerResult,
} from "../api/types";
import {
  formatNumber,
  formatPlatformLabel,
  formatShortLocalDate,
  formatTimeControl,
  isDateRangeInvalid,
} from "../utils/format";
import { FilterPopover } from "./FilterPopover";

interface GameRailProps {
  account: LinkedAccountSummary;
  games: GameListItem[];
  selectedGameId: number | null;
  onSelectGame: (game: GameListItem) => void;
  filters: GameFiltersState;
  activeDrilldown: GameDrilldownDescriptor | null;
  onClearDrilldown: () => void;
  onFiltersChange: (next: GameFiltersState) => void;
  onResetFilters: () => void;
  activeFilterCount: number;
  total: number;
  page: number;
  pageSize: number;
  totalPages: number;
  loading: boolean;
  refreshing: boolean;
  error: string | null;
  isSyncing: boolean;
  onPageChange: (nextPage: number) => void;
  onRetryLoad: () => void;
  onSyncNow: () => void;
  onOpenUploadPgn?: () => void;
  className?: string;
}

const OUTCOME_BAR: Record<PlayerResult, string> = {
  win: "bg-[#5D9674]",
  loss: "bg-[#BA5D5D]",
  draw: "bg-[#68635B]",
};

const OUTCOME_LETTER_COLOR: Record<PlayerResult, string> = {
  win: "text-[#68A27E]",
  loss: "text-[#CA6C6C]",
  draw: "text-[#8E887E]",
};

const OUTCOME_LETTER: Record<PlayerResult, string> = {
  win: "W",
  loss: "L",
  draw: "D",
};

export const GameRail = memo(function GameRail({
  account,
  games,
  selectedGameId,
  onSelectGame,
  filters,
  activeDrilldown,
  onClearDrilldown,
  onFiltersChange,
  onResetFilters,
  activeFilterCount,
  total,
  page,
  pageSize,
  totalPages,
  loading,
  refreshing,
  error,
  isSyncing,
  onPageChange,
  onRetryLoad,
  onSyncNow,
  onOpenUploadPgn,
  className = "",
}: GameRailProps) {
  const [searchInput, setSearchInput] = useState(filters.search);
  const [filterOpen, setFilterOpen] = useState(false);
  const selectedRowRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    setSearchInput(filters.search);
  }, [filters.search]);

  useEffect(() => {
    if (searchInput === filters.search) {
      return;
    }
    const timer = window.setTimeout(() => {
      onFiltersChange({ ...filters, search: searchInput });
    }, 250);
    return () => window.clearTimeout(timer);
  }, [searchInput, filters, onFiltersChange]);

  useEffect(() => {
    if (selectedGameId !== null && selectedRowRef.current) {
      selectedRowRef.current.scrollIntoView({ block: "nearest" });
    }
  }, [selectedGameId]);

  const dateInvalid = isDateRangeInvalid(filters.dateFrom, filters.dateTo);
  const effectiveTotalPages = Math.max(1, totalPages);
  const clampedPage = Math.max(1, Math.min(page, effectiveTotalPages));
  const rangeStart = total > 0 ? (clampedPage - 1) * pageSize + 1 : 0;
  const rangeEnd = total > 0 ? Math.min(clampedPage * pageSize, total) : 0;

  let paginationSummary = "0 games";
  if (total > 0) {
    paginationSummary = `${formatNumber(rangeStart)}–${formatNumber(rangeEnd)} of ${formatNumber(total)}`;
  } else if (activeFilterCount > 0) {
    paginationSummary = "0 matches";
  }

  function handleResetAll() {
    setSearchInput("");
    onResetFilters();
  }

  return (
    <aside
      aria-label="Game list"
      className={`w-full min-[900px]:w-[268px] xl:w-[316px] shrink-0 bg-[#151412] min-[900px]:border-r border-[#272420] flex flex-col min-h-0 ${className}`.trim()}
    >
      {/* Top 44px search + Filter popover trigger */}
      <div
        role="search"
        aria-label="Search and filter games"
        className="h-11 shrink-0 px-3 border-b border-[#24211D] flex items-center gap-2"
      >
        <svg
          width="13"
          height="13"
          viewBox="0 0 16 16"
          fill="none"
          stroke="#6F6A62"
          strokeWidth="1.6"
          className="shrink-0 pointer-events-none"
          aria-hidden="true"
        >
          <circle cx="7" cy="7" r="4.8" />
          <path d="M10.8 10.8L14 14" strokeLinecap="round" />
        </svg>

        <div className="relative flex-1 min-w-0 flex items-center">
          <input
            id="filter-search"
            type="text"
            aria-label="Search opening or opponent"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Search opening or opponent…"
            className="w-full h-7 bg-transparent text-[13px] text-[#EFECE6] placeholder-[#68635B] focus:outline-none pr-5"
          />
          {searchInput && (
            <button
              type="button"
              onClick={() => {
                setSearchInput("");
                onFiltersChange({ ...filters, search: "" });
              }}
              aria-label="Clear search"
              className="absolute right-0 p-0.5 text-[#8E887E] hover:text-[#EFECE6] rounded-[3px]"
            >
              <X className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
          )}
        </div>

        {onOpenUploadPgn && (
          <button
            type="button"
            onClick={onOpenUploadPgn}
            aria-label="Upload PGN games"
            title="Upload PGN / OTB games"
            className="h-7 px-1.5 rounded-[4px] text-[#9A948A] hover:text-[#EFECE6] hover:bg-[#22201C] transition-colors inline-flex items-center justify-center shrink-0 cursor-pointer"
          >
            <Upload className="w-3.5 h-3.5" aria-hidden="true" />
          </button>
        )}

        <FilterPopover
          filters={filters}
          hasActiveDrilldown={Boolean(activeDrilldown)}
          open={filterOpen}
          onOpenChange={setFilterOpen}
          onChange={onFiltersChange}
          onReset={handleResetAll}
        />
      </div>

      {/* Active Overview evidence drill-down banner (FR-014) */}
      {activeDrilldown && (
        <div
          role="status"
          aria-live="polite"
          className="shrink-0 px-3 py-2 border-b border-[#4A3A22] bg-[#211B13] flex items-center justify-between gap-2 text-xs text-[#E8C98F]"
        >
          <span className="leading-snug min-w-0">
            Showing {activeDrilldown.label}
          </span>
          <button
            type="button"
            onClick={onClearDrilldown}
            className="font-semibold text-[#EFECE6] hover:text-[#C89B54] shrink-0 transition-colors"
          >
            Clear
          </button>
        </div>
      )}

      {/* Inline date validation strip when Filter popover is closed */}
      {dateInvalid && !filterOpen && (
        <div
          role="alert"
          className="shrink-0 px-3 py-2 border-b border-[#2F2724] bg-[#181614] flex items-center justify-between gap-2 text-xs text-[#CA6C6C]"
        >
          <span className="leading-snug">
            Start date must be on or before end date.
          </span>
          <button
            type="button"
            onClick={() =>
              onFiltersChange({ ...filters, dateFrom: "", dateTo: "" })
            }
            className="font-semibold text-[#EFECE6] hover:text-[#C89B54] shrink-0"
          >
            Clear
          </button>
        </div>
      )}

      {/* Main scrollable list / honest states */}
      {loading && games.length === 0 ? (
        <div
          aria-label="Loading games"
          className="flex-1 overflow-y-auto divide-y divide-[#201E1A]"
        >
          {Array.from({ length: 8 }).map((_, idx) => (
            <div key={idx} className="pl-4 pr-3.5 py-3 animate-pulse">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 min-w-0">
                  <div className="h-3 w-3 rounded-[2px] bg-[#25231F]" />
                  <div className="h-3.5 w-28 rounded-[2px] bg-[#25231F]" />
                </div>
                <div className="h-3 w-10 rounded-[2px] bg-[#1F1E1A]" />
              </div>
              <div className="mt-2 pl-5 flex items-center justify-between gap-2">
                <div className="h-3 w-36 rounded-[2px] bg-[#1F1E1A]" />
                <div className="h-3 w-8 rounded-[2px] bg-[#1F1E1A]" />
              </div>
            </div>
          ))}
        </div>
      ) : error ? (
        <div
          role="alert"
          className="flex-1 flex flex-col items-center justify-center p-6 text-center"
        >
          <AlertTriangle
            className="w-5 h-5 text-[#CA6C6C] mb-2"
            aria-hidden="true"
          />
          <p className="text-sm font-semibold text-[#EFECE6]">
            Unable to load games
          </p>
          <p className="mt-1 text-xs text-[#8E887E] max-w-[230px] leading-relaxed">
            {error}
          </p>
          <button
            type="button"
            onClick={onRetryLoad}
            className="mt-3.5 h-7 px-3 rounded-[4px] bg-[#24211D] hover:bg-[#2E2A25] border border-[#322E28] text-xs font-semibold text-[#EFECE6] inline-flex items-center gap-1.5 transition-colors"
          >
            <RefreshCw className="w-3 h-3" aria-hidden="true" />
            <span>Try again</span>
          </button>
        </div>
      ) : total === 0 && activeFilterCount > 0 ? (
        <div className="flex-1 flex flex-col items-center justify-center p-6 text-center">
          <p className="text-sm font-semibold text-[#EFECE6]">
            No matching games
          </p>
          <p className="mt-1 text-xs text-[#7D776E]">
            Try clearing your search or filters.
          </p>
          <button
            type="button"
            onClick={handleResetAll}
            className="mt-3 h-7 px-3 rounded-[4px] bg-[#24211D] hover:bg-[#2E2A25] text-xs font-semibold text-[#EFECE6] transition-colors"
          >
            Reset
          </button>
        </div>
      ) : total === 0 ? (
        <div className="flex-1 flex flex-col items-center justify-center p-6 text-center">
          <p className="text-sm font-semibold text-[#EFECE6]">
            {isSyncing ? "Importing games…" : "No standard games yet"}
          </p>
          <p className="mt-1 text-xs text-[#7D776E] max-w-[230px] leading-relaxed">
            {isSyncing
              ? "Monthly archives are downloading newest first. Games will appear here as they finish."
              : `No standard chess games were imported for ${account.display_username}. Non-standard variants are skipped.`}
          </p>
          {!isSyncing && (
            <button
              type="button"
              onClick={onSyncNow}
              className="mt-3.5 h-7 px-3 rounded-[4px] bg-[#24211D] hover:bg-[#2E2A25] border border-[#322E28] text-xs font-semibold text-[#EFECE6] inline-flex items-center gap-1.5 transition-colors"
            >
              <RefreshCw className="w-3 h-3" aria-hidden="true" />
              <span>Sync games</span>
            </button>
          )}
        </div>
      ) : (
        <div className="flex-1 overflow-y-auto divide-y divide-[#201E1A] pb-20 min-[900px]:pb-0">
          {games.map((game) => {
            const selected = game.id === selectedGameId;
            const openingLabel =
              game.opening_name || game.eco_code || "Standard chess";

            return (
              <button
                key={game.id}
                ref={selected ? selectedRowRef : undefined}
                type="button"
                onClick={() => onSelectGame(game)}
                aria-current={selected ? "true" : undefined}
                className={`relative w-full text-left pl-4 pr-3.5 py-3 transition-colors ${
                  selected ? "bg-[#22201C]" : "hover:bg-[#1B1A17]"
                }`}
              >
                {/* Thin 2px left edge indicator */}
                <span
                  aria-hidden="true"
                  className={`absolute left-0 top-0 bottom-0 w-[2px] ${
                    selected
                      ? "bg-[#C89B54]"
                      : `${OUTCOME_BAR[game.player_result]} opacity-50`
                  }`}
                />

                {/* Line 1: W/L/D + player color indicator + opponent + short date */}
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span
                      className={`text-xs font-bold w-3 shrink-0 ${OUTCOME_LETTER_COLOR[game.player_result]}`}
                    >
                      {OUTCOME_LETTER[game.player_result]}
                    </span>
                    <span
                      aria-label={`Played as ${game.player_color}`}
                      title={`You played ${game.player_color === "white" ? "White" : "Black"}`}
                      className={`w-2.5 h-2.5 rounded-[2px] shrink-0 ${
                        game.player_color === "white"
                          ? "bg-[#EFECE6] border border-[#9E988E]"
                          : "bg-[#1A1815] border border-[#635E56]"
                      }`}
                    />
                    <span className="text-[13.5px] font-semibold text-[#EFECE6] truncate">
                      {game.opponent_username}
                    </span>
                  </div>
                  <span className="tabular text-xs text-[#736D65] shrink-0">
                    {formatShortLocalDate(game.played_at)}
                  </span>
                </div>

                {/* Line 2: opening (+ Source tag + Unrated) + accuracy % (when analyzed) + time control */}
                <div className="mt-1 pl-[18px] flex items-center justify-between gap-2 text-xs">
                  <span className="text-[#9A948A] truncate">
                    {openingLabel}
                    {game.platform !== "chesscom" && (
                      <span className="text-[#7D776E]">
                        {" "}
                        · {formatPlatformLabel(game.platform)}
                      </span>
                    )}
                    {!game.rated && (
                      <span className="text-[#68635B]"> · Unrated</span>
                    )}
                  </span>
                  <span className="tabular text-[#736D65] shrink-0 flex items-center gap-2">
                    {game.analysis_status === "analyzed" &&
                    game.player_accuracy !== null &&
                    game.player_accuracy !== undefined ? (
                      <span
                        title={`Stockfish accuracy: ${game.player_accuracy.toFixed(1)}%`}
                        className={
                          game.player_accuracy >= 85
                            ? "text-[#68A27E]"
                            : game.player_accuracy < 75
                              ? "text-[#CA6C6C]"
                              : "text-[#C89B54]"
                        }
                      >
                        {Math.round(game.player_accuracy)}%
                      </span>
                    ) : game.analysis_status === "queued" ||
                      game.analysis_status === "running" ? (
                      <span
                        title="Stockfish analysis in progress"
                        className="w-1.5 h-1.5 rounded-full bg-[#C89B54]/80 inline-block"
                      />
                    ) : null}
                    <span>{formatTimeControl(game.time_control)}</span>
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      )}

      {/* Flush bottom pagination bar (respects iOS safe-area inset on phones) */}
      <div className="min-h-[44px] min-[900px]:min-h-0 min-[900px]:h-10 shrink-0 px-3.5 pb-[env(safe-area-inset-bottom,0px)] min-[900px]:pb-0 border-t border-[#24211D] bg-[#151412] flex items-center justify-between gap-2 text-xs text-[#7D776E] tabular">
        <div className="flex items-center gap-2 min-w-0">
          <span className="truncate">{paginationSummary}</span>
          {refreshing && (
            <span className="text-[#C89B54] shrink-0">Updating…</span>
          )}
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            disabled={clampedPage <= 1 || total === 0}
            onClick={() => onPageChange(Math.max(1, clampedPage - 1))}
            className="px-2.5 py-1.5 min-[900px]:px-2 min-[900px]:py-0.5 rounded-[3px] font-semibold text-[#EFECE6] hover:bg-[#22201C] disabled:text-[#4E4A44] disabled:hover:bg-transparent disabled:cursor-not-allowed transition-colors"
          >
            Prev
          </button>
          <button
            type="button"
            disabled={clampedPage >= effectiveTotalPages || total === 0}
            onClick={() =>
              onPageChange(Math.min(effectiveTotalPages, clampedPage + 1))
            }
            className="px-2.5 py-1.5 min-[900px]:px-2 min-[900px]:py-0.5 rounded-[3px] font-semibold text-[#EFECE6] hover:bg-[#22201C] disabled:text-[#4E4A44] disabled:hover:bg-transparent disabled:cursor-not-allowed transition-colors"
          >
            Next
          </button>
        </div>
      </div>
    </aside>
  );
});
