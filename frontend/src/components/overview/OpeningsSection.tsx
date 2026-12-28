import { useEffect, useMemo, useState } from "react";
import type {
  GameDrilldownDescriptor,
  OpeningFamilyPerformance,
  OpeningRepertoire,
  OverviewColorFilter,
  OverviewFilterSlice,
  PlayerColor,
} from "../../api/types";
import {
  formatNumber,
  formatPct,
  formatSignedDelta,
} from "../../utils/format";
import { RepertoireTreeView } from "./RepertoireTreeView";

export interface RepertoireJumpTarget {
  color: PlayerColor;
  movesUci: string[];
  nonce: number;
}

interface OpeningsSectionProps {
  openings: OpeningRepertoire;
  colorFilter: OverviewColorFilter;
  overviewFilters?: OverviewFilterSlice;
  repertoireTarget?: RepertoireJumpTarget | null;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
  onOpenOpeningGuide?: (familyKey: string, color: PlayerColor) => void;
  onOpenGameAtPly?: (gameId: number, ply: number) => void;
  onOpenInAnalyze?: (movesUci: string[], label?: string) => void;
}

const DEFAULT_VISIBLE_OPENINGS = 8;

type OpeningSortMode = "recent" | "volume" | "weakest" | "strongest";
type OpeningsSubTab = "families" | "tree";

