import { useCallback, useEffect, useState } from "react";
import {
  getErrorMessage,
  getTrainingImpact,
  getTrainingQueue,
  isAbortError,
} from "../../api/client";
import type {
  DrillAttemptResponse,
  GameDrilldownDescriptor,
  TrainingCategoryFilter,
  TrainingDrillCard,
  TrainingImpactResponse,
  TrainingQueueResponse,
} from "../../api/types";
import { formatNumber } from "../../utils/format";
import { PageHeader, WorkspacePageShell } from "../PageHeader";
import { DailyGoalStrip } from "./DailyGoalStrip";
import { DrillBoardStage, type DrillCoachTarget } from "./DrillBoardStage";
import { VerifiedImpactSection } from "./VerifiedImpactSection";

interface TrainViewProps {
  isActive?: boolean;
  category: TrainingCategoryFilter;
  theme: string | null;
  refreshNonce: number;
  analysisBusy: boolean;
  onSelectCategory: (category: TrainingCategoryFilter) => void;
  onSelectTheme: (theme: string | null) => void;
  onAnalyzeLatest50: () => Promise<void>;
  onOpenStudyTab: () => void;
  onOpenStudyGuide: (slug: string) => void;
  onOpenGameAtPly: (gameId: number, plyNumber: number) => void;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
  onAskCoachDrill: (target: DrillCoachTarget) => void;
  onActiveDrillChange?: () => void;
}

const CATEGORY_TABS: Array<{ key: TrainingCategoryFilter; label: string }> = [
  { key: "all", label: "All due" },
  { key: "tactics", label: "Tactics & Checkmates" },
  { key: "strategic", label: "Strategic Leaks" },
  { key: "endgames", label: "Endgames" },
  { key: "openings", label: "Openings" },
];

const CATEGORY_FOCUS_DESCRIPTIONS: Record<TrainingCategoryFilter, string> = {
  all: "Mixed workout — randomized across tactics, strategic habits, endgames, and openings from your games",
  tactics: "Training checkmate patterns, undefended pieces, forks, and calculation oversights",
  strategic: "Training recurring positional habits, castled king safety, and trade discipline",
  endgames: "Training endgame technique, winning conversions, and defensive saves",
  openings: "Training early-game opening ideas, pawn structures, and opponent replies",
};

