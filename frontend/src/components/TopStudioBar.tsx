import { memo, useState, type FormEvent } from "react";
import * as Popover from "@radix-ui/react-popover";
import { Loader2, Plus, Upload } from "lucide-react";
import { getErrorMessage } from "../api/client";
import type {
  AnalysisStatus,
  AuthMode,
  AuthUserRead,
  BatchAnalysisScope,
  CoachingLevelSetting,
  HealthResponse,
  LinkedAccountSummary,
  SyncMode,
  SyncRun,
  WorkspaceTab,
} from "../api/types";
import {
  formatNumber,
  formatPlatformLabel,
  formatRelativeSyncTime,
  isSyncStatusActive,
} from "../utils/format";
import { safeExternalGameHref } from "../utils/safeUrl";
import { BrandMark } from "./BrandMark";

interface TopStudioBarProps {
  account: LinkedAccountSummary | null;
  accounts?: LinkedAccountSummary[];
  activeTab: WorkspaceTab;
  onSelectTab: (tab: WorkspaceTab) => void;
  latestSync: SyncRun | null;
  health: HealthResponse | null;
  healthError: string | null;
  userAgentConfigured: boolean;
  railOpen: boolean;
  analysisStatus: AnalysisStatus | null;
  analysisBusy: boolean;
  analysisError: string | null;
  onBrandClick: () => void;
  onToggleRail: () => void;
  onTriggerSync: (mode: SyncMode) => Promise<void>;
  onTriggerAccountSync?: (accountId: number, mode: SyncMode) => Promise<void>;
  onRequestUnlink: () => void;
  onRequestUnlinkAccount?: (account: LinkedAccountSummary) => void;
  onConnectAccount?: (
    username: string,
    platform: "chesscom" | "lichess"
  ) => Promise<void>;
  onOpenUploadPgn?: () => void;
  onUpdateAnalysisSettings: (payload: {
    background_paused?: boolean;
    default_depth?: number;
    coaching_level?: CoachingLevelSetting;
  }) => Promise<void>;
  onEnqueueBatchAnalysis: (scope: BatchAnalysisScope) => Promise<void>;
  onOpenAccountMenu?: () => void;
  authMode?: AuthMode;
  authUser?: AuthUserRead | null;
  onOpenAccountSettings?: () => void;
  onOpenAdminConsole?: () => void;
  onOpenShortcuts?: () => void;
  onOpenAppGuide?: () => void;
  onSignOut?: () => Promise<void> | void;
}

function getSyncDotClass(isSyncing: boolean, hasSyncProblem: boolean): string {
  if (isSyncing) {
    return "bg-[#C89B54] motion-safe:animate-pulse";
  }
  if (hasSyncProblem) {
    return "bg-[#CA6C6C]";
  }
  return "bg-[#68A27E]";
}

function getSyncButtonTitle(
  userAgentConfigured: boolean,
  isSyncing: boolean
): string {
  if (!userAgentConfigured) {
    return "Configure CHESSCOM_USER_AGENT before syncing";
  }
  if (isSyncing) {
    return "Archive sync in progress";
  }
  return "Sync latest games";
}

function getSyncMetaText(
  account: LinkedAccountSummary | null,
  latestSync: SyncRun | null,
  isSyncing: boolean,
  hasSyncProblem: boolean
): string {
  if (!account) {
    return "";
  }
  if (isSyncing) {
    if (latestSync && latestSync.archives_total > 0) {
      return `Syncing ${formatNumber(latestSync.archives_processed)}/${formatNumber(latestSync.archives_total)} archives · ${formatNumber(latestSync.games_imported)} imported`;
    }
    return "Starting archive sync…";
  }
  if (hasSyncProblem && latestSync) {
    const prefix =
      latestSync.status === "partial" ? "Partial sync" : "Sync failed";
    const detail = latestSync.error_message
      ? ` · ${latestSync.error_message}`
      : ` · ${formatNumber(account.games_count)} ${account.games_count === 1 ? "game" : "games"}`;
    return `${prefix}${detail}`;
  }
  const parts = [
    formatRelativeSyncTime(account.last_synced_at),
    `${formatNumber(account.games_count)} ${account.games_count === 1 ? "game" : "games"}`,
  ];
  if (latestSync && latestSync.games_skipped_variant > 0) {
    parts.push(
      `${formatNumber(latestSync.games_skipped_variant)} ${latestSync.games_skipped_variant === 1 ? "variant" : "variants"} skipped`
    );
  }
  return parts.join(" · ");
}

