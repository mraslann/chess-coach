import { useEffect, useState, type FormEvent } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { Loader2, X } from "lucide-react";
import {
  changePassword,
  deleteMyAccount,
  deleteUserByok,
  getErrorMessage,
  getUserAiSettings,
  getUserPreferences,
  logoutAllDevices,
  saveUserByok,
  sendTestWeeklyDigest,
  updateUserPreferences,
} from "../api/client";
import type {
  AuthUserRead,
  UserAiSettingsResponse,
  UserPreferencesResponse,
} from "../api/types";

interface AccountSettingsModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  user: AuthUserRead | null;
  onAccountDeleted: () => void;
  onSignedOutAll: () => void;
  onByokChanged?: () => void;
}

type SettingsTab = "account" | "preferences" | "byok" | "privacy";

const WEEKDAY_OPTIONS = [
  { value: 0, label: "Monday (UTC)" },
  { value: 1, label: "Tuesday (UTC)" },
  { value: 2, label: "Wednesday (UTC)" },
  { value: 3, label: "Thursday (UTC)" },
  { value: 4, label: "Friday (UTC)" },
  { value: 5, label: "Saturday (UTC)" },
  { value: 6, label: "Sunday (UTC)" },
];

export function AccountSettingsModal({
  open,
  onOpenChange,
  user,
  onAccountDeleted,
  onSignedOutAll,
  onByokChanged,
}: AccountSettingsModalProps) {
  const [tab, setTab] = useState<SettingsTab>("account");

  // Password change state
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [pwBusy, setPwBusy] = useState(false);
  const [pwMessage, setPwMessage] = useState<string | null>(null);
  const [pwError, setPwError] = useState<string | null>(null);

  // Account deletion state
  const [deletePassword, setDeletePassword] = useState("");
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  // BYOK state
  const [aiSettings, setAiSettings] = useState<UserAiSettingsResponse | null>(
    null
  );
  const [aiLoading, setAiLoading] = useState(false);
  const [provider, setProvider] = useState<"gemini" | "openai_compatible">(
    "gemini"
  );
  const [apiKey, setApiKey] = useState("");
  const [baseUrl, setBaseUrl] = useState("https://api.openai.com/v1");
  const [modelName, setModelName] = useState("");
  const [byokBusy, setByokBusy] = useState(false);
  const [byokMessage, setByokMessage] = useState<string | null>(null);
  const [byokError, setByokError] = useState<string | null>(null);

  // Auto-sync & opt-in Weekly Digest email preferences (Spec 013)
  const [prefs, setPrefs] = useState<UserPreferencesResponse | null>(null);
  const [prefsBusy, setPrefsBusy] = useState(false);
  const [prefsMessage, setPrefsMessage] = useState<string | null>(null);
  const [prefsError, setPrefsError] = useState<string | null>(null);
  const [testEmailBusy, setTestEmailBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    setAiLoading(true);
    setPrefsMessage(null);
    setPrefsError(null);
    getUserAiSettings(controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return;
        setAiSettings(res);
        if (res.byok_provider) setProvider(res.byok_provider);
        if (res.byok_base_url) setBaseUrl(res.byok_base_url);
        if (res.byok_model) setModelName(res.byok_model);
      })
      .catch(() => {
        // Handled quietly in tab UI
      })
      .finally(() => {
        if (!controller.signal.aborted) setAiLoading(false);
      });
    getUserPreferences(controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return;
        setPrefs(res);
      })
      .catch(() => {
        // Handled quietly in tab UI
      });
    return () => controller.abort();
  }, [open]);

  async function handleUpdatePrefs(patch: {
    auto_sync_enabled?: boolean;
    weekly_digest_enabled?: boolean;
    weekly_digest_day?: number;
  }) {
    if (prefsBusy) return;
    setPrefsBusy(true);
    setPrefsMessage(null);
    setPrefsError(null);
    try {
      const updated = await updateUserPreferences(patch);
      setPrefs(updated);
      setPrefsMessage("Preferences saved.");
    } catch (err) {
      setPrefsError(getErrorMessage(err, "Could not update preferences."));
    } finally {
      setPrefsBusy(false);
    }
  }

  async function handleSendTestDigest() {
    if (testEmailBusy) return;
    setTestEmailBusy(true);
    setPrefsMessage(null);
    setPrefsError(null);
    try {
      const res = await sendTestWeeklyDigest();
      if (res.sent) {
        setPrefsMessage(
          `Test weekly brief sent to ${res.recipient || user?.email || "your email"}.`
        );
      } else {
        setPrefsError(
          res.error || "Could not send test digest email right now."
        );
      }
    } catch (err) {
      setPrefsError(getErrorMessage(err, "Could not send test digest email."));
    } finally {
      setTestEmailBusy(false);
    }
  }

  async function handleChangePassword(e: FormEvent) {
    e.preventDefault();
    if (pwBusy) return;
    setPwMessage(null);
    setPwError(null);
    if (newPassword.length < 8) {
      setPwError("New password must be at least 8 characters.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setPwError("New passwords do not match.");
      return;
    }
    setPwBusy(true);
    try {
      const res = await changePassword(currentPassword, newPassword);
      setPwMessage(res.message);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
    } catch (err) {
      setPwError(getErrorMessage(err, "Could not update password."));
    } finally {
      setPwBusy(false);
    }
  }

  async function handleLogoutAll() {
    try {
      await logoutAllDevices();
    } finally {
      onOpenChange(false);
      onSignedOutAll();
    }
  }

  async function handleDeleteAccount(e: FormEvent) {
    e.preventDefault();
    if (deleteBusy) return;
    setDeleteError(null);
    if (!deletePassword) {
      setDeleteError("Enter your password to confirm deletion.");
      return;
    }
    setDeleteBusy(true);
    try {
      await deleteMyAccount(deletePassword);
      setDeletePassword("");
      onOpenChange(false);
      onAccountDeleted();
    } catch (err) {
      setDeleteError(getErrorMessage(err, "Could not delete account."));
    } finally {
      setDeleteBusy(false);
    }
  }

  async function handleSaveByok(e: FormEvent) {
    e.preventDefault();
    if (byokBusy) return;
    setByokMessage(null);
    setByokError(null);
    if (apiKey.trim().length < 8) {
      setByokError("Enter a valid API key.");
      return;
    }
    setByokBusy(true);
    try {
      const res = await saveUserByok({
        provider,
        api_key: apiKey.trim(),
        base_url: provider === "openai_compatible" ? baseUrl : undefined,
        model: modelName.trim() || undefined,
      });
      setAiSettings(res);
      setApiKey("");
      setByokMessage("Personal API key saved (encrypted at rest).");
      onByokChanged?.();
    } catch (err) {
      setByokError(getErrorMessage(err, "Could not save personal API key."));
    } finally {
      setByokBusy(false);
    }
  }

  async function handleRemoveByok() {
    if (byokBusy) return;
    setByokMessage(null);
    setByokError(null);
    setByokBusy(true);
    try {
      const res = await deleteUserByok();
      setAiSettings(res);
      setByokMessage("Personal API key removed.");
      onByokChanged?.();
    } catch (err) {
      setByokError(getErrorMessage(err, "Could not remove personal API key."));
    } finally {
      setByokBusy(false);
    }
  }

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/70 backdrop-blur-[2px]" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(560px,calc(100vw-2rem))] max-h-[88dvh] overflow-y-auto -translate-x-1/2 -translate-y-1/2 rounded-[6px] border border-[#322E28] bg-[#181714] p-6 text-[#EFECE6] shadow-2xl">
          <div className="flex items-start justify-between gap-4 pb-3 border-b border-[#272420]">
            <div>
              <Dialog.Title className="text-base font-bold tracking-[-0.02em]">
                Account &amp; AI Settings
              </Dialog.Title>
              <Dialog.Description className="mt-1 text-xs text-[#8E887E]">
                {user?.email || user?.display_name} ·{" "}
                <span className="capitalize">{user?.role || "member"}</span>
              </Dialog.Description>
            </div>
            <Dialog.Close
              aria-label="Close account settings"
              className="p-1 rounded-[4px] text-[#8E887E] hover:text-[#EFECE6] hover:bg-[#24221E] cursor-pointer"
            >
              <X className="w-4 h-4" />
            </Dialog.Close>
          </div>

          <div
            role="tablist"
            className="mt-4 flex items-center gap-1 border-b border-[#272420] pb-2"
          >
            {(
              [
                ["account", "Account"],
                ["preferences", "Sync & Digest"],
                ["byok", "AI Coach (BYOK)"],
                ["privacy", "Privacy"],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                role="tab"
                type="button"
                aria-selected={tab === id}
                onClick={() => setTab(id)}
                className={`px-3 py-1.5 rounded-[4px] text-xs font-semibold transition-colors cursor-pointer ${
                  tab === id
                    ? "bg-[#26221C] text-[#EFECE6] border border-[#3B352C]"
                    : "text-[#8E887E] hover:text-[#EFECE6]"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {tab === "preferences" && (
            <div className="mt-4 space-y-5">
              {/* Smart Auto-Sync preference */}
              <div className="p-3.5 rounded-[5px] border border-[#272420] bg-[#141311] space-y-2">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h3 className="text-xs font-bold text-[#EFECE6]">
                      Smart Auto-Sync on app open
                    </h3>
                    <p className="mt-1 text-xs text-[#8E887E] leading-relaxed">
                      Quietly pulls new Chess.com and Lichess games when you
                      open Chess Study Room if your last sync was more than 6 hours
                      ago.
                    </p>
                  </div>
                  <input
                    type="checkbox"
                    aria-label="Enable smart auto-sync on app open"
                    checked={prefs?.auto_sync_enabled ?? true}
                    disabled={prefsBusy || !prefs}
                    onChange={(e) => {
                      void handleUpdatePrefs({
                        auto_sync_enabled: e.target.checked,
                      });
                    }}
                    className="mt-0.5 h-4 w-4 accent-[#C89B54] cursor-pointer shrink-0"
                  />
                </div>
              </div>

              {/* Opt-in Weekly Coaching Digest Email */}
              <div className="p-3.5 rounded-[5px] border border-[#272420] bg-[#141311] space-y-3">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h3 className="text-xs font-bold text-[#EFECE6]">
                      Weekly Coaching Digest Email (opt-in)
                    </h3>
                    <p className="mt-1 text-xs text-[#8E887E] leading-relaxed">
                      Receive a concise weekly progress summary (games played,
                      per-platform rating change, accuracy trend, focus area,
                      and due drills) sent to{" "}
                      <span className="text-[#C9C3B8]">
                        {prefs?.user_email || user?.email || "your email"}
                      </span>
                      .
                    </p>
                  </div>
                  <input
                    type="checkbox"
                    aria-label="Enable weekly coaching digest email"
                    checked={prefs?.weekly_digest_enabled ?? false}
                    disabled={
                      prefsBusy || !prefs || !prefs.email_digest_available
                    }
                    onChange={(e) => {
                      void handleUpdatePrefs({
                        weekly_digest_enabled: e.target.checked,
                      });
                    }}
                    className="mt-0.5 h-4 w-4 accent-[#C89B54] cursor-pointer shrink-0"
                  />
                </div>

                {prefs?.email_digest_available && (
                  <div className="pt-2 border-t border-[#22201C] flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-center gap-2">
                      <label
                        htmlFor="weekly-digest-day"
                        className="text-xs text-[#9A948A]"
                      >
                        Delivery day
                      </label>
                      <select
                        id="weekly-digest-day"
                        aria-label="Weekly digest delivery day"
                        value={prefs.weekly_digest_day}
                        disabled={prefsBusy}
                        onChange={(e) => {
                          void handleUpdatePrefs({
                            weekly_digest_day: Number.parseInt(
                              e.target.value,
                              10
                            ),
                          });
                        }}
                        className="h-8 px-2 rounded-[4px] bg-[#1A1916] border border-[#322E28] focus:border-[#C89B54] text-xs text-[#EFECE6] focus:outline-none"
                      >
                        {WEEKDAY_OPTIONS.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </select>
                    </div>

                    <button
                      type="button"
                      disabled={testEmailBusy}
                      onClick={() => {
                        void handleSendTestDigest();
                      }}
                      className="h-8 px-3 rounded-[4px] bg-[#24211D] hover:bg-[#2F2B25] border border-[#34302A] text-xs font-semibold text-[#EFECE6] inline-flex items-center gap-1.5 disabled:opacity-50 cursor-pointer"
                    >
                      {testEmailBusy ? (
                        <>
                          <Loader2
                            className="w-3.5 h-3.5 motion-safe:animate-spin"
                            aria-hidden="true"
                          />
                          <span>Sending…</span>
                        </>
                      ) : (
                        <span>Send test digest now</span>
                      )}
                    </button>
                  </div>
                )}
              </div>

              {prefsMessage && (
                <p className="text-xs text-[#7AB88F]">{prefsMessage}</p>
              )}
              {prefsError && (
                <p role="alert" className="text-xs text-[#E39A9A]">
                  {prefsError}
                </p>
              )}
            </div>
          )}

          {tab === "account" && (
            <div className="mt-4 space-y-6">
              <form onSubmit={handleChangePassword} className="space-y-3">
                <h3 className="text-xs font-bold uppercase tracking-wider text-[#9A948A]">
                  Change password
                </h3>
                <input
                  type="password"
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  placeholder="Current password"
                  autoComplete="current-password"
                  className="w-full h-9 px-3 rounded-[4px] bg-[#141311] border border-[#322E28] focus:border-[#C89B54] text-xs text-[#EFECE6] focus:outline-none"
                />
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  <input
                    type="password"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    placeholder="New password (min 8 chars)"
                    autoComplete="new-password"
                    className="w-full h-9 px-3 rounded-[4px] bg-[#141311] border border-[#322E28] focus:border-[#C89B54] text-xs text-[#EFECE6] focus:outline-none"
                  />
                  <input
                    type="password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    placeholder="Confirm new password"
                    autoComplete="new-password"
                    className="w-full h-9 px-3 rounded-[4px] bg-[#141311] border border-[#322E28] focus:border-[#C89B54] text-xs text-[#EFECE6] focus:outline-none"
                  />
                </div>
                <div className="flex items-center justify-between gap-3">
                  <button
                    type="submit"
                    disabled={pwBusy}
                    className="h-9 px-3.5 rounded-[4px] bg-[#C89B54] hover:bg-[#D5AA64] text-[#121110] text-xs font-bold cursor-pointer disabled:opacity-50"
                  >
                    {pwBusy ? "Updating…" : "Update password"}
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleLogoutAll()}
                    className="text-xs text-[#9A948A] hover:text-[#EFECE6] underline cursor-pointer"
                  >
                    Sign out all devices
                  </button>
                </div>
                {pwMessage && (
                  <p className="text-xs text-[#7AB88F]">{pwMessage}</p>
                )}
                {pwError && (
                  <p role="alert" className="text-xs text-[#E39A9A]">
                    {pwError}
                  </p>
                )}
              </form>

              <form
                onSubmit={handleDeleteAccount}
                className="pt-4 border-t border-[#272420] space-y-2.5"
              >
                <h3 className="text-xs font-bold uppercase tracking-wider text-[#CA6C6C]">
                  Delete account
                </h3>
                <p className="text-xs text-[#8E887E] leading-relaxed">
                  Permanently removes your login, linked Chess.com archive,
                  Stockfish analyses, drills, coaching threads, and any saved
                  API key. This cannot be undone.
                </p>
                <div className="flex flex-col sm:flex-row gap-2">
                  <input
                    type="password"
                    value={deletePassword}
                    onChange={(e) => setDeletePassword(e.target.value)}
                    placeholder="Enter password to confirm"
                    autoComplete="current-password"
                    className="flex-1 h-9 px-3 rounded-[4px] bg-[#141311] border border-[#3A2626] focus:border-[#CA6C6C] text-xs text-[#EFECE6] focus:outline-none"
                  />
                  <button
                    type="submit"
                    disabled={deleteBusy}
                    className="h-9 px-3.5 rounded-[4px] border border-[#CA6C6C]/60 bg-[#2A1B1B] hover:bg-[#382121] text-xs font-bold text-[#F0B2B2] cursor-pointer disabled:opacity-50"
                  >
                    {deleteBusy ? "Deleting…" : "Delete my account"}
                  </button>
                </div>
                {deleteError && (
                  <p role="alert" className="text-xs text-[#E39A9A]">
                    {deleteError}
                  </p>
                )}
              </form>
            </div>
          )}

          {tab === "byok" && (
            <div className="mt-4 space-y-4">
              {aiLoading && !aiSettings ? (
                <p className="text-xs text-[#8E887E] inline-flex items-center gap-2">
                  <Loader2 className="w-3.5 h-3.5 animate-spin" /> Loading AI
                  settings…
                </p>
              ) : (
                <>
                  <div className="p-3 rounded-[4px] bg-[#141311] border border-[#272420] text-xs space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="text-[#8E887E]">Active mode</span>
                      <span className="font-bold text-[#EFECE6]">
                        {aiSettings?.has_byok
                          ? `Personal ${
                              aiSettings.byok_provider === "gemini"
                                ? "Gemini"
                                : "OpenAI-compatible"
                            } key (${aiSettings.byok_key_hint})`
                          : aiSettings?.is_unlimited
                            ? "Shared server key (Unlimited)"
                            : `Shared beta quota (${aiSettings?.used_today ?? 0} / ${aiSettings?.daily_quota ?? 20} today)`}
                      </span>
                    </div>
                    {!aiSettings?.is_unlimited && (
                      <p className="text-[11px] text-[#78726A]">
                        Add your own Gemini or OpenAI API key below for
                        unlimited AI coaching without daily caps.
                      </p>
                    )}
                  </div>

                  {aiSettings?.byok_enabled ? (
                    <form onSubmit={handleSaveByok} className="space-y-3">
                      <div>
                        <label
                          htmlFor="byok-provider"
                          className="block text-xs font-semibold text-[#B6B0A6] mb-1"
                        >
                          Provider
                        </label>
                        <select
                          id="byok-provider"
                          value={provider}
                          onChange={(e) =>
                            setProvider(
                              e.target.value as "gemini" | "openai_compatible"
                            )
                          }
                          className="w-full h-9 px-3 rounded-[4px] bg-[#141311] border border-[#322E28] text-xs text-[#EFECE6]"
                        >
                          <option value="gemini">Google Gemini</option>
                          <option value="openai_compatible">
                            OpenAI-compatible (HTTPS)
                          </option>
                        </select>
                      </div>

                      <div>
                        <label
                          htmlFor="byok-api-key"
                          className="block text-xs font-semibold text-[#B6B0A6] mb-1"
                        >
                          API key
                        </label>
                        <input
                          id="byok-api-key"
                          type="password"
                          value={apiKey}
                          onChange={(e) => setApiKey(e.target.value)}
                          placeholder={
                            aiSettings.has_byok
                              ? "Paste new key to replace saved key"
                              : "Paste your API key"
                          }
                          className="w-full h-9 px-3 rounded-[4px] bg-[#141311] border border-[#322E28] focus:border-[#C89B54] text-xs text-[#EFECE6] focus:outline-none"
                        />
                      </div>

                      {provider === "openai_compatible" && (
                        <div>
                          <label
                            htmlFor="byok-base-url"
                            className="block text-xs font-semibold text-[#B6B0A6] mb-1"
                          >
                            Base URL (HTTPS only)
                          </label>
                          <input
                            id="byok-base-url"
                            type="url"
                            value={baseUrl}
                            onChange={(e) => setBaseUrl(e.target.value)}
                            placeholder="https://api.openai.com/v1"
                            className="w-full h-9 px-3 rounded-[4px] bg-[#141311] border border-[#322E28] focus:border-[#C89B54] text-xs text-[#EFECE6] focus:outline-none"
                          />
                        </div>
                      )}

                      <div>
                        <label
                          htmlFor="byok-model"
                          className="block text-xs font-semibold text-[#B6B0A6] mb-1"
                        >
                          Model{" "}
                          <span className="font-normal text-[#78726A]">
                            (optional)
                          </span>
                        </label>
                        <input
                          id="byok-model"
                          type="text"
                          value={modelName}
                          onChange={(e) => setModelName(e.target.value)}
                          placeholder={
                            provider === "gemini"
                              ? "gemini-2.5-flash"
                              : "gpt-4o-mini"
                          }
                          className="w-full h-9 px-3 rounded-[4px] bg-[#141311] border border-[#322E28] focus:border-[#C89B54] text-xs text-[#EFECE6] focus:outline-none"
                        />
                      </div>

                      <div className="flex items-center gap-2.5">
                        <button
                          type="submit"
                          disabled={byokBusy}
                          className="h-9 px-3.5 rounded-[4px] bg-[#C89B54] hover:bg-[#D5AA64] text-[#121110] text-xs font-bold cursor-pointer disabled:opacity-50"
                        >
                          {byokBusy ? "Saving…" : "Save personal key"}
                        </button>
                        {aiSettings.has_byok && (
                          <button
                            type="button"
                            disabled={byokBusy}
                            onClick={() => void handleRemoveByok()}
                            className="h-9 px-3 rounded-[4px] border border-[#322E28] hover:border-[#CA6C6C] text-xs text-[#CA6C6C] cursor-pointer"
                          >
                            Remove key
                          </button>
                        )}
                      </div>
                      {byokMessage && (
                        <p className="text-xs text-[#7AB88F]">{byokMessage}</p>
                      )}
                      {byokError && (
                        <p role="alert" className="text-xs text-[#E39A9A]">
                          {byokError}
                        </p>
                      )}
                    </form>
                  ) : (
                    <p className="text-xs text-[#8E887E]">
                      Personal API keys (BYOK) are not enabled on this server
                      yet.
                    </p>
                  )}
                </>
              )}
            </div>
          )}

          {tab === "privacy" && (
            <div className="mt-4 space-y-3 text-xs leading-relaxed text-[#C9C3B8]">
              <p>
                Chess Study Room stores your login email, a salted scrypt password
                hash, your public Chess.com games, Stockfish analyses, drills,
                and coaching threads — isolated strictly to your account.
              </p>
              <p>
                Personal API keys are encrypted at rest with authenticated
                encryption and never shown again after saving. You can delete
                your account and all associated data permanently from the{" "}
                <strong className="text-[#EFECE6]">Account</strong> tab at any
                time.
              </p>
              <p className="text-[11px] text-[#78726A]">
                Chess Study Room is an independent tool and is not affiliated with
                Chess.com.
              </p>
            </div>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
