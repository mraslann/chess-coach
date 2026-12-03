import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { AlertTriangle, Loader2, Menu, RefreshCw } from "lucide-react";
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
  type ActiveView,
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
import { GameFilters } from "./components/GameFilters";
import { GameLibrary } from "./components/GameLibrary";
import { OnboardingView } from "./components/OnboardingView";
import { SidebarRail } from "./components/SidebarRail";
import { UnlinkAccountDialog } from "./components/UnlinkAccountDialog";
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

  const [selectedGameId, setSelectedGameId] = useState<number | null>(null);
  const [selectedDetail, setSelectedDetail] = useState<GameDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [detailRetryNonce, setDetailRetryNonce] = useState(0);

  const [drawerOpen, setDrawerOpen] = useState(false);
  const [sheetOpen, setSheetOpen] = useState(false);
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

  // Automatically close mobile drawers/sheets when crossing desktop lg breakpoint
  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mq = window.matchMedia("(min-width: 1024px)");
    const handleChange = (event: MediaQueryListEvent) => {
      if (event.matches) {
        setDrawerOpen(false);
        setSheetOpen(false);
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

  // Global ArrowUp / ArrowDown navigation across the current page of games
  useEffect(() => {
    if (
      activeView !== "games" ||
      !account ||
      games.length === 0 ||
      unlinkOpen ||
      drawerOpen
    ) {
      return;
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key !== "ArrowDown" && event.key !== "ArrowUp") {
        return;
      }
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) {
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
  }, [activeView, account, games, selectedGameId, unlinkOpen, drawerOpen]);

  const handleConnect = useCallback(
    async (username: string) => {
      const created = await connectChessCom(username);
      detailCacheRef.current.clear();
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
    detailCacheRef.current.clear();
    setAccount(null);
    setLatestSync(null);
    setSyncError(null);
    lastSyncProgressRef.current = null;
    setFilters(EMPTY_GAME_FILTERS);
    setPage(1);
    setSelectedGameId(null);
    setSelectedDetail(null);
    setSheetOpen(false);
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

  const handleSelectGame = useCallback((game: GameListItem) => {
    setSelectedGameId(game.id);
    if (
      typeof window !== "undefined" &&
      window.matchMedia("(max-width: 1023px)").matches
    ) {
      setSheetOpen(true);
    }
  }, []);

  const handleRetryDetail = useCallback(() => {
    if (selectedGameId !== null) {
      detailCacheRef.current.delete(selectedGameId);
      setDetailRetryNonce((n) => n + 1);
    }
  }, [selectedGameId]);

  const handleSelectView = useCallback((view: ActiveView) => {
    setActiveView(view);
    if (view !== "games") {
      setSheetOpen(false);
    }
  }, []);

  const activeFilterCount = countActiveFilters(filters);
  const userAgentConfigured =
    health === null ? true : health.chesscom_user_agent.configured;
  const showUserAgentWarning =
    health !== null && health.chesscom_user_agent.configured === false;
  const showInfraWarning =
    health !== null && (!health.database.ok || !health.engine.ok);

  return (
    <div className="h-screen overflow-hidden flex flex-col bg-[#141311] text-[#EAE6DF] text-sm">
      {/* Non-fatal CHESSCOM_USER_AGENT configuration strip */}
      {showUserAgentWarning && (
        <div
          role="status"
          aria-live="polite"
          className="shrink-0 px-4 sm:px-5 py-2 bg-[#231D14] border-b border-[#4A3A22] flex items-center gap-2.5 text-xs text-[#E2BD7C]"
        >
          <span
            className="w-1.5 h-1.5 rounded-full bg-[#C49A5C] shrink-0"
            aria-hidden="true"
          />
          <span className="min-w-0 leading-snug">
            <strong className="font-semibold text-[#F0D4A2]">
              Chess.com contact header not configured.
            </strong>{" "}
            Set{" "}
            <span className="px-1 py-0.5 bg-[#16130E] text-[#EAE6DF] rounded-[2px] font-semibold">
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

      {/* Slim mobile & tablet top bar (< 1024px) */}
      <header className="lg:hidden h-12 shrink-0 px-3.5 bg-[#181714] border-b border-[#2C2924] flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 min-w-0">
          <button
            type="button"
            onClick={() => setDrawerOpen(true)}
            aria-label="Open navigation menu"
            className="w-8 h-8 -ml-1 flex items-center justify-center rounded-[3px] text-[#B5AFA5] hover:text-[#EAE6DF] hover:bg-[#25231F] transition-colors shrink-0"
          >
            <Menu className="w-4 h-4" aria-hidden="true" />
          </button>
          <span
            className="w-2 h-2 bg-[#C49A5C] inline-block shrink-0"
            aria-hidden="true"
          />
          <span className="study-display text-[15px] text-[#EAE6DF] truncate">
            Chess Coach
          </span>
        </div>

        {account && activeView === "games" && (
          <button
            type="button"
            disabled={isSyncing}
            onClick={() => {
              void handleTriggerSync("incremental");
            }}
            className="h-7 px-2.5 rounded-[3px] bg-[#25231F] hover:bg-[#2E2B26] border border-[#35312B] text-xs font-semibold text-[#EAE6DF] inline-flex items-center gap-1.5 shrink-0 disabled:opacity-55 transition-colors"
          >
            {isSyncing ? (
              <>
                <Loader2
                  className="w-3 h-3 motion-safe:animate-spin"
                  aria-hidden="true"
                />
                <span>Syncing…</span>
              </>
            ) : (
              <>
                <RefreshCw className="w-3 h-3" aria-hidden="true" />
                <span>Sync</span>
              </>
            )}
          </button>
        )}
      </header>

      {/* Full-viewport 3-pane workbench */}
      <div className="flex-1 min-h-0 flex overflow-hidden">
        {/* Persistent Desktop Left Rail (lg+) */}
        <aside className="hidden lg:block w-[196px] xl:w-[216px] shrink-0 border-r border-[#2C2924]">
          <SidebarRail
            activeView={activeView}
            onSelectView={handleSelectView}
            account={account}
            accountLoading={accountLoading}
            latestSync={latestSync}
            syncError={syncError}
            onDismissSyncError={() => setSyncError(null)}
            onTriggerSync={handleTriggerSync}
            onRequestUnlink={() => setUnlinkOpen(true)}
            health={health}
            healthError={healthError}
          />
        </aside>

        {/* Main Content Region */}
        <main className="flex-1 min-w-0 flex overflow-hidden">
          {activeView === "overview" ? (
            <UpcomingOverview onBackToGames={() => handleSelectView("games")} />
          ) : accountLoading ? (
            <div
              aria-label="Loading workspace"
              className="flex-1 flex items-center justify-center bg-[#141311] text-xs text-[#918B81]"
            >
              Loading workspace…
            </div>
          ) : !account ? (
            <OnboardingView
              userAgentConfigured={userAgentConfigured}
              health={health}
              onConnect={handleConnect}
            />
          ) : (
            <div className="flex-1 min-w-0 flex overflow-hidden">
              {/* Center Pane: Inline Filter Strip + Edge-to-Edge Game Stream */}
              <section
                aria-label="Game Library"
                className="flex-1 min-w-0 flex flex-col lg:border-r border-[#2C2924] bg-[#141311]"
              >
                {games.length > 0 && (
                  <h1 className="sr-only lg:hidden">Game Library</h1>
                )}
                <GameFilters
                  filters={filters}
                  onChange={handleFiltersChange}
                  onReset={handleResetFilters}
                />

                <GameLibrary
                  account={account}
                  games={games}
                  selectedGameId={selectedGameId}
                  onSelectGame={handleSelectGame}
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
              </section>

              {/* Desktop Right Stage Pane (lg+) */}
              <aside
                aria-label="Selected game board and scoresheet"
                className="hidden lg:block w-[360px] lg:w-[390px] xl:w-[436px] shrink-0 bg-[#181714]"
              >
                <BoardStage
                  game={selectedGame}
                  detail={selectedDetail}
                  detailLoading={detailLoading}
                  detailError={detailError}
                  onRetryDetail={handleRetryDetail}
                  headingAs="h1"
                />
              </aside>
            </div>
          )}
        </main>
      </div>

      {/* Always-visible compact non-affiliation footer on mobile & tablet (< 1024px) */}
      <footer className="lg:hidden shrink-0 px-4 py-1.5 bg-[#181714] border-t border-[#2C2924] text-[11px] text-[#6B655D] text-center">
        Chess Coach is an independent tool and is not affiliated with Chess.com.
      </footer>

      {/* Mobile & Tablet Navigation Drawer (< 1024px) */}
      <Dialog.Root open={drawerOpen} onOpenChange={setDrawerOpen}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-40 bg-[#0A0908]/70 lg:hidden" />
          <Dialog.Content
            aria-describedby={undefined}
            className="fixed inset-y-0 left-0 z-50 w-[264px] max-w-[85vw] bg-[#181714] border-r border-[#2C2924] lg:hidden"
          >
            <Dialog.Title className="sr-only">Workspace navigation</Dialog.Title>
            <SidebarRail
              activeView={activeView}
              onSelectView={handleSelectView}
              account={account}
              accountLoading={accountLoading}
              latestSync={latestSync}
              syncError={syncError}
              onDismissSyncError={() => setSyncError(null)}
              onTriggerSync={handleTriggerSync}
              onRequestUnlink={() => {
                setDrawerOpen(false);
                setUnlinkOpen(true);
              }}
              health={health}
              healthError={healthError}
              onCloseDrawer={() => setDrawerOpen(false)}
            />
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>

      {/* Mobile & Tablet Board & Scoresheet Slide-Over Sheet (< 1024px) */}
      <Dialog.Root open={sheetOpen} onOpenChange={setSheetOpen}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-40 bg-[#0A0908]/70 lg:hidden" />
          <Dialog.Content
            aria-describedby={undefined}
            className="fixed inset-y-0 right-0 z-50 w-full max-w-[440px] bg-[#181714] border-l border-[#2C2924] lg:hidden"
          >
            <Dialog.Title className="sr-only">
              Game board and scoresheet
            </Dialog.Title>
            <BoardStage
              game={selectedGame}
              detail={selectedDetail}
              detailLoading={detailLoading}
              detailError={detailError}
              onRetryDetail={handleRetryDetail}
              onCloseSheet={() => setSheetOpen(false)}
              headingAs="h2"
            />
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>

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