function getEngineStatusDisplay(
  health: HealthResponse | null,
  healthError: string | null
): { label: string; colorClass: string } {
  if (health) {
    if (health.engine.ok) {
      const engineName = health.engine.name?.trim() || "Stockfish";
      return {
        label: `${engineName} · Ready`,
        colorClass: "text-[#68A27E]",
      };
    }
    return { label: "Unavailable", colorClass: "text-[#CA6C6C]" };
  }
  if (healthError) {
    return { label: "Unavailable", colorClass: "text-[#CA6C6C]" };
  }
  return { label: "Checking…", colorClass: "text-[#8E887E]" };
}

export const TopStudioBar = memo(function TopStudioBar({
  account,
  accounts,
  activeTab,
  onSelectTab,
  latestSync,
  health,
  healthError,
  userAgentConfigured,
  railOpen,
  analysisStatus,
  analysisBusy,
  analysisError,
  onBrandClick,
  onToggleRail,
  onTriggerSync,
  onTriggerAccountSync,
  onRequestUnlink,
  onRequestUnlinkAccount,
  onConnectAccount,
  onOpenUploadPgn,
  onUpdateAnalysisSettings,
  onEnqueueBatchAnalysis,
  onOpenAccountMenu,
  authMode = "local",
  authUser = null,
  onOpenAccountSettings,
  onOpenAdminConsole,
  onOpenShortcuts,
  onOpenAppGuide,
  onSignOut,
}: TopStudioBarProps) {
  const [accountOpen, setAccountOpen] = useState(false);
  const [addingPlatform, setAddingPlatform] = useState<
    "chesscom" | "lichess" | null
  >(null);
  const [addUsername, setAddUsername] = useState("");
  const [addBusy, setAddBusy] = useState(false);
  const [addError, setAddError] = useState<string | null>(null);

  const connectedAccounts =
    accounts && accounts.length > 0 ? accounts : account ? [account] : [];
  const hasChessCom = connectedAccounts.some((a) => a.platform === "chesscom");
  const hasLichess = connectedAccounts.some((a) => a.platform === "lichess");
  const missingPlatform: "chesscom" | "lichess" | null = !hasLichess
    ? "lichess"
    : !hasChessCom
      ? "chesscom"
      : null;

  const isSyncing = Boolean(
    connectedAccounts.some(
      (a) => a.active_sync || isSyncStatusActive(a.latest_sync_run?.status)
    ) || isSyncStatusActive(latestSync?.status)
  );
  const syncStatus = latestSync?.status ?? null;
  const hasSyncProblem =
    !isSyncing &&
    (syncStatus === "partial" ||
      syncStatus === "failed" ||
      connectedAccounts.some(
        (a) =>
          a.latest_sync_run?.status === "partial" ||
          a.latest_sync_run?.status === "failed"
      ));

  const progressPercent =
    isSyncing && latestSync && latestSync.archives_total > 0
      ? Math.min(
          100,
          Math.max(
            8,
            Math.round(
              (latestSync.archives_processed / latestSync.archives_total) * 100
            )
          )
        )
      : null;

  const syncDotClass = getSyncDotClass(isSyncing, hasSyncProblem);
  const canSyncAnyAccount = connectedAccounts.some(
    (a) => a.platform === "lichess" || userAgentConfigured
  );
  const syncButtonTitle = getSyncButtonTitle(canSyncAnyAccount, isSyncing);

  const { label: engineLabel, colorClass: engineColorClass } =
    getEngineStatusDisplay(health, healthError);

  const syncDisabled = isSyncing || !canSyncAnyAccount;

  async function handleSubmitAddAccount(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!addingPlatform || !onConnectAccount) return;
    const trimmed = addUsername.trim();
    if (!trimmed) {
      setAddError(`Enter your ${formatPlatformLabel(addingPlatform)} username.`);
      return;
    }
    setAddBusy(true);
    setAddError(null);
    try {
      await onConnectAccount(trimmed, addingPlatform);
      setAddUsername("");
      setAddingPlatform(null);
    } catch (err) {
      setAddError(
        getErrorMessage(
          err,
          `Could not connect ${formatPlatformLabel(addingPlatform)} account.`
        )
      );
    } finally {
      setAddBusy(false);
    }
  }

  const backgroundPaused = analysisStatus?.background_paused ?? false;
  const coachingLevel: CoachingLevelSetting =
    analysisStatus?.coaching_level ?? "auto";
  const activeCoachingBand = analysisStatus?.active_coaching_band ?? "club";
  const bandDisplayName =
    activeCoachingBand === "beginner"
      ? "Beginner"
      : activeCoachingBand === "improver"
        ? "Improver"
        : activeCoachingBand === "advanced"
          ? "Advanced"
          : "Club";
  const analyzedCount = analysisStatus?.analyzed_games ?? 0;
  const totalCount = analysisStatus?.total_games ?? account?.games_count ?? 0;
  const queuedCount = analysisStatus?.queued_games ?? 0;
  const runningCount = analysisStatus?.running_games ?? 0;
  const remainingCount =
    (analysisStatus?.pending_games ?? 0) + (analysisStatus?.failed_games ?? 0);

  const analysisSubParts: string[] = [];
  if (runningCount > 0) {
    analysisSubParts.push("Analyzing…");
  }
  if (queuedCount > 0) {
    analysisSubParts.push(`${formatNumber(queuedCount)} queued`);
  }
  if (backgroundPaused) {
    analysisSubParts.push("Paused");
  }
  if (analysisStatus && analysisStatus.failed_games > 0) {
    analysisSubParts.push(`${formatNumber(analysisStatus.failed_games)} failed`);
  }
  const analysisSubLine = analysisSubParts.join(" · ");

  return (
    <>
      <header className="sticky top-0 z-30 shrink-0 bg-[#161513] border-b border-[#272420] pt-[env(safe-area-inset-top,0px)] pl-[env(safe-area-inset-left,0px)] pr-[env(safe-area-inset-right,0px)] select-none">
        <div className="h-[52px] px-2.5 sm:px-5 flex items-center justify-between gap-1.5 sm:gap-3">
        {/* Left: Sightline Knight Brand Mark + Four-Tab Nav + Games Rail Toggle (Games tab only) */}
        <div className="flex items-center gap-1.5 sm:gap-4 min-w-0">
          <button
            type="button"
            onClick={onBrandClick}
            aria-label="Chess Study Room home"
            className="flex items-center rounded-[4px] focus:outline-none shrink-0"
          >
            <BrandMark compactOnMobile={Boolean(account)} />
          </button>

          {account && (
            <nav
              aria-label="Primary workspace navigation"
              className="flex items-center h-[52px] pl-2 sm:pl-4 border-l border-[#272420] gap-0.5 sm:gap-1.5 overflow-x-auto"
            >
              {(
                [
                  ["overview", "Overview"],
                  ["games", "Games"],
                  ["study", "Study"],
                  ["train", "Train"],
                  ["analyze", "Analyze"],
                ] as const
              ).map(([tabKey, label]) => {
                const isActive = activeTab === tabKey;
                return (
                  <button
                    key={tabKey}
                    type="button"
                    data-tour-target={`tab-${tabKey}`}
                    aria-current={isActive ? "page" : undefined}
                    onClick={() => onSelectTab(tabKey)}
                    className={`relative h-full px-1.5 sm:px-3 text-[12.5px] font-semibold transition-colors flex items-center whitespace-nowrap cursor-pointer ${
                      isActive
                        ? "text-[#EFECE6]"
                        : "text-[#8E887E] hover:text-[#D6D1C7]"
                    }`}
                  >
                    <span>{label}</span>
                    {isActive && (
                      <span
                        aria-hidden="true"
                        className="absolute left-1 right-1 sm:left-2.5 sm:right-2.5 bottom-0 h-[2px] bg-[#C89B54]"
                      />
                    )}
                  </button>
                );
              })}
            </nav>
          )}

          {account && activeTab === "games" && (
            <div className="hidden min-[900px]:flex items-center pl-3 border-l border-[#272420]">
              <button
                type="button"
                onClick={onToggleRail}
                aria-label="Toggle game list"
                aria-pressed={railOpen}
                title="Toggle game list (L)"
                className={`h-7 px-2 rounded-[4px] flex items-center gap-1.5 text-xs font-semibold transition-colors ${
                  railOpen
                    ? "text-[#EFECE6] bg-[#22201C]"
                    : "text-[#9A948A] hover:text-[#EFECE6] hover:bg-[#22201C]"
                }`}
              >
                <svg
                  width="14"
                  height="14"
                  viewBox="0 0 16 16"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.4"
                  aria-hidden="true"
                >
                  <rect
                    x="1.75"
                    y="2.25"
                    width="12.5"
                    height="11.5"
                    rx="1.5"
                  />
                  <line x1="6" y1="2.25" x2="6" y2="13.75" />
                </svg>
                <span>Games</span>
                <span className="tabular text-[#6F6A62]">
                  {formatNumber(totalCount)}
                </span>
              </button>
            </div>
          )}
        </div>

        {/* Right: Quick Sync + Account / Workspace Popover */}
        {account && (
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              disabled={syncDisabled}
              title={syncButtonTitle}
              onClick={() => {
                void onTriggerSync("incremental");
              }}
              className="hidden min-[520px]:flex h-8 px-3 rounded-[4px] bg-[#211F1B] hover:bg-[#2A2722] border border-[#322E28] text-xs font-semibold text-[#EFECE6] transition-colors items-center gap-2 disabled:opacity-55 disabled:cursor-not-allowed"
            >
              <span
                className={`w-1.5 h-1.5 rounded-full shrink-0 ${syncDotClass}`}
                aria-hidden="true"
              />
              <span>{isSyncing ? "Syncing…" : "Sync"}</span>
            </button>

            <Popover.Root
              open={accountOpen}
              onOpenChange={(nextOpen) => {
                setAccountOpen(nextOpen);
                if (nextOpen) {
                  onOpenAccountMenu?.();
                }
              }}
            >
              <Popover.Trigger asChild>
                <button
                  type="button"
                  aria-label={`Account menu for ${account.display_username}`}
                  className="h-8 px-1 sm:px-2.5 rounded-[4px] hover:bg-[#211F1B] text-xs font-semibold text-[#D6D1C7] hover:text-[#EFECE6] transition-colors flex items-center gap-1 sm:gap-1.5 max-w-[78px] sm:max-w-[164px]"
                >
                  <span className="truncate">{account.display_username}</span>
                  <svg
                    width="12"
                    height="12"
                    viewBox="0 0 16 16"
                    fill="none"
                    stroke="#8E887E"
                    strokeWidth="1.6"
                    aria-hidden="true"
                    className="shrink-0"
                  >
                    <path
                      d="M4.5 6.5L8 10L11.5 6.5"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                  </svg>
                </button>
              </Popover.Trigger>

              <Popover.Portal>
                <Popover.Content
                  side="bottom"
                  align="end"
                  sideOffset={8}
                  className="z-50 w-[288px] max-w-[calc(100vw-2rem)] max-h-[calc(100dvh-72px)] overflow-y-auto bg-[#1A1916] border border-[#322E28] rounded-[6px] shadow-2xl text-[#EFECE6]"
                >
                  {/* Connected chess accounts (Chess.com & Lichess side-by-side) */}
                  <div className="divide-y divide-[#272420] border-b border-[#272420]">
                    {connectedAccounts.map((acc) => {
                      const accRun =
                        acc.id === account.id
                          ? (latestSync ?? acc.latest_sync_run)
                          : acc.latest_sync_run;
                      const accSyncing = Boolean(
                        acc.active_sync || isSyncStatusActive(accRun?.status)
                      );
                      const accProblem =
                        !accSyncing &&
                        (accRun?.status === "partial" ||
                          accRun?.status === "failed");
                      const accProfileUrl =
                        safeExternalGameHref(acc.platform_profile_url) ||
                        (acc.platform === "lichess"
                          ? `https://lichess.org/@/${encodeURIComponent(acc.display_username)}`
                          : `https://www.chess.com/member/${encodeURIComponent(acc.display_username)}`);
                      const accSyncDisabled =
                        accSyncing ||
                        (acc.platform === "chesscom" && !userAgentConfigured);
                      const accMeta = getSyncMetaText(
                        acc,
                        accRun,
                        accSyncing,
                        accProblem
                      );

                      return (
                        <div key={acc.id} className="p-3 space-y-2">
                          <div>
                            <div className="flex items-center justify-between gap-2">
                              {accProfileUrl ? (
                                <a
                                  href={accProfileUrl}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="text-[13.5px] font-bold text-[#EFECE6] hover:text-[#C89B54] transition-colors truncate"
                                >
                                  {acc.display_username} ↗
                                </a>
                              ) : (
                                <span className="text-[13.5px] font-bold text-[#EFECE6] truncate">
                                  {acc.display_username}
                                </span>
                              )}
                              <span className="text-xs text-[#7D776E] shrink-0">
                                {formatPlatformLabel(acc.platform)}
                              </span>
                            </div>
                            <p
                              className={`mt-0.5 text-xs tabular leading-snug ${
                                accProblem ? "text-[#E39A9A]" : "text-[#8E887E]"
                              }`}
                            >
                              {accMeta}
                            </p>
                          </div>

                          <div className="-mx-1.5 flex items-center gap-1 flex-wrap">
                            <button
                              type="button"
                              disabled={accSyncDisabled}
                              onClick={() => {
                                setAccountOpen(false);
                                if (onTriggerAccountSync) {
                                  void onTriggerAccountSync(
                                    acc.id,
                                    "incremental"
                                  );
                                } else {
                                  void onTriggerSync("incremental");
                                }
                              }}
                              className="px-2 py-1 rounded-[4px] text-xs font-semibold text-[#EFECE6] hover:bg-[#24221E] disabled:opacity-45 disabled:hover:bg-transparent disabled:cursor-not-allowed transition-colors cursor-pointer"
                            >
                              Sync latest
                            </button>
                            <button
                              type="button"
                              disabled={accSyncDisabled}
                              onClick={() => {
                                setAccountOpen(false);
                                if (onTriggerAccountSync) {
                                  void onTriggerAccountSync(acc.id, "full");
                                } else {
                                  void onTriggerSync("full");
                                }
                              }}
                              className="px-2 py-1 rounded-[4px] text-xs text-[#B6B0A6] hover:bg-[#24221E] hover:text-[#EFECE6] disabled:opacity-45 disabled:hover:bg-transparent disabled:cursor-not-allowed transition-colors cursor-pointer"
                            >
                              Full refresh
                            </button>
                            <button
                              type="button"
                              disabled={accSyncing}
                              onClick={() => {
                                setAccountOpen(false);
                                if (onRequestUnlinkAccount) {
                                  onRequestUnlinkAccount(acc);
                                } else {
                                  onRequestUnlink();
                                }
                              }}
                              className="ml-auto px-2 py-1 rounded-[4px] text-xs text-[#CA6C6C] hover:bg-[#2A1F1E] disabled:opacity-45 disabled:hover:bg-transparent disabled:cursor-not-allowed transition-colors cursor-pointer"
                            >
                              Unlink…
                            </button>
                          </div>
                          {accSyncing && (
                            <p className="text-[11px] text-[#7D776E]">
                              Wait for active sync to finish to unlink
                            </p>
                          )}
                        </div>
                      );
                    })}
                  </div>

                  {/* Secondary account connect & manual PGN upload */}
                  {((missingPlatform && onConnectAccount) ||
                    onOpenUploadPgn) && (
                    <div className="p-1.5 border-b border-[#272420] space-y-0.5">
                      {missingPlatform && onConnectAccount && !addingPlatform && (
                        <button
                          type="button"
                          onClick={() => {
                            setAddingPlatform(missingPlatform);
                            setAddUsername("");
                            setAddError(null);
                          }}
                          className="w-full text-left px-2.5 py-1.5 rounded-[4px] text-xs font-semibold text-[#C89B54] hover:bg-[#24221E] transition-colors inline-flex items-center gap-1.5 cursor-pointer"
                        >
                          <Plus className="w-3.5 h-3.5" aria-hidden="true" />
                          <span>
                            Connect {formatPlatformLabel(missingPlatform)}…
                          </span>
                        </button>
                      )}

                      {addingPlatform && onConnectAccount && (
                        <form
                          onSubmit={(e) => {
                            void handleSubmitAddAccount(e);
                          }}
                          className="px-2 py-2 space-y-1.5 bg-[#151412] rounded-[4px] border border-[#2C2924]"
                        >
                          <div className="flex items-center justify-between text-[11px] font-semibold text-[#B6B0A6]">
                            <span>
                              Connect {formatPlatformLabel(addingPlatform)}
                            </span>
                            <button
                              type="button"
                              disabled={addBusy}
                              onClick={() => {
                                setAddingPlatform(null);
                                setAddError(null);
                              }}
                              className="text-[#8E887E] hover:text-[#EFECE6]"
                            >
                              Cancel
                            </button>
                          </div>
                          <div className="flex gap-1.5">
                            <input
                              type="text"
                              value={addUsername}
                              onChange={(e) => {
                                setAddUsername(e.target.value);
                                if (addError) setAddError(null);
                              }}
                              disabled={addBusy}
                              placeholder={
                                addingPlatform === "lichess"
                                  ? "Lichess username"
                                  : "Chess.com username"
                              }
                              spellCheck={false}
                              className="flex-1 min-w-0 h-7 px-2 rounded-[3px] bg-[#1A1916] border border-[#322E28] focus:border-[#C89B54] text-xs text-[#EFECE6] placeholder-[#5E5952] focus:outline-none"
                            />
                            <button
                              type="submit"
                              disabled={addBusy}
                              className="h-7 px-2.5 rounded-[3px] bg-[#C89B54] hover:bg-[#D5AA64] text-[#121110] text-xs font-bold inline-flex items-center justify-center shrink-0 disabled:opacity-60 cursor-pointer"
                            >
                              {addBusy ? (
                                <Loader2
                                  className="w-3 h-3 motion-safe:animate-spin"
                                  aria-hidden="true"
                                />
                              ) : (
                                "Add"
                              )}
                            </button>
                          </div>
                          {addError && (
                            <p
                              role="alert"
                              className="text-[11px] leading-snug text-[#E39A9A]"
                            >
                              {addError}
                            </p>
                          )}
                        </form>
                      )}

                      {onOpenUploadPgn && (
                        <button
                          type="button"
                          onClick={() => {
                            setAccountOpen(false);
                            onOpenUploadPgn();
                          }}
                          className="w-full text-left px-2.5 py-1.5 rounded-[4px] text-xs font-semibold text-[#EFECE6] hover:bg-[#24221E] transition-colors inline-flex items-center gap-1.5 cursor-pointer"
                        >
                          <Upload
                            className="w-3.5 h-3.5 text-[#8E887E]"
                            aria-hidden="true"
                          />
                          <span>Upload PGN / OTB games…</span>
                        </button>
                      )}
                    </div>
                  )}

                  {/* Quiet local analysis controls (zero canvas banners) */}
                  <div className="p-3 border-b border-[#272420] space-y-2.5">
                    <div className="space-y-0.5">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-bold text-[#EFECE6]">
                          Analysis
                        </span>
                        <span className="text-xs text-[#9A948A] tabular">
                          Analyzed {formatNumber(analyzedCount)} of{" "}
                          {formatNumber(totalCount)}
                        </span>
                      </div>
                      {analysisSubLine && (
                        <div className="flex items-center gap-1.5 text-[11px] text-[#7D776E] tabular">
                          {runningCount > 0 && (
                            <span
                              className="w-1.5 h-1.5 rounded-full bg-[#C89B54] motion-safe:animate-pulse shrink-0"
                              aria-hidden="true"
                            />
                          )}
                          <span>{analysisSubLine}</span>
                        </div>
                      )}
                    </div>

                    {/* Pause/Resume & opt-in batch actions */}
                    <div className="-mx-1.5 space-y-0.5">
                      <button
                        type="button"
                        disabled={analysisBusy}
                        onClick={() => {
                          void onUpdateAnalysisSettings({
                            background_paused: !backgroundPaused,
                          });
                        }}
                        className="w-full text-left px-2.5 py-1.5 rounded-[4px] text-xs font-semibold text-[#EFECE6] hover:bg-[#24221E] disabled:opacity-45 disabled:hover:bg-transparent disabled:cursor-not-allowed transition-colors"
                      >
                        {backgroundPaused
                          ? "Resume background analysis"
                          : "Pause background analysis"}
                      </button>
                      <button
                        type="button"
                        disabled={remainingCount === 0 || analysisBusy}
                        onClick={() => {
                          void onEnqueueBatchAnalysis("latest_50");
                        }}
                        className="w-full text-left px-2.5 py-1.5 rounded-[4px] text-xs text-[#B6B0A6] hover:bg-[#24221E] hover:text-[#EFECE6] disabled:opacity-45 disabled:hover:bg-transparent disabled:cursor-not-allowed transition-colors"
                      >
                        Analyze latest 50
                      </button>
                      <button
                        type="button"
                        disabled={remainingCount === 0 || analysisBusy}
                        onClick={() => {
                          void onEnqueueBatchAnalysis("all_remaining");
                        }}
                        className="w-full text-left px-2.5 py-1.5 rounded-[4px] text-xs text-[#B6B0A6] hover:bg-[#24221E] hover:text-[#EFECE6] disabled:opacity-45 disabled:hover:bg-transparent disabled:cursor-not-allowed transition-colors"
                      >
                        Analyze all remaining
                      </button>
                    </div>

                    {analysisError && (
                      <p
                        role="alert"
                        className="text-[11px] leading-snug text-[#E39A9A]"
                      >
                        {analysisError}
                      </p>
                    )}
                  </div>

                  {/* Quiet Coaching Level preference (Auto from rating or manual band) */}
                  <div className="p-3 border-b border-[#272420] space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <label
                        htmlFor="account-coaching-level"
                        className="text-xs font-bold text-[#EFECE6]"
                      >
                        Coaching level
                      </label>
                      <span className="text-[11px] text-[#8E887E]">
                        {coachingLevel === "auto"
                          ? `Auto · ${bandDisplayName}`
                          : bandDisplayName}
                      </span>
                    </div>
                    <select
                      id="account-coaching-level"
                      aria-label="Coaching level"
                      disabled={analysisBusy}
                      value={coachingLevel}
                      onChange={(e) => {
                        void onUpdateAnalysisSettings({
                          coaching_level: e.target
                            .value as CoachingLevelSetting,
                        });
                      }}
                      className="w-full h-8 px-2.5 rounded-[4px] bg-[#141311] border border-[#2D2924] hover:border-[#3E3932] text-xs text-[#EFECE6] focus:border-[#C89B54] focus:outline-none disabled:opacity-50"
                    >
                      <option value="auto">Auto (from rating)</option>
                      <option value="beginner">Beginner (&lt;900)</option>
                      <option value="improver">Improver (900–1399)</option>
                      <option value="club">Club (1400–1799)</option>
                      <option value="advanced">Advanced (1800+)</option>
                    </select>
                  </div>

                  {/* App guide, Shortcuts, Account settings, Admin console & Sign out */}
                  {(onOpenAppGuide || onOpenShortcuts || authMode !== "local") && (
                    <div className="p-1.5 border-b border-[#272420] space-y-0.5">
                      {onOpenAppGuide && (
                        <button
                          type="button"
                          onClick={() => {
                            setAccountOpen(false);
                            onOpenAppGuide();
                          }}
                          className="w-full text-left px-2.5 py-1.5 rounded-[4px] text-xs font-semibold text-[#D6D1C7] hover:text-[#EFECE6] hover:bg-[#24221E] transition-colors cursor-pointer"
                        >
                          App guide
                        </button>
                      )}
                      {onOpenShortcuts && (
                        <button
                          type="button"
                          onClick={() => {
                            setAccountOpen(false);
                            onOpenShortcuts();
                          }}
                          className="w-full flex items-center justify-between text-left px-2.5 py-1.5 rounded-[4px] text-xs font-semibold text-[#D6D1C7] hover:text-[#EFECE6] hover:bg-[#24221E] transition-colors cursor-pointer"
                        >
                          <span>Keyboard shortcuts</span>
                          <kbd className="px-1.5 py-0.5 rounded-[3px] border border-[#34302A] bg-[#161513] font-mono text-[10px] text-[#8E887E]">
                            ?
                          </kbd>
                        </button>
                      )}
                      {authMode === "multiuser" && onOpenAccountSettings && (
                        <button
                          type="button"
                          onClick={() => {
                            setAccountOpen(false);
                            onOpenAccountSettings();
                          }}
                          className="w-full text-left px-2.5 py-1.5 rounded-[4px] text-xs font-semibold text-[#EFECE6] hover:bg-[#24221E] transition-colors cursor-pointer"
                        >
                          Account &amp; AI Key (BYOK)
                        </button>
                      )}
                      {authMode === "multiuser" &&
                        authUser?.role === "admin" &&
                        onOpenAdminConsole && (
                          <button
                            type="button"
                            onClick={() => {
                              setAccountOpen(false);
                              onOpenAdminConsole();
                            }}
                            className="w-full text-left px-2.5 py-1.5 rounded-[4px] text-xs font-semibold text-[#E2BD7C] hover:bg-[#24221E] transition-colors cursor-pointer"
                          >
                            Admin Console
                          </button>
                        )}
                      {authMode !== "local" && onSignOut && (
                        <button
                          type="button"
                          onClick={() => {
                            setAccountOpen(false);
                            void onSignOut();
                          }}
                          className="w-full text-left px-2.5 py-1.5 rounded-[4px] text-xs font-semibold text-[#EFECE6] hover:bg-[#24221E] transition-colors cursor-pointer"
                        >
                          Sign out
                        </button>
                      )}
                    </div>
                  )}

                  {/* System status & non-affiliation notice */}
                  <div className="px-3.5 py-2.5 bg-[#151412] space-y-1.5 text-xs text-[#736D65]">
                    <div className="flex items-center justify-between gap-2">
                      <span>Local engine</span>
                      <span
                        className={`font-semibold truncate ${engineColorClass}`}
                      >
                        {engineLabel}
                      </span>
                    </div>
                    <p className="text-[11px] leading-snug text-[#68635B]">
                      Chess Study Room is an independent tool and is not affiliated with Chess.com or Lichess.
                    </p>
                  </div>
                </Popover.Content>
              </Popover.Portal>
            </Popover.Root>
          </div>
        )}

        {/* Quiet Account / Admin / Sign out when authenticated prior to linking Chess.com */}
        {!account && authMode !== "local" && (
          <div className="flex items-center gap-1 shrink-0">
            {authMode === "multiuser" && onOpenAccountSettings && (
              <button
                type="button"
                onClick={onOpenAccountSettings}
                className="h-8 px-2.5 rounded-[4px] hover:bg-[#211F1B] text-xs font-semibold text-[#C9C3B8] hover:text-[#EFECE6] transition-colors cursor-pointer"
              >
                Account &amp; AI Key
              </button>
            )}
            {authMode === "multiuser" &&
              authUser?.role === "admin" &&
              onOpenAdminConsole && (
                <button
                  type="button"
                  onClick={onOpenAdminConsole}
                  className="h-8 px-2.5 rounded-[4px] hover:bg-[#211F1B] text-xs font-semibold text-[#E2BD7C] hover:text-[#EFECE6] transition-colors cursor-pointer"
                >
                  Admin
                </button>
              )}
            {onSignOut && (
              <button
                type="button"
                onClick={() => {
                  void onSignOut();
                }}
                className="h-8 px-2.5 rounded-[4px] hover:bg-[#211F1B] text-xs font-semibold text-[#9A948A] hover:text-[#EFECE6] transition-colors cursor-pointer"
              >
                Sign out
              </button>
            )}
          </div>
        )}
        </div>
      </header>

      {/* 2px brass sync progress hairline directly beneath top bar while syncing */}
      {isSyncing && (
        <div
          role="progressbar"
          aria-label="Archive sync progress"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={progressPercent ?? undefined}
          className="shrink-0 h-[2px] w-full bg-[#1E1C19] overflow-hidden"
        >
          <div
            className={`h-full bg-[#C89B54] transition-all duration-300 ${
              progressPercent === null
                ? "w-1/3 motion-safe:animate-pulse"
                : ""
            }`}
            style={
              progressPercent !== null
                ? { width: `${progressPercent}%` }
                : undefined
            }
          />
        </div>
      )}
    </>
  );
});