function sortOpenings(
  rows: OpeningFamilyPerformance[],
  sortMode: OpeningSortMode
): OpeningFamilyPerformance[] {
  const copy = [...rows];
  if (sortMode === "recent") {
    copy.sort(
      (a, b) =>
        b.recent_games - a.recent_games ||
        b.total_games - a.total_games ||
        a.family_key.localeCompare(b.family_key)
    );
  } else if (sortMode === "weakest") {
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

export function OpeningsSection({
  openings,
  colorFilter,
  overviewFilters,
  repertoireTarget = null,
  onDrilldown,
  onOpenOpeningGuide,
  onOpenGameAtPly,
  onOpenInAnalyze,
}: OpeningsSectionProps) {
  const [selectedSide, setSelectedSide] = useState<PlayerColor>("white");
  const [sortMode, setSortMode] = useState<OpeningSortMode>("recent");
  const [subTab, setSubTab] = useState<OpeningsSubTab>("families");
  const [showAllOpenings, setShowAllOpenings] = useState(false);

  useEffect(() => {
    if (!repertoireTarget) return;
    setSelectedSide(repertoireTarget.color);
    setSubTab("tree");
  }, [repertoireTarget]);

  const activeSide: PlayerColor =
    colorFilter === "white"
      ? "white"
      : colorFilter === "black"
        ? "black"
        : selectedSide;

  const activeRows = activeSide === "white" ? openings.white : openings.black;

  const visibleRows = useMemo(() => {
    const major = activeRows.filter((r) => r.total_games >= 3);
    const base = major.length > 0 ? major : activeRows;
    return sortOpenings(base, sortMode);
  }, [activeRows, sortMode]);

  const displayedRows = showAllOpenings
    ? visibleRows
    : visibleRows.slice(0, DEFAULT_VISIBLE_OPENINGS);

  return (
    <section
      aria-labelledby="overview-openings-heading"
      className="pt-7 min-w-0"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-3 mb-4">
        <div className="flex flex-wrap items-baseline gap-6">
          <h2
            id="overview-openings-heading"
            className="text-[16px] font-semibold text-[#EFECE6]"
          >
            Openings
          </h2>

          {/* Quiet subtab switcher: Families vs. Personal Repertoire Tree */}
          <div
            role="tablist"
            aria-label="Openings view"
            className="inline-flex items-center p-0.5 rounded-[5px] bg-[#161513] border border-[#25221E] text-xs"
          >
            {(
              [
                ["families", "Families"],
                ["tree", "Repertoire Tree"],
              ] as const
            ).map(([key, label]) => {
              const active = subTab === key;
              return (
                <button
                  key={key}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setSubTab(key)}
                  className={`px-2.5 py-1 rounded-[4px] transition-colors cursor-pointer ${
                    active
                      ? "bg-[#25221D] text-[#EFECE6] font-semibold"
                      : "text-[#8E887E] hover:text-[#D5D0C7]"
                  }`}
                >
                  {label}
                </button>
              );
            })}
          </div>

          {colorFilter === "both" ? (
            <div
              role="group"
              aria-label="Opening repertoire color"
              className="flex items-center gap-4 border-b border-[#23201C]"
            >
              {(["white", "black"] as const).map((side) => {
                const isSelected = activeSide === side;
                return (
                  <button
                    key={side}
                    type="button"
                    aria-pressed={isSelected}
                    onClick={() => setSelectedSide(side)}
                    className={`pt-0.5 pb-1.5 -mb-px border-b-[1.5px] text-[13px] transition-colors ${
                      isSelected
                        ? "border-[#C89B54] text-[#EFECE6] font-semibold"
                        : "border-transparent text-[#8E887E] hover:text-[#D5D0C7]"
                    }`}
                  >
                    {side === "white" ? "As White" : "As Black"}
                  </button>
                );
              })}
            </div>
          ) : (
            <span className="text-[13px] text-[#8E887E]">
              {activeSide === "white" ? "As White" : "As Black"}
            </span>
          )}
        </div>

        {subTab === "families" && (
          <div className="flex flex-wrap items-center gap-2">
            <label htmlFor="overview-openings-sort" className="sr-only">
              Sort openings
            </label>
            <select
              id="overview-openings-sort"
              aria-label="Sort openings"
              value={sortMode}
              onChange={(e) => setSortMode(e.target.value as OpeningSortMode)}
              className="bg-transparent border border-[#272420] hover:border-[#3D3932] hover:bg-[#181614] hover:text-[#EFECE6] rounded-[5px] py-[4px] pl-[10px] text-xs text-[#D5D0C7] transition-colors"
            >
              <option value="recent">Played recently</option>
              <option value="volume">Most played</option>
              <option value="weakest">Lowest score</option>
              <option value="strongest">Highest score</option>
            </select>
          </div>
        )}
      </div>

      {subTab === "tree" ? (
        <RepertoireTreeView
          color={activeSide}
          overviewFilters={
            overviewFilters ?? {
              platform: "all",
              time_class: "all",
              color: colorFilter,
              rated: "rated_only",
              window: "last_30_games",
              rating_time_class: null,
            }
          }
          initialMovesUci={
            repertoireTarget && repertoireTarget.color === activeSide
              ? repertoireTarget.movesUci
              : undefined
          }
          onOpenGameAtPly={onOpenGameAtPly}
          onOpenInAnalyze={onOpenInAnalyze}
        />
      ) : visibleRows.length === 0 ? (
        <p className="py-6 text-[13px] text-[#78726A]">
          No games as {activeSide === "white" ? "White" : "Black"} in this
          filter.
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="text-[12px] text-[#78726A] border-b border-[#23201C]">
                <th className="py-2 font-normal pr-3">Opening family</th>
                <th className="py-2 font-normal text-right pr-4">Games</th>
                <th className="py-2 font-normal w-[110px] hidden sm:table-cell pr-4">
                  Results
                </th>
                <th className="py-2 font-normal text-right pr-4">All-time</th>
                <th className="py-2 font-normal text-right pr-3">Recent</th>
                {onOpenOpeningGuide && (
                  <th className="py-2 font-normal text-right">Study</th>
                )}
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1D1B18] text-[13.5px]">
              {displayedRows.map((row) => {
                const total = Math.max(1, row.total_games);
                const wPct = (row.wins / total) * 100;
                const dPct = (row.draws / total) * 100;
                const lPct = (row.losses / total) * 100;

                const hasVerifiedDelta =
                  row.confidence !== "insufficient" &&
                  row.delta_score_pct !== null;
                const deltaColor = !hasVerifiedDelta
                  ? "text-[#6F6961]"
                  : (row.delta_score_pct ?? 0) > 0
                    ? "text-[#68A27E]"
                    : (row.delta_score_pct ?? 0) < 0
                      ? "text-[#CA6C6C]"
                      : "text-[#9A948A]";

                return (
                  <tr
                    key={`${row.color}:${row.family_key}`}
                    onClick={() => onDrilldown(row.drilldown)}
                    className="hover:bg-[#191714] transition-colors cursor-pointer"
                  >
                    <td className="py-3 pr-3">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onDrilldown(row.drilldown);
                        }}
                        className="text-left focus-visible:outline-2 focus-visible:outline-[#C89B54] rounded-[2px]"
                      >
                        <span className="text-[#EFECE6] font-medium">
                          {row.display_name}
                        </span>
                        {row.eco_range && (
                          <span className="text-[12px] text-[#736D65] ml-2 tabular">
                            {row.eco_range}
                          </span>
                        )}
                      </button>
                    </td>
                    <td className="py-3 text-right pr-4 text-[#9A948A] tabular">
                      {formatNumber(row.total_games)}
                    </td>
                    <td className="py-3 pr-4 hidden sm:table-cell">
                      <div
                        className="h-[4px] w-[96px] rounded-full overflow-hidden flex bg-[#23201C]"
                        title={`${formatNumber(row.wins)}W ${formatNumber(row.draws)}D ${formatNumber(row.losses)}L`}
                      >
                        {wPct > 0 && (
                          <div
                            className="bg-[#68A27E]/85"
                            style={{ width: `${wPct}%` }}
                          />
                        )}
                        {dPct > 0 && (
                          <div
                            className="bg-[#6A655D]"
                            style={{ width: `${dPct}%` }}
                          />
                        )}
                        {lPct > 0 && (
                          <div
                            className="bg-[#CA6C6C]/80"
                            style={{ width: `${lPct}%` }}
                          />
                        )}
                      </div>
                    </td>
                    <td className="py-3 text-right pr-4 text-[#EFECE6] font-medium tabular">
                      {formatPct(row.overall_score_pct)}
                    </td>
                    <td className="py-3 text-right pr-3 tabular text-[13px] whitespace-nowrap">
                      {row.recent_games === 0 ? (
                        <span className="text-[#5E5952]">—</span>
                      ) : hasVerifiedDelta ? (
                        <span className="inline-flex items-baseline gap-1.5">
                          {row.recent_score_pct !== null && (
                            <span className="text-[#D5D0C7]">
                              {formatPct(row.recent_score_pct, 0)}
                            </span>
                          )}
                          <span className={`font-medium ${deltaColor}`}>
                            {formatSignedDelta(row.delta_score_pct, "%")}
                          </span>
                          <span className="text-[11.5px] text-[#78726A]">
                            ({formatNumber(row.recent_games)})
                          </span>
                        </span>
                      ) : (
                        <span
                          className="text-[#8A847B]"
                          title={`Small sample (${formatNumber(row.recent_games)} recent ${row.recent_games === 1 ? "game" : "games"}) — not enough for a trend shift yet`}
                        >
                          {row.recent_score_pct !== null
                            ? `${formatPct(row.recent_score_pct, 0)}`
                            : "—"}
                          <span className="text-[11.5px] text-[#6F6961] ml-1">
                            ({formatNumber(row.recent_games)})
                          </span>
                        </span>
                      )}
                    </td>
                    {onOpenOpeningGuide && (
                      <td className="py-3 text-right whitespace-nowrap">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onOpenOpeningGuide(row.family_key, row.color);
                          }}
                          className="text-[12px] text-[#C89B54] hover:underline cursor-pointer"
                        >
                          Guide
                        </button>
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
          {visibleRows.length > DEFAULT_VISIBLE_OPENINGS && (
            <div className="pt-3">
              <button
                type="button"
                onClick={() => setShowAllOpenings((prev) => !prev)}
                className="text-[12px] font-medium text-[#C89B54] hover:underline cursor-pointer"
              >
                {showAllOpenings
                  ? "Show fewer openings"
                  : `Show all ${visibleRows.length} openings`}
              </button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