export function TrainView({
  isActive = true,
  category,
  theme,
  refreshNonce,
  analysisBusy,
  onSelectCategory,
  onSelectTheme,
  onAnalyzeLatest50,
  onOpenStudyTab,
  onOpenStudyGuide,
  onOpenGameAtPly,
  onDrilldown,
  onAskCoachDrill,
  onActiveDrillChange,
}: TrainViewProps) {
  const [queueData, setQueueData] = useState<TrainingQueueResponse | null>(null);
  const [queueLoading, setQueueLoading] = useState(true);
  const [queueError, setQueueError] = useState<string | null>(null);
  const [includeUpcoming, setIncludeUpcoming] = useState(false);
  const [reloadNonce, setReloadNonce] = useState(0);

  const [sessionCards, setSessionCards] = useState<TrainingDrillCard[]>([]);
  const [sessionIndex, setSessionIndex] = useState(0);
  const [requeueCounts, setRequeueCounts] = useState<Record<number, number>>({});

  const [impactData, setImpactData] = useState<TrainingImpactResponse | null>(
    null
  );
  const [impactLoading, setImpactLoading] = useState(true);
  const [impactError, setImpactError] = useState<string | null>(null);
  const [impactNonce, setImpactNonce] = useState(0);

  // Reset practice-ahead flag when filter changes
  useEffect(() => {
    setIncludeUpcoming(false);
  }, [category, theme]);

  // Fetch drill queue
  useEffect(() => {
    const controller = new AbortController();
    setQueueLoading(true);
    setQueueError(null);

    getTrainingQueue(
      { category, theme, includeUpcoming, limit: 25 },
      controller.signal
    )
      .then((res) => {
        if (controller.signal.aborted) return;
        setQueueData(res);
        setSessionCards(res.items);
        setSessionIndex(0);
        setRequeueCounts({});
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        setQueueError(getErrorMessage(err, "Unable to load mistake drills."));
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setQueueLoading(false);
        }
      });

    return () => controller.abort();
  }, [category, theme, includeUpcoming, refreshNonce, reloadNonce]);

  // Fetch Verified Improvement impact table
  useEffect(() => {
    const controller = new AbortController();
    setImpactLoading(true);
    setImpactError(null);

    getTrainingImpact(controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return;
        setImpactData(res);
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        setImpactError(
          getErrorMessage(err, "Unable to load live-game improvement data.")
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setImpactLoading(false);
        }
      });

    return () => controller.abort();
  }, [refreshNonce, impactNonce]);

  const activeDrill = sessionCards[sessionIndex] ?? null;

  const handleDrillResolved = useCallback(
    (res: DrillAttemptResponse) => {
      // Refresh impact table & summary counts softly in background
      setImpactNonce((n) => n + 1);
      setQueueData((prev) => {
        if (!prev) return prev;
        const wasMastered = activeDrill?.status === "mastered";
        const nowMastered = res.schedule?.status === "mastered";
        const prevTodayIds = prev.summary.practiced_today_drill_ids ?? [];
        const drillId = activeDrill?.id;
        const alreadyCountedToday =
          drillId !== undefined && prevTodayIds.includes(drillId);
        const nextTodayIds =
          drillId !== undefined && !alreadyCountedToday
            ? [...prevTodayIds, drillId]
            : prevTodayIds;
        const nextPracticedToday = alreadyCountedToday
          ? prev.summary.practiced_today_count
          : prev.summary.practiced_today_count + 1;
        const nextDueCount = Math.max(0, prev.summary.due_count - 1);
        const nextTotalDueCount = Math.max(
          0,
          (prev.summary.total_due_count ?? prev.summary.due_count) - 1
        );
        return {
          ...prev,
          summary: {
            ...prev.summary,
            due_count: nextDueCount,
            total_due_count: nextTotalDueCount,
            mastered_count:
              prev.summary.mastered_count +
              (!wasMastered && nowMastered ? 1 : 0),
            practiced_today_count: nextPracticedToday,
            practiced_today_drill_ids: nextTodayIds,
          },
        };
      });

      // Refocus missed / revealed card 2 drills later (NOT buried at the end of a 25-drill queue!)
      // Allow up to 2 refocus passes per drill per session so missed positions get real reinforcement.
      if (res.schedule?.requeue_in_session && activeDrill) {
        const priorRequeues = requeueCounts[activeDrill.id] ?? 0;
        if (priorRequeues < 2) {
          setRequeueCounts((prev) => ({
            ...prev,
            [activeDrill.id]: priorRequeues + 1,
          }));
          setSessionCards((prev) => {
            const insertAt = Math.min(sessionIndex + 3, prev.length);
            const next = [...prev];
            next.splice(insertAt, 0, {
              ...activeDrill,
              priority_reason: "Refocus · Missed earlier",
            });
            return next;
          });
        }
      }
    },
    [activeDrill, requeueCounts, sessionIndex]
  );

  const handleNextDrill = useCallback(() => {
    if (sessionIndex + 1 < sessionCards.length) {
      setSessionIndex((i) => i + 1);
    } else {
      setReloadNonce((n) => n + 1);
    }
  }, [sessionIndex, sessionCards.length]);

  const handleSkipDrill = useCallback(() => {
    if (!activeDrill) return;
    if (sessionCards.length <= 1) return;
    setSessionCards((prev) => {
      const rest = [...prev];
      const [removed] = rest.splice(sessionIndex, 1);
      rest.push(removed);
      return rest;
    });
  }, [activeDrill, sessionCards.length, sessionIndex]);

  const handleDismissed = useCallback(
    (drillId: number) => {
      setSessionCards((prev) => prev.filter((c) => c.id !== drillId));
      setSessionIndex((i) => Math.max(0, Math.min(i, sessionCards.length - 2)));
      setReloadNonce((n) => n + 1);
    },
    [sessionCards.length]
  );

  // P1-2: Clear stale FloatingCoachDrawer drill context whenever active drill changes or unmounts
  useEffect(() => {
    onActiveDrillChange?.();
    return () => {
      onActiveDrillChange?.();
    };
  }, [activeDrill?.id, onActiveDrillChange]);

  const summary = queueData?.summary;
  const hasAnalyzedGames = (queueData?.analyzed_games_count ?? 0) > 0;
  const isCaughtUp =
    !queueLoading &&
    !queueError &&
    hasAnalyzedGames &&
    !activeDrill &&
    (summary?.due_count ?? 0) === 0;

  return (
    <WorkspacePageShell ariaLabel="Train from your games">
      <PageHeader
        title="Train"
        subtitle={
          <>
            {summary
              ? `${formatNumber(summary.mastered_count)} mastered${
                  summary.clean_solve_rate_pct !== null
                    ? ` · ${summary.clean_solve_rate_pct.toFixed(1)}% clean solve rate`
                    : ""
                }`
              : "Spaced-repetition drills from your analyzed mistakes"}
            {queueData ? ` · ${queueData.active_band_label}` : ""}
          </>
        }
        actions={
          theme ? (
            <div className="inline-flex items-center gap-2 text-[12.5px]">
              <span className="text-[#C89B54] font-medium">
                Theme: {queueData?.active_filter.theme_label ?? theme}
              </span>
              <button
                type="button"
                onClick={() => onSelectTheme(null)}
                className="text-[#8E887E] hover:text-[#EFECE6] hover:underline cursor-pointer"
              >
                Clear
              </button>
            </div>
          ) : undefined
        }
      />

      {/* Unified Category Underline Strip */}
      <div
        role="tablist"
        aria-label="Drill categories"
        className="flex items-center gap-6 overflow-x-auto border-b border-[#23201C] pt-3"
      >
        {CATEGORY_TABS.map((tab) => {
          const isActive = !theme && category === tab.key;
          return (
            <button
              key={tab.key}
              type="button"
              role="tab"
              aria-selected={isActive}
              onClick={() => onSelectCategory(tab.key)}
              className={`pb-2.5 text-[13.5px] border-b-[2px] whitespace-nowrap transition-colors inline-flex items-baseline gap-1.5 cursor-pointer ${
                isActive
                  ? "border-[#C89B54] text-[#EFECE6] font-semibold"
                  : "border-transparent text-[#8E887E] hover:text-[#D5D0C7]"
              }`}
            >
              <span>{tab.label}</span>
            </button>
          );
        })}
      </div>

      <div className="pt-6 space-y-8">
      {/* Calm daily goal progress strip */}
      {summary && hasAnalyzedGames && <DailyGoalStrip summary={summary} />}

      {/* Clear 1-line training focus & reshuffle control */}
      <div className="flex flex-wrap items-baseline justify-between gap-2 text-[13px] text-[#8E887E]">
        <span>
          {theme
            ? `Focusing on ${queueData?.active_filter.theme_label ?? theme} drills from your analyzed games`
            : CATEGORY_FOCUS_DESCRIPTIONS[category]}
        </span>
        {!theme && category === "all" && hasAnalyzedGames && (summary?.due_count ?? 0) > 1 && (
          <button
            type="button"
            disabled={queueLoading}
            onClick={() => setReloadNonce((n) => n + 1)}
            className="text-[12px] font-medium text-[#C89B54] hover:underline disabled:opacity-50 cursor-pointer shrink-0"
          >
            Shuffle mix
          </button>
        )}
      </div>

      {/* Main Drill Workspace */}
      {queueLoading && !queueData ? (
        <div className="py-16 text-center text-[13px] text-[#8E887E]">
          Loading your personal mistake drills…
        </div>
      ) : queueError ? (
        <div
          role="alert"
          className="rounded-[6px] border border-[#422929] bg-[#1E1616] p-5 flex items-center justify-between gap-3"
        >
          <p className="text-[13px] text-[#E39A9A]">{queueError}</p>
          <button
            type="button"
            onClick={() => setReloadNonce((n) => n + 1)}
            className="px-3 py-1.5 rounded-[4px] bg-[#24211D] border border-[#322E28] text-[12px] font-semibold text-[#EFECE6] cursor-pointer"
          >
            Retry
          </button>
        </div>
      ) : !hasAnalyzedGames ? (
        <div className="rounded-[6px] border border-[#272420] bg-[#151412] p-6 space-y-3">
          <h2 className="text-[16px] font-bold text-[#EFECE6]">
            Personal drills build automatically from your analyzed games
          </h2>
          <p className="text-[13px] text-[#9A948A] max-w-[620px] leading-relaxed">
            Run local Stockfish analysis on your recent Chess.com games to harvest your real tactical, strategic, endgame, and opening mistakes into spaced-repetition drills.
          </p>
          <div className="flex flex-wrap items-center gap-2.5 pt-1">
            <button
              type="button"
              disabled={analysisBusy}
              onClick={() => void onAnalyzeLatest50()}
              className="px-3.5 py-2 rounded-[4px] bg-[#C89B54] hover:bg-[#D5A963] text-[#141311] text-[12.5px] font-semibold cursor-pointer disabled:opacity-50"
            >
              Analyze latest 50
            </button>
            <button
              type="button"
              onClick={onOpenStudyTab}
              className="px-3 py-2 rounded-[4px] bg-[#211F1B] hover:bg-[#2A2722] border border-[#322E28] text-[12.5px] font-semibold text-[#EFECE6] cursor-pointer"
            >
              Browse Study guides
            </button>
          </div>
        </div>
      ) : isCaughtUp ? (
        <div className="rounded-[6px] border border-[#272420] bg-[#151412] p-6 space-y-3">
          <h2 className="text-[16px] font-bold text-[#EFECE6]">
            {theme
              ? `No drills currently due for ${queueData?.active_filter.theme_label ?? theme}`
              : "All caught up for today"}
          </h2>
          <p className="text-[13px] text-[#9A948A] max-w-[600px] leading-relaxed">
            Your scheduled reviews will return automatically as their intervals come due. You can also review upcoming cards early or switch themes.
          </p>
          <div className="flex flex-wrap items-center gap-2.5 pt-1">
            <button
              type="button"
              onClick={() => setIncludeUpcoming(true)}
              className="px-3.5 py-2 rounded-[4px] bg-[#211F1B] hover:bg-[#2A2722] border border-[#322E28] text-[12.5px] font-semibold text-[#EFECE6] cursor-pointer"
            >
              Practice ahead
            </button>
            {(theme || category !== "all") && (
              <button
                type="button"
                onClick={() => onSelectCategory("all")}
                className="px-3 py-2 rounded-[4px] text-[12.5px] font-semibold text-[#C89B54] hover:underline cursor-pointer"
              >
                Show all due drills
              </button>
            )}
          </div>
        </div>
      ) : activeDrill ? (
        <DrillBoardStage
          drill={activeDrill}
          isActive={isActive}
          queuePositionLabel={`Drill ${sessionIndex + 1} of ${sessionCards.length}`}
          isMixedMode={!theme && category === "all"}
          activeBand={queueData?.active_band ?? "club"}
          activeBandLabel={queueData?.active_band_label ?? "Club (1400–1799)"}
          onResolved={handleDrillResolved}
          onNext={handleNextDrill}
          onSkip={handleSkipDrill}
          onDismissed={handleDismissed}
          onOpenInGames={onOpenGameAtPly}
          onAskCoach={onAskCoachDrill}
          onOpenStudyGuide={onOpenStudyGuide}
          onDrillTheme={(tkey) => onSelectTheme(tkey)}
        />
      ) : (
        <div className="rounded-[6px] border border-[#272420] bg-[#151412] p-6 space-y-2">
          <h2 className="text-[15px] font-bold text-[#EFECE6]">
            No matching drills in this filter yet
          </h2>
          <p className="text-[13px] text-[#8E887E]">
            Try switching to All due or analyzing more games to harvest drills for this category.
          </p>
        </div>
      )}

      {/* Pillar 4: Verified Improvement Loop Table */}
      <VerifiedImpactSection
        impact={impactData}
        loading={impactLoading}
        error={impactError}
        onRetry={() => setImpactNonce((n) => n + 1)}
        onDrillTheme={(tkey) => {
          onSelectTheme(tkey);
          window.scrollTo({ top: 0, behavior: "smooth" });
        }}
        onDrilldown={onDrilldown}
      />
      </div>
    </WorkspacePageShell>
  );
}
