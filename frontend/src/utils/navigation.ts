import type {
  GameDrilldownDescriptor,
  TrainingCategoryFilter,
  WorkspaceTab,
} from "../api/types";

export type OverviewSectionTab =
  | "summary"
  | "openings"
  | "performance"
  | "habits"
  | "coach";

export type PracticeModeTab = "drills" | "openings" | "guides" | "board";

export type StudyPhaseTab =
  | "all"
  | "openings"
  | "tactics"
  | "middlegame"
  | "endgame";

export type TrainModeTab = "drills" | "lab";

const VALID_SECTIONS = new Set<OverviewSectionTab>([
  "summary",
  "openings",
  "performance",
  "habits",
  "coach",
]);

const VALID_PRACTICE_MODES = new Set<PracticeModeTab>([
  "drills",
  "openings",
  "guides",
  "board",
]);

const VALID_STUDY_PHASES = new Set<StudyPhaseTab>([
  "all",
  "openings",
  "tactics",
  "middlegame",
  "endgame",
]);

const VALID_GUIDE_SLUG_RE = /^[a-z0-9-]{1,96}$/;
const VALID_TRAIN_THEME_RE = /^[a-zA-Z0-9_:-]{2,96}$/;
const VALID_TRAIN_CATEGORIES = new Set<TrainingCategoryFilter>([
  "all",
  "tactics",
  "strategic",
  "endgames",
  "openings",
]);

export function studyPhaseToApiCategory(
  phase: StudyPhaseTab
): "all" | "openings" | "tactics_checkmates" | "middlegame" | "endgame" {
  if (phase === "tactics") return "tactics_checkmates";
  return phase;
}

export function apiCategoryToStudyPhase(category: string): StudyPhaseTab {
  if (category === "tactics_checkmates" || category === "tactics") {
    return "tactics";
  }
  if (
    category === "openings" ||
    category === "opening" ||
    category === "middlegame" ||
    category === "endgame"
  ) {
    return category === "opening" ? "openings" : category;
  }
  return "all";
}

export interface AppNavState {
  tab: WorkspaceTab;
  section: OverviewSectionTab;
  practiceMode?: PracticeModeTab;
  gameId: number | null;
  gamePly?: number | null;
  mobileView: "list" | "board";
  drilldown?: GameDrilldownDescriptor | null;
  studyPhase?: StudyPhaseTab;
  studyGuide?: string | null;
  trainMode?: TrainModeTab;
  trainCategory?: TrainingCategoryFilter;
  trainTheme?: string | null;
}

export const DEFAULT_APP_NAV_STATE: AppNavState = {
  tab: "coach",
  section: "summary",
  practiceMode: "drills",
  gameId: null,
  gamePly: null,
  mobileView: "list",
  drilldown: null,
  studyPhase: "all",
  studyGuide: null,
  trainMode: "drills",
  trainCategory: "all",
  trainTheme: null,
};

function parsePracticeMode(
  raw: string | null | undefined
): PracticeModeTab | null {
  if (!raw) return null;
  const cleaned = raw.trim().toLowerCase() as PracticeModeTab;
  return VALID_PRACTICE_MODES.has(cleaned) ? cleaned : null;
}

function parseStudyPhase(raw: string | null | undefined): StudyPhaseTab | null {
  if (!raw) return null;
  const cleaned = raw.trim().toLowerCase();
  if (cleaned === "tactics_checkmates") return "tactics";
  if (VALID_STUDY_PHASES.has(cleaned as StudyPhaseTab)) {
    return cleaned as StudyPhaseTab;
  }
  return null;
}

function parseStudyGuideSlug(raw: string | null | undefined): string | null {
  if (!raw) return null;
  const cleaned = raw.trim().toLowerCase();
  return VALID_GUIDE_SLUG_RE.test(cleaned) ? cleaned : null;
}

function parseTrainCategory(
  raw: string | null | undefined
): TrainingCategoryFilter | null {
  if (!raw) return null;
  const cleaned = raw.trim().toLowerCase() as TrainingCategoryFilter;
  return VALID_TRAIN_CATEGORIES.has(cleaned) ? cleaned : null;
}

function parseTrainTheme(raw: string | null | undefined): string | null {
  if (!raw) return null;
  const cleaned = raw.trim();
  return VALID_TRAIN_THEME_RE.test(cleaned) ? cleaned : null;
}

