import type { ReactNode } from "react";
import {
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  RefreshCw,
  RotateCcw,
} from "lucide-react";
import type {
  GameListItem,
  LinkedAccountSummary,
  PlayerColor,
  PlayerResult,
} from "../api/types";
import {
  formatNumber,
  formatResultLabel,
  formatTermination,
  formatTimeClass,
  formatTimeControl,
  formatUtcDate,
  formatUtcTime,
} from "../utils/format";

interface GameLibraryProps {
  account: LinkedAccountSummary | null;
  games: GameListItem[];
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

const OUTCOME_STYLES: Record<PlayerResult, string> = {
  win: "bg-outcome-winBg text-outcome-winInk",
  loss: "bg-outcome-lossBg text-outcome-lossInk",
  draw: "bg-outcome-drawBg text-outcome-drawInk",
};

function ColorSwatch({ color }: { color: PlayerColor }) {
  const isWhite = color === "white";
  return (
    <span className="inline-flex items-center gap-1.5 text-sm text-ink-primary">
      <span
        aria-hidden="true"
        className={`inline-block w-3 h-3 rounded-[2px] shrink-0 ${
          isWhite
            ? "bg-surface border border-ink-muted"
            : "bg-ink-primary border border-ink-primary"
        }`}
      />
      <span>{isWhite ? "White" : "Black"}</span>
    </span>
  );
}

function OutcomeBadge({ result }: { result: PlayerResult }) {
  return (
    <span
      className={`inline-flex items-center rounded px-2 py-0.5 text-xs font-medium ${OUTCOME_STYLES[result]}`}
    >
      {formatResultLabel(result)}
    </span>
  );
}

function UnratedBadge() {
  return (
    <span className="inline-flex items-center rounded px-1.5 py-0.5 text-[11px] bg-subtle text-ink-muted border border-hairline">
      Unrated
    </span>
  );
}

function RatingLine({
  playerRating,
  opponentRating,
}: {
  playerRating: number | null;
  opponentRating: number | null;
}) {
  if (playerRating === null && opponentRating === null) {
    return <span className="text-xs text-ink-muted">Ratings unavailable</span>;
  }
  return (
    <span className="text-xs text-ink-muted tabular-nums">
      You {playerRating ?? "—"} vs. {opponentRating ?? "—"}
    </span>
  );
}

function OpeningLabel({
  ecoCode,
  openingName,
  compact = false,
}: {
  ecoCode: string | null;
  openingName: string | null;
  compact?: boolean;
}) {
  if (!ecoCode && !openingName) {
    return (
      <span className={compact ? undefined : "text-ink-muted"}>
        Unknown opening
      </span>
    );
  }

  const label = [ecoCode, openingName].filter(Boolean).join(" ");
  return (
    <div
      className={compact ? "truncate" : "text-ink-primary truncate"}
      title={compact ? undefined : label}
    >
      {ecoCode && (
        <span
          className={`font-medium tabular-nums mr-1.5 ${
            compact ? "text-ink-primary" : ""
          }`}
        >
          {ecoCode}
        </span>
      )}
      <span>{openingName || "Standard opening"}</span>
    </div>
  );
}

function ChessComGameLink({
  url,
  opponent,
  compact = false,
}: {
  url: string;
  opponent: string;
  compact?: boolean;
}) {
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={`Open game against ${opponent} on Chess.com`}
      title="View original game on Chess.com"
      className={`inline-flex items-center justify-center rounded text-ink-muted hover:text-accent-primary hover:bg-subtle transition-colors ${
        compact ? "w-7 h-7" : "w-8 h-8"
      }`}
    >
      <ExternalLink
        className={compact ? "w-3.5 h-3.5" : "w-4 h-4"}
        aria-hidden="true"
      />
    </a>
  );
}

