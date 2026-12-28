import { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import type {
  GameDrilldownDescriptor,
  ImpactVerdict,
  ThemeImpactItem,
  TrainingImpactResponse,
} from "../../api/types";
import { formatLocalDate, formatNumber } from "../../utils/format";

const MIN_VERIFIED_PRACTICE_ATTEMPTS = 20;

interface VerifiedImpactSectionProps {
  impact: TrainingImpactResponse | null;
  loading: boolean;
  error: string | null;
  defaultExpanded?: boolean;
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

/**
 * Guard against stale cached responses holding an older "Verified improvement" verdict
 * without sufficient practice volume.
 */
function resolveDisplayVerdict(item: ThemeImpactItem): {
  verdict: ImpactVerdict;
  label: string;
} {
  if (
    item.verdict === "improving" &&
    item.attempts_total < MIN_VERIFIED_PRACTICE_ATTEMPTS
  ) {
    return { verdict: "early_trend", label: "Early trend" };
  }
  if (item.verdict === "early_trend") {
    return { verdict: "early_trend", label: item.verdict_label || "Early trend" };
  }
  if (item.verdict === "early_dip") {
    return { verdict: "early_dip", label: item.verdict_label || "Early dip" };
  }
  return { verdict: item.verdict, label: item.verdict_label };
}

function getBadgeStyle(verdict: ImpactVerdict): string {
  if (verdict === "improving") {
    return "text-[#68A27E] bg-[#16221B] border-[#2A4234]";
  }
  if (verdict === "needs_work") {
    return "text-[#DF8E8E] bg-[#221717] border-[#422929]";
  }
  // Neutral styling for early_trend, early_dip, steady, collecting, insufficient_baseline
  return "text-[#B6B0A6] bg-[#1D1B18] border-[#2F2B26]";
}

function formatConfidenceNote(
  item: ThemeImpactItem,
  displayVerdict: ImpactVerdict
): string {
  if (item.status === "collecting") {
    const remaining = Math.max(0, 10 - item.n_after);
    return `Needs ${remaining} more analyzed`;
  }
  if (item.status === "insufficient_baseline") {
    return `Baseline n=${formatNumber(item.n_before)}`;
  }
  if (displayVerdict === "early_trend") {
    if (item.attempts_total < MIN_VERIFIED_PRACTICE_ATTEMPTS) {
      return `${formatNumber(item.attempts_total)}/${MIN_VERIFIED_PRACTICE_ATTEMPTS} drill attempts`;
    }
    return "Not yet statistically clear";
  }
  if (displayVerdict === "early_dip") {
    return "Within normal variation";
  }
  if (item.confidence === "high") return "High confidence";
  if (item.confidence === "moderate") return "Moderate confidence";
  return `Low confidence (${formatNumber(item.n_after)} games)`;
}

export function VerifiedImpactSection({
  impact,
  loading,
  error,
  defaultExpanded = false,
  onRetry,
  onDrillTheme,
  onDrilldown,
}: VerifiedImpactSectionProps) {
  const [expanded, setExpanded] = useState(defaultExpanded);

  const hasThemes = Boolean(impact && impact.themes.length > 0);
  const verifiedCount = impact
    ? impact.themes.filter(
        (item) => resolveDisplayVerdict(item).verdict === "improving"
      ).length
    : 0;
  const themeSummaryLine = impact
    ? `${formatNumber(impact.themes.length)} ${
        impact.themes.length === 1 ? "theme" : "themes"
      } tracked${
        verifiedCount > 0
          ? ` · ${formatNumber(verifiedCount)} verified`
          : " · 0 verified yet"
      }`
    : "";

  return (
    <section
      aria-labelledby="verified-impact-heading"
      className="border-t border-[#23201C] pt-5 space-y-4"
    >
      {hasThemes ? (
        <button
          type="button"
          aria-expanded={expanded}
          onClick={() => setExpanded((prev) => !prev)}
          className="w-full flex items-center justify-between gap-3 text-left group cursor-pointer"
        >
          <div className="min-w-0 flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
            <h2
              id="verified-impact-heading"
              className="text-[15px] font-semibold text-[#EFECE6] group-hover:text-[#F5DFB6] transition-colors"
            >
              Progress in live games
            </h2>
            <span className="text-[12.5px] text-[#8E887E] tabular">
              {themeSummaryLine}
            </span>
          </div>
          <span className="inline-flex items-center gap-1 text-[12px] text-[#8E887E] group-hover:text-[#EFECE6] shrink-0 transition-colors">
            <span>{expanded ? "Hide details" : "Show details"}</span>
            {expanded ? (
              <ChevronDown className="w-3.5 h-3.5" aria-hidden="true" />
            ) : (
              <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
            )}
          </span>
        </button>
      ) : (
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2
            id="verified-impact-heading"
            className="text-[15px] font-semibold text-[#EFECE6]"
          >
            Progress in live games
          </h2>
        </div>
      )}

      {loading && !impact ? (
        <div className="py-4 text-[13px] text-[#8E887E]">
          Loading live-game progress…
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
        <p className="text-[13px] text-[#8E887E]">
          Complete your first drill above to start tracking how practiced themes change in live games.
        </p>
      ) : impact.themes.length === 0 ? (
        <div className="divide-y divide-[#1E1C19] border-t border-[#23201C] tabular">
          {impact.suggested_themes.map((sug) => (
            <div
              key={sug.theme_key}
              className="py-3 flex flex-wrap items-baseline justify-between gap-3"
            >
              <div>
                <p className="text-[13.5px] font-medium text-[#EFECE6]">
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
                className="text-[12.5px] font-medium text-[#C89B54] hover:underline cursor-pointer"
              >
                Start drilling
              </button>
            </div>
          ))}
        </div>
      ) : !expanded ? null : (
        <>
          <p className="text-[12px] text-[#78726A]">
            Verifies once a theme reaches {MIN_VERIFIED_PRACTICE_ATTEMPTS}+ drill attempts, {impact.min_games_required}+ analyzed games before and after, and 95% confidence.
          </p>
          {/* Desktop Editorial Table (open canvas, hairline rules matching HabitsView) */}
          <div className="hidden md:block overflow-x-auto">
            <table className="w-full text-left border-collapse tabular">
              <thead>
                <tr className="text-[12px] text-[#78726A] border-b border-[#23201C]">
                  <th className="py-2 pr-3 font-normal">Theme</th>
                  <th className="py-2 pr-4 font-normal">Practice</th>
                  <th className="py-2 pr-4 font-normal">Before drilling</th>
                  <th className="py-2 pr-4 font-normal">After drilling</th>
                  <th className="py-2 pr-4 font-normal">Live status</th>
                  <th className="py-2 font-normal text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1D1B18] text-[13px]">
                {impact.themes.map((item) => {
                  const collectPct = Math.min(
                    100,
                    Math.round((item.n_after / impact.min_games_required) * 100)
                  );
                  const display = resolveDisplayVerdict(item);
                  const deltaColor =
                    display.verdict === "improving"
                      ? "text-[#68A27E]"
                      : display.verdict === "needs_work"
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
                          className={`inline-block text-[11.5px] font-semibold px-2 py-0.5 rounded-[4px] border ${getBadgeStyle(display.verdict)}`}
                        >
                          {display.label}
                        </span>
                        <div className="text-[12px] text-[#8E887E] mt-0.5">
                          {formatConfidenceNote(item, display.verdict)}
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
              const display = resolveDisplayVerdict(item);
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
                      className={`text-[11px] font-semibold px-2 py-0.5 rounded-[4px] border shrink-0 ${getBadgeStyle(display.verdict)}`}
                    >
                      {item.status === "collecting"
                        ? `Collecting (${item.n_after}/${impact.min_games_required})`
                        : display.label}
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
