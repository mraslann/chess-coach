import { useEffect, useState, type FormEvent } from "react";
import { Loader2 } from "lucide-react";
import { ApiError, getErrorMessage, login } from "../api/client";
import { BrandMark, SightlineKnightIcon } from "./BrandMark";

interface SignInViewProps {
  sessionExpired?: boolean;
  onAuthenticated: () => void;
}

function formatCountdown(totalSec: number): string {
  const clamped = Math.max(0, Math.ceil(totalSec));
  const mins = Math.floor(clamped / 60);
  const secs = clamped % 60;
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

export function SignInView({
  sessionExpired = false,
  onAuthenticated,
}: SignInViewProps) {
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [lockoutSec, setLockoutSec] = useState<number>(0);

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

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isLockedOut || submitting) {
      return;
    }
    if (!password) {
      setErrorMessage("Enter your passphrase to continue.");
      return;
    }

    setErrorMessage(null);
    setSubmitting(true);
    try {
      const result = await login(password);
      if (result.authenticated) {
        setPassword("");
        onAuthenticated();
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) {
        const waitSec = err.retryAfterSec ?? 60;
        setLockoutSec(waitSec);
        setErrorMessage(null);
      } else {
        setErrorMessage(
          getErrorMessage(err, "Incorrect passphrase. Please try again.")
        );
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen min-h-[100dvh] flex flex-col bg-[#121110] text-[#EFECE6]">
      <header className="sticky top-0 z-30 shrink-0 bg-[#161513] border-b border-[#272420] pt-[env(safe-area-inset-top,0px)] pl-[env(safe-area-inset-left,0px)] pr-[env(safe-area-inset-right,0px)] select-none">
        <div className="h-[52px] px-4 sm:px-5 flex items-center justify-between">
          <BrandMark />
          <span className="text-xs text-[#68635B]">Private study archive</span>
        </div>
      </header>

      <main
        aria-labelledby="signin-heading"
        className="flex-1 flex items-center justify-center px-6 py-10 pb-[calc(2.5rem+env(safe-area-inset-bottom,0px))]"
      >
        <div className="w-full max-w-[380px]">
          <SightlineKnightIcon size={36} className="mb-5" />

          <h1
            id="signin-heading"
            className="text-[26px] font-bold tracking-[-0.025em] text-[#EFECE6] leading-tight"
          >
            Sign in to your study.
          </h1>

          <p className="mt-2.5 text-[14.5px] leading-relaxed text-[#8E887E]">
            Enter your personal passphrase to open your games, analysis, and
            drills.
          </p>

          {sessionExpired && (
            <div
              role="status"
              className="mt-4 px-3 py-2.5 rounded-[4px] bg-[#191714] border border-[#382F22] text-xs leading-relaxed text-[#E2BD7C]"
            >
              Your session expired. Sign in again to continue.
            </div>
          )}

          <form onSubmit={handleSubmit} noValidate className="mt-6">
            <label
              htmlFor="signin-passphrase"
              className="block text-xs font-semibold text-[#B6B0A6] mb-1.5"
            >
              Passphrase
            </label>

            <div className="relative flex items-center">
              <input
                id="signin-passphrase"
                type={showPassword ? "text" : "password"}
                value={password}
                onChange={(e) => {
                  setPassword(e.target.value);
                  if (errorMessage) setErrorMessage(null);
                }}
                placeholder="Enter passphrase"
                autoComplete="current-password"
                autoFocus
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
                aria-label={showPassword ? "Hide passphrase" : "Show passphrase"}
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

            <p className="mt-4 text-xs leading-relaxed text-[#68635B]">
              Chess Coach is an independent tool and is not affiliated with
              Chess.com.
            </p>
          </form>
        </div>
      </main>
    </div>
  );
}
