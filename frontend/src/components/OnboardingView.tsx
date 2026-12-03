import { useState, type FormEvent } from "react";
import { Loader2 } from "lucide-react";
import { getErrorMessage } from "../api/client";
import type { HealthResponse } from "../api/types";

interface OnboardingViewProps {
  userAgentConfigured: boolean;
  health: HealthResponse | null;
  onConnect: (username: string) => Promise<void>;
}

export function OnboardingView({
  userAgentConfigured,
  health,
  onConnect,
}: OnboardingViewProps) {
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
        getErrorMessage(err, "Unable to connect this Chess.com account.")
      );
    } finally {
      setConnecting(false);
    }
  }

  const engineDisplayName = health?.engine.name || "Local Stockfish";

  return (
    <section
      aria-labelledby="onboarding-heading"
      className="flex-1 min-w-0 bg-[#141311] overflow-y-auto flex items-center justify-center p-6 sm:p-8"
    >
      <div className="w-full max-w-[440px]">
        <div className="flex items-center gap-2 text-xs font-semibold text-[#C49A5C] mb-2.5">
          <span
            className="w-1.5 h-1.5 bg-[#C49A5C] inline-block"
            aria-hidden="true"
          />
          <span>Your Chess.com archive</span>
        </div>

        <h1
          id="onboarding-heading"
          className="study-display text-[26px] leading-tight text-[#EAE6DF]"
        >
          Connect your Chess.com account
        </h1>

        <p className="mt-2.5 text-[14px] leading-relaxed text-[#918B81]">
          Enter your public username to import your standard chess games
          locally. Recent months download first so your latest games appear
          right away.
        </p>

        <form onSubmit={handleSubmit} noValidate className="mt-6">
          <label
            htmlFor="onboarding-username"
            className="block text-xs font-semibold text-[#B5AFA5] mb-1.5"
          >
            Chess.com username
          </label>
          <div className="flex flex-col sm:flex-row gap-2">
            <input
              id="onboarding-username"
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
                connectError ? "onboarding-username-error" : undefined
              }
              className={`flex-1 h-10 px-3 bg-[#1B1A17] border rounded-[3px] text-sm text-[#EAE6DF] placeholder-[#5B564F] focus:outline-none disabled:opacity-60 ${
                connectError
                  ? "border-[#C86A6A]"
                  : "border-[#34302A] focus:border-[#C49A5C]"
              }`}
            />
            <button
              type="submit"
              disabled={connecting}
              className="h-10 px-4 rounded-[3px] bg-[#C49A5C] hover:bg-[#D0A86C] text-[#141311] text-[13.5px] font-bold transition-colors shrink-0 inline-flex items-center justify-center gap-1.5 disabled:opacity-60"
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
          </div>

          {connectError && (
            <p
              id="onboarding-username-error"
              role="alert"
              className="mt-2.5 text-xs leading-relaxed text-[#E39A9A]"
            >
              {connectError}
            </p>
          )}

          {!userAgentConfigured && !connectError && (
            <p className="mt-2.5 text-xs leading-relaxed text-[#E2BD7C]">
              Outbound Chess.com requests are paused until{" "}
              <span className="px-1 py-0.5 bg-[#1F1B14] border border-[#4A3A22] text-[#EAE6DF] rounded-[2px] font-semibold">
                CHESSCOM_USER_AGENT
              </span>{" "}
              is configured with real contact info in your environment file.
            </p>
          )}

          <p className="mt-2.5 text-xs text-[#6B655D]">
            Public read-only API access. No password or login required.
          </p>
        </form>

        <div className="mt-8 pt-6 border-t border-[#24211D] grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs">
          <div>
            <div className="text-[#EAE6DF] font-semibold">Engine-grounded</div>
            <div className="mt-0.5 text-[#7C766D] leading-snug">
              {engineDisplayName} &amp; exact clock data
            </div>
          </div>
          <div>
            <div className="text-[#EAE6DF] font-semibold">Private</div>
            <div className="mt-0.5 text-[#7C766D] leading-snug">
              Stored locally in your own database
            </div>
          </div>
          <div>
            <div className="text-[#EAE6DF] font-semibold">No API key needed</div>
            <div className="mt-0.5 text-[#7C766D] leading-snug">
              Full archive works offline without LLMs
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
