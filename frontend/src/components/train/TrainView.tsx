import { useCallback, useEffect, useMemo, useState } from "react";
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
import { DrillBoardStage, type DrillCoachTarget } from "./DrillBoardStage";
import { VerifiedImpactSection } from "./VerifiedImpactSection";

interface TrainViewProps {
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
}

const CATEGORY_TABS: Array<{ key: TrainingCategoryFilter; label: string }> = [
  { key: "all", label: "All due" },
  { key: "tactics", label: "Tactics & Checkmates" },
  { key: "strategic", label: "Strategic Leaks" },
  { key: "endgames", label: "Endgames" },
  { key: "openings", label: "Openings" },
];

export function TrainView({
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
}: TrainViewProps) {
  const [queueData, setQueueData] = useState<TrainingQueueResponse | null>(null);
  const [queueLoading, setQueueLoading] = useState(true);
  const [queueError, setQueueError] = useState<string | null>(null);
  const [includeUpcoming, setIncludeUpcoming] = useState(false);
  const [reloadNonce, setReloadNonce] = useState(0);

  const [sessionCards, setSessionCards] = useState<TrainingDrillCard[]>([]);
  const [sessionIndex, setSessionIndex] = useState(0);
  const [requeuedIds, setRequeuedIds] = useState<Set<number>>(new Set());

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
        setRequeuedIds(new Set());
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
        return {
          ...prev,
          summary: {
            ...prev.summary,
            due_count: Math.max(0, prev.summary.due_count - 1),
            mastered_count:
              prev.summary.mastered_count +
              (!wasMastered && nowMastered ? 1 : 0),
            practiced_today_count: prev.summary.practiced_today_count + 1,
          },
        };
      });

      // Re-queue failed / revealed card ONCE at the end of current session for reinforcement
      if (
        res.schedule?.requeue_in_session &&
        activeDrill &&
        !requeuedIds.has(activeDrill.id)
      ) {
        setRequeuedIds((prev) => new Set(prev).add(activeDrill.id));
        setSessionCards((prev) => [
          ...prev,
          { ...activeDrill, priority_reason: "Retry from this session" },
        ]);
      }
    },
    [activeDrill, requeuedIds]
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

  const categoryCounts = useMemo(() => {
    const map: Record<TrainingCategoryFilter, number> = {
      all: queueData?.summary.due_count ?? 0,
      tactics: 0,
      strategic: 0,
      endgames: 0,
      openings: 0,
    };
    for (const t of queueData?.available_themes ?? []) {
      map[t.category] += t.due_count;
    }
    return map;
  }, [queueData]);

  const summary = queueData?.summary;
  const hasAnalyzedGames = (queueData?.analyzed_games_count ?? 0) > 0;
  const isCaughtUp =
    !queueLoading &&
    !queueError &&
    hasAnalyzedGames &&
    !activeDrill &&
    (summary?.due_count ?? 0) === 0;

  return (
    <main className="w-full max-w-[1180px] mx-auto px-3.5 sm:px-7 py-5 sm:py-6 space-y-6">
      {/* Calm Workbook Header */}
      <header className="flex flex-wrap items-end justify-between gap-4 pb-4 border-b border-[#23201C]">
        <div className="min-w-0">
          <h1 className="text-[20px] font-bold tracking-[-0.02em] text-[#EFECE6]">
            Train from your games
          </h1>
          <p className="mt-0.5 text-[13px] text-[#8E887E]">
            Spaced-repetition drills harvested from your analyzed Chess.com mistakes
            {queueData ? ` · Calibrated to ${queueData.active_band_label}` : ""}
          </p>
        </div>

        {summary && (
          <div className="flex flex-wrap items-center gap-5 tabular">
            <div>
              <div className="text-[18px] font-bold text-[#C89B54] leading-tight">
                {formatNumber(summary.due_count)}
              </div>
              <div className="text-[11.5px] text-[#8E887E]">Due today</div>
            </div>
            <div>
              <div className="text-[18px] font-bold text-[#68A27E] leading-tight">
                {formatNumber(summary.mastered_count)}
              </div>
              <div className="text-[11.5px] text-[#8E887E]">Mastered</div>
            </div>
            <div>
              <div className="text-[18px] font-bold text-[#EFECE6] leading-tight">
                {summary.clean_solve_rate_pct !== null
                  ? `${summary.clean_solve_rate_pct.toFixed(1)}%`
                  : "—"}
              </div>
              <div className="text-[11.5px] text-[#8E887E]">Clean solve rate</div>
            </div>
          </div>
        )}
      </header>

      {/* Category & Active Theme Filter Strip */}
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div
          role="tablist"
          aria-label="Drill categories"
          className="flex flex-wrap items-center gap-1.5"
        >
          {CATEGORY_TABS.map((tab) => {
            const isActive = !theme && category === tab.key;
            return (
              <button
                key={tab.key}
                type="button"
                role="tab"
                aria-selected={isActive}
                onClick={() => {
                  onSelectTheme(null);
                  onSelectCategory(tab.key);
                }}
                className={`px-2.5 py-1.5 rounded-[4px] border text-[12px] font-semibold transition-colors inline-flex items-center gap-1.5 cursor-pointer ${
                  isActive
                    ? "bg-[#211F1B] border-[#C89B54] text-[#EFECE6]"
                    : "bg-[#151412] border-[#272420] text-[#8E887E] hover:text-[#EFECE6] hover:border-[#3A352E]"
                }`}
              >
                <span>{tab.label}</span>
                {tab.key === "all" && queueData && (
                  <span
                    className={`text-[11px] tabular ${
                      isActive ? "text-[#C89B54]" : "text-[#68635B]"
                    }`}
                  >
                    {formatNumber(categoryCounts.all)}
                  </span>
                )}
              </button>
            );
          })}
        </div>

        {theme && (
          <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded-[4px] bg-[#211C15] border border-[#C89B54]/60 text-[12px]">
            <span className="text-[#EFECE6] font-semibold">
              Theme: {queueData?.active_filter.theme_label ?? theme}
            </span>
            <button
              type="button"
              onClick={() => onSelectTheme(null)}
              className="text-[#C89B54] hover:underline font-semibold cursor-pointer"
            >
              Clear
            </button>
          </div>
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
                onClick={() => {
                  onSelectTheme(null);
                  onSelectCategory("all");
                }}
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
          queuePositionLabel={`Drill ${sessionIndex + 1} of ${sessionCards.length}`}
          activeBand={queueData?.active_band ?? "club"}
          activeBandLabel={queueData?.active_band_label ?? "Club (1400–1799)"}
          onResolved={handleDrillResolved}
          onNext={handleNextDrill}
          onSkip={handleSkipDrill}
          onDismissed={handleDismissed}
          onOpenInGames={onOpenGameAtPly}
          onAskCoach={onAskCoachDrill}
          onOpenStudyGuide={onOpenStudyGuide}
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
          onSelectCategory("all");
          onSelectTheme(tkey);
          window.scrollTo({ top: 0, behavior: "smooth" });
        }}
        onDrilldown={onDrilldown}
      />
    </main>
  );
}
