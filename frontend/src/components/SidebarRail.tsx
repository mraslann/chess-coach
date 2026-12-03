import { useState } from "react";
import * as Popover from "@radix-ui/react-popover";
import { Loader2, RefreshCw, X } from "lucide-react";
import type {
  ActiveView,
  HealthResponse,
  LinkedAccountSummary,
  SyncMode,
  SyncRun,
} from "../api/types";
import {
  formatNumber,
  formatRelativeSyncTime,
  formatUtcDateTime,
  isSyncStatusActive,
} from "../utils/format";

interface SidebarRailProps {
  activeView: ActiveView;
  onSelectView: (view: ActiveView) => void;
  account: LinkedAccountSummary | null;
  accountLoading: boolean;
  latestSync: SyncRun | null;
  syncError: string | null;
  onDismissSyncError: () => void;
  onTriggerSync: (mode: SyncMode) => Promise<void>;
  onRequestUnlink: () => void;
  health: HealthResponse | null;
  healthError: string | null;
  onCloseDrawer?: () => void;
}

export function SidebarRail({
  activeView,
  onSelectView,
  account,
  accountLoading,
  latestSync,
  syncError,
  onDismissSyncError,
  onTriggerSync,
  onRequestUnlink,
  health,
  healthError,
  onCloseDrawer,
}: SidebarRailProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [triggeringMode, setTriggeringMode] = useState<SyncMode | null>(null);

  const isSyncing = Boolean(
    account && (account.active_sync || isSyncStatusActive(latestSync?.status))
  );

  async function handleSyncClick(mode: SyncMode) {
    setMenuOpen(false);
    setTriggeringMode(mode);
    try {
      await onTriggerSync(mode);
    } finally {
      setTriggeringMode(null);
    }
  }

  function handleNavSelect(view: ActiveView) {
    onSelectView(view);
    onCloseDrawer?.();
  }

  // Sync status presentation
  const syncStatus = latestSync?.status ?? null;
  const isPartial = !isSyncing && syncStatus === "partial";
  const isFailed = !isSyncing && syncStatus === "failed";

  let statusDotClass = "bg-[#6BA583]";
  let statusText = formatRelativeSyncTime(account?.last_synced_at);

  if (isSyncing) {
    statusDotClass = "bg-[#C49A5C] motion-safe:animate-pulse";
    statusText =
      latestSync?.mode === "full" || triggeringMode === "full"
        ? "Full refresh…"
        : "Syncing…";
  } else if (isPartial) {
    statusDotClass = "bg-[#C49A5C]";
    statusText = "Partial sync";
  } else if (isFailed) {
    statusDotClass = "bg-[#C86A6A]";
    statusText = "Sync failed";
  } else if (!account?.last_synced_at) {
    statusDotClass = "bg-[#6B655D]";
  }

  const archivesChecked = latestSync
    ? Math.min(
        latestSync.archives_total,
        latestSync.archives_processed + latestSync.archives_unchanged
      )
    : 0;
  const progressPercent =
    latestSync && latestSync.archives_total > 0
      ? Math.round((archivesChecked / latestSync.archives_total) * 100)
      : 0;

  let engineLabel = "Local Stockfish";
  let engineStateText = "Checking…";
  let engineStateClass = "text-[#918B81]";

  if (health?.engine.ok) {
    engineLabel = health.engine.name || "Stockfish";
    engineStateText = "Ready";
    engineStateClass = "text-[#6BA583] font-semibold";
  } else if (health && !health.engine.ok) {
    engineLabel = health.engine.name || "Stockfish";
    engineStateText = "Unavailable";
    engineStateClass = "text-[#C86A6A] font-semibold";
  } else if (healthError) {
    engineStateText = "Offline";
    engineStateClass = "text-[#C86A6A] font-semibold";
  }

  return (
    <div className="h-full bg-[#181714] flex flex-col justify-between select-none">
      <div>
        {/* Brand header — zero version tags, zero clipart */}
        <div className="h-12 px-4 flex items-center justify-between border-b border-[#2C2924]">
          <div className="flex items-center gap-2.5 min-w-0">
            <span
              className="w-2 h-2 bg-[#C49A5C] inline-block shrink-0"
              aria-hidden="true"
            />
            <span className="study-display text-[16px] text-[#EAE6DF] truncate">
              Chess Coach
            </span>
          </div>
          {onCloseDrawer && (
            <button
              type="button"
              onClick={onCloseDrawer}
              aria-label="Close navigation"
              className="p-1 rounded-[3px] text-[#918B81] hover:text-[#EAE6DF] hover:bg-[#25231F] transition-colors"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          )}
        </div>

        {/* Primary navigation */}
        <nav aria-label="Primary sections" className="p-2 space-y-0.5 mt-1">
          <button
            type="button"
            onClick={() => handleNavSelect("games")}
            aria-current={activeView === "games" ? "page" : undefined}
            className={`w-full flex items-center justify-between px-2.5 py-2 rounded-[4px] text-[13.5px] transition-colors ${
              activeView === "games"
                ? "bg-[#25231F] text-[#EAE6DF] font-semibold"
                : "text-[#918B81] hover:text-[#EAE6DF] hover:bg-[#1F1E1A]"
            }`}
          >
            <span className="flex items-center gap-2.5">
              <span
                className={`w-[2px] h-3.5 rounded-full ${
                  activeView === "games" ? "bg-[#C49A5C]" : "bg-transparent"
                }`}
                aria-hidden="true"
              />
              <span>Games</span>
            </span>
            <span className="tabular text-xs font-semibold text-[#918B81]">
              {account ? formatNumber(account.games_count) : "0"}
            </span>
          </button>

          <button
            type="button"
            onClick={() => handleNavSelect("overview")}
            aria-current={activeView === "overview" ? "page" : undefined}
            className={`w-full flex items-center justify-between px-2.5 py-2 rounded-[4px] text-[13.5px] transition-colors ${
              activeView === "overview"
                ? "bg-[#25231F] text-[#EAE6DF] font-semibold"
                : "text-[#918B81] hover:text-[#EAE6DF] hover:bg-[#1F1E1A]"
            }`}
          >
            <span className="flex items-center gap-2.5">
              <span
                className={`w-[2px] h-3.5 rounded-full ${
                  activeView === "overview" ? "bg-[#C49A5C]" : "bg-transparent"
                }`}
                aria-hidden="true"
              />
              <span>Overview</span>
            </span>
            <span className="text-xs text-[#6B655D]">Soon</span>
          </button>
        </nav>
      </div>

      {/* Bottom-docked Account, Sync & Legal Footer */}
      <div className="border-t border-[#2C2924]">
        {accountLoading ? (
          <div className="p-3.5 border-b border-[#24211D] space-y-2 animate-pulse">
            <div className="h-4 w-28 rounded-[2px] bg-[#25231F]" />
            <div className="h-3 w-20 rounded-[2px] bg-[#22201C]" />
            <div className="h-8 w-full rounded-[3px] bg-[#25231F]" />
          </div>
        ) : account ? (
          <div className="p-3.5 border-b border-[#24211D]">
            <div className="flex items-center justify-between gap-2">
              {account.platform_profile_url ? (
                <a
                  href={account.platform_profile_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  title={account.display_username}
                  className="text-[13.5px] font-semibold text-[#EAE6DF] hover:text-[#C49A5C] transition-colors truncate"
                >
                  {account.display_username}
                </a>
              ) : (
                <span
                  title={account.display_username}
                  className="text-[13.5px] font-semibold text-[#EAE6DF] truncate"
                >
                  {account.display_username}
                </span>
              )}

              <Popover.Root open={menuOpen} onOpenChange={setMenuOpen}>
                <Popover.Trigger asChild>
                  <button
                    type="button"
                    aria-label="Account actions"
                    className="w-6 h-6 shrink-0 flex items-center justify-center rounded-[3px] text-[#918B81] hover:text-[#EAE6DF] hover:bg-[#25231F] transition-colors"
                  >
                    ···
                  </button>
                </Popover.Trigger>
                <Popover.Portal>
                  <Popover.Content
                    side="top"
                    align="end"
                    sideOffset={6}
                    className="z-50 w-48 bg-[#1F1E1A] border border-[#34302A] rounded-[4px] py-1 text-[#EAE6DF]"
                  >
                    <button
                      type="button"
                      disabled={isSyncing || triggeringMode !== null}
                      onClick={() => {
                        void handleSyncClick("full");
                      }}
                      title={
                        isSyncing
                          ? "A sync is already running."
                          : "Re-check all monthly archives using cached validators."
                      }
                      className="w-full text-left px-3 py-1.5 text-xs text-[#EAE6DF] hover:bg-[#2A2823] disabled:opacity-45 disabled:cursor-not-allowed disabled:hover:bg-transparent transition-colors"
                    >
                      Full archive refresh
                    </button>
                    <div className="my-1 border-t border-[#2C2924]" />
                    <button
                      type="button"
                      disabled={isSyncing}
                      onClick={() => {
                        setMenuOpen(false);
                        onRequestUnlink();
                      }}
                      title={
                        isSyncing
                          ? "Wait for the active sync to finish before unlinking."
                          : "Unlink this account and delete its local archive."
                      }
                      className="w-full text-left px-3 py-1.5 text-xs text-[#C86A6A] hover:bg-[#2A201F] disabled:opacity-45 disabled:cursor-not-allowed disabled:hover:bg-transparent transition-colors"
                    >
                      Unlink account…
                    </button>
                    {isSyncing && (
                      <p className="px-3 pt-1 pb-1 text-[11px] leading-snug text-[#7C766D]">
                        Available after active sync finishes.
                      </p>
                    )}
                  </Popover.Content>
                </Popover.Portal>
              </Popover.Root>
            </div>

            <div className="mt-1 flex items-center justify-between gap-2 text-xs text-[#918B81]">
              <span
                className="flex items-center gap-1.5 min-w-0"
                title={formatUtcDateTime(account.last_synced_at)}
              >
                <span
                  className={`w-1.5 h-1.5 rounded-full shrink-0 ${statusDotClass}`}
                  aria-hidden="true"
                />
                <span className="truncate">{statusText}</span>
              </span>
              <span className="text-xs text-[#6B655D] shrink-0">Chess.com</span>
            </div>

            {/* Inline live sync progress */}
            {isSyncing && (
              <div
                role="status"
                aria-live="polite"
                className="mt-2.5 space-y-1.5"
              >
                <div
                  className="h-[2px] w-full bg-[#2C2924] overflow-hidden"
                  role="progressbar"
                  aria-label="Archive sync progress"
                  aria-valuenow={progressPercent}
                  aria-valuemin={0}
                  aria-valuemax={100}
                >
                  <div
                    className="h-full bg-[#C49A5C] transition-[width] duration-300"
                    style={{
                      width: `${
                        latestSync && latestSync.archives_total > 0
                          ? Math.max(progressPercent, 6)
                          : 20
                      }%`,
                    }}
                  />
                </div>
                <div className="text-xs text-[#918B81] tabular leading-snug">
                  {latestSync && latestSync.archives_total > 0
                    ? `Checking archives ${formatNumber(archivesChecked)} of ${formatNumber(latestSync.archives_total)}…`
                    : "Preparing archive index…"}
                </div>
                {latestSync &&
                  (latestSync.games_imported > 0 ||
                    latestSync.games_skipped_variant > 0) && (
                    <div className="text-[11px] text-[#7C766D] tabular leading-snug">
                      {formatNumber(latestSync.games_imported)} imported
                      {latestSync.games_skipped_variant > 0
                        ? ` · ${formatNumber(latestSync.games_skipped_variant)} variants skipped`
                        : ""}
                    </div>
                  )}
              </div>
            )}

            {/* Quiet completion detail when variants/failures were skipped */}
            {!isSyncing &&
              latestSync?.status === "completed" &&
              (latestSync.games_skipped_variant > 0 ||
                latestSync.games_failed > 0) && (
                <p className="mt-2 text-[11px] leading-snug text-[#7C766D] tabular">
                  Last run: {formatNumber(latestSync.games_imported)} imported
                  {latestSync.games_skipped_variant > 0
                    ? ` · ${formatNumber(latestSync.games_skipped_variant)} variants skipped`
                    : ""}
                  {latestSync.games_failed > 0
                    ? ` · ${formatNumber(latestSync.games_failed)} skipped`
                    : ""}
                </p>
              )}

            {/* Partial or failed sync callout */}
            {(isPartial || isFailed) && latestSync && (
              <div
                role="alert"
                className={`mt-2.5 rounded-[3px] border px-2.5 py-2 text-xs leading-snug ${
                  isPartial
                    ? "bg-[#231D14] border-[#4A3A22] text-[#E2BD7C]"
                    : "bg-[#281919] border-[#5A2B2B] text-[#E39A9A]"
                }`}
              >
                <p className="font-semibold">
                  {isPartial
                    ? "Partial sync — saved completed months."
                    : "Sync did not complete."}
                </p>
                {latestSync.error_message && (
                  <p className="mt-1 text-[11px] opacity-90 break-words">
                    {latestSync.error_message}
                  </p>
                )}
                {(latestSync.games_imported > 0 ||
                  latestSync.games_skipped_variant > 0) && (
                  <p className="mt-1 text-[11px] tabular opacity-85">
                    {formatNumber(latestSync.games_imported)} imported
                    {latestSync.games_skipped_variant > 0
                      ? ` · ${formatNumber(latestSync.games_skipped_variant)} variants skipped`
                      : ""}
                  </p>
                )}
                <button
                  type="button"
                  disabled={isSyncing || triggeringMode !== null}
                  onClick={() => {
                    void handleSyncClick(latestSync.mode);
                  }}
                  className="mt-2 inline-flex items-center gap-1 text-[11px] font-semibold text-[#EAE6DF] hover:text-[#C49A5C] transition-colors disabled:opacity-50"
                >
                  <RefreshCw className="w-3 h-3" aria-hidden="true" />
                  <span>Retry</span>
                </button>
              </div>
            )}

            {/* Trigger error callout */}
            {syncError && (
              <div
                role="alert"
                className="mt-2.5 rounded-[3px] border border-[#5A2B2B] bg-[#281919] px-2.5 py-2 text-xs text-[#E39A9A] flex items-start justify-between gap-2"
              >
                <span className="leading-snug break-words">{syncError}</span>
                <button
                  type="button"
                  onClick={onDismissSyncError}
                  aria-label="Dismiss sync error"
                  className="p-0.5 text-[#E39A9A] hover:text-[#FAF7F2] shrink-0"
                >
                  <X className="w-3.5 h-3.5" aria-hidden="true" />
                </button>
              </div>
            )}

            <button
              type="button"
              disabled={isSyncing || triggeringMode !== null}
              onClick={() => {
                void handleSyncClick("incremental");
              }}
              className="mt-3 w-full h-8 rounded-[3px] bg-[#25231F] hover:bg-[#2E2B26] border border-[#35312B] text-xs font-semibold text-[#EAE6DF] transition-colors flex items-center justify-center gap-1.5 disabled:opacity-50 disabled:cursor-not-allowed disabled:hover:bg-[#25231F]"
            >
              {isSyncing || triggeringMode !== null ? (
                <>
                  <Loader2
                    className="w-3.5 h-3.5 motion-safe:animate-spin"
                    aria-hidden="true"
                  />
                  <span>Syncing…</span>
                </>
              ) : (
                <span>Sync games</span>
              )}
            </button>
          </div>
        ) : (
          <div className="p-3.5 border-b border-[#24211D]">
            <div className="text-xs font-semibold text-[#918B81]">
              No account linked
            </div>
            <div className="mt-1 text-xs text-[#6B655D] leading-snug">
              Connect Chess.com to import your games.
            </div>
          </div>
        )}

        <div className="px-3.5 py-3 space-y-2 text-xs text-[#6B655D]">
          <div className="flex items-center justify-between gap-2">
            <span className="truncate" title={engineLabel}>
              {engineLabel}
            </span>
            <span className={`shrink-0 ${engineStateClass}`}>
              {engineStateText}
            </span>
          </div>
          <p className="leading-snug text-[#6B655D]">
            Chess Coach is an independent tool and is not affiliated with
            Chess.com.
          </p>
        </div>
      </div>
    </div>
  );
}
