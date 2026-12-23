import { useState, type FormEvent } from "react";
import { Loader2 } from "lucide-react";
import { getErrorMessage } from "../api/client";
import { SightlineKnightIcon } from "./BrandMark";

export type OnboardingPlatform = "chesscom" | "lichess";

interface OnboardingViewProps {
  userAgentConfigured: boolean;
  onConnect: (username: string, platform?: OnboardingPlatform) => Promise<void>;
}

export function OnboardingView({
  userAgentConfigured,
  onConnect,
}: OnboardingViewProps) {
  const [platform, setPlatform] = useState<OnboardingPlatform>("chesscom");
  const [username, setUsername] = useState("");
  const [connectError, setConnectError] = useState<string | null>(null);
  const [connecting, setConnecting] = useState(false);

  const isLichess = platform === "lichess";
  const platformLabel = isLichess ? "Lichess" : "Chess.com";

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = username.trim();
    if (!trimmed) {
      setConnectError(
        `Enter your public ${platformLabel} username to continue.`
      );
      return;
    }

    setConnectError(null);
    setConnecting(true);
    try {
      await onConnect(trimmed, platform);
      setUsername("");
    } catch (err) {
      setConnectError(
        getErrorMessage(err, `Unable to connect this ${platformLabel} account.`)
      );
    } finally {
      setConnecting(false);
    }
  }

  return (
    <main
      aria-labelledby="onboarding-heading"
      className="flex-1 min-h-0 bg-[#121110] overflow-y-auto flex items-center justify-center p-6 sm:p-8"
    >
      <div className="w-full max-w-[420px]">
        <SightlineKnightIcon size={36} className="mb-5" />

        <h1
          id="onboarding-heading"
          className="text-[26px] font-bold tracking-[-0.025em] text-[#EFECE6] leading-tight"
        >
          Bring your games to the board.
        </h1>

        <p className="mt-2.5 text-[14.5px] leading-relaxed text-[#8E887E]">
          Connect your public Chess.com or Lichess account to import your
          standard chess archive. You can link the other platform or upload PGN
          games anytime after setup.
        </p>

        {/* Quiet two-platform switcher (Chess.com | Lichess — no PGN onboarding) */}
        <div
          role="tablist"
          aria-label="Chess platform"
          className="mt-6 grid grid-cols-2 gap-1.5 p-1 rounded-[5px] bg-[#171613] border border-[#272420]"
        >
          {(
            [
              ["chesscom", "Chess.com"],
              ["lichess", "Lichess"],
            ] as const
          ).map(([key, label]) => {
            const active = platform === key;
            return (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={active}
                disabled={connecting}
                onClick={() => {
                  setPlatform(key);
                  setConnectError(null);
                }}
                className={`h-8 rounded-[4px] text-xs font-semibold transition-colors cursor-pointer ${
                  active
                    ? "bg-[#24211C] text-[#EFECE6] border border-[#3A352D]"
                    : "text-[#8E887E] hover:text-[#D6D1C7] border border-transparent"
                }`}
              >
                {label}
              </button>
            );
          })}
        </div>

        <form onSubmit={handleSubmit} noValidate className="mt-4">
          <label
            htmlFor="onboarding-username"
            className="block text-xs font-semibold text-[#B6B0A6] mb-1.5"
          >
            {platformLabel} username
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
              placeholder={isLichess ? "e.g. DrNykterstein" : "e.g. MagnusCarlsen"}
              autoComplete="username"
              spellCheck={false}
              disabled={connecting}
              aria-invalid={connectError ? true : undefined}
              aria-describedby={
                connectError ? "onboarding-username-error" : undefined
              }
              className={`flex-1 h-10 px-3 bg-[#1A1916] border rounded-[4px] text-sm text-[#EFECE6] placeholder-[#5E5952] focus:outline-none disabled:opacity-60 ${
                connectError
                  ? "border-[#CA6C6C]"
                  : "border-[#322E28] focus:border-[#C89B54]"
              }`}
            />
            <button
              type="submit"
              disabled={connecting}
              className="h-10 px-4 rounded-[4px] bg-[#C89B54] hover:bg-[#D5AA64] text-[#121110] text-[13.5px] font-bold transition-colors shrink-0 inline-flex items-center justify-center gap-1.5 disabled:opacity-60 cursor-pointer"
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
                <span>Connect</span>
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

          {!isLichess && !userAgentConfigured && !connectError && (
            <p className="mt-2.5 text-xs leading-relaxed text-[#E2BD7C]">
              Outbound Chess.com requests are paused until{" "}
              <span className="px-1 py-0.5 bg-[#1F1B14] border border-[#4A3A22] text-[#EFECE6] rounded-[2px] font-semibold">
                CHESSCOM_USER_AGENT
              </span>{" "}
              is configured with real contact info in your environment file.
            </p>
          )}

          <p className="mt-2.5 text-xs text-[#68635B]">
            {isLichess
              ? "Uses Lichess's public read-only API. Independent tool, not affiliated with Lichess."
              : "Uses Chess.com's public read-only API. Independent tool, not affiliated with Chess.com."}
          </p>
        </form>

        {/* Quiet newcomer overview of what unlocks */}
        <div className="mt-7 pt-5 border-t border-[#23201C] space-y-2.5 text-xs">
          <div className="text-[11px] font-semibold uppercase tracking-[0.07em] text-[#8E887E]">
            Inside your study workspace
          </div>
          <ul className="space-y-2 text-[#9A948A] leading-relaxed">
            <li className="flex items-start gap-2">
              <span className="mt-1.5 w-1.5 h-1.5 rounded-full bg-[#C89B54] shrink-0" />
              <span>
                <strong className="text-[#D6D1C7] font-medium">
                  Overview &amp; Repertoire Tree
                </strong>{" "}
                — spot rating trends, recurring habits, and opening leaks.
              </span>
            </li>
            <li className="flex items-start gap-2">
              <span className="mt-1.5 w-1.5 h-1.5 rounded-full bg-[#C89B54] shrink-0" />
              <span>
                <strong className="text-[#D6D1C7] font-medium">
                  Games, Study &amp; Train
                </strong>{" "}
                — Stockfish + AI review, lessons, and spaced-repetition drills
                built from your own mistakes.
              </span>
            </li>
            <li className="flex items-start gap-2">
              <span className="mt-1.5 w-1.5 h-1.5 rounded-full bg-[#C89B54] shrink-0" />
              <span>
                <strong className="text-[#D6D1C7] font-medium">Analyze</strong>{" "}
                — visual board editor, 7-piece Syzygy tablebases, and Practice
                vs. Stockfish.
              </span>
            </li>
          </ul>
        </div>
      </div>
    </main>
  );
}
