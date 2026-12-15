import type {
  GameDrilldownDescriptor,
  ThemeImpactItem,
  TrainingImpactResponse,
} from "../../api/types";
import { formatLocalDate, formatNumber } from "../../utils/format";

interface VerifiedImpactSectionProps {
  impact: TrainingImpactResponse | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  onDrillTheme: (themeKey: string) => void;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
}

function formatMetricValue(item: ThemeImpactItem, value: number | null): string {
  if (value === null) return "—";
  if (item.metric_kind === "phase_accuracy_pct") {
    return `${value.toFixed(1)}% accuracy`;
  }
  return `${value.toFixed(1)}% of games`;
}

function formatSignedPct(delta: number): string {
  if (delta > 0) return `+${delta.toFixed(1)}%`;
  if (delta < 0) return `−${Math.abs(delta).toFixed(1)}%`;
  return "0.0%";
}

function getBadgeStyle(item: ThemeImpactItem): string {
  if (item.verdict === "improving") {
    return item.confidence === "low"
      ? "text-[#C89B54] bg-[#211C15] border-[#3C3222]"
      : "text-[#68A27E] bg-[#16221B] border-[#2A4234]";
  }
  if (item.verdict === "needs_work") {
    return "text-[#DF8E8E] bg-[#221717] border-[#422929]";
  }
  return "text-[#8E887E] bg-[#1D1B18] border-[#2F2B26]";
}

function formatConfidenceNote(item: ThemeImpactItem): string {
  if (item.status === "collecting") {
    const remaining = Math.max(0, 10 - item.n_after);
    return `Needs ${remaining} more analyzed`;
  }
  if (item.status === "insufficient_baseline") {
    return `Baseline n=${formatNumber(item.n_before)}`;
  }
  if (item.confidence === "high") return "High confidence";
  if (item.confidence === "moderate") return "Moderate confidence";
  return `Early signal (${formatNumber(item.n_after)} games)`;
}

