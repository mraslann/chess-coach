import type { ReactNode } from "react";
import { AlertTriangle } from "lucide-react";
import type { ActiveView, HealthResponse } from "../api/types";

interface LayoutShellProps {
  activeView: ActiveView;
  onSelectView: (view: ActiveView) => void;
  health: HealthResponse | null;
  healthError: string | null;
  children: ReactNode;
}

function LedgerMark() {
  return (
    <svg
      width="20"
      height="20"
      viewBox="0 0 20 20"
      fill="none"
      aria-hidden="true"
      className="shrink-0"
    >
      <rect
        x="1"
        y="1"
        width="18"
        height="18"
        rx="2"
        stroke="#24476B"
        strokeWidth="1.5"
        fill="#FFFFFF"
      />
      <rect x="2" y="2" width="8" height="8" fill="#24476B" />
      <rect x="10" y="10" width="8" height="8" fill="#24476B" />
    </svg>
  );
}

function navTabClass(isActive: boolean): string {
  const activeStyle = isActive
    ? "border-accent-primary text-ink-primary"
    : "border-transparent text-ink-muted hover:text-ink-primary";
  return `relative py-3 sm:py-5 text-sm font-medium whitespace-nowrap border-b-2 transition-colors ${activeStyle}`;
}

function EngineStatusLabel({
  health,
  healthError,
}: {
  health: HealthResponse | null;
  healthError: string | null;
}) {
  if (health?.engine.ok) {
    return (
      <span>
        Local engine ready
        {health.engine.name ? `: ${health.engine.name}` : ""}
      </span>
    );
  }
  if (health && !health.engine.ok) {
    return (
      <span className="text-outcome-lossInk">Local engine unavailable</span>
    );
  }
  if (healthError) {
    return <span>Health status unavailable</span>;
  }
  return <span>Checking local engine…</span>;
}

export function LayoutShell({
  activeView,
  onSelectView,
  health,
  healthError,
  children,
}: LayoutShellProps) {
  const showUserAgentWarning =
    health !== null && health.chesscom_user_agent.configured === false;
  const showInfraWarning =
    health !== null && (!health.database.ok || !health.engine.ok);

  return (
    <div className="min-h-screen flex flex-col bg-canvas text-ink-primary">
      <header className="bg-surface border-b border-hairline">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 sm:gap-6 pt-3.5 sm:pt-0 sm:h-16">
            <div className="flex items-center gap-2.5 min-w-0">
              <LedgerMark />
              <span className="font-serif text-[21px] font-medium tracking-[-0.015em] text-ink-primary">
                Chess Coach
              </span>
            </div>

            <nav
              aria-label="Primary sections"
              className="flex items-center gap-6 -mb-px overflow-x-auto"
            >
              <button
                type="button"
                onClick={() => onSelectView("games")}
                aria-current={activeView === "games" ? "page" : undefined}
                className={navTabClass(activeView === "games")}
              >
                Games
              </button>

              <button
                type="button"
                onClick={() => onSelectView("overview")}
                aria-current={activeView === "overview" ? "page" : undefined}
                className={`${navTabClass(activeView === "overview")} inline-flex items-center gap-2`}
              >
                <span>Overview &amp; Trends</span>
                <span className="inline-flex items-center rounded px-1.5 py-0.5 text-[11px] font-normal bg-subtle text-ink-muted border border-hairline">
                  Upcoming
                </span>
              </button>
            </nav>
          </div>
        </div>
      </header>

      {showUserAgentWarning && (
        <div
          role="status"
          aria-live="polite"
          className="bg-outcome-warnBg border-b border-outcome-warnBorder text-outcome-warnInk"
        >
          <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-3 flex items-start gap-3 text-sm">
            <AlertTriangle
              className="w-4 h-4 mt-0.5 shrink-0"
              aria-hidden="true"
            />
            <div className="min-w-0">
              <span className="font-medium">
                Chess.com contact User-Agent not configured:{" "}
              </span>
              <span>
                {health.chesscom_user_agent.warning ||
                  "Set CHESSCOM_USER_AGENT with your real contact information in .env before connecting or syncing Chess.com."}
              </span>
            </div>
          </div>
        </div>
      )}

      {showInfraWarning && (
        <div
          role="alert"
          className="bg-outcome-lossBg border-b border-outcome-lossInk/20 text-outcome-lossInk"
        >
          <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-2.5 flex items-start gap-3 text-sm">
            <AlertTriangle
              className="w-4 h-4 mt-0.5 shrink-0"
              aria-hidden="true"
            />
            <div className="min-w-0">
              {!health.database.ok && (
                <span>Database connectivity check failed. </span>
              )}
              {!health.engine.ok && (
                <span>
                  Local chess engine check failed
                  {health.engine.error ? ` (${health.engine.error})` : ""}.
                </span>
              )}
            </div>
          </div>
        </div>
      )}

      <main className="flex-1 w-full max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
        {children}
      </main>

      <footer className="border-t border-hairline bg-canvas">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 text-xs text-ink-muted">
          <p>
            Chess Coach is an independent tool and is not affiliated with
            Chess.com.
          </p>
          <p className="tabular-nums">
            <EngineStatusLabel health={health} healthError={healthError} />
          </p>
        </div>
      </footer>
    </div>
  );
}
