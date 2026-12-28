import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, Search } from "lucide-react";
import {
  getErrorMessage,
  getOpeningStudyGuide,
  getStudyGuideDetail,
  getStudyGuides,
  isAbortError,
} from "../../api/client";
import type {
  CoachingLevelSetting,
  GameDrilldownDescriptor,
  PlayerColor,
  StudyGuideSummary,
  StudyHubResponse,
} from "../../api/types";
import { formatNumber, formatPct } from "../../utils/format";
import {
  apiCategoryToStudyPhase,
  type StudyPhaseTab,
} from "../../utils/navigation";
import {
  buildOpeningBoardModel,
  buildPhaseBoardModel,
  InteractiveStudyBoard,
  type LiveStudyCoachContext,
  type StudyBoardModel,
} from "./InteractiveStudyBoard";
import { CollapsibleSection } from "../CollapsibleSection";
import { PageHeader, WorkspacePageShell } from "../PageHeader";

interface StudyViewProps {
  isActive?: boolean;
  activePhase: StudyPhaseTab;
  activeGuideSlug: string | null;
  coachingLevel: CoachingLevelSetting;
  coachingLevelBusy: boolean;
  coachDrawerOpen: boolean;
  refreshNonce: number;
  onSelectPhase: (phase: StudyPhaseTab) => void;
  onOpenGuide: (phase: StudyPhaseTab, slug: string) => void;
  onCloseGuide: () => void;
  onChangeCoachingLevel: (level: CoachingLevelSetting) => Promise<void>;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
  onPracticeTheme?: (themeKey: string) => void;
  onAskCoachPosition: (context: LiveStudyCoachContext) => void;
  onLiveStudyContextChange: (context: LiveStudyCoachContext | null) => void;
}

const PHASE_TABS: Array<{ key: StudyPhaseTab; label: string }> = [
  { key: "all", label: "All phases" },
  { key: "openings", label: "Openings" },
  { key: "tactics", label: "Tactics & mates" },
  { key: "middlegame", label: "Middlegame" },
  { key: "endgame", label: "Endgames" },
];

const COACHING_LEVEL_OPTIONS: Array<{
  value: CoachingLevelSetting;
  label: string;
}> = [
  { value: "auto", label: "Auto (from rating)" },
  { value: "beginner", label: "Beginner (<900)" },
  { value: "improver", label: "Improver (900–1399)" },
  { value: "club", label: "Club (1400–1799)" },
  { value: "advanced", label: "Advanced (1800+)" },
];

function formatPoolLabel(pool: string | null): string {
  if (!pool) return "";
  return pool.charAt(0).toUpperCase() + pool.slice(1);
}

function formatProfileSubtitle(hub: StudyHubResponse): string {
  const p = hub.profile;
  if (p.is_override) {
    return `Manual level · ${p.band_label}`;
  }
  if (p.rating_source === "unrated_default" || p.detected_rating === null) {
    return `Auto · ${p.band_label} (default for unrated)`;
  }
  const poolText = p.source_time_class ? ` ${formatPoolLabel(p.source_time_class)}` : "";
  return `Auto · ${p.band_label} (${formatNumber(p.detected_rating)}${poolText})`;
}