export function VerifiedImpactSection({
  impact,
  loading,
  error,
  onRetry,
  onDrillTheme,
  onDrilldown,
}: VerifiedImpactSectionProps) {
  return (
    <section
      aria-labelledby="verified-impact-heading"
      className="border-t border-[#23201C] pt-6 space-y-4"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2
          id="verified-impact-heading"
          className="text-[15.5px] font-bold text-[#EFECE6]"
        >
          Verified improvement in live games
        </h2>
        <p className="text-[12.5px] text-[#8E887E]">
          Compares analyzed Chess.com games before vs. after you began drilling each theme · Requires{" "}
          {impact?.min_games_required ?? 10}+ live games after practice
        </p>
      </div>

      {loading && !impact ? (
        <div className="py-8 text-[13px] text-[#8E887E]">
          Loading live-game impact…
        </div>
      ) : error ? (
        <div
          role="alert"
          className="rounded-[5px] border border-[#422929] bg-[#1E1616] px-4 py-3 flex items-center justify-between gap-3 text-[13px] text-[#E39A9A]"
        >
          <span>{error}</span>
          <button
            type="button"
            onClick={onRetry}
            className="px-2.5 py-1 rounded-[4px] bg-[#24211D] border border-[#322E28] text-xs font-semibold text-[#EFECE6] cursor-pointer"
          >
            Retry
          </button>
        </div>
      ) : !impact || (impact.themes.length === 0 && impact.suggested_themes.length === 0) ? (
        <div className="rounded-[6px] border border-[#23201C] bg-[#151412] p-5 text-[13px] text-[#8E887E]">
          Complete your first drill above to start measuring before-and-after performance in subsequent live Chess.com games.
        </div>
      ) : impact.themes.length === 0 ? (
        <div className="rounded-[6px] border border-[#272420] bg-[#151412] divide-y divide-[#23201C] tabular">
          <div className="px-4 py-2.5 text-[12px] text-[#8E887E] bg-[#171614]">
            Active themes ready to drill — start practicing any theme to track live impact
          </div>
          {impact.suggested_themes.map((sug) => (
            <div
              key={sug.theme_key}
              className="px-4 py-3 flex flex-wrap items-center justify-between gap-3"
            >
              <div>
                <p className="text-[13.5px] font-semibold text-[#EFECE6]">
                  {sug.label}
                </p>
                <p className="text-[12px] text-[#8E887E] mt-0.5">
                  Appeared in {formatNumber(sug.recent_games_affected)} of your last{" "}
                  {formatNumber(sug.recent_window_games)} analyzed games ·{" "}
                  {formatNumber(sug.drills_available)}{" "}
                  {sug.drills_available === 1 ? "drill" : "drills"} ready
                </p>
              </div>
              <button
                type="button"
                onClick={() => onDrillTheme(sug.theme_key)}
                className="text-[12px] font-semibold text-[#C89B54] hover:underline cursor-pointer"
              >
                Start drilling
              </button>
            </div>
          ))}
        </div>
      ) : (
        <>
          {/* Desktop Editorial Table */}
          <div className="hidden md:block overflow-x-auto rounded-[6px] border border-[#272420] bg-[#151412]">
            <table className="w-full text-left border-collapse tabular">
              <thead>
                <tr className="text-[12px] font-semibold text-[#8E887E] bg-[#171614] border-b border-[#272420]">
                  <th className="py-2.5 px-3.5 font-semibold">Theme</th>
                  <th className="py-2.5 px-3.5 font-semibold">Practice</th>
                  <th className="py-2.5 px-3.5 font-semibold">Before drilling</th>
                  <th className="py-2.5 px-3.5 font-semibold">After drilling</th>
                  <th className="py-2.5 px-3.5 font-semibold">Live status</th>
                  <th className="py-2.5 px-3.5 font-semibold text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#23201C] text-[13px]">
                {impact.themes.map((item) => {
                  const collectPct = Math.min(
                    100,
                    Math.round((item.n_after / impact.min_games_required) * 100)
                  );
                  const deltaColor =
                    item.verdict === "improving"
                      ? "text-[#68A27E]"
                      : item.verdict === "needs_work"
                        ? "text-[#CA6C6C]"
                        : "text-[#EFECE6]";

                  return (
                    <tr key={item.theme_key}>
                      <td className="py-3 px-3.5 align-middle">
                        <div className="font-semibold text-[#EFECE6]">
                          {item.label}
                        </div>
                        <div className="text-[12px] text-[#8E887E] mt-0.5">
                          Started {formatLocalDate(item.first_practiced_at)}
                        </div>
                      </td>
                      <td className="py-3 px-3.5 align-middle">
                        <div className="text-[#EFECE6]">
                          {formatNumber(item.drills_practiced)} of{" "}
                          {formatNumber(item.drills_total)} practiced ·{" "}
                          {formatNumber(item.drills_mastered)} mastered
                        </div>
                        <div className="text-[12px] text-[#8E887E] mt-0.5">
                          {item.clean_solve_rate_pct !== null
                            ? `${item.clean_solve_rate_pct.toFixed(1)}% clean solve rate`
                            : "No attempts yet"}
                        </div>
                      </td>
                      <td className="py-3 px-3.5 align-middle">
                        <div className="text-[#EFECE6]">
                          {formatMetricValue(item, item.before_value)}
                        </div>
                        <div className="text-[12px] text-[#8E887E] mt-0.5">
                          n={formatNumber(item.n_before)} analyzed
                        </div>
                      </td>
                      <td className="py-3 px-3.5 align-middle">
                        {item.status === "ok" &&
                        item.after_value !== null &&
                        item.delta !== null ? (
                          <>
                            <div className={`font-semibold ${deltaColor}`}>
                              {item.after_value.toFixed(1)}% (
                              {formatSignedPct(item.delta)})
                            </div>
                            <div className="text-[12px] text-[#8E887E] mt-0.5">
                              n={formatNumber(item.n_after)} analyzed
                            </div>
                          </>
                        ) : item.status === "collecting" ? (
                          <div>
                            <div className="text-[#8E887E]">
                              Collecting live games ({formatNumber(item.n_after)}/
                              {formatNumber(impact.min_games_required)})
                            </div>
                            <div className="w-28 h-1 bg-[#26231E] rounded-[2px] mt-1.5 overflow-hidden">
                              <div
                                className="h-full bg-[#C89B54]"
                                style={{ width: `${collectPct}%` }}
                              />
                            </div>
                          </div>
                        ) : (
                          <div className="text-[#8E887E]">
                            Needs {impact.min_games_required}+ baseline games
                          </div>
                        )}
                      </td>
                      <td className="py-3 px-3.5 align-middle">
                        <span
                          className={`inline-block text-[11.5px] font-semibold px-2 py-0.5 rounded-[4px] border ${getBadgeStyle(item)}`}
                        >
                          {item.verdict_label}
                        </span>
                        <div className="text-[12px] text-[#8E887E] mt-0.5">
                          {formatConfidenceNote(item)}
                        </div>
                      </td>
                      <td className="py-3 px-3.5 align-middle text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-3 text-[12px]">
                          <button
                            type="button"
                            onClick={() => onDrillTheme(item.theme_key)}
                            className="font-semibold text-[#C89B54] hover:underline cursor-pointer"
                          >
                            Drill theme
                          </button>
                          {item.drilldown && (
                            <button
                              type="button"
                              onClick={() => onDrilldown(item.drilldown!)}
                              className="text-[#BDB7AD] hover:text-[#EFECE6] hover:underline cursor-pointer"
                            >
                              Review games
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Mobile Stacked Cards (375px zero-overflow) */}
          <div className="md:hidden space-y-2.5 tabular">
            {impact.themes.map((item) => {
              const collectPct = Math.min(
                100,
                Math.round((item.n_after / impact.min_games_required) * 100)
              );
              return (
                <div
                  key={item.theme_key}
                  className="rounded-[6px] border border-[#272420] bg-[#151412] p-3.5 space-y-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[13.5px] font-semibold text-[#EFECE6]">
                      {item.label}
                    </span>
                    <span
                      className={`text-[11px] font-semibold px-2 py-0.5 rounded-[4px] border shrink-0 ${getBadgeStyle(item)}`}
                    >
                      {item.status === "collecting"
                        ? `Collecting (${item.n_after}/${impact.min_games_required})`
                        : item.verdict_label}
                    </span>
                  </div>
                  <p className="text-[12px] text-[#8E887E]">
                    {formatNumber(item.drills_practiced)} practiced ·{" "}
                    {item.clean_solve_rate_pct !== null
                      ? `${item.clean_solve_rate_pct.toFixed(1)}% clean`
                      : "No attempts"}{" "}
                    · Started {formatLocalDate(item.first_practiced_at)}
                  </p>
                  <p className="text-[12px] text-[#C7C1B8]">
                    {item.status_note}
                  </p>
                  {item.status === "collecting" && (
                    <div className="w-full h-1 bg-[#26231E] rounded-[2px] overflow-hidden">
                      <div
                        className="h-full bg-[#C89B54]"
                        style={{ width: `${collectPct}%` }}
                      />
                    </div>
                  )}
                  <div className="flex items-center gap-3 pt-1 text-[12px]">
                    <button
                      type="button"
                      onClick={() => onDrillTheme(item.theme_key)}
                      className="font-semibold text-[#C89B54] hover:underline cursor-pointer"
                    >
                      Drill theme
                    </button>
                    {item.drilldown && (
                      <button
                        type="button"
                        onClick={() => onDrilldown(item.drilldown!)}
                        className="text-[#BDB7AD] hover:text-[#EFECE6] hover:underline cursor-pointer"
                      >
                        Review games
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </>
      )}
    </section>
  );
}