function normalizeTabAndPracticeMode(
  rawTab: string | null,
  rawSection: string | null,
  rawMode: string | null,
  rawTrainMode: string | null,
  stateObj: Partial<AppNavState> | null
): { tab: WorkspaceTab; practiceMode: PracticeModeTab } {
  const explicitMode = parsePracticeMode(rawMode);

  // Canonical 4-tab values: Coach | Practice | Games | Insights
  if (rawTab === "coach" || rawTab === "today") {
    return { tab: "coach", practiceMode: explicitMode ?? "drills" };
  }
  if (rawTab === "games") {
    return { tab: "games", practiceMode: explicitMode ?? "drills" };
  }
  if (rawTab === "insights") {
    if (rawSection === "coach") {
      return { tab: "coach", practiceMode: "drills" };
    }
    return { tab: "insights", practiceMode: explicitMode ?? "drills" };
  }
  if (rawTab === "practice") {
    return {
      tab: "practice",
      practiceMode:
        explicitMode ?? parsePracticeMode(stateObj?.practiceMode) ?? "drills",
    };
  }

  // Backward-compatible legacy query parameters
  if (rawTab === "overview") {
    if (rawSection === "coach") {
      return { tab: "coach", practiceMode: "drills" };
    }
    return { tab: "insights", practiceMode: "drills" };
  }
  if (rawTab === "train") {
    return {
      tab: "practice",
      practiceMode: rawTrainMode === "lab" ? "board" : "drills",
    };
  }
  if (rawTab === "study") {
    return { tab: "practice", practiceMode: "guides" };
  }
  if (rawTab === "analyze") {
    return { tab: "practice", practiceMode: "board" };
  }

  // Fallback to history.state if valid, else default to `coach`
  const stateTab = stateObj?.tab as string | undefined;
  if (stateTab === "today") {
    return { tab: "coach", practiceMode: "drills" };
  }
  if (
    stateTab === "coach" ||
    stateTab === "games" ||
    stateTab === "practice" ||
    stateTab === "insights"
  ) {
    return {
      tab: stateTab,
      practiceMode: parsePracticeMode(stateObj?.practiceMode) ?? "drills",
    };
  }
  if (stateTab === "overview") {
    return { tab: "insights", practiceMode: "drills" };
  }
  if (stateTab === "study") {
    return { tab: "practice", practiceMode: "guides" };
  }
  if (stateTab === "analyze") {
    return { tab: "practice", practiceMode: "board" };
  }
  if (stateTab === "train") {
    return {
      tab: "practice",
      practiceMode: stateObj?.trainMode === "lab" ? "board" : "drills",
    };
  }

  return { tab: "coach", practiceMode: "drills" };
}

