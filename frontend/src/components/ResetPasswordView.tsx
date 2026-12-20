import { useState, type FormEvent } from "react";
import { Loader2 } from "lucide-react";
import { getErrorMessage, resetPassword } from "../api/client";
import { BrandMark, SightlineKnightIcon } from "./BrandMark";

interface ResetPasswordViewProps {
  token: string;
  onBackToSignIn: () => void;
}

export function ResetPasswordView({
  token,
  onBackToSignIn,
}: ResetPasswordViewProps) {
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [doneMessage, setDoneMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (submitting) return;
    if (newPassword.length < 8) {
      setErrorMessage("Password must be at least 8 characters.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setErrorMessage("Passwords do not match.");
      return;
    }
    setErrorMessage(null);
    setSubmitting(true);
    try {
      const res = await resetPassword(token, newPassword);
      setDoneMessage(res.message);
    } catch (err) {
      setErrorMessage(
        getErrorMessage(err, "This password reset link is invalid or expired.")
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
          <span className="text-xs text-[#68635B]">Password reset</span>
        </div>
      </header>

      <main className="flex-1 flex items-center justify-center px-6 py-10">
        <div className="w-full max-w-[380px]">
          <SightlineKnightIcon size={36} className="mb-5" />
          <h1 className="text-[25px] font-bold tracking-[-0.025em]">
            Set a new password.
          </h1>

          {doneMessage ? (
            <div className="mt-4 space-y-4">
              <p className="text-sm text-[#C9C3B8] leading-relaxed">
                {doneMessage}
              </p>
              <button
                type="button"
                onClick={onBackToSignIn}
                className="h-10 px-4 rounded-[4px] bg-[#C89B54] hover:bg-[#D5AA64] text-[#121110] text-xs font-bold cursor-pointer"
              >
                Continue to sign in
              </button>
            </div>
          ) : (
            <form onSubmit={handleSubmit} noValidate className="mt-5 space-y-3.5">
              <div>
                <label
                  htmlFor="reset-new-password"
                  className="block text-xs font-semibold text-[#B6B0A6] mb-1"
                >
                  New password (min 8 characters)
                </label>
                <input
                  id="reset-new-password"
                  type="password"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  autoComplete="new-password"
                  disabled={submitting}
                  className="w-full h-10 px-3 bg-[#1A1916] border border-[#322E28] focus:border-[#C89B54] rounded-[4px] text-sm text-[#EFECE6] focus:outline-none"
                />
              </div>

              <div>
                <label
                  htmlFor="reset-confirm-password"
                  className="block text-xs font-semibold text-[#B6B0A6] mb-1"
                >
                  Confirm new password
                </label>
                <input
                  id="reset-confirm-password"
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
                    <span>Updating…</span>
                  </>
                ) : (
                  <span>Update password</span>
                )}
              </button>

              {errorMessage && (
                <p role="alert" className="text-xs text-[#E39A9A]">
                  {errorMessage}
                </p>
              )}

              <button
                type="button"
                onClick={onBackToSignIn}
                className="text-xs text-[#8E887E] hover:text-[#EFECE6] cursor-pointer"
              >
                ← Back to sign in
              </button>
            </form>
          )}
        </div>
      </main>
    </div>
  );
}
