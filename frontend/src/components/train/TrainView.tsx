import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Shuffle, X } from "lucide-react";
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
import { WorkspacePageShell } from "../PageHeader";
import { DEFAULT_DAILY_DRILL_GOAL } from "./DailyGoalStrip";
import { DrillBoardStage, type DrillCoachTarget } from "./DrillBoardStage";
import { VerifiedImpactSection } from "./VerifiedImpactSection";

interface TrainViewProps {
  isActive?: boolean;
  focusedSession?: boolean;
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
  onDrillResolvedNotify?: () => void;
}

const CATEGORY_TABS: Array<{ key: TrainingCategoryFilter; label: string }> = [
  { key: "all", label: "All due" },
  { key: "tactics", label: "Tactics & Checkmates" },
  { key: "strategic", label: "Strategic Leaks" },
  { key: "endgames", label: "Endgames" },
  { key: "openings", label: "Openings" },
];

export function TrainView({
  isActive = true,
  focusedSession = false,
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
  onDrillResolvedNotify,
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
      {
        category,
        theme,
        includeUpcoming,
        limit: 25,
        bypassCache: reloadNonce > 0,
      },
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
      onDrillResolvedNotify?.();
      setQueueData((prev) => {
        if (!prev) return prev;
        const wasNew = activeDrill?.status === "new";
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
        const prevPracticedTotal =
          prev.summary.practiced_count ??
          prev.summary.learning_count +
            prev.summary.review_count +
            prev.summary.mastered_count;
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
            practiced_count: prevPracticedTotal + (wasNew ? 1 : 0),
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
    [activeDrill, onDrillResolvedNotify, requeueCounts, sessionIndex]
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

  const practicedToday = Math.max(0, summary?.practiced_today_count ?? 0);
  const dailyGoalDefault = summary?.daily_goal || DEFAULT_DAILY_DRILL_GOAL;
  const totalDue =
    typeof summary?.total_due_count === "number"
      ? summary.total_due_count
      : (summary?.due_count ?? 0);
  const dailyTarget =
    typeof summary?.daily_goal_target === "number"
      ? summary.daily_goal_target
      : Math.min(dailyGoalDefault, practicedToday + totalDue);
  const effectiveGoalTarget = dailyTarget > 0 ? dailyTarget : dailyGoalDefault;
  const goalComplete = practicedToday >= effectiveGoalTarget;
  const goalPct = Math.min(
    100,
    Math.round((practicedToday / effectiveGoalTarget) * 100)
  );
  const practicedTotal = summary
    ? (summary.practiced_count ??
      summary.learning_count + summary.review_count + summary.mastered_count)
    : 0;

  return (
    <WorkspacePageShell ariaLabel="Train from your games">
      {/* Single calm utility bar (hidden during Coach focused session) */}
      {!focusedSession && (
        <div className="flex flex-wrap items-center justify-between gap-3 pb-4 mb-5 border-b border-[#23201C]">
          {/* Left: quiet inline daily progress + lifetime summary */}
          <div className="flex flex-wrap items-center gap-3 min-w-0 text-[12.5px] tabular">
            {summary && hasAnalyzedGames ? (
              <>
                <div className="inline-flex items-center gap-2">
                  {goalComplete && (
                    <CheckCircle2
                      className="w-3.5 h-3.5 text-[#68A27E] shrink-0"
                      aria-hidden="true"
                    />
                  )}
                  <span className="font-semibold text-[#EFECE6]">
                    Today {formatNumber(practicedToday)}/{formatNumber(effectiveGoalTarget)}
                  </span>
                  <span
                    aria-hidden="true"
                    className="w-12 h-1.5 rounded-full bg-[#24211D] overflow-hidden inline-block"
                  >
                    <span
                      className={`block h-full rounded-full transition-[width] duration-300 ${
                        goalComplete ? "bg-[#68A27E]" : "bg-[#C89B54]"
                      }`}
                      style={{ width: `${goalPct}%` }}
                    />
                  </span>
                </div>
                <span className="hidden sm:inline text-[#78726A]">
                  {practicedTotal > 0 ? `${formatNumber(practicedTotal)} practiced · ` : ""}
                  {formatNumber(summary.mastered_count)} mastered
                  {summary.clean_solve_rate_pct !== null
                    ? ` · ${summary.clean_solve_rate_pct.toFixed(0)}% clean`
                    : ""}
                </span>
              </>
            ) : (
              <span className="text-[#8E887E]">
                Personal mistake drills from your games
              </span>
            )}
          </div>

          {/* Right: compact Category dropdown + optional Theme chip + Shuffle */}
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            {theme && (
              <span className="inline-flex items-center gap-1.5 h-8 px-2.5 rounded-[5px] border border-[#C89B54]/45 bg-[#C89B54]/10 text-[12px] text-[#EFECE6]">
                <span className="text-[#C89B54] font-medium">
                  {queueData?.active_filter.theme_label ?? theme}
                </span>
                <button
                  type="button"
                  aria-label="Clear theme filter"
                  onClick={() => onSelectTheme(null)}
                  className="text-[#9A948A] hover:text-[#EFECE6] cursor-pointer"
                >
                  <X className="w-3 h-3" aria-hidden="true" />
                </button>
              </span>
            )}

            <label htmlFor="drill-category-filter" className="sr-only">
              Drill category
            </label>
            <select
              id="drill-category-filter"
              aria-label="Drill category"
              value={theme ? "all" : category}
              onChange={(e) => {
                if (theme) onSelectTheme(null);
                onSelectCategory(e.target.value as TrainingCategoryFilter);
              }}
              className="bg-[#161513] border border-[#272420] hover:border-[#3D3932] rounded-[5px] py-[6px] pl-2.5 pr-7 text-[12.5px] leading-snug text-[#EFECE6] transition-colors cursor-pointer"
            >
              {CATEGORY_TABS.map((tab) => (
                <option key={tab.key} value={tab.key}>
                  {tab.label}
                </option>
              ))}
            </select>

            {summary && hasAnalyzedGames && (summary.due_count ?? 0) > 1 && (
              <button
                type="button"
                disabled={queueLoading}
                onClick={() => setReloadNonce((n) => n + 1)}
                title="Shuffle next drill"
                className="py-[6px] px-2.5 rounded-[5px] border border-[#272420] bg-[#161513] hover:border-[#3D3932] hover:bg-[#1E1C19] text-[12px] leading-snug font-medium text-[#BDB7AD] hover:text-[#EFECE6] inline-flex items-center gap-1.5 disabled:opacity-50 transition-colors cursor-pointer"
              >
                <Shuffle className="w-3 h-3 text-[#C89B54]" aria-hidden="true" />
                <span className="hidden sm:inline">Shuffle</span>
              </button>
            )}
          </div>
        </div>
      )}

      <div className="space-y-6">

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
