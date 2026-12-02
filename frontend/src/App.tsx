import { useCallback, useEffect, useRef, useState } from "react";
import {
  connectChessCom,
  getAccounts,
  getErrorMessage,
  getGames,
  getHealth,
  getLatestSyncRun,
  isAbortError,
  triggerSync,
  unlinkAccount,
} from "./api/client";
import {
  EMPTY_GAME_FILTERS,
  type ActiveView,
  type GameFiltersState,
  type HealthResponse,
  type LinkedAccountSummary,
  type PaginatedGamesResponse,
  type SyncMode,
  type SyncRun,
} from "./api/types";
import { AccountPanel } from "./components/AccountPanel";
import { GameFilters } from "./components/GameFilters";
import { GameLibrary } from "./components/GameLibrary";
import { LayoutShell } from "./components/LayoutShell";
import { UpcomingOverview } from "./components/UpcomingOverview";
import {
  countActiveFilters,
  isDateRangeInvalid,
  isSyncStatusActive,
} from "./utils/format";

const PAGE_SIZE = 25;
const SYNC_POLL_INTERVAL_MS = 1200;

export function App() {
  const [activeView, setActiveView] = useState<ActiveView>("games");

  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);

  const [account, setAccount] = useState<LinkedAccountSummary | null>(null);
  const [accountLoading, setAccountLoading] = useState(true);
  const [latestSync, setLatestSync] = useState<SyncRun | null>(null);
  const [syncError, setSyncError] = useState<string | null>(null);

  const [filters, setFilters] = useState<GameFiltersState>(EMPTY_GAME_FILTERS);
  const [page, setPage] = useState(1);

  const [gamesData, setGamesData] = useState<PaginatedGamesResponse | null>(
    null
  );
  const [gamesLoading, setGamesLoading] = useState(true);
  const [gamesRefreshing, setGamesRefreshing] = useState(false);
  const [gamesError, setGamesError] = useState<string | null>(null);
  const [gamesRefreshNonce, setGamesRefreshNonce] = useState(0);

  const hasLoadedGamesRef = useRef(false);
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
      // Account load errors will surface through games/health states cleanly.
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
  }, [filters, page, gamesRefreshNonce, account?.id, dateRangeInvalid]);

  const handleConnect = useCallback(
    async (username: string) => {
      const created = await connectChessCom(username);
      setAccount(created);
      setLatestSync(created.latest_sync_run);
      setFilters(EMPTY_GAME_FILTERS);
      setPage(1);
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
    setAccount(null);
    setLatestSync(null);
    setSyncError(null);
    lastSyncProgressRef.current = null;
    setFilters(EMPTY_GAME_FILTERS);
    setPage(1);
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

  const activeFilterCount = countActiveFilters(filters);
  const userAgentConfigured =
    health === null ? true : health.chesscom_user_agent.configured;

  return (
    <LayoutShell
      activeView={activeView}
      onSelectView={setActiveView}
      health={health}
      healthError={healthError}
    >
      {activeView === "overview" ? (
        <UpcomingOverview onBackToGames={() => setActiveView("games")} />
      ) : (
        <div className="space-y-5">
          <AccountPanel
            account={account}
            loading={accountLoading}
            userAgentConfigured={userAgentConfigured}
            latestSync={latestSync}
            syncError={syncError}
            onDismissSyncError={() => setSyncError(null)}
            onConnect={handleConnect}
            onTriggerSync={handleTriggerSync}
            onUnlink={handleUnlink}
          />

          {account !== null && (
            <GameFilters
              filters={filters}
              onChange={handleFiltersChange}
              onReset={handleResetFilters}
            />
          )}

          <GameLibrary
            account={account}
            games={gamesData?.items ?? []}
            total={gamesData?.total ?? 0}
            page={gamesData?.page ?? page}
            pageSize={gamesData?.page_size ?? PAGE_SIZE}
            totalPages={gamesData?.total_pages ?? 0}
            loading={gamesLoading}
            refreshing={gamesRefreshing}
            error={gamesError}
            activeFilterCount={activeFilterCount}
            isSyncing={isSyncing}
            onPageChange={setPage}
            onResetFilters={handleResetFilters}
            onRetryLoad={handleRetryLoad}
            onSyncNow={() => {
              void handleTriggerSync("incremental");
            }}
          />
        </div>
      )}
    </LayoutShell>
  );
}

export default App;