function PhaseGuideCard({
  item,
  onSelect,
}: {
  item: StudyGuideSummary;
  onSelect: () => void;
}) {
  const recentCnt = item.recent_matching_games ?? 0;
  const recentWin = item.recent_window_games ?? 0;
  const showCleanedUpBadge =
    recentCnt === 0 && item.matching_games_count > 0 && recentWin >= 15;

  return (
    <button
      type="button"
      onClick={onSelect}
      className="group text-left py-4 px-2 -mx-2 rounded-[4px] border-t border-[#23201C] hover:bg-[#171613] transition-colors flex flex-col justify-between gap-2.5 cursor-pointer"
    >
      <div className="space-y-1.5">
        <div className="flex items-start justify-between gap-3">
          <h3 className="text-[14.5px] font-semibold text-[#EFECE6] group-hover:text-[#F5DFB6] transition-colors leading-snug">
            {item.title}
          </h3>
          {recentCnt > 0 && recentWin > 0 ? (
            <span className="shrink-0 text-[11.5px] font-medium text-[#C89B54] tabular">
              {formatNumber(recentCnt)} / {formatNumber(recentWin)} recent
            </span>
          ) : showCleanedUpBadge ? (
            <span className="shrink-0 text-[11.5px] font-medium text-[#68A27E] tabular">
              0 recent
            </span>
          ) : item.matching_games_count > 0 ? (
            <span className="shrink-0 text-[11.5px] font-medium text-[#C89B54] tabular">
              {formatNumber(item.matching_games_count)}{" "}
              {item.matching_games_count === 1 ? "game" : "games"}
            </span>
          ) : null}
        </div>
        <p className="text-[13px] text-[#8E887E] leading-relaxed">
          {item.subtitle}
        </p>
      </div>

      <div className="flex items-center gap-2 pt-0.5 text-[11.5px] text-[#78726A] tabular">
        <span>
          {item.scenario_count}{" "}
          {item.scenario_count === 1 ? "scenario" : "scenarios"}
        </span>
      </div>
    </button>
  );
}