function EmptyLedgerState({
  ariaLabel,
  title,
  description,
  action,
}: {
  ariaLabel: string;
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <section
      aria-label={ariaLabel}
      className="bg-surface border border-hairline rounded-md p-6 sm:p-10"
    >
      <div className="max-w-xl">
        <h2 className="font-serif text-xl font-medium text-ink-primary">
          {title}
        </h2>
        <p className="mt-2 text-sm text-ink-muted leading-relaxed">
          {description}
        </p>
        {action}
      </div>
    </section>
  );
}

export function GameLibrary({
  account,
  games,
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
  if (loading && games.length === 0) {
    return (
      <section
        aria-label="Loading games"
        className="bg-surface border border-hairline rounded-md overflow-hidden"
      >
        <div className="px-4 py-3 border-b border-hairline bg-subtle/60">
          <div className="h-4 w-40 rounded bg-hairline/70 animate-pulse" />
        </div>
        <div className="divide-y divide-hairline">
          {Array.from({ length: 6 }).map((_, idx) => (
            <div
              key={idx}
              className="px-4 py-3.5 flex items-center justify-between gap-4 animate-pulse"
            >
              <div className="space-y-1.5 flex-1">
                <div className="h-4 w-48 max-w-full rounded bg-subtle" />
                <div className="h-3.5 w-32 rounded bg-subtle" />
              </div>
              <div className="h-5 w-16 rounded bg-subtle" />
              <div className="hidden sm:block h-4 w-28 rounded bg-subtle" />
              <div className="hidden md:block h-4 w-12 rounded bg-subtle" />
            </div>
          ))}
        </div>
      </section>
    );
  }

  if (error) {
    return (
      <section
        role="alert"
        className="bg-surface border border-hairline rounded-md p-6 sm:p-8"
      >
        <div className="max-w-lg flex items-start gap-3">
          <AlertTriangle
            className="w-5 h-5 text-outcome-lossInk mt-0.5 shrink-0"
            aria-hidden="true"
          />
          <div>
            <h2 className="font-serif text-xl font-medium text-ink-primary">
              Unable to load Game Library
            </h2>
            <p className="mt-1.5 text-sm text-ink-muted leading-relaxed">
              {error}
            </p>
            <button
              type="button"
              onClick={onRetryLoad}
              className="mt-4 h-9 px-3.5 rounded border border-hairline bg-surface hover:bg-subtle text-sm font-medium text-ink-primary inline-flex items-center gap-2"
            >
              <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Try again</span>
            </button>
          </div>
        </div>
      </section>
    );
  }

  if (!account && total === 0) {
    return (
      <EmptyLedgerState
        ariaLabel="Empty Game Library"
        title="Your game ledger is empty"
        description="Connect your public Chess.com username above to import your standard chess history. Recent monthly archives download first so your latest games appear in the ledger right away."
      />
    );
  }

  if (total === 0 && activeFilterCount > 0) {
    return (
      <EmptyLedgerState
        ariaLabel="No matching games"
        title="No games match your current filters"
        description="Try widening your date range, clearing your search query, or resetting active filters to return to your full archive."
        action={
          <button
            type="button"
            onClick={onResetFilters}
            className="mt-4 h-9 px-3.5 rounded border border-hairline bg-surface hover:bg-subtle text-sm font-medium text-ink-primary inline-flex items-center gap-2"
          >
            <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Reset filters</span>
          </button>
        }
      />
    );
  }

  if (total === 0 && account) {
    return (
      <EmptyLedgerState
        ariaLabel="No imported games"
        title={
          isSyncing
            ? "Importing standard games from Chess.com"
            : `No standard chess games imported for ${account.display_username}`
        }
        description={
          isSyncing
            ? "Monthly archives are downloading newest to oldest. Imported games will appear in this ledger as soon as the first archive completes."
            : "This account currently has zero imported standard chess games. Non-standard variants such as Chess960 or Bughouse are intentionally skipped in v1."
        }
        action={
          !isSyncing ? (
            <button
              type="button"
              onClick={onSyncNow}
              className="mt-4 h-9 px-3.5 rounded bg-accent-primary hover:bg-accent-hover text-white text-sm font-medium inline-flex items-center gap-2"
            >
              <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Sync now</span>
            </button>
          ) : undefined
        }
      />
    );
  }

  const effectiveTotalPages = Math.max(1, totalPages);
  const clampedPage = Math.max(1, Math.min(page, effectiveTotalPages));
  const rangeStart = (clampedPage - 1) * pageSize + 1;
  const rangeEnd = Math.min(clampedPage * pageSize, total);
  const rangeSummary = `Showing ${formatNumber(rangeStart)}–${formatNumber(rangeEnd)} of ${formatNumber(total)} ${total === 1 ? "game" : "games"}`;

  return (
    <section
      aria-label="Game Library"
      className="bg-surface border border-hairline rounded-md overflow-hidden"
    >
      {/* Top ledger summary bar */}
      <div className="px-4 py-2.5 border-b border-hairline bg-subtle/50 flex flex-wrap items-center justify-between gap-2 text-xs text-ink-muted tabular-nums">
        <span>{rangeSummary}</span>
        {refreshing && (
          <span className="text-accent-primary">Updating ledger…</span>
        )}
      </div>

      {/* Desktop tabular ledger (>= 1024px) */}
      <div className="hidden lg:block">
        <table className="w-full border-collapse text-left">
          <thead>
            <tr className="border-b border-hairline bg-subtle/30 text-xs font-medium text-ink-muted">
              <th scope="col" className="py-2.5 pl-4 pr-3 font-medium">
                Date (UTC)
              </th>
              <th scope="col" className="py-2.5 px-3 font-medium">
                Opponent
              </th>
              <th scope="col" className="py-2.5 px-3 font-medium">
                Color
              </th>
              <th scope="col" className="py-2.5 px-3 font-medium">
                Result
              </th>
              <th scope="col" className="py-2.5 px-3 font-medium">
                Time
              </th>
              <th scope="col" className="py-2.5 px-3 font-medium">
                Opening
              </th>
              <th
                scope="col"
                className="py-2.5 px-3 font-medium text-right whitespace-nowrap"
              >
                Moves
              </th>
              <th scope="col" className="py-2.5 pl-2 pr-4 font-medium w-10">
                <span className="sr-only">Chess.com link</span>
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-hairline text-sm">
            {games.map((game) => (
              <tr
                key={game.id}
                className="hover:bg-canvas/70 transition-colors align-top"
              >
                <td className="py-3 pl-4 pr-3 whitespace-nowrap tabular-nums">
                  <div className="text-ink-primary font-medium">
                    {formatUtcDate(game.played_at)}
                  </div>
                  <div className="text-xs text-ink-muted mt-0.5">
                    {formatUtcTime(game.played_at)}
                  </div>
                </td>

                <td className="py-3 px-3 min-w-[160px] max-w-[210px]">
                  <div
                    className="font-medium text-ink-primary truncate"
                    title={game.opponent_username}
                  >
                    {game.opponent_username}
                  </div>
                  <div className="mt-0.5">
                    <RatingLine
                      playerRating={game.player_rating}
                      opponentRating={game.opponent_rating}
                    />
                  </div>
                </td>

                <td className="py-3 px-3 whitespace-nowrap">
                  <ColorSwatch color={game.player_color} />
                </td>

                <td className="py-3 px-3 whitespace-nowrap">
                  <OutcomeBadge result={game.player_result} />
                  <div className="text-xs text-ink-muted mt-1">
                    {formatTermination(game.termination)}
                  </div>
                </td>

                <td className="py-3 px-3 whitespace-nowrap">
                  <div className="flex items-center gap-1.5">
                    <span className="text-ink-primary">
                      {formatTimeClass(game.time_class)}
                    </span>
                    {!game.rated && <UnratedBadge />}
                  </div>
                  <div className="text-xs text-ink-muted tabular-nums mt-0.5">
                    {formatTimeControl(game.time_control)}
                  </div>
                </td>

                <td className="py-3 px-3 min-w-[180px] max-w-[260px]">
                  <OpeningLabel
                    ecoCode={game.eco_code}
                    openingName={game.opening_name}
                  />
                  {game.initial_fen && (
                    <div className="text-xs text-ink-muted mt-0.5">
                      Custom starting position
                    </div>
                  )}
                </td>

                <td className="py-3 px-3 text-right tabular-nums text-ink-primary whitespace-nowrap">
                  {formatNumber(game.move_count)}
                </td>

                <td className="py-3 pl-2 pr-4 text-right whitespace-nowrap">
                  <ChessComGameLink
                    url={game.external_url}
                    opponent={game.opponent_username}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Tablet & Mobile stacked ledger rows (< 1024px) */}
      <div className="lg:hidden divide-y divide-hairline">
        {games.map((game) => (
          <article key={game.id} className="p-4 space-y-2.5">
            <div className="flex items-start justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2 min-w-0">
                <OutcomeBadge result={game.player_result} />
                <span className="text-xs text-ink-muted">
                  {formatTermination(game.termination)}
                </span>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                <span className="text-xs text-ink-muted tabular-nums">
                  {formatUtcDate(game.played_at)}
                </span>
                <ChessComGameLink
                  url={game.external_url}
                  opponent={game.opponent_username}
                  compact
                />
              </div>
            </div>

            <div className="flex flex-col sm:flex-row sm:items-baseline sm:justify-between gap-1">
              <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 min-w-0">
                <ColorSwatch color={game.player_color} />
                <span className="text-sm font-medium text-ink-primary break-all">
                  vs. {game.opponent_username}
                </span>
              </div>
              <RatingLine
                playerRating={game.player_rating}
                opponentRating={game.opponent_rating}
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-xs text-ink-muted">
              <div className="flex flex-wrap items-center gap-2 min-w-0">
                <span className="text-ink-primary font-medium">
                  {formatTimeClass(game.time_class)}
                </span>
                <span className="tabular-nums">
                  {formatTimeControl(game.time_control)}
                </span>
                {!game.rated && <UnratedBadge />}
              </div>

              <span className="tabular-nums shrink-0">
                {formatNumber(game.move_count)}{" "}
                {game.move_count === 1 ? "move" : "moves"}
              </span>
            </div>

            <div className="text-xs text-ink-muted">
              <OpeningLabel
                ecoCode={game.eco_code}
                openingName={game.opening_name}
                compact
              />
            </div>
          </article>
        ))}
      </div>

      {/* Pagination footer */}
      <div className="border-t border-hairline px-4 py-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 bg-surface">
        <p className="text-xs text-ink-muted tabular-nums">{rangeSummary}</p>

        <div className="flex items-center justify-between sm:justify-end gap-2">
          <button
            type="button"
            onClick={() =>
              onPageChange(Math.max(1, Math.min(page - 1, effectiveTotalPages)))
            }
            disabled={page <= 1}
            className="h-8 px-2.5 rounded border border-hairline bg-surface hover:bg-subtle text-xs font-medium text-ink-primary inline-flex items-center gap-1 disabled:opacity-45 disabled:hover:bg-surface"
          >
            <ChevronLeft className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Previous</span>
          </button>

          <span className="text-xs text-ink-muted tabular-nums px-1.5">
            Page {formatNumber(clampedPage)} of {formatNumber(effectiveTotalPages)}
          </span>

          <button
            type="button"
            onClick={() => onPageChange(clampedPage + 1)}
            disabled={clampedPage >= effectiveTotalPages}
            className="h-8 px-2.5 rounded border border-hairline bg-surface hover:bg-subtle text-xs font-medium text-ink-primary inline-flex items-center gap-1 disabled:opacity-45 disabled:hover:bg-surface"
          >
            <span>Next</span>
            <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
          </button>
        </div>
      </div>
    </section>
  );
}
