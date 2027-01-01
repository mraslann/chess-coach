import { useEffect, useState } from "react";
import type {
  CoachingBand,
  CoachingLevelSetting,
  GameDrilldownDescriptor,
  OverviewFilterSlice,
  PlayerColor,
  TrainingCategoryFilter,
} from "../../api/types";
import type { PracticeModeTab, StudyPhaseTab } from "../../utils/navigation";
import type { LiveStudyCoachContext } from "../study/InteractiveStudyBoard";
import { WorkspacePageShell } from "../PageHeader";
import {
  AnalysisLabView,
  type LabSeedPosition,
} from "../train/AnalysisLabView";
import type { RepertoireJumpTarget } from "../overview/OpeningsSection";
import { RepertoireTreeView } from "../overview/RepertoireTreeView";
import { StudyView } from "../study/StudyView";
import type { DrillCoachTarget } from "../train/DrillBoardStage";
import { TrainView } from "../train/TrainView";

const PRACTICE_SUBTABS: Array<{
  key: PracticeModeTab;
  label: string;
  mobileLabel: string;
  description: string;
}> = [
  {
    key: "drills",
    label: "Mistake Drills",
    mobileLabel: "Drills",
    description: "Fix real mistakes from your recent games",
  },
  {
    key: "openings",
    label: "Opening Trainer",
    mobileLabel: "Openings",
    description: "Practice your openings and fix recurring leaks",
  },
  {
    key: "guides",
    label: "Study Guides",
    mobileLabel: "Guides",
    description: "Short visual lessons matched to your rating",
  },
  {
    key: "board",
    label: "Free Board",
    mobileLabel: "Free Board",
    description: "Explore positions, set up a board, or spar vs. Stockfish",
  },
];

interface PracticeViewProps {
  mode: PracticeModeTab;
  onSelectMode: (mode: PracticeModeTab) => void;
  focusedSession?: boolean;
  // Drills (TrainView)
  trainCategory: TrainingCategoryFilter;
  trainTheme: string | null;
  trainRefreshNonce: number;
  analysisBusy: boolean;
  onSelectTrainCategory: (category: TrainingCategoryFilter) => void;
  onSelectTrainTheme: (theme: string | null) => void;
  onAnalyzeLatest50: () => Promise<void>;
  onOpenStudyGuideModal: (slug: string) => void;
  onOpenGameAtPly: (gameId: number, plyNumber: number) => void;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
  onAskCoachDrill: (target: DrillCoachTarget) => void;
  onActiveDrillChange: () => void;
  onDrillCompleted?: () => void;
  // Opening Trainer (RepertoireTreeView)
  overviewFilters: OverviewFilterSlice;
  repertoireTarget: RepertoireJumpTarget | null;
  autoStartRepertoireMode?: "leaks" | "line" | null;
  autoStartRepertoireNonce?: number;
  onOpenInAnalyze: (movesUci: string[], label?: string) => void;
  onRepertoireDrillCompleted?: () => void;
  // Study Guides (StudyView)
  studyPhase: StudyPhaseTab;
  studyGuide: string | null;
  coachingLevel: CoachingLevelSetting;
  coachDrawerOpen: boolean;
  studyRefreshNonce: number;
  onSelectStudyPhase: (phase: StudyPhaseTab) => void;
  onOpenStudyGuideInTab: (phase: StudyPhaseTab, slug: string) => void;
  onCloseStudyGuideInTab: () => void;
  onChangeCoachingLevel: (level: CoachingLevelSetting) => Promise<void>;
  onPracticeTheme: (themeKey: string) => void;
  onAskCoachStudyPosition: (context: LiveStudyCoachContext) => void;
  onLiveTabStudyCoachChange: (context: LiveStudyCoachContext | null) => void;
  // Free Board (AnalysisLabView)
  labSeed: LabSeedPosition | null;
  activeBand: CoachingBand;
  activeBandLabel: string;
  engineName: string;
  onLiveLabCoachChange: (context: LiveStudyCoachContext | null) => void;
}

