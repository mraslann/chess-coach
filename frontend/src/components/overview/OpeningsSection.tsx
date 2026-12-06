import { useMemo, useState } from "react";
import type {
  GameDrilldownDescriptor,
  OpeningFamilyPerformance,
  OpeningRepertoire,
  OverviewColorFilter,
} from "../../api/types";
import {
  formatNumber,
  formatPct,
  formatSignedDelta,
} from "../../utils/format";

interface OpeningsSectionProps {
  openings: OpeningRepertoire;
  colorFilter: OverviewColorFilter;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
}

type OpeningSortMode = "volume" | "weakest" | "strongest";

function sortOpenings(
  rows: OpeningFamilyPerformance[],
  sortMode: OpeningSortMode
): OpeningFamilyPerformance[] {
  const copy = [...rows];
  if (sortMode === "weakest") {
    copy.sort(
      (a, b) =>
        a.overall_score_pct - b.overall_score_pct ||
        b.total_games - a.total_games ||
        a.family_key.localeCompare(b.family_key)
    );
  } else if (sortMode === "strongest") {
    copy.sort(
      (a, b) =>
        b.overall_score_pct - a.overall_score_pct ||
        b.total_games - a.total_games ||
        a.family_key.localeCompare(b.family_key)
    );
  } else {
    copy.sort(
      (a, b) =>
        b.total_games - a.total_games ||
        a.family_key.localeCompare(b.family_key)
    );
  }
  return copy;
}

