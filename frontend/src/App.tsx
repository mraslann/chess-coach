import {
  Suspense,
  lazy,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { RefreshCw, X } from "lucide-react";
import {
  clearClientReadCache,
  completeTodayStep,
  connectChessCom,
  connectLichess,
  deleteUploadedGame,
  enqueueBatchAnalysis,
  enqueueGameAnalysis,
  getAccounts,
  getAnalysisStatus,
  getAuthStatus,
  getCoachStatus,
  getErrorMessage,
  getGameDetail,
  getGames,
  getHealth,
  getLatestSyncRun,
  getOverview,
  getOverviewHabits,
  getStudyGuides,
  getTodayPlan,
  getTrainingImpact,
  getTrainingQueue,
  isAbortError,
  logout,
  setUnauthorizedHandler,
  triggerAutoSync,
  triggerSync,
  unlinkAccount,
  updateAnalysisSettings,
} from "./api/client";
import {
  DEFAULT_OVERVIEW_FILTERS,
  EMPTY_GAME_FILTERS,
  type AnalysisStatus,
  type AuthMode,
  type AuthStatusResponse,
  type AuthUserRead,
  type BatchAnalysisScope,
  type CoachingBand,
  type CoachingLevelSetting,
  type CoachNavigationAction,
  type CoachStatusResponse,
  type DepthPreset,
  type GameDetail,
  type GameDrilldownDescriptor,
  type GameFiltersState,
  type GameListItem,
  type HealthResponse,
  type ImportPgnResponse,
  type LinkedAccountSummary,
  type OverviewFilterSlice,
  type OverviewResponse,
  type PaginatedGamesResponse,
  type PlayerColor,
  type SyncMode,
  type SyncRun,
  type TodayPlanResponse,
  type TodayPlanStep,
  type TrainingCategoryFilter,
  type WorkspaceTab,
} from "./api/types";
import type { LiveDrillCoachContext } from "./components/coach/FloatingCoachDrawer";
import type { OnboardingPlatform } from "./components/OnboardingView";
import type { LiveStudyCoachContext } from "./components/study/InteractiveStudyBoard";
import type { StudyModalTarget } from "./components/study/StudyGuideModal";
import { hasSeenAppIntro, markAppIntroSeen } from "./components/AppIntroModal";
import type { RepertoireJumpTarget } from "./components/overview/OpeningsSection";
import { TopStudioBar } from "./components/TopStudioBar";
import type { LabSeedPosition } from "./components/train/AnalysisLabView";
import type { DrillCoachTarget } from "./components/train/DrillBoardStage";

const AccountSettingsModal = lazy(() =>
  import("./components/AccountSettingsModal").then((m) => ({
    default: m.AccountSettingsModal,
  }))
);
const AppIntroModal = lazy(() =>
  import("./components/AppIntroModal").then((m) => ({
    default: m.AppIntroModal,
  }))
);
const AdminConsoleModal = lazy(() =>
  import("./components/AdminConsoleModal").then((m) => ({
    default: m.AdminConsoleModal,
  }))
);
const BoardStage = lazy(() =>
  import("./components/BoardStage").then((m) => ({ default: m.BoardStage }))
);
const CoachView = lazy(() =>
  import("./components/coach/CoachView").then((m) => ({
    default: m.CoachView,
  }))
);
const FloatingCoachDrawer = lazy(() =>
  import("./components/coach/FloatingCoachDrawer").then((m) => ({
    default: m.FloatingCoachDrawer,
  }))
);
const GameRail = lazy(() =>
  import("./components/GameRail").then((m) => ({ default: m.GameRail }))
);
const GuidedSessionStrip = lazy(() =>
  import("./components/today/GuidedSessionStrip").then((m) => ({
    default: m.GuidedSessionStrip,
  }))
);
const InviteAcceptView = lazy(() =>
  import("./components/InviteAcceptView").then((m) => ({
    default: m.InviteAcceptView,
  }))
);
const OnboardingView = lazy(() =>
  import("./components/OnboardingView").then((m) => ({
    default: m.OnboardingView,
  }))
);
const OverviewView = lazy(() =>
  import("./components/overview/OverviewView").then((m) => ({
    default: m.OverviewView,
  }))
);
const PracticeView = lazy(() =>
  import("./components/practice/PracticeView").then((m) => ({
    default: m.PracticeView,
  }))
);
const ResetPasswordView = lazy(() =>
  import("./components/ResetPasswordView").then((m) => ({
    default: m.ResetPasswordView,
  }))
);
const ShortcutsModal = lazy(() =>
  import("./components/ShortcutsModal").then((m) => ({
    default: m.ShortcutsModal,
  }))
);
const SignInView = lazy(() =>
  import("./components/SignInView").then((m) => ({ default: m.SignInView }))
);
const StudyGuideModal = lazy(() =>
  import("./components/study/StudyGuideModal").then((m) => ({
    default: m.StudyGuideModal,
  }))
);
const UnlinkAccountDialog = lazy(() =>
  import("./components/UnlinkAccountDialog").then((m) => ({
    default: m.UnlinkAccountDialog,
  }))
);
const UploadPgnModal = lazy(() =>
  import("./components/UploadPgnModal").then((m) => ({
    default: m.UploadPgnModal,
  }))
);
import {
  countActiveFilters,
  isDateRangeInvalid,
  isSyncStatusActive,
  STANDARD_START_FEN,
} from "./utils/format";
import {
  setLiveDrillCoach,
  setLiveGameCoach,
  setLiveLabCoach,
  setLiveModalStudyCoach,
  setLiveTabStudyCoach,
} from "./utils/liveCoachStore";
import {
  apiCategoryToStudyPhase,
  buildUrlForNavState,
  DEFAULT_APP_NAV_STATE,
  isSameNavLocation,
  parseNavStateFromLocation,
  type AppNavState,
  type OverviewSectionTab,
  type PracticeModeTab,
  type StudyPhaseTab,
} from "./utils/navigation";

const PAGE_SIZE = 25;
const SYNC_POLL_INTERVAL_MS = 1200;
const ANALYSIS_POLL_INTERVAL_MS = 1800;

function getRailVisibilityClass(
  mobileView: "list" | "board",
  railOpen: boolean
): string {
  if (mobileView === "list") {
    return railOpen ? "flex" : "flex min-[900px]:hidden";
  }
  return railOpen ? "hidden min-[900px]:flex" : "hidden";
}

function getEmptyStageReason(
  activeFilterCount: number,
  totalGames: number
): "empty-archive" | "no-matches" | "unselected" {
  if (activeFilterCount > 0) {
    return "no-matches";
  }
  if (totalGames === 0) {
    return "empty-archive";
  }
  return "unselected";
}

function getSyncBannerMessage(
  syncError: string | null,
  syncRunIssue: SyncRun | null
): string {
  if (syncError) {
    return syncError;
  }
  if (syncRunIssue?.status === "partial") {
    return `Sync completed partially. ${syncRunIssue.error_message || "Already-completed archives were saved; retry to resume remaining months."}`;
  }
  return `Sync failed. ${syncRunIssue?.error_message || "Please try syncing again."}`;
}

function resolveActiveBandInfo(
  coachingLevel: CoachingLevelSetting | undefined,
  overviewData: OverviewResponse | null
): { band: CoachingBand; label: string } {
  const labels: Record<CoachingBand, string> = {
    beginner: "Beginner (<900)",
    improver: "Improver (900–1399)",
    club: "Club (1400–1799)",
    advanced: "Advanced (1800+)",
  };
  if (
    coachingLevel === "beginner" ||
    coachingLevel === "improver" ||
    coachingLevel === "club" ||
    coachingLevel === "advanced"
  ) {
    return { band: coachingLevel, label: labels[coachingLevel] };
  }
  const latestRating =
    overviewData?.archive.rating_trajectory.current_rating ?? null;
  if (latestRating === null) {
    return { band: "club", label: labels.club };
  }
  if (latestRating < 900) return { band: "beginner", label: labels.beginner };
  if (latestRating < 1400) return { band: "improver", label: labels.improver };
  if (latestRating < 1800) return { band: "club", label: labels.club };
  return { band: "advanced", label: labels.advanced };
}

interface AuthenticatedWorkspaceProps {
  authMode: AuthMode;
  authUser: AuthUserRead | null;
  onSignOut: () => Promise<void>;
  onForceSignedOut: () => void;
}

function AuthenticatedWorkspace({
  authMode,
  authUser,
  onSignOut,
  onForceSignedOut,
}: AuthenticatedWorkspaceProps) {
  const [accountSettingsOpen, setAccountSettingsOpen] = useState(false);
  const [adminConsoleOpen, setAdminConsoleOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [appIntroOpen, setAppIntroOpen] = useState(false);
  const [repertoireTarget, setRepertoireTarget] =
    useState<RepertoireJumpTarget | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [coachStatus, setCoachStatus] = useState<CoachStatusResponse | null>(
    null
  );

  const [accounts, setAccounts] = useState<LinkedAccountSummary[]>([]);
  const account = accounts[0] ?? null;
  const [accountLoading, setAccountLoading] = useState(true);
  const [latestSync, setLatestSync] = useState<SyncRun | null>(null);
  const [syncError, setSyncError] = useState<string | null>(null);
  const [dismissedSyncRunId, setDismissedSyncRunId] = useState<number | null>(
    null
  );
  const [uploadPgnOpen, setUploadPgnOpen] = useState(false);

  const [analysisStatus, setAnalysisStatus] = useState<AnalysisStatus | null>(
    null
  );
  const [analysisPopoverBusy, setAnalysisPopoverBusy] = useState(false);
  const [analysisPopoverError, setAnalysisPopoverError] = useState<
    string | null
  >(null);
  const [stageAnalyzeBusy, setStageAnalyzeBusy] = useState(false);
  const [stageAnalyzeError, setStageAnalyzeError] = useState<string | null>(
    null
  );

  const initialNavRef = useRef<AppNavState | null>(null);
  if (initialNavRef.current === null) {
    initialNavRef.current =
      typeof window !== "undefined"
        ? parseNavStateFromLocation(window.location.search, window.history.state)
        : DEFAULT_APP_NAV_STATE;
  }
  const initialNav = initialNavRef.current;

  const [activeTab, setActiveTab] = useState<WorkspaceTab>(initialNav.tab);
  const [practiceMode, setPracticeMode] = useState<PracticeModeTab>(
    initialNav.practiceMode ?? "drills"
  );
  const [overviewSection, setOverviewSection] = useState<OverviewSectionTab>(
    initialNav.section
  );
  const [todayPlan, setTodayPlan] = useState<TodayPlanResponse | null>(null);
  const [todayLoading, setTodayLoading] = useState(true);
  const [todayError, setTodayError] = useState<string | null>(null);
  const [todayRefreshNonce, setTodayRefreshNonce] = useState(0);
  const [activeGuidedStep, setActiveGuidedStep] = useState<number | null>(null);
  const [guidedStepInteracted, setGuidedStepInteracted] = useState(false);
  const [markingGuidedDone, setMarkingGuidedDone] = useState(false);
  const [autoStartRepertoire, setAutoStartRepertoire] = useState<{
    mode: "leaks" | "line";
    nonce: number;
  } | null>(null);
  const [studyPhase, setStudyPhase] = useState<StudyPhaseTab>(
    initialNav.studyPhase ?? "all"
  );
  const [studyGuide, setStudyGuide] = useState<string | null>(
    initialNav.studyGuide ?? null
  );
  const [labSeed, setLabSeed] = useState<LabSeedPosition | null>(null);
  const [trainCategory, setTrainCategory] = useState<TrainingCategoryFilter>(
    initialNav.trainCategory ?? "all"
  );
  const [trainTheme, setTrainTheme] = useState<string | null>(
    initialNav.trainTheme ?? null
  );
  const [trainRefreshNonce, setTrainRefreshNonce] = useState(0);
  const [gamePly, setGamePly] = useState<number | null>(
    initialNav.gamePly ?? null
  );
  const [studyModalTarget, setStudyModalTarget] =
    useState<StudyModalTarget | null>(null);
  const [studyRefreshNonce, setStudyRefreshNonce] = useState(0);
  const [coachDrawerOpen, setCoachDrawerOpen] = useState(false);
  const [studyCoachOpenRequest, setStudyCoachOpenRequest] = useState<{
    nonce: number;
    context: LiveStudyCoachContext;
  } | null>(null);
  const [drillCoachOpenRequest, setDrillCoachOpenRequest] = useState<{
    nonce: number;
    context: LiveDrillCoachContext;
  } | null>(null);
  const [overviewFilters, setOverviewFilters] = useState<OverviewFilterSlice>(
    DEFAULT_OVERVIEW_FILTERS
  );
  const [overviewData, setOverviewData] = useState<OverviewResponse | null>(
    null
  );
  const [overviewLoading, setOverviewLoading] = useState(true);
  const [overviewRefreshing, setOverviewRefreshing] = useState(false);
  const [overviewError, setOverviewError] = useState<string | null>(null);
  const [overviewRefreshNonce, setOverviewRefreshNonce] = useState(0);

  const [filters, setFilters] = useState<GameFiltersState>(EMPTY_GAME_FILTERS);
  const [activeDrilldown, setActiveDrilldown] =
    useState<GameDrilldownDescriptor | null>(initialNav.drilldown ?? null);
  const [page, setPage] = useState(1);

  const [gamesData, setGamesData] = useState<PaginatedGamesResponse | null>(
    null
  );
  const [gamesLoading, setGamesLoading] = useState(true);
  const [gamesRefreshing, setGamesRefreshing] = useState(false);
  const [gamesError, setGamesError] = useState<string | null>(null);
  const [gamesRefreshNonce, setGamesRefreshNonce] = useState(0);

  const [selectedGameId, setSelectedGameId] = useState<number | null>(
    initialNav.gameId
  );
  const [selectedDetail, setSelectedDetail] = useState<GameDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [detailRetryNonce, setDetailRetryNonce] = useState(0);

  const [railOpen, setRailOpen] = useState(true);
  const [mobileView, setMobileView] = useState<"list" | "board">(
    initialNav.mobileView
  );
  const [isDesktop, setIsDesktop] = useState(() =>
    typeof window !== "undefined" && window.matchMedia
      ? window.matchMedia("(min-width: 900px)").matches
      : true
  );
  const [unlinkTarget, setUnlinkTarget] =
    useState<LinkedAccountSummary | null>(null);
  const unlinkOpen = unlinkTarget !== null;

  const hasLoadedGamesRef = useRef(false);
  const hasLoadedOverviewRef = useRef(false);
  const detailCacheRef = useRef<Map<number, GameDetail>>(new Map());
  const lastSyncProgressRef = useRef<{
    id: number;
    imported: number;
    processed: number;
  } | null>(null);
  const prevAnalysisRef = useRef<{
    analyzed: number;
    failed: number;
    activeGameId: number | null;
  } | null>(null);
  const selectedGameIdRef = useRef<number | null>(null);
  const pinnedGameIdRef = useRef<number | null>(initialNav.gameId);
  const selectedDetailIdRef = useRef<number | null>(null);
  const selectedGameStatusRef = useRef<string | null>(null);
  const navStateRef = useRef<AppNavState>(initialNav);
  navStateRef.current = {
    tab: activeTab,
    practiceMode,
    section: overviewSection,
    gameId: selectedGameId,
    gamePly,
    mobileView,
    drilldown: activeDrilldown,
    studyPhase,
    studyGuide,
    trainCategory,
    trainTheme,
  };

  const commitNavHistory = useCallback(
    (next: AppNavState, mode: "push" | "replace" = "push") => {
      if (typeof window === "undefined" || !window.history) return;
      const current = parseNavStateFromLocation(
        window.location.search,
        window.history.state
      );
      const url = buildUrlForNavState(next);
      if (mode === "replace" || isSameNavLocation(current, next)) {
        window.history.replaceState(next, "", url);
      } else {
        window.history.pushState(next, "", url);
      }
    },
    []
  );

  // Seed initial browser history entry and handle Back / Forward (popstate) cleanly
  useEffect(() => {
    if (typeof window === "undefined" || !window.history) return;
    commitNavHistory(initialNav, "replace");

    function handlePopState(event: PopStateEvent) {
      const restored = parseNavStateFromLocation(
        window.location.search,
        event.state
      );
      setActiveTab(restored.tab);
      setPracticeMode(restored.practiceMode ?? "drills");
      setOverviewSection(restored.section);
      pinnedGameIdRef.current = restored.gameId;
      setSelectedGameId(restored.gameId);
      setGamePly(restored.gamePly ?? null);
      setMobileView(restored.mobileView);
      setActiveDrilldown(restored.drilldown ?? null);
      setStudyPhase(restored.studyPhase ?? "all");
      setStudyGuide(restored.studyGuide ?? null);
      setTrainCategory(restored.trainCategory ?? "all");
      setTrainTheme(restored.trainTheme ?? null);
      setStudyModalTarget(null);
      setStudyCoachOpenRequest(null);
      setLiveDrillCoach(null);
      setDrillCoachOpenRequest(null);
      if (restored.tab === "games" && restored.drilldown) {
        setFilters(EMPTY_GAME_FILTERS);
        setPage(1);
      }
    }

    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, [commitNavHistory, initialNav]);

  const invalidateStaleDetailCache = useCallback(
    (extraGameIds?: (number | null | undefined)[]) => {
      for (const [id, cached] of detailCacheRef.current.entries()) {
        if (cached.analysis_status !== "analyzed") {
          detailCacheRef.current.delete(id);
        }
      }
      if (extraGameIds) {
        for (const id of extraGameIds) {
          if (typeof id === "number") {
            detailCacheRef.current.delete(id);
          }
        }
      }
    },
    []
  );

  const applyAnalysisStatus = useCallback(
    (next: AnalysisStatus) => {
      const prev = prevAnalysisRef.current;
      prevAnalysisRef.current = {
        analyzed: next.analyzed_games,
        failed: next.failed_games,
        activeGameId: next.active_game_id,
      };
      setAnalysisStatus(next);

      const countChanged =
        prev !== null &&
        (next.analyzed_games !== prev.analyzed ||
          next.failed_games !== prev.failed);
      if (countChanged) {
        clearClientReadCache();
      }
      const activeChanged =
        prev !== null && prev.activeGameId !== next.active_game_id;

      const selectedId = selectedGameIdRef.current;
      const selectedStatus = selectedGameStatusRef.current;
      const selectedIsActive =
        selectedStatus === "queued" || selectedStatus === "running";
      const selectedTransitioned =
        selectedId !== null &&
        selectedIsActive &&
        (countChanged ||
          (prev?.activeGameId === selectedId &&
            next.active_game_id !== selectedId) ||
          (next.active_game_id === selectedId && selectedStatus === "queued") ||
          (next.queued_games === 0 && next.running_games === 0));

      if (countChanged || activeChanged || selectedTransitioned) {
        invalidateStaleDetailCache([
          prev?.activeGameId,
          next.active_game_id,
          selectedId,
        ]);

        if (countChanged || selectedTransitioned) {
          setGamesRefreshNonce((n) => n + 1);
        }
        if (countChanged) {
          setOverviewRefreshNonce((n) => n + 1);
          setStudyRefreshNonce((n) => n + 1);
          setTrainRefreshNonce((n) => n + 1);
          setTodayRefreshNonce((n) => n + 1);
        }

        if (
          selectedTransitioned ||
          (selectedId !== null &&
            (prev?.activeGameId === selectedId ||
              next.active_game_id === selectedId))
        ) {
          setDetailRetryNonce((n) => n + 1);
        }
      }
    },
    [invalidateStaleDetailCache]
  );

  const refreshAnalysisStatus = useCallback(
    async (signal?: AbortSignal) => {
      try {
        const next = await getAnalysisStatus(signal);
        applyAnalysisStatus(next);
      } catch (err) {
        if (isAbortError(err)) return;
      }
    },
    [applyAnalysisStatus]
  );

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
      const nextAccounts = await getAccounts(signal);
      setAccounts(nextAccounts);
      const activeAcc =
        nextAccounts.find(
          (a) => a.active_sync || isSyncStatusActive(a.latest_sync_run?.status)
        ) ?? nextAccounts[0] ?? null;
      setLatestSync(activeAcc?.latest_sync_run ?? null);
    } catch (err) {
      if (isAbortError(err)) return;
    } finally {
      setAccountLoading(false);
    }
  }, []);

  const fetchCoachStatus = useCallback(async (signal?: AbortSignal) => {
    try {
      const data = await getCoachStatus(signal);
      setCoachStatus(data);
    } catch (err) {
      if (isAbortError(err)) return;
      setCoachStatus({
        configured: false,
        provider_label: "disabled",
        model_name: null,
        setup_hint: null,
      });
    }
  }, []);

  const autoSyncAttemptedRef = useRef(false);

  // Initial health, coach status & accounts boot + silent smart auto-sync once per session
  useEffect(() => {
    const controller = new AbortController();
    void fetchHealth(controller.signal);
    void fetchCoachStatus(controller.signal);
    void refreshAccounts(controller.signal).then(() => {
      if (controller.signal.aborted || autoSyncAttemptedRef.current) return;
      autoSyncAttemptedRef.current = true;
      void triggerAutoSync()
        .then((res) => {
          if (
            !controller.signal.aborted &&
            res.triggered_account_ids.length > 0
          ) {
            void refreshAccounts();
          }
        })
        .catch(() => {
          // Silent background convenience — never interrupt user with errors.
        });
    });
    return () => controller.abort();
  }, [fetchHealth, fetchCoachStatus, refreshAccounts]);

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
  const syncingAccountIdsKey = accounts
    .filter(
      (a) => a.active_sync || isSyncStatusActive(a.latest_sync_run?.status)
    )
    .map((a) => a.id)
    .join(",");
  const isSyncing = Boolean(
    syncingAccountIdsKey.length > 0 || isSyncStatusActive(latestSync?.status)
  );

  // Live sync progress polling (every 1.2s while any connected account is queued/running)
  useEffect(() => {
    const activeIds = syncingAccountIdsKey
      ? syncingAccountIdsKey.split(",").map((id) => Number.parseInt(id, 10))
      : accountId !== null && isSyncStatusActive(latestSync?.status)
        ? [accountId]
        : [];
    if (activeIds.length === 0) {
      return;
    }

    let cancelled = false;
    let timeoutId: number | undefined;

    async function poll() {
      try {
        const runs = await Promise.all(
          activeIds.map(async (id) => ({
            id,
            run: await getLatestSyncRun(id),
          }))
        );
        if (cancelled) return;

        let anyStillActive = false;
        let anyFinished = false;
        let primaryRun: SyncRun | null = null;

        setAccounts((prev) =>
          prev.map((acc) => {
            const match = runs.find((r) => r.id === acc.id);
            if (!match || !match.run) return acc;
            return {
              ...acc,
              active_sync: isSyncStatusActive(match.run.status),
              latest_sync_run: match.run,
            };
          })
        );

        for (const { run } of runs) {
          if (!run) continue;
          if (primaryRun === null || isSyncStatusActive(run.status)) {
            primaryRun = run;
          }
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
              setOverviewRefreshNonce((n) => n + 1);
            }
          }

          if (isSyncStatusActive(run.status)) {
            anyStillActive = true;
          } else {
            anyFinished = true;
          }
        }

        if (primaryRun) {
          setLatestSync(primaryRun);
        }

        if (anyFinished) {
          detailCacheRef.current.clear();
          await refreshAccounts();
          await refreshAnalysisStatus();
          setGamesRefreshNonce((n) => n + 1);
          setOverviewRefreshNonce((n) => n + 1);
          if (!anyStillActive) {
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
  }, [
    accountId,
    syncingAccountIdsKey,
    latestSync?.status,
    refreshAccounts,
    refreshAnalysisStatus,
  ]);

  // Fetch initial analysis status whenever an account is linked
  useEffect(() => {
    if (accountId === null) {
      setAnalysisStatus(null);
      prevAnalysisRef.current = null;
      return;
    }
    const controller = new AbortController();
    void refreshAnalysisStatus(controller.signal);
    return () => controller.abort();
  }, [accountId, refreshAnalysisStatus]);

  // Fetch Today's 3-step guided plan whenever account, games, analysis, or drills update
  const hasLoadedTodayRef = useRef(false);
  useEffect(() => {
    if (accountId === null) {
      hasLoadedTodayRef.current = false;
      setTodayPlan(null);
      setTodayLoading(false);
      setTodayError(null);
      return;
    }

    const controller = new AbortController();
    if (!hasLoadedTodayRef.current) {
      setTodayLoading(true);
    }
    setTodayError(null);

    getTodayPlan({ bypassCache: todayRefreshNonce > 0 }, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return;
        hasLoadedTodayRef.current = true;
        setTodayPlan(res);
        setTodayError(null);
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        setTodayError(
          getErrorMessage(err, "Unable to load today's study plan.")
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setTodayLoading(false);
        }
      });

    return () => controller.abort();
  }, [accountId, todayRefreshNonce, overviewRefreshNonce, trainRefreshNonce]);

  // Fetch Player Overview silently in place whenever slice filters, account, or refresh nonce change
  useEffect(() => {
    if (accountId === null) {
      hasLoadedOverviewRef.current = false;
      setOverviewData(null);
      setOverviewLoading(false);
      setOverviewRefreshing(false);
      setOverviewError(null);
      return;
    }

    const controller = new AbortController();
    if (!hasLoadedOverviewRef.current) {
      setOverviewLoading(true);
    } else {
      setOverviewRefreshing(true);
    }
    setOverviewError(null);

    getOverview(overviewFilters, controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return;
        hasLoadedOverviewRef.current = true;
        setOverviewData(response);
        setOverviewError(null);
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        setOverviewError(
          getErrorMessage(err, "Unable to load player overview.")
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setOverviewLoading(false);
          setOverviewRefreshing(false);
        }
      });

    return () => controller.abort();
  }, [accountId, overviewFilters, overviewRefreshNonce]);

  // Gently warm secondary tabs (chunks + cached read APIs) once Overview settles so tab switches feel instant
  useEffect(() => {
    if (
      accountId === null ||
      !overviewData ||
      overviewData.partition.total_archive_games === 0
    ) {
      return;
    }
    const timer = window.setTimeout(() => {
      void getOverviewHabits(overviewFilters).catch(() => {});
      void getStudyGuides().catch(() => {});
      void getTrainingQueue({
        category: "all",
        theme: null,
        includeUpcoming: false,
        limit: 25,
      }).catch(() => {});
      void getTrainingImpact().catch(() => {});
      void import("./components/practice/PracticeView").catch(() => {});
      void import("./components/overview/OverviewView").catch(() => {});
      void import("./components/GameRail").catch(() => {});
      void import("./components/BoardStage").catch(() => {});
    }, 600);
    return () => window.clearTimeout(timer);
  }, [accountId, overviewData?.partition.total_archive_games, overviewFilters]);

  const dateRangeInvalid =
    !activeDrilldown && isDateRangeInvalid(filters.dateFrom, filters.dateTo);

  // Fetch games whenever filters, active drill-down, page, account, or refresh nonce change
  useEffect(() => {
    if (accountId === null) {
      hasLoadedGamesRef.current = false;
      setGamesData(null);
      setGamesLoading(false);
      setGamesRefreshing(false);
      setGamesError(null);
      return;
    }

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
      drilldown: activeDrilldown,
      page,
      pageSize: PAGE_SIZE,
      signal: controller.signal,
    })
      .then((response) => {
        if (controller.signal.aborted) return;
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
  }, [filters, activeDrilldown, page, gamesRefreshNonce, accountId, dateRangeInvalid]);

  const games = useMemo(() => gamesData?.items ?? [], [gamesData]);

  // Auto-select first game on current page whenever games list changes (replaceState, never traps Back)
  useEffect(() => {
    if (!account) {
      setSelectedGameId(null);
      return;
    }
    if (gamesData === null) {
      return;
    }
    if (games.length === 0) {
      setSelectedGameId(null);
      return;
    }
    setSelectedGameId((current) => {
      if (
        current !== null &&
        (games.some((g) => g.id === current) ||
          current === pinnedGameIdRef.current)
      ) {
        return current;
      }
      const fallbackId = games[0].id;
      if (navStateRef.current.tab === "games") {
        commitNavHistory(
          { ...navStateRef.current, gameId: fallbackId, gamePly: null },
          "replace"
        );
      }
      return fallbackId;
    });
  }, [account, gamesData, games, commitNavHistory]);

  const selectedGame = useMemo<GameListItem | null>(() => {
    const fromPage = games.find((g) => g.id === selectedGameId) ?? null;
    if (fromPage) return fromPage;
    if (selectedDetail && selectedDetail.id === selectedGameId) {
      return selectedDetail;
    }
    return null;
  }, [games, selectedGameId, selectedDetail]);

  const selectedGameStatus =
    (selectedDetail && selectedDetail.id === selectedGameId
      ? selectedDetail.analysis_status
      : selectedGame?.analysis_status) ?? null;

  selectedGameIdRef.current = selectedGameId;
  selectedDetailIdRef.current = selectedDetail?.id ?? null;
  selectedGameStatusRef.current = selectedGameStatus;

  // Clear stage-level analyze error when switching games
  useEffect(() => {
    setStageAnalyzeError(null);
  }, [selectedGameId]);

  // Live analysis status polling (every 1.8s while work is active)
  const hasActiveBackgroundWork = Boolean(
    analysisStatus &&
      (analysisStatus.running_games > 0 ||
        (!analysisStatus.background_paused && analysisStatus.queued_games > 0))
  );
  const selectedGameActive =
    selectedGameStatus === "queued" || selectedGameStatus === "running";
  const shouldPollAnalysis = Boolean(
    accountId !== null && (hasActiveBackgroundWork || selectedGameActive)
  );

  useEffect(() => {
    if (!shouldPollAnalysis) {
      return;
    }

    let cancelled = false;
    let timeoutId: number | undefined;

    async function poll() {
      try {
        const next = await getAnalysisStatus();
        if (cancelled) return;
        applyAnalysisStatus(next);
      } catch {
        // Keep polling gracefully on transient hiccups.
      }

      if (!cancelled) {
        timeoutId = window.setTimeout(() => {
          void poll();
        }, ANALYSIS_POLL_INTERVAL_MS);
      }
    }

    timeoutId = window.setTimeout(() => {
      void poll();
    }, ANALYSIS_POLL_INTERVAL_MS);

    return () => {
      cancelled = true;
      if (timeoutId !== undefined) {
        window.clearTimeout(timeoutId);
      }
    };
  }, [shouldPollAnalysis, applyAnalysisStatus]);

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
    const isSilentRefresh = selectedDetailIdRef.current === selectedGameId;
    if (!isSilentRefresh) {
      setDetailLoading(true);
    }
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

  // Global keyboard shortcuts (Games tab ONLY per FR-015): L toggles Focus Mode; ArrowUp/ArrowDown step games
  useEffect(() => {
    if (!account || unlinkOpen || activeTab !== "games") {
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

      if (
        document.querySelector('[role="dialog"]') ||
        document.querySelector("[data-radix-popper-content-wrapper]")
      ) {
        return;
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
  }, [account, activeTab, games, selectedGameId, unlinkOpen]);

  // Global `?` keyboard shortcut cheat sheet launcher (strictly ignores inputs & open dialogs)
  useEffect(() => {
    if (!account) return;
    function handleShortcutHelpKey(event: KeyboardEvent) {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.key !== "?") return;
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
      if (document.querySelector('[role="dialog"]')) {
        return;
      }
      event.preventDefault();
      setShortcutsOpen(true);
    }
    window.addEventListener("keydown", handleShortcutHelpKey);
    return () => window.removeEventListener("keydown", handleShortcutHelpKey);
  }, [account]);

  const handleConnect = useCallback(
    async (username: string, platform: OnboardingPlatform = "chesscom") => {
      const hadAccountBefore = accounts.length > 0;
      const created =
        platform === "lichess"
          ? await connectLichess(username)
          : await connectChessCom(username);
      detailCacheRef.current.clear();
      setAccounts((prev) => [
        ...prev.filter((a) => a.id !== created.id),
        created,
      ]);
      setLatestSync(created.latest_sync_run);
      setSyncError(null);
      setDismissedSyncRunId(null);
      setAnalysisPopoverError(null);
      setStageAnalyzeError(null);
      if (!hadAccountBefore) {
        hasLoadedOverviewRef.current = false;
        hasLoadedTodayRef.current = false;
        setActiveTab("coach");
        setPracticeMode("drills");
        setActiveGuidedStep(null);
        setGuidedStepInteracted(false);
        setStudyPhase("all");
        setStudyGuide(null);
        setTrainCategory("all");
        setTrainTheme(null);
        setGamePly(null);
        pinnedGameIdRef.current = null;
        setStudyModalTarget(null);
        setLiveTabStudyCoach(null);
        setLiveModalStudyCoach(null);
        setLiveDrillCoach(null);
        setStudyCoachOpenRequest(null);
        setDrillCoachOpenRequest(null);
        setOverviewFilters(DEFAULT_OVERVIEW_FILTERS);
        setOverviewData(null);
        setFilters(EMPTY_GAME_FILTERS);
        setActiveDrilldown(null);
        setPage(1);
        setRailOpen(true);
        setMobileView("list");
        prevAnalysisRef.current = null;
      }
      lastSyncProgressRef.current = null;
      await refreshAccounts();
      await refreshAnalysisStatus();
      setGamesRefreshNonce((n) => n + 1);
      setOverviewRefreshNonce((n) => n + 1);
    },
    [accounts.length, refreshAccounts, refreshAnalysisStatus]
  );

  const handleTriggerAccountSync = useCallback(
    async (targetAccountId: number, mode: SyncMode) => {
      setSyncError(null);
      setDismissedSyncRunId(null);
      try {
        const run = await triggerSync(targetAccountId, mode);
        setLatestSync(run);
        setAccounts((prev) =>
          prev.map((a) =>
            a.id === targetAccountId
              ? {
                  ...a,
                  active_sync: isSyncStatusActive(run.status),
                  latest_sync_run: run,
                }
              : a
          )
        );
      } catch (err) {
        setSyncError(getErrorMessage(err, "Unable to start sync."));
      }
    },
    []
  );

  const handleTriggerSync = useCallback(
    async (mode: SyncMode) => {
      if (accounts.length === 0) return;
      const uaOk =
        health === null ? true : health.chesscom_user_agent.configured;
      const syncable = accounts.filter(
        (a) => a.platform === "lichess" || (a.platform === "chesscom" && uaOk)
      );
      if (syncable.length === 0) return;
      setSyncError(null);
      setDismissedSyncRunId(null);
      for (const acc of syncable) {
        await handleTriggerAccountSync(acc.id, mode);
      }
    },
    [accounts, health, handleTriggerAccountSync]
  );

  const handleUnlink = useCallback(async () => {
    const target = unlinkTarget ?? account;
    if (!target) return;
    await unlinkAccount(target.id);
    detailCacheRef.current.clear();
    const remaining = await getAccounts().catch(() =>
      accounts.filter((a) => a.id !== target.id)
    );
    setAccounts(remaining);
    setUnlinkTarget(null);
    setSyncError(null);
    setDismissedSyncRunId(null);
    setAnalysisPopoverError(null);
    setStageAnalyzeError(null);
    lastSyncProgressRef.current = null;

    if (remaining.length > 0) {
      setLatestSync(remaining[0].latest_sync_run ?? null);
      await refreshAnalysisStatus();
      setGamesRefreshNonce((n) => n + 1);
      setOverviewRefreshNonce((n) => n + 1);
      return;
    }

    hasLoadedOverviewRef.current = false;
    hasLoadedTodayRef.current = false;
    setLatestSync(null);
    setAnalysisStatus(null);
    prevAnalysisRef.current = null;
    setActiveTab("coach");
    setPracticeMode("drills");
    setActiveGuidedStep(null);
    setGuidedStepInteracted(false);
    setTodayPlan(null);
    setStudyPhase("all");
    setStudyGuide(null);
    setTrainCategory("all");
    setTrainTheme(null);
    setGamePly(null);
    pinnedGameIdRef.current = null;
    setStudyModalTarget(null);
    setLiveTabStudyCoach(null);
    setLiveModalStudyCoach(null);
    setLiveDrillCoach(null);
    setStudyCoachOpenRequest(null);
    setDrillCoachOpenRequest(null);
    setOverviewFilters(DEFAULT_OVERVIEW_FILTERS);
    setOverviewData(null);
    setOverviewError(null);
    setFilters(EMPTY_GAME_FILTERS);
    setActiveDrilldown(null);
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
  }, [account, accounts, refreshAnalysisStatus, unlinkTarget]);

  const handlePgnImported = useCallback(
    (_res: ImportPgnResponse) => {
      detailCacheRef.current.clear();
      void refreshAnalysisStatus();
      setGamesRefreshNonce((n) => n + 1);
      setOverviewRefreshNonce((n) => n + 1);
    },
    [refreshAnalysisStatus]
  );

  const handleOpenImportedGame = useCallback(
    (gameId: number) => {
      pinnedGameIdRef.current = gameId;
      setActiveDrilldown(null);
      setFilters(EMPTY_GAME_FILTERS);
      setPage(1);
      setSelectedGameId(gameId);
      setGamePly(null);
      setActiveTab("games");
      setMobileView("board");
      commitNavHistory(
        {
          ...navStateRef.current,
          tab: "games",
          gameId,
          gamePly: null,
          mobileView: "board",
          drilldown: null,
        },
        "push"
      );
    },
    [commitNavHistory]
  );

  const handleDeleteUploadedGame = useCallback(
    async (gameId: number) => {
      await deleteUploadedGame(gameId);
      detailCacheRef.current.delete(gameId);
      if (selectedGameIdRef.current === gameId) {
        pinnedGameIdRef.current = null;
        setSelectedGameId(null);
        setSelectedDetail(null);
      }
      await refreshAnalysisStatus();
      setGamesRefreshNonce((n) => n + 1);
      setOverviewRefreshNonce((n) => n + 1);
    },
    [refreshAnalysisStatus]
  );

  const handleRequestAnalyze = useCallback(
    async (
      gameId: number,
      options?: { target_depth?: number; depth_preset?: DepthPreset; force?: boolean }
    ) => {
      setStageAnalyzeBusy(true);
      setStageAnalyzeError(null);
      try {
        const res = await enqueueGameAnalysis(gameId, options);
        detailCacheRef.current.delete(gameId);

        setSelectedDetail((prev) =>
          prev && prev.id === gameId
            ? {
                ...prev,
                analysis_status: res.analysis_status,
                analysis_target_depth: res.target_depth,
                analysis_error: null,
              }
            : prev
        );

        await refreshAnalysisStatus();
        setGamesRefreshNonce((n) => n + 1);
        if (res.action === "already_analyzed") {
          setDetailRetryNonce((n) => n + 1);
        }
      } catch (err) {
        setStageAnalyzeError(
          getErrorMessage(err, "Unable to queue game analysis.")
        );
      } finally {
        setStageAnalyzeBusy(false);
      }
    },
    [refreshAnalysisStatus]
  );

  const handleUpdateAnalysisSettings = useCallback(
    async (payload: {
      background_paused?: boolean;
      default_depth?: number;
      default_depth_preset?: DepthPreset;
      coaching_level?: CoachingLevelSetting;
    }) => {
      setAnalysisPopoverBusy(true);
      setAnalysisPopoverError(null);
      try {
        const next = await updateAnalysisSettings(payload);
        applyAnalysisStatus(next);
        if (payload.coaching_level !== undefined) {
          setStudyRefreshNonce((n) => n + 1);
          setTrainRefreshNonce((n) => n + 1);
        }
      } catch (err) {
        setAnalysisPopoverError(
          getErrorMessage(err, "Unable to update analysis settings.")
        );
      } finally {
        setAnalysisPopoverBusy(false);
      }
    },
    [applyAnalysisStatus]
  );

  const handleEnqueueBatchAnalysis = useCallback(
    async (scope: BatchAnalysisScope) => {
      setAnalysisPopoverBusy(true);
      setAnalysisPopoverError(null);
      try {
        const res = await enqueueBatchAnalysis({ scope });
        invalidateStaleDetailCache([selectedGameIdRef.current]);
        applyAnalysisStatus(res.status);
        setGamesRefreshNonce((n) => n + 1);
        const currentStatus = selectedGameStatusRef.current;
        if (
          selectedGameIdRef.current !== null &&
          (currentStatus === "pending" || currentStatus === "failed")
        ) {
          setDetailRetryNonce((n) => n + 1);
        }
      } catch (err) {
        setAnalysisPopoverError(
          getErrorMessage(err, "Unable to queue batch analysis.")
        );
      } finally {
        setAnalysisPopoverBusy(false);
      }
    },
    [applyAnalysisStatus, invalidateStaleDetailCache]
  );

  const handleFiltersChange = useCallback((next: GameFiltersState) => {
    pinnedGameIdRef.current = null;
    setGamePly(null);
    setActiveDrilldown(null);
    setFilters(next);
    setPage(1);
  }, []);

  const handleResetFilters = useCallback(() => {
    pinnedGameIdRef.current = null;
    setGamePly(null);
    setActiveDrilldown(null);
    setFilters(EMPTY_GAME_FILTERS);
    setPage(1);
  }, []);

  const handleClearDrilldown = useCallback(() => {
    hasLoadedGamesRef.current = false;
    pinnedGameIdRef.current = null;
    setGamePly(null);
    setGamesData(null);
    setSelectedDetail(null);
    setSelectedGameId(null);
    setActiveDrilldown(null);
    setPage(1);
    commitNavHistory(
      { ...navStateRef.current, gameId: null, gamePly: null, drilldown: null },
      "replace"
    );
  }, [commitNavHistory]);

  const handleOverviewDrilldown = useCallback(
    (descriptor: GameDrilldownDescriptor) => {
      hasLoadedGamesRef.current = false;
      pinnedGameIdRef.current = null;
      setGamePly(null);
      setStudyModalTarget(null);
      setStudyCoachOpenRequest(null);
      setLiveDrillCoach(null);
      setDrillCoachOpenRequest(null);
      setGamesData(null);
      setSelectedDetail(null);
      setSelectedGameId(null);
      setFilters(EMPTY_GAME_FILTERS);
      setActiveDrilldown(descriptor);
      setPage(1);
      setRailOpen(true);
      setMobileView("list");
      setActiveTab("games");
      commitNavHistory(
        {
          tab: "games",
          practiceMode: navStateRef.current.practiceMode,
          section: navStateRef.current.section,
          gameId: null,
          gamePly: null,
          mobileView: "list",
          drilldown: descriptor,
          studyPhase: navStateRef.current.studyPhase,
          studyGuide: navStateRef.current.studyGuide,
          trainCategory: navStateRef.current.trainCategory,
          trainTheme: navStateRef.current.trainTheme,
        },
        "push"
      );
    },
    [commitNavHistory]
  );

  const clearDrillCoachState = useCallback(() => {
    setLiveDrillCoach(null);
    setDrillCoachOpenRequest(null);
  }, []);

  const handleSelectPracticeMode = useCallback(
    (nextMode: PracticeModeTab) => {
      clearDrillCoachState();
      setPracticeMode(nextMode);
      setActiveTab("practice");
      commitNavHistory(
        {
          ...navStateRef.current,
          tab: "practice",
          practiceMode: nextMode,
        },
        "push"
      );
    },
    [commitNavHistory, clearDrillCoachState]
  );

  const handlePracticeTheme = useCallback(
    (themeKey: string) => {
      setStudyModalTarget(null);
      setStudyCoachOpenRequest(null);
      clearDrillCoachState();
      setTrainCategory("all");
      setTrainTheme(themeKey || null);
      setPracticeMode("drills");
      setActiveTab("practice");
      commitNavHistory(
        {
          ...navStateRef.current,
          tab: "practice",
          practiceMode: "drills",
          trainCategory: "all",
          trainTheme: themeKey || null,
        },
        "push"
      );
    },
    [commitNavHistory, clearDrillCoachState]
  );

  const handleSelectTrainCategory = useCallback(
    (category: TrainingCategoryFilter) => {
      clearDrillCoachState();
      setTrainCategory(category);
      setTrainTheme(null);
      commitNavHistory(
        {
          ...navStateRef.current,
          tab: "practice",
          practiceMode: "drills",
          trainCategory: category,
          trainTheme: null,
        },
        "push"
      );
    },
    [commitNavHistory, clearDrillCoachState]
  );

  const handleSelectTrainTheme = useCallback(
    (themeKey: string | null) => {
      clearDrillCoachState();
      setTrainTheme(themeKey);
      if (themeKey !== null) {
        setTrainCategory("all");
      }
      commitNavHistory(
        {
          ...navStateRef.current,
          tab: "practice",
          practiceMode: "drills",
          trainCategory: themeKey !== null ? "all" : navStateRef.current.trainCategory,
          trainTheme: themeKey,
        },
        "push"
      );
    },
    [commitNavHistory, clearDrillCoachState]
  );

  const handleOpenGameAtPly = useCallback(
    (gameId: number, plyNumber: number) => {
      pinnedGameIdRef.current = gameId;
      setStudyModalTarget(null);
      setStudyCoachOpenRequest(null);
      clearDrillCoachState();
      setActiveDrilldown(null);
      setSelectedGameId(gameId);
      setGamePly(plyNumber);
      setMobileView("board");
      setActiveTab("games");
      commitNavHistory(
        {
          ...navStateRef.current,
          tab: "games",
          gameId,
          gamePly: plyNumber,
          drilldown: null,
          mobileView: "board",
        },
        "push"
      );
    },
    [commitNavHistory]
  );

  const handleAskCoachDrillPosition = useCallback(
    (target: DrillCoachTarget) => {
      const context: LiveDrillCoachContext = {
        gameId: target.gameId,
        anchorPly: target.plyNumber,
        anchorLabel: target.anchorLabel,
      };
      setLiveDrillCoach(context);
      setDrillCoachOpenRequest({
        nonce: Date.now() + Math.random(),
        context,
      });
    },
    []
  );

  const handleSelectStudyPhase = useCallback(
    (nextPhase: StudyPhaseTab) => {
      setStudyPhase(nextPhase);
      setStudyGuide(null);
      setStudyCoachOpenRequest(null);
      setPracticeMode("guides");
      setActiveTab("practice");
      commitNavHistory(
        {
          ...navStateRef.current,
          tab: "practice",
          practiceMode: "guides",
          studyPhase: nextPhase,
          studyGuide: null,
        },
        "push"
      );
    },
    [commitNavHistory]
  );

  const handleOpenStudyGuideInTab = useCallback(
    (phase: StudyPhaseTab, slug: string) => {
      setStudyPhase(phase);
      setStudyGuide(slug);
      setPracticeMode("guides");
      setActiveTab("practice");
      setStudyCoachOpenRequest(null);
      commitNavHistory(
        {
          ...navStateRef.current,
          tab: "practice",
          practiceMode: "guides",
          studyPhase: phase,
          studyGuide: slug,
        },
        "push"
      );
    },
    [commitNavHistory]
  );

  const handleCloseStudyGuideInTab = useCallback(() => {
    setStudyGuide(null);
    setStudyCoachOpenRequest(null);
    commitNavHistory(
      {
        ...navStateRef.current,
        tab: "practice",
        practiceMode: "guides",
        studyGuide: null,
      },
      "push"
    );
  }, [commitNavHistory]);

  const handleOpenOpeningGuideModal = useCallback(
    (familyKey: string, color: PlayerColor) => {
      setStudyModalTarget({ kind: "opening", familyKey, color });
    },
    []
  );

  const handleOpenPhaseGuideModal = useCallback((slug: string) => {
    setStudyModalTarget({ kind: "guide", slug });
  }, []);

  const handleOpenModalInStudyTab = useCallback(
    (target: StudyModalTarget, category?: string) => {
      setStudyModalTarget(null);
      if (target.kind === "opening") {
        handleOpenStudyGuideInTab("openings", target.familyKey);
      } else {
        const nextPhase: StudyPhaseTab = category
          ? apiCategoryToStudyPhase(category)
          : "all";
        handleOpenStudyGuideInTab(nextPhase, target.slug);
      }
    },
    [handleOpenStudyGuideInTab]
  );

  const handleAskCoachStudyPosition = useCallback(
    (context: LiveStudyCoachContext) => {
      setStudyCoachOpenRequest({
        nonce: Date.now() + Math.random(),
        context,
      });
    },
    []
  );

  const handleSelectWorkspaceTab = useCallback(
    (nextTab: WorkspaceTab) => {
      if (nextTab === "coach") {
        setActiveGuidedStep(null);
        setGuidedStepInteracted(false);
        setTodayRefreshNonce((n) => n + 1);
      } else if (nextTab !== navStateRef.current.tab || activeGuidedStep !== null) {
        setActiveGuidedStep(null);
        setGuidedStepInteracted(false);
      }
      if (nextTab === navStateRef.current.tab) return;
      setActiveTab(nextTab);
      setStudyModalTarget(null);
      setStudyCoachOpenRequest(null);
      clearDrillCoachState();
      commitNavHistory(
        {
          ...navStateRef.current,
          tab: nextTab,
        },
        "push"
      );
    },
    [activeGuidedStep, commitNavHistory, clearDrillCoachState]
  );

  const handleOpenInLab = useCallback(
    (rootFen: string, movesUci: string[], label?: string) => {
      setLabSeed({
        rootFen,
        movesUci,
        label,
        nonce: Date.now() + Math.random(),
      });
      setPracticeMode("board");
      setActiveTab("practice");
      setStudyModalTarget(null);
      setStudyCoachOpenRequest(null);
      clearDrillCoachState();
      commitNavHistory(
        {
          ...navStateRef.current,
          tab: "practice",
          practiceMode: "board",
        },
        "push"
      );
    },
    [commitNavHistory, clearDrillCoachState]
  );

  const handleStartTodayStep = useCallback(
    (step: TodayPlanStep) => {
      const action = step.action;
      if (action.kind === "analyze_batch") {
        void handleEnqueueBatchAnalysis("latest_50");
        return;
      }
      setActiveGuidedStep(step.step_number);
      setGuidedStepInteracted(false);
      if (action.kind === "open_game" && action.game_id) {
        handleOpenGameAtPly(action.game_id, action.ply_number ?? 0);
        return;
      }
      if (action.kind === "practice_drills") {
        setTrainCategory("all");
        setTrainTheme(action.theme_key ?? null);
        handleSelectPracticeMode("drills");
        return;
      }
      if (action.kind === "practice_openings") {
        const targetColor = action.color === "black" ? "black" : "white";
        setRepertoireTarget({
          color: targetColor,
          movesUci: action.moves_uci ?? [],
          nonce: Date.now(),
        });
        setAutoStartRepertoire({ mode: "leaks", nonce: Date.now() });
        handleSelectPracticeMode("openings");
        return;
      }
      if (action.kind === "practice_guide") {
        if (action.guide_slug) {
          handleOpenStudyGuideInTab("all", action.guide_slug);
        } else {
          handleSelectPracticeMode("guides");
        }
      }
    },
    [
      handleEnqueueBatchAnalysis,
      handleOpenGameAtPly,
      handleOpenStudyGuideInTab,
      handleSelectPracticeMode,
    ]
  );

  const handleMarkGuidedStepDone = useCallback(
    async (explicitStepKey?: "review_game" | "study_guide") => {
      const activeStepObj = todayPlan?.steps.find(
        (s) => s.step_number === activeGuidedStep
      );
      const stepKey =
        explicitStepKey ??
        (activeStepObj?.step_key === "review_game" ||
        activeStepObj?.step_key === "study_guide"
          ? activeStepObj.step_key
          : null);
      if (!stepKey || markingGuidedDone) return;
      setMarkingGuidedDone(true);
      try {
        const updated = await completeTodayStep({ step_key: stepKey });
        setTodayPlan(updated);
      } catch {
        // Keep user moving smoothly even on transient error
      } finally {
        setMarkingGuidedDone(false);
      }
    },
    [activeGuidedStep, markingGuidedDone, todayPlan]
  );

  const handleGuidedQuizCompleted = useCallback(() => {
    const activeStepObj = todayPlan?.steps.find(
      (s) => s.step_number === activeGuidedStep
    );
    if (
      activeStepObj?.step_key === "review_game" &&
      activeStepObj.status !== "completed"
    ) {
      void handleMarkGuidedStepDone("review_game");
    }
  }, [activeGuidedStep, handleMarkGuidedStepDone, todayPlan]);

  const handleGuidedDrillResolved = useCallback(() => {
    setTodayRefreshNonce((n) => n + 1);
  }, []);

  const handleGuidedRepertoireCompleted = useCallback(() => {
    setTodayRefreshNonce((n) => n + 1);
  }, []);

  const introUserKey = authUser?.id
    ? `u-${authUser.id}`
    : account?.normalized_username || "local";

  useEffect(() => {
    if (!account) return;
    if (!hasSeenAppIntro(introUserKey)) {
      setAppIntroOpen(true);
    }
  }, [account, introUserKey]);

  const handleCloseAppIntro = useCallback(() => {
    markAppIntroSeen(introUserKey);
    setAppIntroOpen(false);
  }, [introUserKey]);

  const handleCoachNavigationAction = useCallback(
    (action: CoachNavigationAction) => {
      setActiveGuidedStep(null);
      setGuidedStepInteracted(false);
      switch (action.kind) {
        case "train_theme": {
          if (action.theme_key && action.theme_key !== "all") {
            handlePracticeTheme(action.theme_key);
          } else {
            handleSelectPracticeMode("drills");
          }
          break;
        }
        case "repertoire_tree": {
          const targetColor = action.color === "black" ? "black" : "white";
          setRepertoireTarget({
            color: targetColor,
            movesUci: action.moves_uci ?? [],
            nonce: Date.now(),
          });
          setAutoStartRepertoire(null);
          handleSelectPracticeMode("openings");
          break;
        }
        case "study_guide": {
          if (action.study_slug) {
            handleOpenStudyGuideInTab("all", action.study_slug);
          } else {
            handleSelectPracticeMode("guides");
          }
          break;
        }
        case "opening_guide": {
          if (action.opening_family_key) {
            handleOpenOpeningGuideModal(
              action.opening_family_key,
              action.color === "black" ? "black" : "white"
            );
          } else {
            handleSelectPracticeMode("guides");
          }
          break;
        }
        case "games_drilldown": {
          if (action.drilldown) {
            handleOverviewDrilldown(action.drilldown);
          } else {
            handleSelectWorkspaceTab("games");
          }
          break;
        }
        case "overview_section": {
          const sec = action.overview_section ?? "summary";
          if (sec === "coach") {
            handleSelectWorkspaceTab("coach");
            break;
          }
          setActiveTab("insights");
          setOverviewSection(sec);
          commitNavHistory(
            {
              ...navStateRef.current,
              tab: "insights",
              section: sec,
            },
            "push"
          );
          break;
        }
        case "analyze": {
          handleSelectPracticeMode("board");
          break;
        }
        case "analyze_batch": {
          void handleEnqueueBatchAnalysis("latest_50");
          break;
        }
      }
    },
    [
      commitNavHistory,
      handleEnqueueBatchAnalysis,
      handleOpenOpeningGuideModal,
      handleOpenStudyGuideInTab,
      handleOverviewDrilldown,
      handlePracticeTheme,
      handleSelectPracticeMode,
      handleSelectWorkspaceTab,
    ]
  );

  const handleSelectOverviewSection = useCallback(
    (nextSection: OverviewSectionTab) => {
      if (
        navStateRef.current.tab === "insights" &&
        nextSection === navStateRef.current.section
      ) {
        return;
      }
      setOverviewSection(nextSection);
      commitNavHistory(
        {
          ...navStateRef.current,
          tab: "insights",
          section: nextSection,
        },
        "push"
      );
    },
    [commitNavHistory]
  );

  const handleRetryOverview = useCallback(() => {
    if (health === null) {
      void fetchHealth();
    }
    void refreshAccounts();
    setOverviewRefreshNonce((n) => n + 1);
  }, [health, fetchHealth, refreshAccounts]);

  const handleRetryLoad = useCallback(() => {
    if (health === null) {
      void fetchHealth();
    }
    void refreshAccounts();
    setGamesRefreshNonce((n) => n + 1);
  }, [health, fetchHealth, refreshAccounts]);

  const handleSelectGame = useCallback(
    (game: GameListItem) => {
      const nextMobileView: "list" | "board" = !isDesktop ? "board" : mobileView;
      pinnedGameIdRef.current = null;
      setGamePly(null);
      setSelectedGameId(game.id);
      if (!isDesktop) {
        setMobileView("board");
      }
      commitNavHistory(
        {
          ...navStateRef.current,
          tab: "games",
          gameId: game.id,
          gamePly: null,
          mobileView: nextMobileView,
        },
        "push"
      );
    },
    [isDesktop, mobileView, commitNavHistory]
  );

  const handleRetryDetail = useCallback(() => {
    if (selectedGameId !== null) {
      detailCacheRef.current.delete(selectedGameId);
      setDetailRetryNonce((n) => n + 1);
    }
  }, [selectedGameId]);

  const handleToggleRail = useCallback(() => {
    if (!isDesktop) {
      const nextView: "list" | "board" = mobileView === "board" ? "list" : "board";
      setMobileView(nextView);
      commitNavHistory(
        {
          ...navStateRef.current,
          tab: "games",
          mobileView: nextView,
        },
        "push"
      );
      return;
    }
    setRailOpen((prev) => !prev);
  }, [isDesktop, mobileView, commitNavHistory]);

  const handleBackToList = useCallback(() => {
    setMobileView("list");
    commitNavHistory(
      {
        ...navStateRef.current,
        tab: "games",
        mobileView: "list",
      },
      "push"
    );
  }, [commitNavHistory]);

  const handleBrandClick = useCallback(() => {
    if (account) {
      setActiveTab("coach");
      setActiveGuidedStep(null);
      setGuidedStepInteracted(false);
      setTodayRefreshNonce((n) => n + 1);
      setStudyPhase("all");
      setStudyGuide(null);
      setTrainCategory("all");
      setTrainTheme(null);
      setGamePly(null);
      pinnedGameIdRef.current = null;
      setStudyModalTarget(null);
      setLiveTabStudyCoach(null);
      setLiveModalStudyCoach(null);
      setLiveDrillCoach(null);
      setStudyCoachOpenRequest(null);
      setDrillCoachOpenRequest(null);
      setOverviewSection("summary");
      commitNavHistory(
        {
          ...navStateRef.current,
          tab: "coach",
          section: "summary",
        },
        "push"
      );
    }
  }, [account, commitNavHistory]);

  const activeFilterCount =
    countActiveFilters(filters) + (activeDrilldown ? 1 : 0);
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
  const syncBannerMessage = showSyncBanner
    ? getSyncBannerMessage(syncError, syncRunIssue)
    : "";

  const railVisibilityClass = getRailVisibilityClass(mobileView, railOpen);

  const stageVisibilityClass =
    mobileView === "board" ? "flex" : "hidden min-[900px]:flex";

  const emptyStageReason = getEmptyStageReason(
    activeFilterCount,
    gamesData?.total ?? 0
  );

  const activeBandInfo = useMemo(
    () => resolveActiveBandInfo(analysisStatus?.coaching_level, overviewData),
    [analysisStatus?.coaching_level, overviewData]
  );

  const activeGuidedStepObj =
    activeGuidedStep !== null && todayPlan
      ? (todayPlan.steps.find((s) => s.step_number === activeGuidedStep) ?? null)
      : null;
  const canMarkGuidedDone = Boolean(
    activeGuidedStepObj &&
      (activeGuidedStepObj.step_key === "review_game" ||
        activeGuidedStepObj.step_key === "study_guide")
  );

  return (
    <div
      className={`${
        account && activeTab !== "games"
          ? "min-h-screen min-h-[100dvh]"
          : "h-screen h-[100dvh] overflow-hidden"
      } flex flex-col bg-[#121110] text-[#EFECE6] text-sm`}
    >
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
          className="shrink-0 px-4 sm:px-5 py-2 bg-[#181614] border-b border-[#2F2724] flex items-center gap-2.5 text-xs text-[#CA6C6C]"
        >
          <span className="min-w-0 leading-snug">
            {!health.database.ok && "Database connection unavailable. "}
            {!health.engine.ok &&
              `Stockfish engine unavailable${health.engine.error ? ` (${health.engine.error})` : ""}.`}
          </span>
        </div>
      )}

      {/* Single 52px Top Studio Bar (+ 2px brass hairline directly below while syncing) */}
      <TopStudioBar
        account={account}
        accounts={accounts}
        activeTab={activeTab}
        onSelectTab={handleSelectWorkspaceTab}
        latestSync={latestSync}
        health={health}
        healthError={healthError}
        userAgentConfigured={userAgentConfigured}
        railOpen={isDesktop ? railOpen : mobileView === "list"}
        analysisStatus={analysisStatus}
        analysisBusy={analysisPopoverBusy}
        analysisError={analysisPopoverError}
        onBrandClick={handleBrandClick}
        onToggleRail={handleToggleRail}
        onTriggerSync={handleTriggerSync}
        onTriggerAccountSync={handleTriggerAccountSync}
        onRequestUnlink={() => {
          if (account) setUnlinkTarget(account);
        }}
        onRequestUnlinkAccount={(target) => setUnlinkTarget(target)}
        onConnectAccount={handleConnect}
        onOpenUploadPgn={() => setUploadPgnOpen(true)}
        onUpdateAnalysisSettings={handleUpdateAnalysisSettings}
        onEnqueueBatchAnalysis={handleEnqueueBatchAnalysis}
        onOpenAccountMenu={() => {
          void refreshAnalysisStatus();
        }}
        authMode={authMode}
        authUser={authUser}
        onOpenAccountSettings={() => setAccountSettingsOpen(true)}
        onOpenAdminConsole={() => setAdminConsoleOpen(true)}
        onOpenShortcuts={() => setShortcutsOpen(true)}
        onOpenAppGuide={() => setAppIntroOpen(true)}
        onSignOut={onSignOut}
      />

      {/* Non-fatal transient inline sync warning/error banner (never hidden inside closed popover) */}
      {showSyncBanner && (
        <div
          role="alert"
          className={`shrink-0 px-4 sm:px-5 py-2 border-b flex items-center justify-between gap-3 text-xs ${
            syncRunIssue?.status === "partial" && !syncError
              ? "bg-[#191714] border-[#332B1E] text-[#C89B54]"
              : "bg-[#181614] border-[#2F2724] text-[#CA6C6C]"
          }`}
        >
          <span className="min-w-0 leading-snug truncate">
            {syncBannerMessage}
          </span>

          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              disabled={isSyncing || !userAgentConfigured}
              onClick={() => {
                void handleTriggerSync(syncRunIssue?.mode ?? "incremental");
              }}
              className="h-6 px-2.5 rounded-[4px] bg-[#1E1C19] hover:bg-[#272420] border border-[#34302A] text-xs font-medium text-[#EFECE6] inline-flex items-center gap-1.5 disabled:opacity-50 transition-colors cursor-pointer"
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

      {/* Guided Session Return Strip (active when stepping into a Coach daily step) */}
      <Suspense fallback={null}>
        {account &&
          activeTab !== "coach" &&
          activeGuidedStep !== null &&
          todayPlan && (
            <GuidedSessionStrip
              plan={todayPlan}
              activeStepNumber={activeGuidedStep}
              hasInteracted={guidedStepInteracted}
              canMarkDone={canMarkGuidedDone}
              markingDone={markingGuidedDone}
              onBackToToday={() => handleSelectWorkspaceTab("coach")}
              onMarkStepDone={() => void handleMarkGuidedStepDone()}
              onContinueNextStep={handleStartTodayStep}
              onFinishSession={() => handleSelectWorkspaceTab("coach")}
            />
          )}
      </Suspense>

      {/* Main Content Region */}
      <Suspense
        fallback={
          <main
            aria-label="Loading view"
            className="flex-1 min-h-0 flex items-center justify-center bg-[#121110] text-xs text-[#8E887E]"
          >
            Loading…
          </main>
        }
      >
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
      ) : activeTab === "coach" ? (
        <CoachView
          account={account}
          todayPlan={todayPlan}
          todayLoading={todayLoading}
          todayError={todayError}
          filters={overviewFilters}
          onFiltersChange={setOverviewFilters}
          overviewData={overviewData}
          coachStatus={coachStatus}
          isSyncing={isSyncing}
          analysisStatus={analysisStatus}
          analysisBusy={analysisPopoverBusy}
          onRetryToday={() => setTodayRefreshNonce((n) => n + 1)}
          onSyncNow={() => {
            void handleTriggerSync("incremental");
          }}
          onStartStep={handleStartTodayStep}
          onOpenInsights={() => handleSelectWorkspaceTab("insights")}
          onOpenPracticeDrills={() => handleSelectPracticeMode("drills")}
          onAnalyzeLatest50={() => handleEnqueueBatchAnalysis("latest_50")}
          onDrilldown={handleOverviewDrilldown}
          onOpenOpeningGuide={handleOpenOpeningGuideModal}
          onNavigateCoachAction={handleCoachNavigationAction}
        />
      ) : activeTab === "insights" ? (
        <OverviewView
          account={account}
          authMode={authMode}
          filters={overviewFilters}
          onFiltersChange={setOverviewFilters}
          data={overviewData}
          loading={overviewLoading}
          refreshing={overviewRefreshing}
          error={overviewError}
          isSyncing={isSyncing}
          analysisStatus={analysisStatus}
          analysisBusy={analysisPopoverBusy}
          analysisError={analysisPopoverError}
          coachStatus={coachStatus}
          sectionTab={overviewSection}
          onSectionTabChange={handleSelectOverviewSection}
          onRetry={handleRetryOverview}
          onSyncNow={() => {
            void handleTriggerSync("incremental");
          }}
          onAnalyzeLatest50={() => handleEnqueueBatchAnalysis("latest_50")}
          onResumeAnalysis={() =>
            handleUpdateAnalysisSettings({ background_paused: false })
          }
          onDrilldown={handleOverviewDrilldown}
          onOpenOpeningGuide={handleOpenOpeningGuideModal}
          onOpenStudyGuide={handleOpenPhaseGuideModal}
          onPracticeTheme={(themeKey) => {
            if (themeKey) {
              handlePracticeTheme(themeKey);
            } else {
              handleSelectPracticeMode("drills");
            }
          }}
          onOpenGameAtPly={handleOpenGameAtPly}
          onOpenInAnalyze={(movesUci, label) => {
            handleOpenInLab(STANDARD_START_FEN, movesUci, label);
          }}
          onOpenOpeningTrainer={(side) => {
            setRepertoireTarget({ color: side, movesUci: [], nonce: Date.now() });
            setAutoStartRepertoire(null);
            handleSelectPracticeMode("openings");
          }}
          onNavigateCoachAction={handleCoachNavigationAction}
          repertoireTarget={repertoireTarget}
          onOpenAccountSettings={
            authMode === "multiuser"
              ? () => setAccountSettingsOpen(true)
              : undefined
          }
        />
      ) : activeTab === "practice" ? (
        <PracticeView
          mode={practiceMode}
          onSelectMode={handleSelectPracticeMode}
          focusedSession={activeGuidedStep !== null}
          trainCategory={trainCategory}
          trainTheme={trainTheme}
          trainRefreshNonce={trainRefreshNonce}
          analysisBusy={analysisPopoverBusy}
          onSelectTrainCategory={handleSelectTrainCategory}
          onSelectTrainTheme={handleSelectTrainTheme}
          onAnalyzeLatest50={() => handleEnqueueBatchAnalysis("latest_50")}
          onOpenStudyGuideModal={handleOpenPhaseGuideModal}
          onOpenGameAtPly={handleOpenGameAtPly}
          onDrilldown={handleOverviewDrilldown}
          onAskCoachDrill={handleAskCoachDrillPosition}
          onActiveDrillChange={clearDrillCoachState}
          onDrillCompleted={handleGuidedDrillResolved}
          overviewFilters={overviewFilters}
          repertoireTarget={repertoireTarget}
          autoStartRepertoireMode={autoStartRepertoire?.mode ?? null}
          autoStartRepertoireNonce={autoStartRepertoire?.nonce ?? 0}
          onOpenInAnalyze={(movesUci, label) => {
            handleOpenInLab(STANDARD_START_FEN, movesUci, label);
          }}
          onRepertoireDrillCompleted={handleGuidedRepertoireCompleted}
          studyPhase={studyPhase}
          studyGuide={studyGuide}
          coachingLevel={analysisStatus?.coaching_level ?? "auto"}
          coachDrawerOpen={coachDrawerOpen}
          studyRefreshNonce={studyRefreshNonce}
          onSelectStudyPhase={handleSelectStudyPhase}
          onOpenStudyGuideInTab={handleOpenStudyGuideInTab}
          onCloseStudyGuideInTab={handleCloseStudyGuideInTab}
          onChangeCoachingLevel={async (level) => {
            await handleUpdateAnalysisSettings({ coaching_level: level });
          }}
          onPracticeTheme={handlePracticeTheme}
          onAskCoachStudyPosition={handleAskCoachStudyPosition}
          onLiveTabStudyCoachChange={setLiveTabStudyCoach}
          labSeed={labSeed}
          activeBand={activeBandInfo.band}
          activeBandLabel={activeBandInfo.label}
          engineName={health?.engine.name?.trim() || "Stockfish 17.1"}
          onLiveLabCoachChange={setLiveLabCoach}
        />
      ) : (
        <main className="flex-1 min-h-0 flex overflow-hidden">
          <GameRail
            account={account}
            games={games}
            selectedGameId={selectedGameId}
            onSelectGame={handleSelectGame}
            filters={filters}
            activeDrilldown={activeDrilldown}
            onClearDrilldown={handleClearDrilldown}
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
            onOpenUploadPgn={() => setUploadPgnOpen(true)}
            className={railVisibilityClass}
          />

          <BoardStage
            game={selectedGame}
            detail={selectedDetail}
            detailLoading={detailLoading}
            detailError={detailError}
            activeDrilldown={activeDrilldown}
            isVisible={isDesktop || mobileView === "board"}
            engineName={health?.engine.name?.trim() || "Stockfish 17.1"}
            defaultDepth={analysisStatus?.default_depth ?? 14}
            minDepth={analysisStatus?.min_depth ?? 10}
            maxDepth={analysisStatus?.max_depth ?? 24}
            deepDepth={analysisStatus?.deep_depth ?? 20}
            analysisActionLoading={stageAnalyzeBusy}
            analysisActionError={stageAnalyzeError}
            coachStatus={coachStatus}
            initialPly={gamePly}
            activeBand={activeBandInfo.band}
            activeBandLabel={activeBandInfo.label}
            onRetryDetail={handleRetryDetail}
            onRequestAnalyze={handleRequestAnalyze}
            onSaveDefaultDepth={async (depth) => {
              await handleUpdateAnalysisSettings({ default_depth: depth });
            }}
            onBackToList={handleBackToList}
            onLiveCoachContextChange={setLiveGameCoach}
            onOpenOpeningGuide={handleOpenOpeningGuideModal}
            onOpenInLab={handleOpenInLab}
            onDeleteUploadedGame={handleDeleteUploadedGame}
            onGuidedGameInteraction={() => setGuidedStepInteracted(true)}
            onGuidedQuizCompleted={handleGuidedQuizCompleted}
            emptyReason={emptyStageReason}
            className={stageVisibilityClass}
          />
        </main>
      )}
      </Suspense>

      {/* Contextual Study Guide Modal (z-40, strictly beneath FloatingCoachDrawer z-50) */}
      <Suspense fallback={null}>
      {account && studyModalTarget && (
        <StudyGuideModal
          target={studyModalTarget}
          coachingLevel={analysisStatus?.coaching_level ?? "auto"}
          refreshNonce={studyRefreshNonce}
          coachDrawerOpen={coachDrawerOpen}
          onClose={() => {
            setStudyModalTarget(null);
            setStudyCoachOpenRequest(null);
          }}
          onOpenInStudyTab={handleOpenModalInStudyTab}
          onDrilldown={handleOverviewDrilldown}
          onPracticeTheme={handlePracticeTheme}
          onAskCoachPosition={handleAskCoachStudyPosition}
          onLiveStudyContextChange={setLiveModalStudyCoach}
        />
      )}

      {/* Persistent Floating Ask Coach Drawer (bottom-right on every page) */}
      {account && (
        <FloatingCoachDrawer
          activeTab={activeTab}
          practiceMode={practiceMode}
          hasStudyModalOpen={studyModalTarget !== null}
          mobileAboveBottomBar={activeTab === "games" && !isDesktop && mobileView === "list"}
          overviewSection={overviewSection}
          overviewFilters={overviewFilters}
          studyOpenRequest={studyCoachOpenRequest}
          drillOpenRequest={drillCoachOpenRequest}
          onOpenChange={setCoachDrawerOpen}
          coachStatus={coachStatus}
          onDrilldown={handleOverviewDrilldown}
          onNavigateCoachAction={handleCoachNavigationAction}
        />
      )}

      {/* Newcomer Welcome & App Guide Modal */}
      {account && appIntroOpen && (
        <AppIntroModal open={appIntroOpen} onClose={handleCloseAppIntro} />
      )}

      {/* Keyboard Shortcuts Cheat Sheet (`?`) */}
      {account && shortcutsOpen && (
        <ShortcutsModal open={shortcutsOpen} onOpenChange={setShortcutsOpen} />
      )}

      {/* Unlink Confirmation Dialog */}
      {unlinkTarget && (
        <UnlinkAccountDialog
          account={unlinkTarget}
          open={unlinkOpen}
          onOpenChange={(nextOpen) => {
            if (!nextOpen) setUnlinkTarget(null);
          }}
          onUnlink={handleUnlink}
        />
      )}

      {/* Manual PGN / OTB Upload Modal (available only after connecting an account) */}
      {account && uploadPgnOpen && (
        <UploadPgnModal
          open={uploadPgnOpen}
          onOpenChange={setUploadPgnOpen}
          defaultPlayerHint={accounts.map((a) => a.display_username).join(", ")}
          onImported={handlePgnImported}
          onOpenGame={handleOpenImportedGame}
        />
      )}

      {authMode === "multiuser" && accountSettingsOpen && (
        <AccountSettingsModal
          open={accountSettingsOpen}
          onOpenChange={setAccountSettingsOpen}
          user={authUser}
          onAccountDeleted={onForceSignedOut}
          onSignedOutAll={onForceSignedOut}
          onByokChanged={() => {
            void getCoachStatus()
              .then((st) => setCoachStatus(st))
              .catch(() => {});
          }}
        />
      )}

      {authMode === "multiuser" &&
        authUser?.role === "admin" &&
        adminConsoleOpen && (
          <AdminConsoleModal
            open={adminConsoleOpen}
            onOpenChange={setAdminConsoleOpen}
          />
        )}
      </Suspense>
    </div>
  );
}

