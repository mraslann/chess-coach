import { useState, type FormEvent } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  Loader2,
  RefreshCw,
  RotateCw,
  Unlink,
  X,
} from "lucide-react";
import { getErrorMessage } from "../api/client";
import type {
  LinkedAccountSummary,
  SyncMode,
  SyncRun,
} from "../api/types";
import {
  formatNumber,
  formatUtcDateTime,
  isSyncStatusActive,
} from "../utils/format";

interface AccountPanelProps {
  account: LinkedAccountSummary | null;
  loading: boolean;
  userAgentConfigured: boolean;
  latestSync: SyncRun | null;
  syncError: string | null;
  onDismissSyncError: () => void;
  onConnect: (username: string) => Promise<void>;
  onTriggerSync: (mode: SyncMode) => Promise<void>;
  onUnlink: () => Promise<void>;
}

function ConnectAccountCard({
  userAgentConfigured,
  onConnect,
}: {
  userAgentConfigured: boolean;
  onConnect: (username: string) => Promise<void>;
}) {
  const [username, setUsername] = useState("");
  const [connectError, setConnectError] = useState<string | null>(null);
  const [connecting, setConnecting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = username.trim();
    if (!trimmed) {
      setConnectError("Enter your public Chess.com username to continue.");
      return;
    }
    setConnectError(null);
    setConnecting(true);
    try {
      await onConnect(trimmed);
      setUsername("");
    } catch (err) {
      setConnectError(
        getErrorMessage(err, "Unable to connect Chess.com account.")
      );
    } finally {
      setConnecting(false);
    }
  }

  return (
    <section
      aria-labelledby="connect-chesscom-heading"
      className="bg-surface border border-hairline rounded-md p-5 sm:p-6"
    >
      <div className="max-w-2xl">
        <h1
          id="connect-chesscom-heading"
          className="font-serif text-2xl font-medium text-ink-primary"
        >
          Connect your Chess.com account
        </h1>
        <p className="mt-1.5 text-sm text-ink-muted leading-relaxed">
          Enter your public Chess.com username to import your standard chess
          games from newest monthly archive to oldest. Only standard chess games
          are imported; non-standard variants are skipped and counted.
        </p>

        <form
          onSubmit={handleSubmit}
          noValidate
          className="mt-4 flex flex-col sm:flex-row sm:items-end gap-3"
        >
          <div className="flex-1 min-w-0">
            <label
              htmlFor="chesscom-username"
              className="block text-xs font-medium text-ink-muted mb-1"
            >
              Chess.com username
            </label>
            <input
              id="chesscom-username"
              type="text"
              value={username}
              onChange={(e) => {
                setUsername(e.target.value);
                if (connectError) setConnectError(null);
              }}
              placeholder="e.g. MagnusCarlsen"
              autoComplete="username"
              spellCheck={false}
              disabled={connecting}
              aria-invalid={connectError ? true : undefined}
              aria-describedby={
                connectError ? "connect-username-error" : undefined
              }
              className={`h-10 w-full rounded border bg-surface px-3 text-sm text-ink-primary placeholder:text-ink-muted/70 disabled:opacity-60 ${
                connectError ? "border-outcome-lossInk" : "border-hairline"
              }`}
            />
          </div>

          <button
            type="submit"
            disabled={connecting}
            className="h-10 px-4 rounded bg-accent-primary hover:bg-accent-hover text-white text-sm font-medium inline-flex items-center justify-center gap-2 whitespace-nowrap disabled:opacity-60 transition-colors"
          >
            {connecting ? (
              <>
                <Loader2
                  className="w-4 h-4 motion-safe:animate-spin"
                  aria-hidden="true"
                />
                <span>Connecting…</span>
              </>
            ) : (
              <span>Connect &amp; sync</span>
            )}
          </button>
        </form>

        {connectError && (
          <p
            id="connect-username-error"
            role="alert"
            className="mt-2.5 text-sm text-outcome-lossInk"
          >
            {connectError}
          </p>
        )}

        {!userAgentConfigured && !connectError && (
          <p className="mt-2.5 text-xs text-outcome-warnInk">
            Outbound Chess.com requests are paused until{" "}
            <code className="font-mono text-[11px] bg-outcome-warnBg px-1 py-0.5 rounded border border-outcome-warnBorder">
              CHESSCOM_USER_AGENT
            </code>{" "}
            is configured with real contact information in{" "}
            <code className="font-mono text-[11px] bg-outcome-warnBg px-1 py-0.5 rounded border border-outcome-warnBorder">
              .env
            </code>
            .
          </p>
        )}
      </div>
    </section>
  );
}