export function StudyView({
  isActive = true,
  activePhase,
  activeGuideSlug,
  coachingLevel,
  coachingLevelBusy,
  coachDrawerOpen,
  refreshNonce,
  onSelectPhase,
  onOpenGuide,
  onCloseGuide,
  onChangeCoachingLevel,
  onDrilldown,
  onPracticeTheme,
  onAskCoachPosition,
  onLiveStudyContextChange,
}: StudyViewProps) {
  const [hub, setHub] = useState<StudyHubResponse | null>(null);
  const [hubLoading, setHubLoading] = useState(true);
  const [hubError, setHubError] = useState<string | null>(null);
  const [hubRetryNonce, setHubRetryNonce] = useState(0);

  const [openingSearch, setOpeningSearch] = useState("");
  const [openingSideFilter, setOpeningSideFilter] = useState<
    "all" | PlayerColor
  >("all");
  const [selectedOpeningColor, setSelectedOpeningColor] =
    useState<PlayerColor | null>(null);

  const [activeModel, setActiveModel] = useState<StudyBoardModel | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [detailRetryNonce, setDetailRetryNonce] = useState(0);

  // Load personalized Study Hub catalog (always fetch full catalog so omitted-phase ?guide=<slug> resolves cleanly)
  useEffect(() => {
    const controller = new AbortController();
    setHubLoading(true);
    setHubError(null);
    getStudyGuides("all", controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return;
        setHub(res);
        setHubLoading(false);
      })
      .catch((err: unknown) => {
        if (isAbortError(err) || controller.signal.aborted) return;
        setHubError(getErrorMessage(err, "Couldn't load study guides."));
        setHubLoading(false);
      });
    return () => controller.abort();
  }, [coachingLevel, refreshNonce, hubRetryNonce]);

  const curatedPhaseSlugs = useMemo(() => {
    const set = new Set<string>();
    if (!hub) return set;
    for (const g of hub.tactics_checkmates) set.add(g.slug);
    for (const g of hub.middlegame) set.add(g.slug);
    for (const g of hub.endgame) set.add(g.slug);
    return set;
  }, [hub]);

  // Primitive mode resolution prevents background hub refreshes from aborting/resetting the board (P1-2 & P2-4)
  const resolvedMode: "none" | "pending" | "opening" | "phase" = !activeGuideSlug
    ? "none"
    : activePhase === "openings"
      ? "opening"
      : activePhase !== "all"
        ? "phase"
        : !hub
          ? "pending"
          : curatedPhaseSlugs.has(activeGuideSlug)
            ? "phase"
            : "opening";

  // Resolve & load active guide (handles explicit phase AND omitted-phase ?tab=study&guide=<slug> cleanly, P2-2)
  useEffect(() => {
    if (resolvedMode === "none" || !activeGuideSlug) {
      setActiveModel(null);
      setDetailLoading(false);
      setDetailError(null);
      return;
    }
    // P2-4: never fall through to getOpeningStudyGuide when activePhase === "all" and hub hasn't loaded
    if (resolvedMode === "pending") {
      if (hubError) {
        setDetailError(hubError);
        setDetailLoading(false);
      } else {
        setDetailLoading(true);
      }
      return;
    }

    const controller = new AbortController();
    setDetailLoading(true);
    setDetailError(null);

    const req =
      resolvedMode === "opening"
        ? getOpeningStudyGuide(
            activeGuideSlug,
            selectedOpeningColor,
            controller.signal
          ).then(buildOpeningBoardModel)
        : getStudyGuideDetail(activeGuideSlug, controller.signal).then(
            buildPhaseBoardModel
          );

    req
      .then((loaded) => {
        if (controller.signal.aborted) return;
        setActiveModel(loaded);
        setDetailLoading(false);
      })
      .catch((err: unknown) => {
        if (isAbortError(err) || controller.signal.aborted) return;
        setDetailError(
          getErrorMessage(err, "This study guide could not be found.")
        );
        setActiveModel(null);
        setDetailLoading(false);
      });

    return () => controller.abort();
  }, [
    activeGuideSlug,
    resolvedMode,
    hubError,
    selectedOpeningColor,
    coachingLevel,
    detailRetryNonce,
  ]);

  const normalizedQuery = openingSearch.trim().toLowerCase();

  const filteredPlayedOpenings = useMemo(() => {
    if (!hub) return [];
    return hub.played_openings.filter((item) => {
      if (openingSideFilter !== "all" && item.color !== openingSideFilter) {
        return false;
      }
      if (!normalizedQuery) return true;
      return (
        item.display_name.toLowerCase().includes(normalizedQuery) ||
        item.family_key.includes(normalizedQuery) ||
        (item.eco?.toLowerCase().includes(normalizedQuery) ?? false)
      );
    });
  }, [hub, openingSideFilter, normalizedQuery]);

  const filteredCuratedOpenings = useMemo(() => {
    if (!hub) return [];
    return hub.curated_openings.filter((item) => {
      if (
        openingSideFilter !== "all" &&
        item.recommended_side !== openingSideFilter
      ) {
        return false;
      }
      if (!normalizedQuery) return true;
      return (
        item.name.toLowerCase().includes(normalizedQuery) ||
        item.family_key.includes(normalizedQuery) ||
        item.eco.toLowerCase().includes(normalizedQuery) ||
        item.description.toLowerCase().includes(normalizedQuery)
      );
    });
  }, [hub, openingSideFilter, normalizedQuery]);

  const showOpenings = activePhase === "all" || activePhase === "openings";
  const showTactics = activePhase === "all" || activePhase === "tactics";
  const showMiddlegame = activePhase === "all" || activePhase === "middlegame";
  const showEndgame = activePhase === "all" || activePhase === "endgame";

  return (
    <WorkspacePageShell ariaLabel="Study guides">
      <PageHeader
        title="Study"
        subtitle={
          hub
            ? formatProfileSubtitle(hub)
            : "Board-first study guides"
        }
        actions={
          <div className="flex items-center gap-2 shrink-0">
            <label
              htmlFor="study-coaching-level"
              className="text-[12px] text-[#8E887E]"
            >
              Coaching level
            </label>
            <select
              id="study-coaching-level"
              aria-label="Coaching level"
              value={coachingLevel}
              disabled={coachingLevelBusy}
              onChange={(e) => {
                void onChangeCoachingLevel(
                  e.target.value as CoachingLevelSetting
                );
              }}
              className="bg-transparent border border-[#272420] hover:border-[#3D3932] hover:bg-[#181614] rounded-[5px] py-1.5 pl-2.5 pr-7 text-[12.5px] text-[#EFECE6] disabled:opacity-55 transition-colors cursor-pointer"
            >
              {COACHING_LEVEL_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
        }
      />

      {/* Unified Phase Sub-Navigation */}
      <div
        role="tablist"
        aria-label="Study phase filter"
        className="flex items-center gap-6 overflow-x-auto border-b border-[#23201C] pt-3"
      >
        {PHASE_TABS.map((tab) => {
          const isActive = !activeGuideSlug && activePhase === tab.key;
          return (
            <button
              key={tab.key}
              role="tab"
              type="button"
              aria-selected={isActive}
              onClick={() => {
                setSelectedOpeningColor(null);
                onSelectPhase(tab.key);
              }}
              className={`pb-2.5 text-[13.5px] border-b-[2px] whitespace-nowrap transition-colors cursor-pointer ${
                isActive
                  ? "border-[#C89B54] text-[#EFECE6] font-semibold"
                  : "border-transparent text-[#8E887E] hover:text-[#D5D0C7]"
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* Active Guide Stage View */}
      {activeGuideSlug ? (
        <section className="pt-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <button
              type="button"
              onClick={() => {
                setSelectedOpeningColor(null);
                onCloseGuide();
              }}
              className="inline-flex items-center gap-1.5 text-[13px] text-[#9A948A] hover:text-[#EFECE6] transition-colors cursor-pointer"
            >
              <ArrowLeft className="w-4 h-4" aria-hidden="true" />
              <span>All study guides</span>
            </button>
          </div>

          {detailLoading && !activeModel ? (
            <div className="py-16 text-center text-[13px] text-[#8E887E]">
              Loading interactive guide…
            </div>
          ) : detailError ? (
            <div
              role="alert"
              className="p-6 rounded-[6px] bg-[#161513] border border-[#2B2622] text-center max-w-md mx-auto space-y-3"
            >
              <p className="text-[14px] font-semibold text-[#EFECE6]">
                Couldn&apos;t open this study guide
              </p>
              <p className="text-[12.5px] text-[#9A948A]">{detailError}</p>
              <div className="flex items-center justify-center gap-2.5 pt-1">
                <button
                  type="button"
                  onClick={() => {
                    if (!hub) setHubRetryNonce((n) => n + 1);
                    setDetailRetryNonce((n) => n + 1);
                  }}
                  className="px-3 py-1.5 rounded-[4px] bg-[#24211D] hover:bg-[#2E2A25] border border-[#322E28] text-xs font-medium text-[#EFECE6] cursor-pointer"
                >
                  Retry
                </button>
                <button
                  type="button"
                  onClick={onCloseGuide}
                  className="px-3 py-1.5 rounded-[4px] border border-[#2B2823] text-xs text-[#C89B54] hover:text-[#EFECE6] cursor-pointer"
                >
                  Back to hub
                </button>
              </div>
            </div>
          ) : activeModel ? (
            <div className="space-y-4">
              <div>
                <div className="flex flex-wrap items-baseline gap-2.5">
                  {activeModel.eco && (
                    <span className="text-[13px] font-bold text-[#C89B54] tabular">
                      {activeModel.eco}
                    </span>
                  )}
                  <h2 className="text-[18px] font-semibold text-[#EFECE6]">
                    {activeModel.title}
                  </h2>
                </div>
                {activeModel.subtitle && (
                  <p className="text-[13px] text-[#8E887E] mt-1">
                    {activeModel.subtitle}
                  </p>
                )}
              </div>

              <InteractiveStudyBoard
                model={activeModel}
                isActive={isActive}
                coachDrawerOpen={coachDrawerOpen}
                onDrilldown={onDrilldown}
                onPracticeTheme={onPracticeTheme}
                onAskCoachPosition={onAskCoachPosition}
                onLiveStudyContextChange={onLiveStudyContextChange}
              />
            </div>
          ) : null}
        </section>
      ) : hubLoading && !hub ? (
        <div className="pt-7 space-y-6 animate-pulse">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="h-28 rounded-[5px] bg-[#161513] border border-[#23201C]" />
            <div className="h-28 rounded-[5px] bg-[#161513] border border-[#23201C]" />
          </div>
          <div className="h-56 rounded-[5px] bg-[#161513] border border-[#23201C]" />
        </div>
      ) : hubError && !hub ? (
        <div
          role="alert"
          className="my-10 p-6 bg-[#161513] border border-[#2B2622] rounded-[6px] text-center max-w-md mx-auto"
        >
          <p className="text-sm font-semibold text-[#EFECE6]">
            Couldn&apos;t load study guides
          </p>
          <p className="mt-1.5 text-xs text-[#9A948A]">{hubError}</p>
          <button
            type="button"
            onClick={() => setHubRetryNonce((n) => n + 1)}
            className="mt-4 h-8 px-3.5 rounded-[5px] bg-[#24211D] hover:bg-[#2E2A25] border border-[#322E28] text-xs font-medium text-[#EFECE6] cursor-pointer"
          >
            Retry
          </button>
        </div>
      ) : hub ? (
        <div className="pt-6 space-y-6">
          {/* Recommended for you (top 3 guides on All phases view, never duplicated below) */}
          {activePhase === "all" && hub.recommended.length > 0 && (
            <section
              aria-labelledby="study-recommended-heading"
              className="pb-4 space-y-3"
            >
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h2
                  id="study-recommended-heading"
                  className="text-[15.5px] font-semibold text-[#EFECE6]"
                >
                  Recommended for you
                </h2>
                <span className="text-[12px] text-[#78726A] tabular">
                  Based on your recent games
                </span>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-x-7">
                {hub.recommended.slice(0, 3).map((rec) => {
                  const targetPhase = apiCategoryToStudyPhase(rec.category);
                  return (
                    <button
                      key={`${rec.guide_type}:${rec.slug}`}
                      type="button"
                      onClick={() => onOpenGuide(targetPhase, rec.slug)}
                      className="group text-left py-4 px-2 -mx-2 rounded-[4px] border-t border-[#23201C] hover:bg-[#171613] transition-colors flex flex-col justify-between gap-1.5 cursor-pointer"
                    >
                      <div className="space-y-1">
                        <div className="flex items-start justify-between gap-2">
                          <h3 className="text-[14.5px] font-semibold text-[#EFECE6] group-hover:text-[#F5DFB6] transition-colors leading-snug">
                            {rec.title}
                          </h3>
                          <span className="text-[11.5px] text-[#C89B54] shrink-0 tabular">
                            {rec.recommendation_reason}
                          </span>
                        </div>
                        <p className="text-[12.5px] text-[#8E887E] leading-relaxed">
                          {rec.subtitle}
                        </p>
                      </div>
                    </button>
                  );
                })}
              </div>
            </section>
          )}

          {/* Checkmates & Tactics */}
          {showTactics &&
            hub.tactics_checkmates.length > 0 &&
            (() => {
              const recSlugs = new Set(
                activePhase === "all"
                  ? hub.recommended.slice(0, 3).map((r) => r.slug)
                  : []
              );
              const items = hub.tactics_checkmates.filter(
                (i) => !recSlugs.has(i.slug)
              );
              if (items.length === 0) return null;
              const grid = (
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-x-8">
                  {items.map((item) => (
                    <PhaseGuideCard
                      key={item.slug}
                      item={item}
                      onSelect={() => onOpenGuide("tactics", item.slug)}
                    />
                  ))}
                </div>
              );
              if (activePhase === "all") {
                return (
                  <CollapsibleSection
                    id="study-tactics-heading"
                    title="Checkmates & tactical patterns"
                    summary={`${items.length} guides`}
                    defaultOpen={false}
                  >
                    {grid}
                  </CollapsibleSection>
                );
              }
              return (
                <section
                  aria-labelledby="study-tactics-heading"
                  className="pb-6 space-y-4"
                >
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <h2
                      id="study-tactics-heading"
                      className="text-[16px] font-semibold text-[#EFECE6]"
                    >
                      Checkmates &amp; tactical patterns
                    </h2>
                    <span className="text-[12px] text-[#78726A] tabular">
                      {items.length} guides
                    </span>
                  </div>
                  {grid}
                </section>
              );
            })()}

          {/* Middlegame Plans */}
          {showMiddlegame &&
            hub.middlegame.length > 0 &&
            (() => {
              const recSlugs = new Set(
                activePhase === "all"
                  ? hub.recommended.slice(0, 3).map((r) => r.slug)
                  : []
              );
              const items = hub.middlegame.filter((i) => !recSlugs.has(i.slug));
              if (items.length === 0) return null;
              const grid = (
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-x-8">
                  {items.map((item) => (
                    <PhaseGuideCard
                      key={item.slug}
                      item={item}
                      onSelect={() => onOpenGuide("middlegame", item.slug)}
                    />
                  ))}
                </div>
              );
              if (activePhase === "all") {
                return (
                  <CollapsibleSection
                    id="study-middlegame-heading"
                    title="Middlegame plans"
                    summary={`${items.length} guides`}
                    defaultOpen={false}
                  >
                    {grid}
                  </CollapsibleSection>
                );
              }
              return (
                <section
                  aria-labelledby="study-middlegame-heading"
                  className="pb-6 space-y-4"
                >
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <h2
                      id="study-middlegame-heading"
                      className="text-[16px] font-semibold text-[#EFECE6]"
                    >
                      Middlegame plans
                    </h2>
                    <span className="text-[12px] text-[#78726A] tabular">
                      {items.length} guides
                    </span>
                  </div>
                  {grid}
                </section>
              );
            })()}

          {/* Endgames */}
          {showEndgame &&
            hub.endgame.length > 0 &&
            (() => {
              const recSlugs = new Set(
                activePhase === "all"
                  ? hub.recommended.slice(0, 3).map((r) => r.slug)
                  : []
              );
              const items = hub.endgame.filter((i) => !recSlugs.has(i.slug));
              if (items.length === 0) return null;
              const grid = (
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-x-8">
                  {items.map((item) => (
                    <PhaseGuideCard
                      key={item.slug}
                      item={item}
                      onSelect={() => onOpenGuide("endgame", item.slug)}
                    />
                  ))}
                </div>
              );
              if (activePhase === "all") {
                return (
                  <CollapsibleSection
                    id="study-endgame-heading"
                    title="Endgame guides"
                    summary={`${items.length} guides`}
                    defaultOpen={false}
                  >
                    {grid}
                  </CollapsibleSection>
                );
              }
              return (
                <section
                  aria-labelledby="study-endgame-heading"
                  className="pb-6 space-y-4"
                >
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <h2
                      id="study-endgame-heading"
                      className="text-[16px] font-semibold text-[#EFECE6]"
                    >
                      Endgame guides
                    </h2>
                    <span className="text-[12px] text-[#78726A] tabular">
                      {items.length} guides
                    </span>
                  </div>
                  {grid}
                </section>
              );
            })()}

          {/* Openings */}
          {showOpenings &&
            (() => {
              const openingsBody = (
                <div className="space-y-6">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    {activePhase !== "all" && (
                      <h2
                        id="study-openings-heading"
                        className="text-[16px] font-semibold text-[#EFECE6]"
                      >
                        Opening guides
                      </h2>
                    )}

                    <div className="flex flex-wrap items-center gap-2">
                      <div
                        role="group"
                        aria-label="Filter openings by side"
                        className="inline-flex rounded-[5px] border border-[#272420] bg-[#161513] p-0.5 text-[12px]"
                      >
                        {(
                          [
                            ["all", "All"],
                            ["white", "White"],
                            ["black", "Black"],
                          ] as const
                        ).map(([key, label]) => (
                          <button
                            key={key}
                            type="button"
                            aria-pressed={openingSideFilter === key}
                            onClick={() => setOpeningSideFilter(key)}
                            className={`px-2.5 py-1 rounded-[4px] transition-colors cursor-pointer ${
                              openingSideFilter === key
                                ? "bg-[#24211D] text-[#EFECE6] font-medium"
                                : "text-[#8E887E] hover:text-[#D5D0C7]"
                            }`}
                          >
                            {label}
                          </button>
                        ))}
                      </div>

                      <div className="relative">
                        <Search
                          className="w-3.5 h-3.5 text-[#78726A] absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
                          aria-hidden="true"
                        />
                        <input
                          type="text"
                          value={openingSearch}
                          onChange={(e) => setOpeningSearch(e.target.value)}
                          placeholder="Filter opening or ECO…"
                          aria-label="Filter openings by name or ECO code"
                          className="h-8 w-[190px] sm:w-[220px] pl-8 pr-2.5 rounded-[5px] bg-[#161513] border border-[#272420] focus:border-[#C89B54]/60 focus:outline-none text-[12.5px] text-[#EFECE6] placeholder:text-[#6E6961]"
                        />
                      </div>
                    </div>
                  </div>

                  {/* Your Played Openings */}
                  {filteredPlayedOpenings.length > 0 && (
                    <div className="space-y-3">
                      <h3 className="text-[13.5px] font-semibold text-[#D5D0C7]">
                        Your played openings
                      </h3>
                      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-x-8">
                        {filteredPlayedOpenings.slice(0, 12).map((row) => (
                          <button
                            key={`${row.color}:${row.family_key}`}
                            type="button"
                            onClick={() => {
                              setSelectedOpeningColor(row.color);
                              onOpenGuide("openings", row.family_key);
                            }}
                            className="group text-left py-3.5 px-2 -mx-2 rounded-[4px] border-t border-[#23201C] hover:bg-[#171613] transition-colors flex items-start justify-between gap-3 cursor-pointer"
                          >
                            <div className="min-w-0">
                              <div className="flex items-baseline gap-2">
                                <span className="text-[14px] font-medium text-[#EFECE6] group-hover:text-[#F5DFB6] transition-colors truncate">
                                  {row.display_name}
                                </span>
                                {row.eco && (
                                  <span className="text-[11.5px] text-[#78726A] tabular shrink-0">
                                    {row.eco}
                                  </span>
                                )}
                              </div>
                              <p className="text-[12px] text-[#8E887E] mt-1 tabular">
                                As {row.color === "white" ? "White" : "Black"} ·{" "}
                                {formatNumber(row.total_games)}{" "}
                                {row.total_games === 1 ? "game" : "games"} ·{" "}
                                {formatPct(row.score_pct, 0)}
                              </p>
                            </div>
                            <span className="text-[11.5px] text-[#C89B54] shrink-0 pt-0.5">
                              {row.is_curated
                                ? `${row.response_count} lines`
                                : "Guide"}
                            </span>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Curated Library */}
                  <div className="space-y-3">
                    <h3 className="text-[13.5px] font-semibold text-[#D5D0C7] tabular">
                      Curated opening library ({filteredCuratedOpenings.length})
                    </h3>
                    {filteredCuratedOpenings.length === 0 ? (
                      <p className="text-[13px] text-[#78726A] py-4">
                        No openings match &ldquo;{openingSearch}&rdquo;.
                      </p>
                    ) : (
                      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-x-8">
                        {filteredCuratedOpenings.map((item) => (
                          <button
                            key={item.family_key}
                            type="button"
                            onClick={() => {
                              setSelectedOpeningColor(item.recommended_side);
                              onOpenGuide("openings", item.family_key);
                            }}
                            className="group text-left py-4 px-2 -mx-2 rounded-[4px] border-t border-[#23201C] hover:bg-[#171613] transition-colors flex flex-col justify-between gap-2 cursor-pointer"
                          >
                            <div className="space-y-1">
                              <div className="flex items-baseline justify-between gap-2">
                                <span className="text-[14.5px] font-semibold text-[#EFECE6] group-hover:text-[#F5DFB6] transition-colors">
                                  {item.name}
                                </span>
                                <span className="text-[11.5px] font-semibold text-[#C89B54] tabular shrink-0">
                                  {item.eco}
                                </span>
                              </div>
                              <p className="text-[12.5px] text-[#8E887E] leading-relaxed">
                                {item.description}
                              </p>
                            </div>
                            <div className="flex items-center justify-between gap-2 pt-1 text-[11.5px] text-[#78726A] tabular">
                              <span>
                                {item.recommended_side === "white"
                                  ? "For White"
                                  : "For Black"}{" "}
                                · {item.response_count} responses
                              </span>
                              {item.played_games_white +
                                item.played_games_black >
                                0 && (
                                <span className="text-[#9A948A]">
                                  Played{" "}
                                  {formatNumber(
                                    item.played_games_white +
                                      item.played_games_black
                                  )}
                                </span>
                              )}
                            </div>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              );

              if (activePhase === "all") {
                return (
                  <CollapsibleSection
                    id="study-openings-heading"
                    title="Opening guides"
                    summary={`${hub.played_openings.length} played · ${hub.curated_openings.length} curated`}
                    defaultOpen={false}
                  >
                    {openingsBody}
                  </CollapsibleSection>
                );
              }
              return (
                <section aria-labelledby="study-openings-heading">
                  {openingsBody}
                </section>
              );
            })()}
        </div>
      ) : null}
    </WorkspacePageShell>
  );
}
