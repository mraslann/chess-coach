import { useEffect, useState, type FormEvent } from "react";
import { Loader2 } from "lucide-react";
import {
  ApiError,
  forgotPassword,
  getErrorMessage,
  login,
  requestInvite,
} from "../api/client";
import type { AuthMode, AuthStatusResponse } from "../api/types";
import { BrandMark, SightlineKnightIcon } from "./BrandMark";
import { PrivacyNoticeModal } from "./PrivacyNoticeModal";

interface SignInViewProps {
  authMode?: AuthMode;
  sessionExpired?: boolean;
  onAuthenticated: (res?: AuthStatusResponse) => void;
}

type MultiUserTab = "signin" | "request" | "forgot";

function formatCountdown(totalSec: number): string {
  const clamped = Math.max(0, Math.ceil(totalSec));
  const mins = Math.floor(clamped / 60);
  const secs = clamped % 60;
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

export function SignInView({
  authMode = "password",
  sessionExpired = false,
  onAuthenticated,
}: SignInViewProps) {
  const isMultiUser = authMode === "multiuser";
  const [tab, setTab] = useState<MultiUserTab>("signin");
  const [privacyOpen, setPrivacyOpen] = useState(false);

  // Sign-in form state
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [lockoutSec, setLockoutSec] = useState<number>(0);

  // Request-invite state
  const [reqEmail, setReqEmail] = useState("");
  const [reqChesscom, setReqChesscom] = useState("");
  const [reqNote, setReqNote] = useState("");
  const [reqSuccess, setReqSuccess] = useState<string | null>(null);

  // Forgot-password state
  const [forgotEmail, setForgotEmail] = useState("");
  const [forgotSuccess, setForgotSuccess] = useState<string | null>(null);

  useEffect(() => {
    if (lockoutSec <= 0) {
      return;
    }
    const timer = window.setInterval(() => {
      setLockoutSec((prev) => {
        if (prev <= 1) {
          window.clearInterval(timer);
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => window.clearInterval(timer);
  }, [lockoutSec > 0]);

  const isLockedOut = lockoutSec > 0;

  async function handleSignInSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isLockedOut || submitting) {
      return;
    }
    if (isMultiUser && !email.trim()) {
      setErrorMessage("Enter your email address to continue.");
      return;
    }
    if (!password) {
      setErrorMessage(
        isMultiUser
          ? "Enter your password to continue."
          : "Enter your passphrase to continue."
      );
      return;
    }

    setErrorMessage(null);
    setSubmitting(true);
    try {
      const result = isMultiUser
        ? await login(password, email.trim())
        : await login(password);
      if (result.authenticated) {
        setPassword("");
        onAuthenticated(result);
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) {
        const waitSec = err.retryAfterSec ?? 60;
        setLockoutSec(waitSec);
        setErrorMessage(null);
      } else {
        setErrorMessage(
          getErrorMessage(
            err,
            isMultiUser
              ? "Invalid email or password."
              : "Incorrect passphrase. Please try again."
          )
        );
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function handleInviteRequestSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;
    if (!reqEmail.trim()) {
      setErrorMessage("Enter your email address.");
      return;
    }
    setErrorMessage(null);
    setReqSuccess(null);
    setSubmitting(true);
    try {
      const res = await requestInvite({
        email: reqEmail.trim(),
        chesscom_username: reqChesscom.trim() || undefined,
        note: reqNote.trim() || undefined,
      });
      setReqSuccess(res.message);
      setReqEmail("");
      setReqChesscom("");
      setReqNote("");
    } catch (err) {
      setErrorMessage(
        getErrorMessage(err, "Could not submit invite request.")
      );
    } finally {
      setSubmitting(false);
    }
  }

  async function handleForgotSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;
    if (!forgotEmail.trim()) {
      setErrorMessage("Enter your account email address.");
      return;
    }
    setErrorMessage(null);
    setForgotSuccess(null);
    setSubmitting(true);
    try {
      const res = await forgotPassword(forgotEmail.trim());
      setForgotSuccess(res.message);
    } catch (err) {
      setErrorMessage(
        getErrorMessage(err, "Could not request password reset.")
      );
    } finally {
      setSubmitting(false);
    }
  }

  function switchTab(next: MultiUserTab) {
    setTab(next);
    setErrorMessage(null);
    setReqSuccess(null);
    setForgotSuccess(null);
  }

  return (
    <div className="min-h-screen min-h-[100dvh] flex flex-col bg-[#121110] text-[#EFECE6]">
      <header className="sticky top-0 z-30 shrink-0 bg-[#161513] border-b border-[#272420] pt-[env(safe-area-inset-top,0px)] pl-[env(safe-area-inset-left,0px)] pr-[env(safe-area-inset-right,0px)] select-none">
        <div className="h-[52px] px-4 sm:px-5 flex items-center justify-between">
          <BrandMark />
          <span className="text-xs text-[#68635B]">
            {isMultiUser ? "Invite-only beta" : "Private study archive"}
          </span>
        </div>
      </header>

      <main
        aria-labelledby="signin-heading"
        className="flex-1 flex items-center justify-center px-6 py-10 pb-[calc(2.5rem+env(safe-area-inset-bottom,0px))]"
      >
        <div className="w-full max-w-[390px]">
          <SightlineKnightIcon size={36} className="mb-5" />

          {isMultiUser && (
            <div
              role="tablist"
              className="mb-5 flex items-center gap-1 border-b border-[#272420] pb-2"
            >
              <button
                role="tab"
                type="button"
                aria-selected={tab === "signin" || tab === "forgot"}
                onClick={() => switchTab("signin")}
                className={`px-3 py-1.5 rounded-[4px] text-xs font-semibold cursor-pointer ${
                  tab === "signin" || tab === "forgot"
                    ? "bg-[#24211C] text-[#EFECE6] border border-[#36312A]"
                    : "text-[#8E887E] hover:text-[#EFECE6]"
                }`}
              >
                Sign in
              </button>
              <button
                role="tab"
                type="button"
                aria-selected={tab === "request"}
                onClick={() => switchTab("request")}
                className={`px-3 py-1.5 rounded-[4px] text-xs font-semibold cursor-pointer ${
                  tab === "request"
                    ? "bg-[#24211C] text-[#EFECE6] border border-[#36312A]"
                    : "text-[#8E887E] hover:text-[#EFECE6]"
                }`}
              >
                Request invite
              </button>
            </div>
          )}

          {(!isMultiUser || tab === "signin") && (
            <>
              <h1
                id="signin-heading"
                className="text-[26px] font-bold tracking-[-0.025em] text-[#EFECE6] leading-tight"
              >
                Sign in to your study.
              </h1>

              <p className="mt-2.5 text-[14.5px] leading-relaxed text-[#8E887E]">
                {isMultiUser
                  ? "Sign in with your invited email and password to open your games, analysis, and drills."
                  : "Enter your personal passphrase to open your games, analysis, and drills."}
              </p>

              {sessionExpired && (
                <div
                  role="status"
                  className="mt-4 px-3 py-2.5 rounded-[4px] bg-[#191714] border border-[#382F22] text-xs leading-relaxed text-[#E2BD7C]"
                >
                  Your session expired. Sign in again to continue.
                </div>
              )}

              <form onSubmit={handleSignInSubmit} noValidate className="mt-6">
                {isMultiUser && (
                  <div className="mb-3.5">
                    <label
                      htmlFor="signin-email"
                      className="block text-xs font-semibold text-[#B6B0A6] mb-1.5"
                    >
                      Email
                    </label>
                    <input
                      id="signin-email"
                      type="email"
                      value={email}
                      onChange={(e) => {
                        setEmail(e.target.value);
                        if (errorMessage) setErrorMessage(null);
                      }}
                      placeholder="you@example.com"
                      autoComplete="email"
                      autoFocus
                      disabled={submitting || isLockedOut}
                      className="w-full h-11 px-3 bg-[#1A1916] border border-[#322E28] focus:border-[#C89B54] rounded-[4px] text-sm text-[#EFECE6] placeholder-[#5E5952] focus:outline-none disabled:opacity-55"
                    />
                  </div>
                )}

                <div className="flex items-center justify-between mb-1.5">
                  <label
                    htmlFor="signin-passphrase"
                    className="block text-xs font-semibold text-[#B6B0A6]"
                  >
                    {isMultiUser ? "Password" : "Passphrase"}
                  </label>
                  {isMultiUser && (
                    <button
                      type="button"
                      onClick={() => {
                        setForgotEmail(email);
                        switchTab("forgot");
                      }}
                      className="text-xs text-[#9A948A] hover:text-[#C89B54] cursor-pointer"
                    >
                      Forgot password?
                    </button>
                  )}
                </div>

                <div className="relative flex items-center">
                  <input
                    id="signin-passphrase"
                    type={showPassword ? "text" : "password"}
                    value={password}
                    onChange={(e) => {
                      setPassword(e.target.value);
                      if (errorMessage) setErrorMessage(null);
                    }}
                    placeholder={
                      isMultiUser ? "Enter password" : "Enter passphrase"
                    }
                    autoComplete="current-password"
                    autoFocus={!isMultiUser}
                    disabled={submitting || isLockedOut}
                    aria-invalid={errorMessage || isLockedOut ? true : undefined}
                    aria-describedby={
                      isLockedOut
                        ? "signin-lockout"
                        : errorMessage
                          ? "signin-error"
                          : undefined
                    }
                    className={`w-full h-11 pl-3 pr-16 bg-[#1A1916] border rounded-[4px] text-sm text-[#EFECE6] placeholder-[#5E5952] focus:outline-none disabled:opacity-55 disabled:cursor-not-allowed ${
                      errorMessage
                        ? "border-[#CA6C6C]"
                        : "border-[#322E28] focus:border-[#C89B54]"
                    }`}
                  />
                  <button
                    type="button"
                    disabled={submitting || isLockedOut}
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={
                      showPassword
                        ? isMultiUser
                          ? "Hide password"
                          : "Hide passphrase"
                        : isMultiUser
                          ? "Show password"
                          : "Show passphrase"
                    }
                    className="absolute right-1.5 h-8 px-2 rounded-[3px] text-xs font-semibold text-[#9A948A] hover:text-[#EFECE6] hover:bg-[#23201C] transition-colors disabled:opacity-45 cursor-pointer"
                  >
                    {showPassword ? "Hide" : "Show"}
                  </button>
                </div>

                <button
                  type="submit"
                  disabled={submitting || isLockedOut}
                  className="mt-3 w-full h-11 px-4 rounded-[4px] bg-[#C89B54] hover:bg-[#D5AA64] disabled:bg-[#2A2621] disabled:text-[#6E6961] text-[#121110] text-sm font-bold transition-colors inline-flex items-center justify-center gap-2 cursor-pointer disabled:cursor-not-allowed"
                >
                  {submitting ? (
                    <>
                      <Loader2
                        className="w-4 h-4 motion-safe:animate-spin"
                        aria-hidden="true"
                      />
                      <span>Signing in…</span>
                    </>
                  ) : (
                    <span>Sign in</span>
                  )}
                </button>

                {errorMessage && !isLockedOut && (
                  <p
                    id="signin-error"
                    role="alert"
                    className="mt-2.5 text-xs leading-relaxed text-[#E39A9A]"
                  >
                    {errorMessage}
                  </p>
                )}

                {isLockedOut && (
                  <div
                    id="signin-lockout"
                    role="alert"
                    className="mt-3 px-3 py-2.5 rounded-[4px] bg-[#181614] border border-[#3A2626] text-xs leading-relaxed text-[#E39A9A]"
                  >
                    Too many sign-in attempts. Try again in{" "}
                    <span className="tabular font-bold text-[#EFECE6]">
                      {formatCountdown(lockoutSec)}
                    </span>
                    .
                  </div>
                )}
              </form>
            </>
          )}

          {isMultiUser && tab === "request" && (
            <>
              <h1
                id="signin-heading"
                className="text-[25px] font-bold tracking-[-0.025em] text-[#EFECE6] leading-tight"
              >
                Request beta access.
              </h1>
              <p className="mt-2 text-sm leading-relaxed text-[#8E887E]">
                Chess Study Room is currently invite-only. Leave your email and
                optional Chess.com handle and you&apos;ll get an invite link
                once approved.
              </p>

              <form
                onSubmit={handleInviteRequestSubmit}
                noValidate
                className="mt-5 space-y-3"
              >
                <div>
                  <label
                    htmlFor="req-email"
                    className="block text-xs font-semibold text-[#B6B0A6] mb-1"
                  >
                    Email
                  </label>
                  <input
                    id="req-email"
                    type="email"
                    value={reqEmail}
                    onChange={(e) => setReqEmail(e.target.value)}
                    placeholder="you@example.com"
                    disabled={submitting}
                    className="w-full h-10 px-3 bg-[#1A1916] border border-[#322E28] focus:border-[#C89B54] rounded-[4px] text-sm text-[#EFECE6] focus:outline-none"
                  />
                </div>
                <div>
                  <label
                    htmlFor="req-chesscom"
                    className="block text-xs font-semibold text-[#B6B0A6] mb-1"
                  >
                    Chess.com username{" "}
                    <span className="font-normal text-[#78726A]">
                      (optional)
                    </span>
                  </label>
                  <input
                    id="req-chesscom"
                    type="text"
                    value={reqChesscom}
                    onChange={(e) => setReqChesscom(e.target.value)}
                    placeholder="Auto-filled on invite approval"
                    disabled={submitting}
                    className="w-full h-10 px-3 bg-[#1A1916] border border-[#322E28] focus:border-[#C89B54] rounded-[4px] text-sm text-[#EFECE6] focus:outline-none"
                  />
                </div>
                <div>
                  <label
                    htmlFor="req-note"
                    className="block text-xs font-semibold text-[#B6B0A6] mb-1"
                  >
                    Short note{" "}
                    <span className="font-normal text-[#78726A]">
                      (optional)
                    </span>
                  </label>
                  <textarea
                    id="req-note"
                    rows={2}
                    maxLength={500}
                    value={reqNote}
                    onChange={(e) => setReqNote(e.target.value)}
                    placeholder="How we know each other or what you want to work on"
                    disabled={submitting}
                    className="w-full px-3 py-2 bg-[#1A1916] border border-[#322E28] focus:border-[#C89B54] rounded-[4px] text-sm text-[#EFECE6] focus:outline-none resize-none"
                  />
                </div>
                <button
                  type="submit"
                  disabled={submitting}
                  className="w-full h-11 px-4 rounded-[4px] bg-[#C89B54] hover:bg-[#D5AA64] disabled:bg-[#2A2621] text-[#121110] text-sm font-bold cursor-pointer"
                >
                  {submitting ? "Sending request…" : "Request invite"}
                </button>
                {reqSuccess && (
                  <p
                    role="status"
                    className="text-xs leading-relaxed text-[#7AB88F]"
                  >
                    {reqSuccess}
                  </p>
                )}
                {errorMessage && (
                  <p role="alert" className="text-xs text-[#E39A9A]">
                    {errorMessage}
                  </p>
                )}
              </form>
            </>
          )}

          {isMultiUser && tab === "forgot" && (
            <>
              <h1
                id="signin-heading"
                className="text-[25px] font-bold tracking-[-0.025em] text-[#EFECE6] leading-tight"
              >
                Reset password.
              </h1>
              <p className="mt-2 text-sm leading-relaxed text-[#8E887E]">
                Enter your email and we&apos;ll send a single-use reset link.
              </p>
              <form
                onSubmit={handleForgotSubmit}
                noValidate
                className="mt-5 space-y-3"
              >
                <input
                  id="forgot-email"
                  type="email"
                  value={forgotEmail}
                  onChange={(e) => setForgotEmail(e.target.value)}
                  placeholder="you@example.com"
                  disabled={submitting}
                  className="w-full h-10 px-3 bg-[#1A1916] border border-[#322E28] focus:border-[#C89B54] rounded-[4px] text-sm text-[#EFECE6] focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={submitting}
                  className="w-full h-11 px-4 rounded-[4px] bg-[#C89B54] hover:bg-[#D5AA64] disabled:bg-[#2A2621] text-[#121110] text-sm font-bold cursor-pointer"
                >
                  {submitting ? "Sending…" : "Send reset link"}
                </button>
                {forgotSuccess && (
                  <p role="status" className="text-xs text-[#7AB88F]">
                    {forgotSuccess}
                  </p>
                )}
                {errorMessage && (
                  <p role="alert" className="text-xs text-[#E39A9A]">
                    {errorMessage}
                  </p>
                )}
                <button
                  type="button"
                  onClick={() => switchTab("signin")}
                  className="text-xs text-[#8E887E] hover:text-[#EFECE6] cursor-pointer"
                >
                  ← Back to sign in
                </button>
              </form>
            </>
          )}

          <div className="mt-5 flex items-center justify-between gap-3 text-xs text-[#68635B]">
            <p className="leading-relaxed">
              Chess Study Room is an independent tool and is not affiliated with
              Chess.com.
            </p>
            {isMultiUser && (
              <button
                type="button"
                onClick={() => setPrivacyOpen(true)}
                className="shrink-0 text-[#9A948A] hover:text-[#EFECE6] underline cursor-pointer"
              >
                Privacy
              </button>
            )}
          </div>
        </div>
      </main>

      <PrivacyNoticeModal open={privacyOpen} onOpenChange={setPrivacyOpen} />
    </div>
  );
}
