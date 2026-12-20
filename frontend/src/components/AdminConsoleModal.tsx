import { useCallback, useEffect, useState, type FormEvent } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { Check, Copy, Loader2, X } from "lucide-react";
import {
  approveAdminInviteRequest,
  createAdminDirectInvite,
  declineAdminInviteRequest,
  getErrorMessage,
  listAdminInviteRequests,
  listAdminUsers,
  sendAdminPasswordReset,
  updateAdminUser,
} from "../api/client";
import type { AdminUserRead, InviteRequestRead } from "../api/types";

interface AdminConsoleModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

type AdminTab = "invites" | "members";

interface GeneratedLinkBanner {
  label: string;
  url: string;
  emailSent: boolean;
  emailError: string | null;
}

export function AdminConsoleModal({
  open,
  onOpenChange,
}: AdminConsoleModalProps) {
  const [tab, setTab] = useState<AdminTab>("invites");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [requests, setRequests] = useState<InviteRequestRead[]>([]);
  const [users, setUsers] = useState<AdminUserRead[]>([]);
  const [busyId, setBusyId] = useState<string | null>(null);

  // Direct invite form
  const [directEmail, setDirectEmail] = useState("");
  const [directHandle, setDirectHandle] = useState("");

  // Copyable single-use link banner (invite or password reset)
  const [linkBanner, setLinkBanner] = useState<GeneratedLinkBanner | null>(null);
  const [copied, setCopied] = useState(false);

  const loadAll = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const [reqRes, userRes] = await Promise.all([
        listAdminInviteRequests("all", signal),
        listAdminUsers(signal),
      ]);
      if (signal?.aborted) return;
      setRequests(reqRes.items);
      setUsers(userRes.items);
    } catch (err) {
      if (!signal?.aborted) {
        setError(getErrorMessage(err, "Could not load admin console data."));
      }
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    void loadAll(controller.signal);
    return () => controller.abort();
  }, [open, loadAll]);

  async function handleCopyLink(url: string) {
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Fallback: user can still highlight & copy the displayed URL
    }
  }

  async function handleApprove(req: InviteRequestRead) {
    setBusyId(`approve-${req.id}`);
    setError(null);
    try {
      const res = await approveAdminInviteRequest(req.id);
      setRequests((prev) =>
        prev.map((item) => (item.id === req.id ? res.request : item))
      );
      setLinkBanner({
        label: `Invite link for ${res.request.email}`,
        url: res.invite_url,
        emailSent: res.email_sent,
        emailError: res.email_error,
      });
    } catch (err) {
      setError(getErrorMessage(err, "Could not approve invite request."));
    } finally {
      setBusyId(null);
    }
  }

  async function handleDecline(req: InviteRequestRead) {
    setBusyId(`decline-${req.id}`);
    setError(null);
    try {
      const updated = await declineAdminInviteRequest(req.id);
      setRequests((prev) =>
        prev.map((item) => (item.id === req.id ? updated : item))
      );
    } catch (err) {
      setError(getErrorMessage(err, "Could not decline invite request."));
    } finally {
      setBusyId(null);
    }
  }

  async function handleDirectInvite(e: FormEvent) {
    e.preventDefault();
    if (!directEmail.trim()) return;
    setBusyId("direct-invite");
    setError(null);
    try {
      const res = await createAdminDirectInvite({
        email: directEmail.trim(),
        chesscom_username: directHandle.trim() || undefined,
      });
      setDirectEmail("");
      setDirectHandle("");
      setLinkBanner({
        label: `Direct invite link for ${res.email}`,
        url: res.invite_url,
        emailSent: res.email_sent,
        emailError: res.email_error,
      });
    } catch (err) {
      setError(getErrorMessage(err, "Could not create direct invite."));
    } finally {
      setBusyId(null);
    }
  }

  async function handleToggleActive(u: AdminUserRead) {
    setBusyId(`active-${u.id}`);
    setError(null);
    try {
      const updated = await updateAdminUser(u.id, { is_active: !u.is_active });
      setUsers((prev) => prev.map((row) => (row.id === u.id ? updated : row)));
    } catch (err) {
      setError(getErrorMessage(err, "Could not update user status."));
    } finally {
      setBusyId(null);
    }
  }

  async function handleSendReset(u: AdminUserRead) {
    setBusyId(`reset-${u.id}`);
    setError(null);
    try {
      const res = await sendAdminPasswordReset(u.id);
      setLinkBanner({
        label: `Password reset link for ${res.email}`,
        url: res.reset_url,
        emailSent: res.email_sent,
        emailError: res.email_error,
      });
    } catch (err) {
      setError(getErrorMessage(err, "Could not generate password reset link."));
    } finally {
      setBusyId(null);
    }
  }

  const pendingCount = requests.filter((r) => r.status === "pending").length;

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/70 backdrop-blur-[2px]" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(720px,calc(100vw-2rem))] max-h-[88dvh] overflow-y-auto -translate-x-1/2 -translate-y-1/2 rounded-[6px] border border-[#322E28] bg-[#181714] p-6 text-[#EFECE6] shadow-2xl">
          <div className="flex items-start justify-between gap-4 pb-3 border-b border-[#272420]">
            <div>
              <Dialog.Title className="text-base font-bold tracking-[-0.02em]">
                Admin Console
              </Dialog.Title>
              <Dialog.Description className="mt-1 text-xs text-[#8E887E]">
                Approve invite requests, create direct invites, and manage beta
                members.
              </Dialog.Description>
            </div>
            <Dialog.Close
              aria-label="Close admin console"
              className="p-1 rounded-[4px] text-[#8E887E] hover:text-[#EFECE6] hover:bg-[#24221E] cursor-pointer"
            >
              <X className="w-4 h-4" />
            </Dialog.Close>
          </div>

          <div
            role="tablist"
            className="mt-4 flex items-center gap-1 border-b border-[#272420] pb-2"
          >
            <button
              role="tab"
              type="button"
              aria-selected={tab === "invites"}
              onClick={() => setTab("invites")}
              className={`px-3 py-1.5 rounded-[4px] text-xs font-semibold cursor-pointer ${
                tab === "invites"
                  ? "bg-[#26221C] text-[#EFECE6] border border-[#3B352C]"
                  : "text-[#8E887E] hover:text-[#EFECE6]"
              }`}
            >
              Invites {pendingCount > 0 ? `(${pendingCount})` : ""}
            </button>
            <button
              role="tab"
              type="button"
              aria-selected={tab === "members"}
              onClick={() => setTab("members")}
              className={`px-3 py-1.5 rounded-[4px] text-xs font-semibold cursor-pointer ${
                tab === "members"
                  ? "bg-[#26221C] text-[#EFECE6] border border-[#3B352C]"
                  : "text-[#8E887E] hover:text-[#EFECE6]"
              }`}
            >
              Members ({users.length})
            </button>
          </div>

          {linkBanner && (
            <div className="mt-4 p-3 rounded-[4px] bg-[#1E1A14] border border-[#C89B54]/45 space-y-1.5">
              <div className="flex items-center justify-between gap-2 text-xs">
                <span className="font-bold text-[#E2BD7C]">
                  {linkBanner.label}
                </span>
                <span className="text-[11px] text-[#9A948A]">
                  {linkBanner.emailSent
                    ? "Email sent"
                    : linkBanner.emailError || "Email not sent — share link manually"}
                </span>
              </div>
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  readOnly
                  value={linkBanner.url}
                  aria-label="Generated single-use link"
                  className="flex-1 h-8 px-2.5 rounded-[4px] bg-[#141311] border border-[#322E28] text-[11px] text-[#EFECE6] font-mono"
                />
                <button
                  type="button"
                  onClick={() => void handleCopyLink(linkBanner.url)}
                  className="h-8 px-2.5 rounded-[4px] bg-[#C89B54] text-[#121110] text-xs font-bold inline-flex items-center gap-1 cursor-pointer"
                >
                  {copied ? (
                    <>
                      <Check className="w-3.5 h-3.5" /> Copied
                    </>
                  ) : (
                    <>
                      <Copy className="w-3.5 h-3.5" /> Copy
                    </>
                  )}
                </button>
              </div>
            </div>
          )}

          {error && (
            <p role="alert" className="mt-3 text-xs text-[#E39A9A]">
              {error}
            </p>
          )}

          {loading ? (
            <p className="mt-6 text-xs text-[#8E887E] inline-flex items-center gap-2">
              <Loader2 className="w-3.5 h-3.5 animate-spin" /> Loading…
            </p>
          ) : tab === "invites" ? (
            <div className="mt-4 space-y-5">
              <form
                onSubmit={handleDirectInvite}
                className="p-3.5 rounded-[4px] bg-[#141311] border border-[#272420] space-y-2.5"
              >
                <h3 className="text-xs font-bold text-[#EFECE6]">
                  Direct invite
                </h3>
                <div className="grid grid-cols-1 sm:grid-cols-[1fr_180px_auto] gap-2">
                  <input
                    type="email"
                    required
                    value={directEmail}
                    onChange={(e) => setDirectEmail(e.target.value)}
                    placeholder="friend@example.com"
                    className="h-9 px-3 rounded-[4px] bg-[#1A1916] border border-[#322E28] focus:border-[#C89B54] text-xs text-[#EFECE6] focus:outline-none"
                  />
                  <input
                    type="text"
                    value={directHandle}
                    onChange={(e) => setDirectHandle(e.target.value)}
                    placeholder="Chess.com (optional)"
                    className="h-9 px-3 rounded-[4px] bg-[#1A1916] border border-[#322E28] focus:border-[#C89B54] text-xs text-[#EFECE6] focus:outline-none"
                  />
                  <button
                    type="submit"
                    disabled={busyId === "direct-invite"}
                    className="h-9 px-3.5 rounded-[4px] bg-[#C89B54] hover:bg-[#D5AA64] text-[#121110] text-xs font-bold cursor-pointer disabled:opacity-50"
                  >
                    Send invite
                  </button>
                </div>
              </form>

              <div className="space-y-2">
                <h3 className="text-xs font-bold uppercase tracking-wider text-[#9A948A]">
                  Invite requests
                </h3>
                {requests.length === 0 ? (
                  <p className="text-xs text-[#78726A]">
                    No invite requests yet.
                  </p>
                ) : (
                  <div className="divide-y divide-[#272420] border border-[#272420] rounded-[4px]">
                    {requests.map((req) => (
                      <div
                        key={req.id}
                        className="p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5"
                      >
                        <div className="min-w-0 space-y-0.5">
                          <div className="flex items-center gap-2">
                            <span className="text-xs font-bold text-[#EFECE6] truncate">
                              {req.email}
                            </span>
                            <span
                              className={`text-[10px] font-bold uppercase px-1.5 py-0.5 rounded-[3px] ${
                                req.status === "pending"
                                  ? "bg-[#2C2416] text-[#E2BD7C]"
                                  : req.status === "approved"
                                    ? "bg-[#1A2A20] text-[#7AB88F]"
                                    : "bg-[#272220] text-[#8E887E]"
                              }`}
                            >
                              {req.status}
                            </span>
                          </div>
                          {(req.chesscom_username || req.note) && (
                            <p className="text-[11px] text-[#9A948A] break-words">
                              {req.chesscom_username
                                ? `Chess.com: ${req.chesscom_username}`
                                : ""}
                              {req.chesscom_username && req.note ? " · " : ""}
                              {req.note || ""}
                            </p>
                          )}
                        </div>
                        {req.status === "pending" && (
                          <div className="flex items-center gap-1.5 shrink-0">
                            <button
                              type="button"
                              disabled={busyId !== null}
                              onClick={() => void handleApprove(req)}
                              className="h-7 px-2.5 rounded-[4px] bg-[#C89B54] hover:bg-[#D5AA64] text-[#121110] text-xs font-bold cursor-pointer disabled:opacity-50"
                            >
                              Approve
                            </button>
                            <button
                              type="button"
                              disabled={busyId !== null}
                              onClick={() => void handleDecline(req)}
                              className="h-7 px-2.5 rounded-[4px] border border-[#322E28] hover:border-[#CA6C6C] text-xs text-[#9A948A] hover:text-[#E39A9A] cursor-pointer disabled:opacity-50"
                            >
                              Decline
                            </button>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ) : (
            <div className="mt-4 divide-y divide-[#272420] border border-[#272420] rounded-[4px]">
              {users.map((u) => (
                <div
                  key={u.id}
                  className="p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5"
                >
                  <div className="min-w-0 space-y-0.5">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-xs font-bold text-[#EFECE6]">
                        {u.email || u.display_name}
                      </span>
                      <span className="text-[10px] font-bold uppercase px-1.5 py-0.5 rounded-[3px] bg-[#24211C] text-[#C89B54]">
                        {u.role}
                      </span>
                      {!u.is_active && (
                        <span className="text-[10px] font-bold uppercase px-1.5 py-0.5 rounded-[3px] bg-[#2A1B1B] text-[#E39A9A]">
                          Suspended
                        </span>
                      )}
                      {u.has_byok && (
                        <span className="text-[10px] font-bold uppercase px-1.5 py-0.5 rounded-[3px] bg-[#1A2A20] text-[#7AB88F]">
                          BYOK
                        </span>
                      )}
                    </div>
                    <p className="text-[11px] text-[#8E887E] tabular">
                      {u.linked_username
                        ? `Chess.com: ${u.linked_username}`
                        : "No Chess.com linked"}{" "}
                      · {u.games_count} games · AI today: {u.ai_requests_today}
                      {u.effective_daily_quota !== null
                        ? `/${u.effective_daily_quota}`
                        : " (unlimited)"}
                    </p>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    {u.email && (
                      <button
                        type="button"
                        disabled={busyId !== null}
                        onClick={() => void handleSendReset(u)}
                        className="h-7 px-2.5 rounded-[4px] border border-[#322E28] hover:border-[#C89B54] text-xs text-[#C9C3B8] hover:text-[#EFECE6] cursor-pointer disabled:opacity-50"
                      >
                        Reset pw
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={busyId !== null}
                      onClick={() => void handleToggleActive(u)}
                      className="h-7 px-2.5 rounded-[4px] border border-[#322E28] hover:border-[#CA6C6C] text-xs text-[#C9C3B8] hover:text-[#EFECE6] cursor-pointer disabled:opacity-50"
                    >
                      {u.is_active ? "Suspend" : "Reactivate"}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
