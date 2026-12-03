import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, RefreshCw, X } from "lucide-react";
import {
  connectChessCom,
  getAccounts,
  getErrorMessage,
  getGameDetail,
  getGames,
  getHealth,
  getLatestSyncRun,
  isAbortError,
  triggerSync,
  unlinkAccount,
} from "./api/client";
import {
  EMPTY_GAME_FILTERS,
  type GameDetail,
  type GameFiltersState,
  type GameListItem,
  type HealthResponse,
  type LinkedAccountSummary,
  type PaginatedGamesResponse,
  type SyncMode,
  type SyncRun,
} from "./api/types";
import { BoardStage } from "./components/BoardStage";
import { GameRail } from "./components/GameRail";
import { OnboardingView } from "./components/OnboardingView";
import { TopStudioBar } from "./components/TopStudioBar";
import { UnlinkAccountDialog } from "./components/UnlinkAccountDialog";
import {
  countActiveFilters,
  isDateRangeInvalid,
  isSyncStatusActive,
} from "./utils/format";

const PAGE_SIZE = 25;
const SYNC_POLL_INTERVAL_MS = 1200;

export function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);

  const [account, setAccount] = useState<LinkedAccountSummary | null>(null);
  const [accountLoading, setAccountLoading] = useState(true);
  const [latestSync, setLatestSync] = useState<SyncRun | null>(null);
  const [syncError, setSyncError] = useState<string | null>(null);
  const [dismissedSyncRunId, setDismissedSyncRunId] = useState<number | null>(
    null
  );

  const [filters, setFilters] = useState<GameFiltersState>(EMPTY_GAME_FILTERS);
  const [page, setPage] = useState(1);

  const [gamesData, setGamesData] = useState<PaginatedGamesResponse | null>(
    null
  );
  const [gamesLoading, setGamesLoading] = useState(true);
  const [gamesRefreshing, setGamesRefreshing] = useState(false);
  const [gamesError, setGamesError] = useState<string | null>(null);
  const [gamesRefreshNonce, setGamesRefreshNonce] = useState(0);

  const [selectedGameId, setSelectedGameId] = useState<number | null>(null);
  const [selectedDetail, setSelectedDetail] = useState<GameDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [detailRetryNonce, setDetailRetryNonce] = useState(0);

  const [railOpen, setRailOpen] = useState(true);
  const [mobileView, setMobileView] = useState<"list" | "board">("list");
  const [isDesktop, setIsDesktop] = useState(() =>
    typeof window !== "undefined" && window.matchMedia
      ? window.matchMedia("(min-width: 900px)").matches
      : true
  );
  const [unlinkOpen, setUnlinkOpen] = useState(false);

  const hasLoadedGamesRef = useRef(false);
  const detailCacheRef = useRef<Map<number, GameDetail>>(new Map());
  const lastSyncProgressRef = useRef<{
    id: number;
    imported: number;
    processed: number;
  } | null>(null);

  const fetchHealth = useCallback(async (signal?: AbortSignal) => {
    try {
      const data = await getHealth(signal);
      setHealth(data);
      setHealthError(null);
    } catch (err) {
      if (isAbortError(err)) return;
      setHealthError(getErrorMessage(err, "Health check failed."));
    }
  }, []);

  const refreshAccounts = useCallback(async (signal?: AbortSignal) => {
    try {
      const accounts = await getAccounts(signal);
      const primary = accounts[0] ?? null;
      setAccount(primary);
      setLatestSync(primary?.latest_sync_run ?? null);
    } catch (err) {
      if (isAbortError(err)) return;
    } finally {
      setAccountLoading(false);
    }
  }, []);

  // Initial health & accounts boot
  useEffect(() => {
    const controller = new AbortController();
    void fetchHealth(controller.signal);
    void refreshAccounts(controller.signal);
    return () => controller.abort();
  }, [fetchHealth, refreshAccounts]);

  // Track 900px studio breakpoint cleanly
  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mq = window.matchMedia("(min-width: 900px)");
    setIsDesktop(mq.matches);
    const handleChange = (event: MediaQueryListEvent) => {
      setIsDesktop(event.matches);
      if (event.matches) {
        setMobileView("list");
      }
    };
    mq.addEventListener("change", handleChange);
    return () => mq.removeEventListener("change", handleChange);
  }, []);

  const accountId = account?.id ?? null;
  const isSyncing = Boolean(
    account && (account.active_sync || isSyncStatusActive(latestSync?.status))
  );

  // Live sync progress polling (every 1.2s while queued/running)
  useEffect(() => {
    if (accountId === null || !isSyncing) {
      return;
    }

    const activeAccountId = accountId;
    let cancelled = false;
    let timeoutId: number | undefined;

    async function poll() {
      try {
        const run = await getLatestSyncRun(activeAccountId);
        if (cancelled) return;

        setLatestSync(run);

        if (run) {
          const prev = lastSyncProgressRef.current;
          const progressChanged =
            !prev ||
            prev.id !== run.id ||
            prev.imported !== run.games_imported ||
            prev.processed !== run.archives_processed;

          if (progressChanged) {
            lastSyncProgressRef.current = {
              id: run.id,
              imported: run.games_imported,
              processed: run.archives_processed,
            };
            if (run.games_imported > 0 || run.archives_processed > 0) {
              setGamesRefreshNonce((n) => n + 1);
            }
          }

          if (!isSyncStatusActive(run.status)) {
            detailCacheRef.current.clear();
            await refreshAccounts();
            setGamesRefreshNonce((n) => n + 1);
            return;
          }
        }
      } catch {
        // Keep polling gracefully on transient hiccups.
      }

      if (!cancelled) {
        timeoutId = window.setTimeout(() => {
          void poll();
        }, SYNC_POLL_INTERVAL_MS);
      }
    }

    timeoutId = window.setTimeout(() => {
      void poll();
    }, SYNC_POLL_INTERVAL_MS);

    return () => {
      cancelled = true;
      if (timeoutId !== undefined) {
        window.clearTimeout(timeoutId);
      }
    };
  }, [accountId, isSyncing, refreshAccounts]);

  const dateRangeInvalid = isDateRangeInvalid(filters.dateFrom, filters.dateTo);

  // Fetch games whenever filters, page, account, or refresh nonce change
  useEffect(() => {
    if (dateRangeInvalid) {
      setGamesLoading(false);
      setGamesRefreshing(false);
      return;
    }

    const controller = new AbortController();
    if (!hasLoadedGamesRef.current) {
      setGamesLoading(true);
    } else {
      setGamesRefreshing(true);
    }
    setGamesError(null);

    getGames({
      filters,
      page,
      pageSize: PAGE_SIZE,
      signal: controller.signal,
    })
      .then((response) => {
        hasLoadedGamesRef.current = true;
        setGamesData(response);
        setGamesError(null);
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        setGamesError(getErrorMessage(err, "Unable to load games."));
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setGamesLoading(false);
          setGamesRefreshing(false);
        }
      });

    return () => controller.abort();
  }, [filters, page, gamesRefreshNonce, accountId, dateRangeInvalid]);

  const games = useMemo(() => gamesData?.items ?? [], [gamesData]);

  // Auto-select first game on current page whenever games list changes
  useEffect(() => {
    if (!account || games.length === 0) {
      setSelectedGameId(null);
      return;
    }
    setSelectedGameId((current) => {
      if (current !== null && games.some((g) => g.id === current)) {
        return current;
      }
      return games[0].id;
    });
  }, [account, games]);

  const selectedGame = useMemo(
    () => games.find((g) => g.id === selectedGameId) ?? null,
    [games, selectedGameId]
  );

  // Fetch canonical game detail for selectedGameId with in-memory cache + AbortController
  useEffect(() => {
    if (selectedGameId === null) {
      setSelectedDetail(null);
      setDetailLoading(false);
      setDetailError(null);
      return;
    }

    const cached = detailCacheRef.current.get(selectedGameId);
    if (cached) {
      setSelectedDetail(cached);
      setDetailLoading(false);
      setDetailError(null);
      return;
    }

    const controller = new AbortController();
    setDetailLoading(true);
    setDetailError(null);

    getGameDetail(selectedGameId, controller.signal)
      .then((detail) => {
        detailCacheRef.current.set(detail.id, detail);
        setSelectedDetail(detail);
        setDetailError(null);
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        setDetailError(getErrorMessage(err, "Unable to load game details."));
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setDetailLoading(false);
        }
      });

    return () => controller.abort();
  }, [selectedGameId, detailRetryNonce]);

  // Global keyboard shortcuts: L toggles Focus Mode; ArrowUp/ArrowDown step games
  useEffect(() => {
    if (!account || unlinkOpen) {
      return;
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.altKey || event.ctrlKey || event.metaKey) {
        return;
      }

      const activeEl = document.activeElement as HTMLElement | null;
      if (activeEl) {
        const tag = activeEl.tagName;
        if (
          tag === "INPUT" ||
          tag === "SELECT" ||
          tag === "TEXTAREA" ||
          activeEl.isContentEditable
        ) {
          return;
        }
      }

      if (event.key === "l" || event.key === "L") {
        event.preventDefault();
        setRailOpen((prev) => !prev);
        return;
      }

      if (
        (event.key !== "ArrowDown" && event.key !== "ArrowUp") ||
        event.shiftKey ||
        games.length === 0
      ) {
        return;
      }

      const currentIdx = games.findIndex((g) => g.id === selectedGameId);
      if (event.key === "ArrowDown") {
        const nextIdx =
          currentIdx < 0 ? 0 : Math.min(games.length - 1, currentIdx + 1);
        if (nextIdx !== currentIdx) {
          event.preventDefault();
          setSelectedGameId(games[nextIdx].id);
        }
      } else if (event.key === "ArrowUp") {
        const prevIdx = currentIdx < 0 ? 0 : Math.max(0, currentIdx - 1);
        if (prevIdx !== currentIdx) {
          event.preventDefault();
          setSelectedGameId(games[prevIdx].id);
        }
      }
    }

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [account, games, selectedGameId, unlinkOpen]);

  const handleConnect = useCallback(
    async (username: string) => {
      const created = await connectChessCom(username);
      detailCacheRef.current.clear();
      setAccount(created);
      setLatestSync(created.latest_sync_run);
      setSyncError(null);
      setDismissedSyncRunId(null);
      setFilters(EMPTY_GAME_FILTERS);
      setPage(1);
      setRailOpen(true);
      setMobileView("list");
      lastSyncProgressRef.current = null;
      await refreshAccounts();
      setGamesRefreshNonce((n) => n + 1);
    },
    [refreshAccounts]
  );

  const handleTriggerSync = useCallback(
    async (mode: SyncMode) => {
      if (!account) return;
      setSyncError(null);
      setDismissedSyncRunId(null);
      try {
        const run = await triggerSync(account.id, mode);
        setLatestSync(run);
        setAccount((prev) =>
          prev
            ? {
                ...prev,
                active_sync: isSyncStatusActive(run.status),
                latest_sync_run: run,
              }
            : prev
        );
      } catch (err) {
        setSyncError(getErrorMessage(err, "Unable to start sync."));
      }
    },
    [account]
  );

  const handleUnlink = useCallback(async () => {
    if (!account) return;
    await unlinkAccount(account.id);
    detailCacheRef.current.clear();
    setAccount(null);
    setLatestSync(null);
    setSyncError(null);
    setDismissedSyncRunId(null);
    lastSyncProgressRef.current = null;
    setFilters(EMPTY_GAME_FILTERS);
    setPage(1);
    setSelectedGameId(null);
    setSelectedDetail(null);
    setRailOpen(true);
    setMobileView("list");
    setGamesData({
      items: [],
      total: 0,
      page: 1,
      page_size: PAGE_SIZE,
      total_pages: 0,
    });
    setGamesError(null);
  }, [account]);

  const handleFiltersChange = useCallback((next: GameFiltersState) => {
    setFilters(next);
    setPage(1);
  }, []);

  const handleResetFilters = useCallback(() => {
    setFilters(EMPTY_GAME_FILTERS);
    setPage(1);
  }, []);

  const handleRetryLoad = useCallback(() => {
    if (health === null) {
      void fetchHealth();
    }
    void refreshAccounts();
    setGamesRefreshNonce((n) => n + 1);
  }, [health, fetchHealth, refreshAccounts]);

  const handleSelectGame = useCallback(
    (game: GameListItem) => {
      setSelectedGameId(game.id);
      if (!isDesktop) {
        setMobileView("board");
      }
    },
    [isDesktop]
  );

  const handleRetryDetail = useCallback(() => {
    if (selectedGameId !== null) {
      detailCacheRef.current.delete(selectedGameId);
      setDetailRetryNonce((n) => n + 1);
    }
  }, [selectedGameId]);

  const handleToggleRail = useCallback(() => {
    if (!isDesktop) {
      setMobileView((prev) => (prev === "board" ? "list" : "board"));
      return;
    }
    setRailOpen((prev) => !prev);
  }, [isDesktop]);

  const handleBrandClick = useCallback(() => {
    setRailOpen(true);
    setMobileView("list");
  }, []);

  const activeFilterCount = countActiveFilters(filters);
  const userAgentConfigured =
    health === null ? true : health.chesscom_user_agent.configured;
  const showUserAgentWarning =
    health !== null && health.chesscom_user_agent.configured === false;
  const showInfraWarning =
    health !== null && (!health.database.ok || !health.engine.ok);

  const syncRunIssue =
    account &&
    !isSyncing &&
    latestSync &&
    (latestSync.status === "partial" || latestSync.status === "failed") &&
    dismissedSyncRunId !== latestSync.id
      ? latestSync
      : null;

  const showSyncBanner = Boolean(syncError || syncRunIssue);

  const railVisibilityClass =
    mobileView === "list"
      ? railOpen
        ? "flex"
        : "flex min-[900px]:hidden"
      : railOpen
        ? "hidden min-[900px]:flex"
        : "hidden";

  const stageVisibilityClass =
    mobileView === "board" ? "flex" : "hidden min-[900px]:flex";

  const emptyStageReason =
    activeFilterCount > 0
      ? "no-matches"
      : (gamesData?.total ?? 0) === 0
        ? "empty-archive"
        : "unselected";

  return (
    <div className="h-screen overflow-hidden flex flex-col bg-[#121110] text-[#EFECE6] text-sm">
      {/* Non-fatal CHESSCOM_USER_AGENT configuration strip */}
      {showUserAgentWarning && (
        <div
          role="status"
          aria-live="polite"
          className="shrink-0 px-4 sm:px-5 py-2 bg-[#231D14] border-b border-[#4A3A22] flex items-center gap-2.5 text-xs text-[#E2BD7C]"
        >
          <span
            className="w-1.5 h-1.5 rounded-full bg-[#C89B54] shrink-0"
            aria-hidden="true"
          />
          <span className="min-w-0 leading-snug">
            <strong className="font-semibold text-[#F0D4A2]">
              Chess.com contact header not configured.
            </strong>{" "}
            Set{" "}
            <span className="px-1 py-0.5 bg-[#16130E] text-[#EFECE6] rounded-[2px] font-semibold">
              CHESSCOM_USER_AGENT
            </span>{" "}
            with your real contact info in your environment file before syncing.
          </span>
        </div>
      )}

      {/* Infrastructure health warning strip (DB or Stockfish degraded) */}
      {showInfraWarning && (
        <div
          role="alert"
          className="shrink-0 px-4 sm:px-5 py-2 bg-[#281919] border-b border-[#5A2B2B] flex items-center gap-2.5 text-xs text-[#E39A9A]"
        >
          <AlertTriangle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
          <span className="min-w-0 leading-snug">
            {!health.database.ok && "Database connectivity check failed. "}
            {!health.engine.ok &&
              `Local chess engine check failed${health.engine.error ? ` (${health.engine.error})` : ""}.`}
          </span>
        </div>
      )}

      {/* Single 52px Top Studio Bar (+ 2px brass hairline directly below while syncing) */}
      <TopStudioBar
        account={account}
        latestSync={latestSync}
        health={health}
        healthError={healthError}
        userAgentConfigured={userAgentConfigured}
        railOpen={isDesktop ? railOpen : mobileView === "list"}
        onBrandClick={handleBrandClick}
        onToggleRail={handleToggleRail}
        onTriggerSync={handleTriggerSync}
        onRequestUnlink={() => setUnlinkOpen(true)}
      />

      {/* Non-fatal transient inline sync warning/error banner (never hidden inside closed popover) */}
      {showSyncBanner && (
        <div
          role="alert"
          className={`shrink-0 px-4 sm:px-5 py-2 border-b flex items-center justify-between gap-3 text-xs ${
            syncRunIssue?.status === "partial" && !syncError
              ? "bg-[#231D14] border-[#4A3A22] text-[#E2BD7C]"
              : "bg-[#281919] border-[#5A2B2B] text-[#E39A9A]"
          }`}
        >
          <div className="flex items-center gap-2 min-w-0">
            <AlertTriangle
              className="w-3.5 h-3.5 shrink-0"
              aria-hidden="true"
            />
            <span className="min-w-0 leading-snug truncate">
              {syncError
                ? syncError
                : syncRunIssue?.status === "partial"
                  ? `Sync completed partially. ${syncRunIssue.error_message || "Already-completed archives were saved; retry to resume remaining months."}`
                  : `Sync failed. ${syncRunIssue?.error_message || "Please try syncing again."}`}
            </span>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              disabled={isSyncing || !userAgentConfigured}
              onClick={() => {
                void handleTriggerSync(syncRunIssue?.mode ?? "incremental");
              }}
              className="h-6 px-2.5 rounded-[4px] bg-[#1A1916] hover:bg-[#25231F] border border-[#3A342C] text-xs font-semibold text-[#EFECE6] inline-flex items-center gap-1.5 disabled:opacity-50 transition-colors"
            >
              <RefreshCw className="w-3 h-3" aria-hidden="true" />
              <span>Retry sync</span>
            </button>
            <button
              type="button"
              aria-label="Dismiss sync notice"
              onClick={() => {
                setSyncError(null);
                if (syncRunIssue) {
                  setDismissedSyncRunId(syncRunIssue.id);
                }
              }}
              className="p-1 rounded-[3px] hover:bg-[#1A1916]/60 transition-colors"
            >
              <X className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
          </div>
        </div>
      )}

      {/* Main Content Region */}
      {accountLoading ? (
        <main
          aria-label="Loading workspace"
          className="flex-1 min-h-0 flex items-center justify-center bg-[#121110] text-xs text-[#8E887E]"
        >
          Loading workspace…
        </main>
      ) : !account ? (
        <OnboardingView
          userAgentConfigured={userAgentConfigured}
          onConnect={handleConnect}
        />
      ) : (
        <main className="flex-1 min-h-0 flex overflow-hidden">
          <GameRail
            account={account}
            games={games}
            selectedGameId={selectedGameId}
            onSelectGame={handleSelectGame}
            filters={filters}
            onFiltersChange={handleFiltersChange}
            onResetFilters={handleResetFilters}
            activeFilterCount={activeFilterCount}
            total={gamesData?.total ?? 0}
            page={gamesData?.page ?? page}
            pageSize={gamesData?.page_size ?? PAGE_SIZE}
            totalPages={gamesData?.total_pages ?? 0}
            loading={gamesLoading}
            refreshing={gamesRefreshing}
            error={gamesError}
            isSyncing={isSyncing}
            onPageChange={setPage}
            onRetryLoad={handleRetryLoad}
            onSyncNow={() => {
              void handleTriggerSync("incremental");
            }}
            className={railVisibilityClass}
          />

          <BoardStage
            game={selectedGame}
            detail={selectedDetail}
            detailLoading={detailLoading}
            detailError={detailError}
            onRetryDetail={handleRetryDetail}
            onBackToList={() => setMobileView("list")}
            emptyReason={emptyStageReason}
            className={stageVisibilityClass}
          />
        </main>
      )}

      {/* Unlink Confirmation Dialog */}
      {account && (
        <UnlinkAccountDialog
          account={account}
          open={unlinkOpen}
          onOpenChange={setUnlinkOpen}
          onUnlink={handleUnlink}
        />
      )}
    </div>
  );
}

export default App;