function parseAuthTokenRoute():
  | { kind: "invite"; token: string }
  | { kind: "reset"; token: string }
  | null {
  if (typeof window === "undefined") return null;
  const pathname = window.location.pathname;
  const params = new URLSearchParams(window.location.search);
  const token = (params.get("token") || "").trim();
  if (!token) return null;
  if (pathname === "/invite") return { kind: "invite", token };
  if (pathname === "/reset-password") return { kind: "reset", token };
  return null;
}

export function App() {
  const [authChecking, setAuthChecking] = useState(true);
  const [authMode, setAuthMode] = useState<AuthMode>("local");
  const [authUser, setAuthUser] = useState<AuthUserRead | null>(null);
  const [authenticated, setAuthenticated] = useState(false);
  const [sessionExpired, setSessionExpired] = useState(false);
  const [authBootError, setAuthBootError] = useState<string | null>(null);
  const [bootRetryNonce, setBootRetryNonce] = useState(0);
  const [tokenRoute, setTokenRoute] = useState(parseAuthTokenRoute);

  const clearTokenRouteToRoot = useCallback(() => {
    setTokenRoute(null);
    if (typeof window !== "undefined") {
      window.history.replaceState(null, "", "/");
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setAuthChecking(true);
    setAuthBootError(null);

    getAuthStatus(controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return;
        setAuthMode(res.auth_mode);
        setAuthUser(res.user ?? null);
        setAuthenticated(res.authenticated);
        setSessionExpired(false);
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        setAuthBootError(
          getErrorMessage(err, "Unable to reach the Chess Study Room service.")
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setAuthChecking(false);
        }
      });

    return () => controller.abort();
  }, [bootRetryNonce]);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setAuthenticated(false);
      setAuthUser(null);
      setSessionExpired(true);
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  const handleSignOut = useCallback(async () => {
    try {
      await logout();
    } catch {
      // Clear client session view even on transient network errors.
    } finally {
      setAuthenticated(false);
      setAuthUser(null);
      setSessionExpired(false);
    }
  }, []);

  const handleForceSignedOut = useCallback(() => {
    setAuthenticated(false);
    setAuthUser(null);
    setSessionExpired(false);
  }, []);

  if (authChecking) {
    return (
      <main
        aria-label="Checking session"
        className="min-h-screen min-h-[100dvh] flex items-center justify-center bg-[#121110] text-xs text-[#8E887E]"
      >
        Loading workspace…
      </main>
    );
  }

  if (authBootError) {
    return (
      <main
        aria-label="Service unavailable"
        className="min-h-screen min-h-[100dvh] flex items-center justify-center bg-[#121110] p-6 text-[#EFECE6]"
      >
        <div className="w-full max-w-[380px] space-y-3">
          <h1 className="text-lg font-bold tracking-[-0.02em]">
            Unable to reach Chess Study Room
          </h1>
          <p className="text-sm text-[#8E887E] leading-relaxed">
            {authBootError}
          </p>
          <button
            type="button"
            onClick={() => setBootRetryNonce((n) => n + 1)}
            className="h-10 px-4 rounded-[4px] bg-[#C89B54] hover:bg-[#D5AA64] text-[#121110] text-xs font-bold transition-colors cursor-pointer"
          >
            Try again
          </button>
        </div>
      </main>
    );
  }

  if (authMode === "multiuser" && tokenRoute?.kind === "invite") {
    return (
      <Suspense fallback={<div className="min-h-screen bg-[#121110]" />}>
        <InviteAcceptView
          token={tokenRoute.token}
          onAccepted={(res) => {
            clearTokenRouteToRoot();
            setAuthUser(res.user ?? null);
            setSessionExpired(false);
            setAuthenticated(true);
          }}
          onBackToSignIn={clearTokenRouteToRoot}
        />
      </Suspense>
    );
  }

  if (authMode === "multiuser" && tokenRoute?.kind === "reset") {
    return (
      <Suspense fallback={<div className="min-h-screen bg-[#121110]" />}>
        <ResetPasswordView
          token={tokenRoute.token}
          onBackToSignIn={clearTokenRouteToRoot}
        />
      </Suspense>
    );
  }

  if (!authenticated) {
    return (
      <Suspense fallback={<div className="min-h-screen bg-[#121110]" />}>
        <SignInView
          authMode={authMode}
          sessionExpired={sessionExpired}
          onAuthenticated={(res?: AuthStatusResponse) => {
            if (res?.user !== undefined) {
              setAuthUser(res.user ?? null);
            }
            setSessionExpired(false);
            setAuthenticated(true);
          }}
        />
      </Suspense>
    );
  }

  return (
    <AuthenticatedWorkspace
      authMode={authMode}
      authUser={authUser}
      onSignOut={handleSignOut}
      onForceSignedOut={handleForceSignedOut}
    />
  );
}

export default App;