function OpeningColorTable({
  title,
  side,
  rows,
  sortMode,
  showRare,
  onDrilldown,
}: {
  title: string;
  side: "white" | "black";
  rows: OpeningFamilyPerformance[];
  sortMode: OpeningSortMode;
  showRare: boolean;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
}) {
  const visibleRows = useMemo(() => {
    const filtered = showRare
      ? rows
      : rows.filter((r) => r.total_games >= 3);
    const base = filtered.length > 0 ? filtered : rows;
    return sortOpenings(base, sortMode);
  }, [rows, showRare, sortMode]);

  return (
    <div className="min-w-0">
      <div className="flex items-center gap-2 pb-2 border-b border-[#24211D]">
        <span
          aria-hidden="true"
          className={`w-2.5 h-2.5 rounded-[2px] ${
            side === "white"
              ? "bg-[#EFECE6] border border-[#9E988E]"
              : "bg-[#1E1C19] border border-[#524D45]"
          }`}
        />
        <h3 className="text-xs font-bold uppercase tracking-[0.05em] text-[#9A948A]">
          {title}
        </h3>
      </div>

      {visibleRows.length === 0 ? (
        <p className="py-4 text-xs text-[#68635B]">No games as {title.toLowerCase()} in this slice.</p>
      ) : (
        <div className="divide-y divide-[#1E1C18]">
          {/* Compact column header */}
          <div className="py-1.5 grid grid-cols-[minmax(0,1fr)_44px_54px_56px] sm:grid-cols-[minmax(0,1fr)_54px_62px_78px] gap-2 text-[11px] text-[#68635B]">
            <span>Opening family</span>
            <span className="text-right">Games</span>
            <span className="text-right">Overall</span>
            <span className="text-right">Recent Δ</span>
          </div>

          {visibleRows.map((row) => {
            const hasVerifiedDelta =
              row.confidence !== "insufficient" && row.delta_score_pct !== null;
            const deltaColor =
              !hasVerifiedDelta
                ? "text-[#736D65]"
                : (row.delta_score_pct ?? 0) > 0
                  ? "text-[#68A27E]"
                  : (row.delta_score_pct ?? 0) < 0
                    ? "text-[#CA6C6C]"
                    : "text-[#9A948A]";

            return (
              <button
                key={`${row.color}:${row.family_key}`}
                type="button"
                onClick={() => onDrilldown(row.drilldown)}
                className="w-full py-2.5 px-1 -mx-1 rounded-[3px] grid grid-cols-[minmax(0,1fr)_44px_54px_56px] sm:grid-cols-[minmax(0,1fr)_54px_62px_78px] gap-2 items-center text-left hover:bg-[#1A1916] transition-colors group"
              >
                <div className="min-w-0">
                  <div className="flex items-baseline gap-2 min-w-0">
                    {row.eco_range && (
                      <span className="text-[11px] font-bold text-[#C89B54] tabular shrink-0">
                        {row.eco_range}
                      </span>
                    )}
                    <span className="text-[13px] font-semibold text-[#EFECE6] group-hover:text-[#C89B54] truncate transition-colors">
                      {row.display_name}
                    </span>
                  </div>
                  <p className="mt-0.5 text-[11px] text-[#736D65] tabular">
                    {formatNumber(row.wins)}W · {formatNumber(row.draws)}D ·{" "}
                    {formatNumber(row.losses)}L
                    {row.recent_games > 0 && (
                      <span>
                        {" "}
                        · Recent {formatPct(row.recent_score_pct)} ({row.recent_games})
                      </span>
                    )}
                  </p>
                </div>

                <span className="text-right text-xs text-[#BDB7AD] tabular">
                  {formatNumber(row.total_games)}
                </span>

                <span className="text-right text-[13px] font-semibold text-[#EFECE6] tabular">
                  {formatPct(row.overall_score_pct)}
                </span>

                <span className={`text-right text-xs font-semibold tabular ${deltaColor}`}>
                  {hasVerifiedDelta
                    ? formatSignedDelta(row.delta_score_pct, " pp")
                    : "Low n"}
                </span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

export function OpeningsSection({
  openings,
  colorFilter,
  onDrilldown,
}: OpeningsSectionProps) {
  const [sortMode, setSortMode] = useState<OpeningSortMode>("volume");
  const [showRare, setShowRare] = useState(false);

  const showWhite = colorFilter === "both" || colorFilter === "white";
  const showBlack = colorFilter === "both" || colorFilter === "black";

  const rareCount =
    (showWhite ? openings.white.filter((r) => r.total_games < 3).length : 0) +
    (showBlack ? openings.black.filter((r) => r.total_games < 3).length : 0);

  const hasMajorOpenings =
    (showWhite && openings.white.some((r) => r.total_games >= 3)) ||
    (showBlack && openings.black.some((r) => r.total_games >= 3));

  return (
    <section
      aria-labelledby="overview-openings-heading"
      className="py-5 border-b border-[#272420]"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2
            id="overview-openings-heading"
            className="text-[15px] font-bold tracking-[-0.02em] text-[#EFECE6]"
          >
            Opening repertoire
          </h2>
          <p className="mt-0.5 text-xs text-[#736D65]">
            Consolidated by opening family · Click any line to inspect games
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label htmlFor="overview-openings-sort" className="sr-only">
            Sort openings
          </label>
          <select
            id="overview-openings-sort"
            value={sortMode}
            onChange={(e) => setSortMode(e.target.value as OpeningSortMode)}
            className="h-7 px-2.5 rounded-[4px] bg-[#161513] border border-[#2B2823] text-xs font-semibold text-[#D6D1C7] focus:outline-none"
          >
            <option value="volume">Most played</option>
            <option value="weakest">Weakest score</option>
            <option value="strongest">Strongest score</option>
          </select>

          {rareCount > 0 && hasMajorOpenings && (
            <button
              type="button"
              onClick={() => setShowRare((prev) => !prev)}
              className="h-7 px-2.5 rounded-[4px] border border-[#2B2823] bg-[#161513] hover:bg-[#1E1C19] text-xs text-[#9A948A] hover:text-[#EFECE6] transition-colors tabular"
            >
              {showRare
                ? "Hide 1–2 game lines"
                : `Show ${formatNumber(rareCount)} rare (1–2 games)`}
            </button>
          )}
        </div>
      </div>

      <div
        className={`mt-4 grid grid-cols-1 ${
          showWhite && showBlack ? "lg:grid-cols-2" : ""
        } gap-7`}
      >
        {showWhite && (
          <OpeningColorTable
            title="As White"
            side="white"
            rows={openings.white}
            sortMode={sortMode}
            showRare={showRare}
            onDrilldown={onDrilldown}
          />
        )}
        {showBlack && (
          <OpeningColorTable
            title="As Black"
            side="black"
            rows={openings.black}
            sortMode={sortMode}
            showRare={showRare}
            onDrilldown={onDrilldown}
          />
        )}
      </div>
    </section>
  );
}