export function parseNavStateFromLocation(
  search: string,
  historyState?: unknown
): AppNavState {
  const params = new URLSearchParams(search);
  const rawTab = params.get("tab");
  const rawSection = params.get("section");
  const rawMode = params.get("mode");
  const rawGame = params.get("game");
  const rawPly = params.get("ply");
  const rawView = params.get("view");
  const rawPhase = params.get("phase");
  const rawGuide = params.get("guide");
  const rawTrainMode = params.get("trainMode");
  const rawCategory = params.get("category");
  const rawTheme = params.get("theme");

  const stateObj =
    historyState && typeof historyState === "object"
      ? (historyState as Partial<AppNavState>)
      : null;

  const { tab, practiceMode } = normalizeTabAndPracticeMode(
    rawTab,
    rawSection,
    rawMode,
    rawTrainMode,
    stateObj
  );

  const rawResolvedSection: OverviewSectionTab =
    rawSection && VALID_SECTIONS.has(rawSection as OverviewSectionTab)
      ? (rawSection as OverviewSectionTab)
      : stateObj?.section && VALID_SECTIONS.has(stateObj.section)
        ? stateObj.section
        : "summary";
  const section: OverviewSectionTab =
    rawResolvedSection === "coach" ? "summary" : rawResolvedSection;

  let gameId: number | null = null;
  if (rawGame !== null && /^\d+$/.test(rawGame)) {
    const parsed = Number.parseInt(rawGame, 10);
    if (Number.isFinite(parsed) && parsed > 0) {
      gameId = parsed;
    }
  } else if (typeof stateObj?.gameId === "number" && stateObj.gameId > 0) {
    gameId = stateObj.gameId;
  }

  let gamePly: number | null = null;
  if (rawPly !== null && /^\d+$/.test(rawPly)) {
    const parsed = Number.parseInt(rawPly, 10);
    if (Number.isFinite(parsed) && parsed >= 0) {
      gamePly = parsed;
    }
  } else if (
    tab === "games" &&
    typeof stateObj?.gamePly === "number" &&
    stateObj.gamePly >= 0
  ) {
    gamePly = stateObj.gamePly;
  }

  const mobileView: "list" | "board" =
    rawView === "board"
      ? "board"
      : rawView === "list"
        ? "list"
        : stateObj?.mobileView === "board"
          ? "board"
          : "list";

  const drilldown =
    tab === "games" && stateObj && "drilldown" in stateObj
      ? (stateObj.drilldown ?? null)
      : null;

  const studyPhase: StudyPhaseTab =
    parseStudyPhase(rawPhase) ??
    parseStudyPhase(stateObj?.studyPhase) ??
    "all";

  const studyGuide: string | null =
    parseStudyGuideSlug(rawGuide) ??
    (tab === "practice" && practiceMode === "guides"
      ? parseStudyGuideSlug(stateObj?.studyGuide)
      : null);

  const trainMode: TrainModeTab = practiceMode === "board" ? "lab" : "drills";

  const trainCategory: TrainingCategoryFilter =
    parseTrainCategory(rawCategory) ??
    (tab === "practice" && practiceMode === "drills"
      ? parseTrainCategory(stateObj?.trainCategory)
      : null) ??
    "all";

  const trainTheme: string | null =
    parseTrainTheme(rawTheme) ??
    (tab === "practice" && practiceMode === "drills"
      ? parseTrainTheme(stateObj?.trainTheme)
      : null);

  return {
    tab,
    section,
    practiceMode,
    gameId,
    gamePly,
    mobileView,
    drilldown,
    studyPhase,
    studyGuide,
    trainMode,
    trainCategory,
    trainTheme,
  };
}

export function buildUrlForNavState(state: AppNavState): string {
  const params = new URLSearchParams();
  if (state.tab === "coach") {
    return "/";
  }
  if (state.tab === "insights") {
    params.set("tab", "insights");
    if (state.section !== "summary" && state.section !== "coach") {
      params.set("section", state.section);
    }
  } else if (state.tab === "practice") {
    params.set("tab", "practice");
    const mode = state.practiceMode ?? "drills";
    if (mode !== "drills") {
      params.set("mode", mode);
    }
    if (mode === "drills") {
      if (state.trainCategory && state.trainCategory !== "all") {
        params.set("category", state.trainCategory);
      }
      if (state.trainTheme) {
        params.set("theme", state.trainTheme);
      }
    } else if (mode === "guides") {
      if (state.studyPhase && state.studyPhase !== "all") {
        params.set("phase", state.studyPhase);
      }
      if (state.studyGuide) {
        params.set("guide", state.studyGuide);
      }
    }
  } else {
    params.set("tab", "games");
    if (state.gameId !== null) {
      params.set("game", String(state.gameId));
    }
    if (typeof state.gamePly === "number" && state.gamePly >= 0) {
      params.set("ply", String(state.gamePly));
    }
    if (state.mobileView === "board") {
      params.set("view", "board");
    }
  }
  const qs = params.toString();
  return qs ? `/?${qs}` : "/";
}

export function isSameNavLocation(a: AppNavState, b: AppNavState): boolean {
  return (
    a.tab === b.tab &&
    a.section === b.section &&
    (a.practiceMode ?? "drills") === (b.practiceMode ?? "drills") &&
    a.gameId === b.gameId &&
    (a.gamePly ?? null) === (b.gamePly ?? null) &&
    a.mobileView === b.mobileView &&
    (a.drilldown?.label ?? null) === (b.drilldown?.label ?? null) &&
    (a.studyPhase ?? "all") === (b.studyPhase ?? "all") &&
    (a.studyGuide ?? null) === (b.studyGuide ?? null) &&
    (a.trainMode ?? "drills") === (b.trainMode ?? "drills") &&
    (a.trainCategory ?? "all") === (b.trainCategory ?? "all") &&
    (a.trainTheme ?? null) === (b.trainTheme ?? null)
  );
}
