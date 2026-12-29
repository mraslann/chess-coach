import { useEffect, useState, type FormEvent } from "react";
import { Loader2 } from "lucide-react";
import { acceptInvite, getErrorMessage, getInvitePreview } from "../api/client";
import type { AcceptInviteResponse, InvitePreviewResponse } from "../api/types";
import { BrandMark, SightlineKnightIcon } from "./BrandMark";

interface InviteAcceptViewProps {
  token: string;
  onAccepted: (res: AcceptInviteResponse) => void;
  onBackToSignIn: () => void;
}

export function InviteAcceptView({
  token,
  onAccepted,
  onBackToSignIn,
}: InviteAcceptViewProps) {
  const [loading, setLoading] = useState(true);
  const [preview, setPreview] = useState<InvitePreviewResponse | null>(null);
  const [displayName, setDisplayName] = useState("");
  const [chesscomUsername, setChesscomUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    getInvitePreview(token, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return;
        setPreview(res);
        if (res.prefill_chesscom_username) {
          setChesscomUsername(res.prefill_chesscom_username);
        }
        if (res.email) {
          setDisplayName(res.email.split("@")[0] ?? "");
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setPreview({
            valid: false,
            email: null,
            prefill_chesscom_username: null,
            expires_at: null,
          });
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [token]);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (submitting) return;
    if (password.length < 8) {
      setErrorMessage("Password must be at least 8 characters.");
      return;
    }
    if (password !== confirmPassword) {
      setErrorMessage("Passwords do not match.");
      return;
    }

    setErrorMessage(null);
    setSubmitting(true);
    try {
      const res = await acceptInvite({
        token,
        password,
        display_name: displayName,
        chesscom_username: chesscomUsername,
      });
      onAccepted(res);
    } catch (err) {
      setErrorMessage(
        getErrorMessage(err, "Could not accept invite. Please try again.")
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen min-h-[100dvh] flex flex-col bg-[#121110] text-[#EFECE6]">
      <header className="sticky top-0 z-30 shrink-0 bg-[#161513] border-b border-[#272420] pt-[env(safe-area-inset-top,0px)] select-none">
        <div className="h-[52px] px-4 sm:px-5 flex items-center justify-between">
          <BrandMark />
          <span className="text-xs text-[#68635B]">Beta invite</span>
        </div>
      </header>

      <main className="flex-1 flex items-center justify-center px-6 py-10">
        <div className="w-full max-w-[400px]">
          <SightlineKnightIcon size={36} className="mb-5" />

          {loading ? (
            <p className="text-sm text-[#8E887E]">Checking invite link…</p>
          ) : !preview?.valid ? (
            <div className="space-y-4">
              <h1 className="text-[24px] font-bold tracking-[-0.025em]">
                Invite link unavailable
              </h1>
              <p className="text-sm text-[#8E887E] leading-relaxed">
                This invite link is invalid, already used, or has expired. Ask
                the admin for a fresh invite or sign in if you already created
                your account.
              </p>
              <button
                type="button"
                onClick={onBackToSignIn}
                className="h-10 px-4 rounded-[4px] bg-[#C89B54] hover:bg-[#D5AA64] text-[#121110] text-xs font-bold cursor-pointer"
              >
                Back to sign in
              </button>
            </div>
          ) : (
            <>
              <h1 className="text-[25px] font-bold tracking-[-0.025em] leading-tight">
                Join Chess Study Room.
              </h1>
              <p className="mt-2 text-sm text-[#8E887E] leading-relaxed">
                Invited as{" "}
                <strong className="text-[#EFECE6]">{preview.email}</strong>.
                Pick a password (8+ characters) to start studying.
              </p>

              <form onSubmit={handleSubmit} noValidate className="mt-6 space-y-3.5">
                <div>
                  <label
                    htmlFor="invite-display-name"
                    className="block text-xs font-semibold text-[#B6B0A6] mb-1"
                  >
                    Display name
                  </label>
                  <input
                    id="invite-display-name"
                    type="text"
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    placeholder="Your name"
                    disabled={submitting}
                    className="w-full h-10 px-3 bg-[#1A1916] border border-[#322E28] focus:border-[#C89B54] rounded-[4px] text-sm text-[#EFECE6] focus:outline-none"
                  />
                </div>

                <div>
                  <label
                    htmlFor="invite-chesscom"
                    className="block text-xs font-semibold text-[#B6B0A6] mb-1"
                  >
                    Chess.com username{" "}
                    <span className="font-normal text-[#78726A]">(optional)</span>
                  </label>
                  <input
                    id="invite-chesscom"
                    type="text"
                    value={chesscomUsername}
                    onChange={(e) => setChesscomUsername(e.target.value)}
                    placeholder="Auto-links your public games"
                    disabled={submitting}
                    className="w-full h-10 px-3 bg-[#1A1916] border border-[#322E28] focus:border-[#C89B54] rounded-[4px] text-sm text-[#EFECE6] focus:outline-none"
                  />
                </div>

                <div>
                  <label
                    htmlFor="invite-password"
                    className="block text-xs font-semibold text-[#B6B0A6] mb-1"
                  >
                    Password (min 8 characters)
                  </label>
                  <input
                    id="invite-password"
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    autoComplete="new-password"
                    disabled={submitting}
                    className="w-full h-10 px-3 bg-[#1A1916] border border-[#322E28] focus:border-[#C89B54] rounded-[4px] text-sm text-[#EFECE6] focus:outline-none"
                  />
                </div>

                <div>
                  <label
                    htmlFor="invite-confirm-password"
                    className="block text-xs font-semibold text-[#B6B0A6] mb-1"
                  >
                    Confirm password
                  </label>
                  <input
                    id="invite-confirm-password"
                    type="password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    autoComplete="new-password"
                    disabled={submitting}
                    className="w-full h-10 px-3 bg-[#1A1916] border border-[#322E28] focus:border-[#C89B54] rounded-[4px] text-sm text-[#EFECE6] focus:outline-none"
                  />
                </div>

                <button
                  type="submit"
                  disabled={submitting}
                  className="mt-2 w-full h-11 px-4 rounded-[4px] bg-[#C89B54] hover:bg-[#D5AA64] disabled:bg-[#2A2621] text-[#121110] text-sm font-bold inline-flex items-center justify-center gap-2 cursor-pointer"
                >
                  {submitting ? (
                    <>
                      <Loader2 className="w-4 h-4 motion-safe:animate-spin" />
                      <span>Creating account…</span>
                    </>
                  ) : (
                    <span>Create account</span>
                  )}
                </button>

                {errorMessage && (
                  <p role="alert" className="text-xs text-[#E39A9A]">
                    {errorMessage}
                  </p>
                )}
              </form>
            </>
          )}
        </div>
      </main>
    </div>
  );
}