function UnlinkAccountDialog({
  account,
  isSyncing,
  onUnlink,
}: {
  account: LinkedAccountSummary;
  isSyncing: boolean;
  onUnlink: () => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [unlinking, setUnlinking] = useState(false);
  const [unlinkError, setUnlinkError] = useState<string | null>(null);

  async function handleConfirmUnlink() {
    setUnlinkError(null);
    setUnlinking(true);
    try {
      await onUnlink();
      setOpen(false);
    } catch (err) {
      setUnlinkError(getErrorMessage(err, "Unable to unlink account."));
    } finally {
      setUnlinking(false);
    }
  }

  return (
    <Dialog.Root
      open={open}
      onOpenChange={(nextOpen) => {
        if (nextOpen && isSyncing) return;
        setOpen(nextOpen);
        if (!nextOpen) setUnlinkError(null);
      }}
    >
      <Dialog.Trigger asChild>
        <button
          type="button"
          disabled={isSyncing}
          title={
            isSyncing
              ? "Wait for the active sync to finish before unlinking."
              : "Unlink this Chess.com account and remove its imported games."
          }
          className="h-9 px-3 rounded border border-hairline bg-surface hover:bg-outcome-lossBg hover:text-outcome-lossInk hover:border-outcome-lossInk/30 text-ink-muted text-sm font-medium inline-flex items-center gap-1.5 disabled:opacity-50 disabled:cursor-not-allowed disabled:hover:bg-surface disabled:hover:text-ink-muted disabled:hover:border-hairline transition-colors"
        >
          <Unlink className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Unlink</span>
        </button>
      </Dialog.Trigger>

      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-ink-primary/40" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-md border border-hairline bg-surface p-6">
          <div className="flex items-start justify-between gap-4">
            <Dialog.Title className="font-serif text-xl font-medium text-ink-primary">
              Unlink Chess.com account?
            </Dialog.Title>
            <Dialog.Close asChild>
              <button
                type="button"
                aria-label="Close dialog"
                className="p-1 text-ink-muted hover:text-ink-primary rounded"
              >
                <X className="w-4 h-4" aria-hidden="true" />
              </button>
            </Dialog.Close>
          </div>

          <Dialog.Description className="mt-2.5 text-sm text-ink-muted leading-relaxed">
            Removing{" "}
            <span className="font-medium text-ink-primary">
              {account.display_username}
            </span>{" "}
            will delete the linked account, sync checkpoints, and all{" "}
            <span className="tabular-nums font-medium text-ink-primary">
              {formatNumber(account.games_count)}
            </span>{" "}
            imported games from this local Chess Coach workspace. Your original
            games on Chess.com are not affected.
          </Dialog.Description>

          {unlinkError && (
            <div
              role="alert"
              className="mt-4 rounded border border-outcome-lossInk/25 bg-outcome-lossBg px-3 py-2.5 text-sm text-outcome-lossInk"
            >
              {unlinkError}
            </div>
          )}

          <div className="mt-6 flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
            <Dialog.Close asChild>
              <button
                type="button"
                disabled={unlinking}
                className="h-9 px-3.5 rounded border border-hairline bg-surface hover:bg-subtle text-sm font-medium text-ink-primary disabled:opacity-60"
              >
                Cancel
              </button>
            </Dialog.Close>

            <button
              type="button"
              onClick={handleConfirmUnlink}
              disabled={unlinking}
              className="h-9 px-3.5 rounded bg-outcome-lossInk hover:bg-outcome-lossInk/90 text-white text-sm font-medium inline-flex items-center justify-center gap-2 disabled:opacity-60"
            >
              {unlinking ? (
                <>
                  <Loader2
                    className="w-4 h-4 motion-safe:animate-spin"
                    aria-hidden="true"
                  />
                  <span>Removing…</span>
                </>
              ) : (
                <span>Remove account and imported games</span>
              )}
            </button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function SyncStatusBanner({
  latestSync,
  isSyncing,
  triggering,
  onRetry,
}: {
  latestSync: SyncRun | null;
  isSyncing: boolean;
  triggering: boolean;
  onRetry: (mode: SyncMode) => void;
}) {
  if (!latestSync) {
    return null;
  }

  if (isSyncStatusActive(latestSync.status)) {
    const archivesChecked = Math.min(
      latestSync.archives_total,
      latestSync.archives_processed + latestSync.archives_unchanged
    );
    const progressPercent =
      latestSync.archives_total > 0
        ? Math.round((archivesChecked / latestSync.archives_total) * 100)
        : 0;

    return (
      <div
        role="status"
        aria-live="polite"
        className="border-t border-hairline bg-subtle/60 px-4 py-3 sm:px-5 space-y-2"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs sm:text-sm">
          <div className="flex items-center gap-2 text-ink-primary font-medium">
            <Loader2
              className="w-4 h-4 text-accent-primary motion-safe:animate-spin shrink-0"
              aria-hidden="true"
            />
            <span className="tabular-nums">
              {latestSync.archives_total > 0
                ? `Syncing archives: ${formatNumber(archivesChecked)} of ${formatNumber(latestSync.archives_total)} checked`
                : "Preparing Chess.com archive index…"}
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-muted tabular-nums">
            <span>{formatNumber(latestSync.archives_processed)} processed</span>
            <span>{formatNumber(latestSync.archives_unchanged)} unchanged</span>
            <span>{formatNumber(latestSync.games_imported)} imported</span>
            {latestSync.games_skipped_variant > 0 && (
              <span>
                {formatNumber(latestSync.games_skipped_variant)} variants
                skipped
              </span>
            )}
            {latestSync.games_failed > 0 && (
              <span>
                {formatNumber(latestSync.games_failed)} skipped/unparseable
              </span>
            )}
          </div>
        </div>

        {latestSync.archives_total > 0 && (
          <div
            className="h-1.5 w-full rounded-full bg-hairline overflow-hidden"
            role="progressbar"
            aria-label="Archive sync progress"
            aria-valuenow={progressPercent}
            aria-valuemin={0}
            aria-valuemax={100}
          >
            <div
              className="h-full bg-accent-primary transition-[width] duration-300"
              style={{ width: `${progressPercent}%` }}
            />
          </div>
        )}
      </div>
    );
  }

  if (latestSync.status === "completed") {
    return (
      <div className="border-t border-hairline bg-canvas/60 px-4 py-2.5 sm:px-5 flex flex-wrap items-center justify-between gap-2 text-xs text-ink-muted tabular-nums">
        <div className="flex items-center gap-2 text-ink-primary">
          <CheckCircle2
            className="w-3.5 h-3.5 text-outcome-winInk shrink-0"
            aria-hidden="true"
          />
          <span>
            {latestSync.mode === "full"
              ? "Full refresh completed"
              : "Latest sync completed"}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-x-3.5 gap-y-1">
          <span>{formatNumber(latestSync.games_imported)} imported</span>
          <span>
            {formatNumber(latestSync.archives_unchanged)} unchanged{" "}
            {latestSync.archives_unchanged === 1 ? "archive" : "archives"}
          </span>
          {latestSync.games_skipped_variant > 0 && (
            <span>
              {formatNumber(latestSync.games_skipped_variant)} variants skipped
            </span>
          )}
          {latestSync.games_failed > 0 && (
            <span>
              {formatNumber(latestSync.games_failed)} unparseable/unmatched
              skipped
            </span>
          )}
        </div>
      </div>
    );
  }

  const isPartial = latestSync.status === "partial";
  return (
    <div
      role="alert"
      className={`border-t border-hairline px-4 py-3 sm:px-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 text-sm ${
        isPartial
          ? "bg-outcome-warnBg text-outcome-warnInk"
          : "bg-outcome-lossBg text-outcome-lossInk"
      }`}
    >
      <div className="flex items-start gap-2.5 min-w-0">
        <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" aria-hidden="true" />
        <div className="space-y-1 min-w-0">
          <p className="font-medium">
            {isPartial
              ? "Sync partially completed — completed archives were saved."
              : "Latest sync did not complete."}
          </p>
          {latestSync.error_message && (
            <p className="text-xs leading-relaxed opacity-95">
              {latestSync.error_message}
            </p>
          )}
          <p className="text-xs tabular-nums opacity-90">
            {formatNumber(latestSync.archives_processed)} processed,{" "}
            {formatNumber(latestSync.archives_unchanged)} unchanged,{" "}
            {formatNumber(latestSync.games_imported)} imported
            {latestSync.games_skipped_variant > 0
              ? `, ${formatNumber(latestSync.games_skipped_variant)} variants skipped`
              : ""}
            {latestSync.games_failed > 0
              ? `, ${formatNumber(latestSync.games_failed)} skipped/failed`
              : ""}
          </p>
        </div>
      </div>

      <button
        type="button"
        onClick={() => onRetry(latestSync.mode)}
        disabled={isSyncing || triggering}
        className="h-8 px-3 rounded border border-current/30 bg-surface text-ink-primary hover:bg-subtle text-xs font-medium inline-flex items-center gap-1.5 self-start sm:self-center shrink-0 disabled:opacity-60"
      >
        <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
        <span>Retry sync</span>
      </button>
    </div>
  );
}

export function AccountPanel({
  account,
  loading,
  userAgentConfigured,
  latestSync,
  syncError,
  onDismissSyncError,
  onConnect,
  onTriggerSync,
  onUnlink,
}: AccountPanelProps) {
  const [triggeringMode, setTriggeringMode] = useState<SyncMode | null>(null);

  const isSyncing = Boolean(
    account?.active_sync || isSyncStatusActive(latestSync?.status)
  );

  async function handleSyncClick(mode: SyncMode) {
    setTriggeringMode(mode);
    try {
      await onTriggerSync(mode);
    } finally {
      setTriggeringMode(null);
    }
  }

  if (loading) {
    return (
      <section
        aria-label="Account status loading"
        className="bg-surface border border-hairline rounded-md p-5"
      >
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 animate-pulse">
          <div className="space-y-2">
            <div className="h-5 w-44 rounded bg-subtle" />
            <div className="h-4 w-64 rounded bg-subtle" />
          </div>
          <div className="flex gap-2">
            <div className="h-9 w-24 rounded bg-subtle" />
            <div className="h-9 w-28 rounded bg-subtle" />
          </div>
        </div>
      </section>
    );
  }

  if (!account) {
    return (
      <ConnectAccountCard
        userAgentConfigured={userAgentConfigured}
        onConnect={onConnect}
      />
    );
  }

  return (
    <section
      aria-label="Connected Chess.com account"
      className="bg-surface border border-hairline rounded-md overflow-hidden"
    >
      <div className="p-4 sm:px-5 sm:py-4 flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
            <h1 className="font-serif text-[22px] font-medium text-ink-primary min-w-0 break-all">
              {account.platform_profile_url ? (
                <a
                  href={account.platform_profile_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="hover:text-accent-primary inline-flex items-center gap-1.5 min-w-0 break-all"
                >
                  <span>{account.display_username}</span>
                  <ExternalLink
                    className="w-3.5 h-3.5 text-ink-muted shrink-0"
                    aria-hidden="true"
                  />
                </a>
              ) : (
                account.display_username
              )}
            </h1>
            <span className="inline-flex items-center rounded px-2 py-0.5 text-xs bg-subtle text-ink-muted border border-hairline">
              Chess.com
            </span>
          </div>

          <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs sm:text-sm text-ink-muted tabular-nums">
            <span>
              {formatNumber(account.games_count)}{" "}
              {account.games_count === 1 ? "standard game" : "standard games"}
            </span>
            <span className="hidden sm:inline text-hairline" aria-hidden="true">
              |
            </span>
            <span>Last synced {formatUtcDateTime(account.last_synced_at)}</span>
          </div>
        </div>

        <div className="flex flex-col items-start lg:items-end gap-1.5 shrink-0">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => handleSyncClick("incremental")}
              disabled={isSyncing || triggeringMode !== null}
              className="h-9 px-3.5 rounded bg-accent-primary hover:bg-accent-hover text-white text-sm font-medium inline-flex items-center gap-2 disabled:opacity-60 transition-colors"
            >
              <RefreshCw
                className={`w-3.5 h-3.5 ${
                  isSyncing || triggeringMode === "incremental"
                    ? "motion-safe:animate-spin"
                    : ""
                }`}
                aria-hidden="true"
              />
              <span>{isSyncing ? "Syncing…" : "Sync now"}</span>
            </button>

            <button
              type="button"
              onClick={() => handleSyncClick("full")}
              disabled={isSyncing || triggeringMode !== null}
              title="Re-validate all historical monthly archives using conditional cache headers."
              className="h-9 px-3 rounded border border-hairline bg-surface hover:bg-subtle text-ink-primary text-sm font-medium inline-flex items-center gap-1.5 disabled:opacity-60 transition-colors"
            >
              <RotateCw
                className={`w-3.5 h-3.5 ${
                  triggeringMode === "full" ? "motion-safe:animate-spin" : ""
                }`}
                aria-hidden="true"
              />
              <span>Full refresh</span>
            </button>

            <UnlinkAccountDialog
              account={account}
              isSyncing={isSyncing}
              onUnlink={onUnlink}
            />
          </div>

          {isSyncing && (
            <p className="text-xs text-ink-muted">
              Unlinking is disabled while a sync is in progress.
            </p>
          )}
        </div>
      </div>

      {syncError && (
        <div
          role="alert"
          className="border-t border-hairline bg-outcome-lossBg px-4 py-3 sm:px-5 flex items-start justify-between gap-3 text-sm text-outcome-lossInk"
        >
          <div className="flex items-start gap-2.5 min-w-0">
            <AlertTriangle
              className="w-4 h-4 mt-0.5 shrink-0"
              aria-hidden="true"
            />
            <span>{syncError}</span>
          </div>
          <button
            type="button"
            onClick={onDismissSyncError}
            aria-label="Dismiss error"
            className="p-0.5 rounded hover:bg-outcome-lossInk/10 shrink-0"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>
      )}

      <SyncStatusBanner
        latestSync={latestSync}
        isSyncing={isSyncing}
        triggering={triggeringMode !== null}
        onRetry={(mode) => {
          void handleSyncClick(mode);
        }}
      />
    </section>
  );
}