export function PracticeView({
  mode,
  onSelectMode,
  focusedSession = false,
  trainCategory,
  trainTheme,
  trainRefreshNonce,
  analysisBusy,
  onSelectTrainCategory,
  onSelectTrainTheme,
  onAnalyzeLatest50,
  onOpenStudyGuideModal,
  onOpenGameAtPly,
  onDrilldown,
  onAskCoachDrill,
  onActiveDrillChange,
  onDrillCompleted,
  overviewFilters,
  repertoireTarget,
  autoStartRepertoireMode = null,
  autoStartRepertoireNonce = 0,
  onOpenInAnalyze,
  onRepertoireDrillCompleted,
  studyPhase,
  studyGuide,
  coachingLevel,
  coachDrawerOpen,
  studyRefreshNonce,
  onSelectStudyPhase,
  onOpenStudyGuideInTab,
  onCloseStudyGuideInTab,
  onChangeCoachingLevel,
  onPracticeTheme,
  onAskCoachStudyPosition,
  onLiveTabStudyCoachChange,
  labSeed,
  activeBand,
  activeBandLabel,
  engineName,
  onLiveLabCoachChange,
}: PracticeViewProps) {
  const [openingSide, setOpeningSide] = useState<PlayerColor>(
    repertoireTarget?.color ?? "white"
  );

  useEffect(() => {
    if (repertoireTarget) {
      setOpeningSide(repertoireTarget.color);
    }
  }, [repertoireTarget]);

  const activeMeta =
    PRACTICE_SUBTABS.find((t) => t.key === mode) ?? PRACTICE_SUBTABS[0];

  return (
    <div className="flex-1 min-h-0 flex flex-col overflow-hidden">
      {/* Recessed Practice Mode Switcher (distinct tactile feel from top nav) */}
      {!focusedSession && (
        <div className="shrink-0 bg-[#121110] px-4 sm:px-6 pt-3.5 pb-1">
          <div className="max-w-[1160px] mx-auto flex flex-wrap items-center justify-between gap-3">
            <div
              role="tablist"
              aria-label="Practice modes"
              className="inline-flex items-center p-0.5 rounded-[6px] bg-[#161513] border border-[#25221E] overflow-x-auto max-w-full"
            >
              {PRACTICE_SUBTABS.map((tab) => {
                const active = mode === tab.key;
                return (
                  <button
                    key={tab.key}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => onSelectMode(tab.key)}
                    className={`px-3 py-1.5 rounded-[5px] text-[12.5px] whitespace-nowrap transition-colors cursor-pointer ${
                      active
                        ? "bg-[#25221D] text-[#EFECE6] font-semibold shadow-[0_1px_2px_rgba(0,0,0,0.35)]"
                        : "text-[#8E887E] hover:text-[#D5D0C7]"
                    }`}
                  >
                    <span className="sm:hidden">{tab.mobileLabel}</span>
                    <span className="hidden sm:inline">{tab.label}</span>
                  </button>
                );
              })}
            </div>
            <p className="hidden md:block text-[12px] text-[#78726A] truncate">
              {activeMeta.description}
            </p>
          </div>
        </div>
      )}

      {/* Mode Content */}
      {mode === "drills" ? (
        <TrainView
          isActive
          focusedSession={focusedSession}
          category={trainCategory}
          theme={trainTheme}
          refreshNonce={trainRefreshNonce}
          analysisBusy={analysisBusy}
          onSelectCategory={onSelectTrainCategory}
          onSelectTheme={onSelectTrainTheme}
          onAnalyzeLatest50={onAnalyzeLatest50}
          onOpenStudyTab={() => onSelectMode("guides")}
          onOpenStudyGuide={onOpenStudyGuideModal}
          onOpenGameAtPly={onOpenGameAtPly}
          onDrilldown={onDrilldown}
          onAskCoachDrill={onAskCoachDrill}
          onActiveDrillChange={onActiveDrillChange}
          onDrillResolvedNotify={onDrillCompleted}
        />
      ) : mode === "openings" ? (
        <WorkspacePageShell ariaLabel="Opening Trainer">
          <div className="space-y-4">
            {!focusedSession && (
              <div className="flex items-center justify-between gap-3 pb-3 border-b border-[#23201C]">
                <span className="text-[12.5px] text-[#8E887E]">
                  Explore your opening tree or drill recurring leaks
                </span>
                <div
                  role="group"
                  aria-label="Opening side"
                  className="inline-flex items-center p-0.5 rounded-[5px] bg-[#161513] border border-[#25221E] text-xs shrink-0"
                >
                  {(["white", "black"] as const).map((side) => (
                    <button
                      key={side}
                      type="button"
                      aria-pressed={openingSide === side}
                      onClick={() => setOpeningSide(side)}
                      className={`px-3 py-1 rounded-[4px] transition-colors cursor-pointer ${
                        openingSide === side
                          ? "bg-[#25221D] text-[#EFECE6] font-semibold"
                          : "text-[#8E887E] hover:text-[#D5D0C7]"
                      }`}
                    >
                      {side === "white" ? "As White" : "As Black"}
                    </button>
                  ))}
                </div>
              </div>
            )}

            <RepertoireTreeView
              color={openingSide}
              overviewFilters={overviewFilters}
              initialMovesUci={
                repertoireTarget && repertoireTarget.color === openingSide
                  ? repertoireTarget.movesUci
                  : []
              }
              autoStartDrillMode={autoStartRepertoireMode}
              autoStartDrillNonce={autoStartRepertoireNonce}
              onOpenGameAtPly={onOpenGameAtPly}
              onOpenInAnalyze={onOpenInAnalyze}
              onDrillCompleted={onRepertoireDrillCompleted}
            />
          </div>
        </WorkspacePageShell>
      ) : mode === "guides" ? (
        <StudyView
          isActive
          activePhase={studyPhase}
          activeGuideSlug={studyGuide}
          coachingLevel={coachingLevel}
          coachingLevelBusy={analysisBusy}
          coachDrawerOpen={coachDrawerOpen}
          refreshNonce={studyRefreshNonce}
          onSelectPhase={onSelectStudyPhase}
          onOpenGuide={onOpenStudyGuideInTab}
          onCloseGuide={onCloseStudyGuideInTab}
          onChangeCoachingLevel={onChangeCoachingLevel}
          onDrilldown={onDrilldown}
          onPracticeTheme={onPracticeTheme}
          onAskCoachPosition={onAskCoachStudyPosition}
          onLiveStudyContextChange={onLiveTabStudyCoachChange}
        />
      ) : (
        <AnalysisLabView
          isActive
          seed={labSeed}
          activeBand={activeBand}
          activeBandLabel={activeBandLabel}
          engineName={engineName}
          onLiveLabContextChange={onLiveLabCoachChange}
          onAskCoachLab={onAskCoachStudyPosition}
        />
      )}
    </div>
  );
}
