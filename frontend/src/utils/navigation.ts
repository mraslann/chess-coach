import type { GameDrilldownDescriptor, WorkspaceTab } from "../api/types";

export type OverviewSectionTab =
  | "summary"
  | "openings"
  | "performance"
  | "habits"
  | "coach";

export type StudyPhaseTab =
  | "all"
  | "openings"
  | "tactics"
  | "middlegame"
  | "endgame";

const VALID_SECTIONS = new Set<OverviewSectionTab>([
  "summary",
  "openings",
  "performance",
  "habits",
  "coach",
]);

const VALID_STUDY_PHASES = new Set<StudyPhaseTab>([
  "all",
  "openings",
  "tactics",
  "middlegame",
  "endgame",
]);

const VALID_GUIDE_SLUG_RE = /^[a-z0-9-]{1,96}$/;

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
  gameId: number | null;
  mobileView: "list" | "board";
  drilldown?: GameDrilldownDescriptor | null;
  studyPhase?: StudyPhaseTab;
  studyGuide?: string | null;
}

export const DEFAULT_APP_NAV_STATE: AppNavState = {
  tab: "overview",
  section: "summary",
  gameId: null,
  mobileView: "list",
  drilldown: null,
  studyPhase: "all",
  studyGuide: null,
};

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

export function parseNavStateFromLocation(
  search: string,
  historyState?: unknown
): AppNavState {
  const params = new URLSearchParams(search);
  const rawTab = params.get("tab");
  const rawSection = params.get("section");
  const rawGame = params.get("game");
  const rawView = params.get("view");
  const rawPhase = params.get("phase");
  const rawGuide = params.get("guide");

  const stateObj =
    historyState && typeof historyState === "object"
      ? (historyState as Partial<AppNavState>)
      : null;

  const tab: WorkspaceTab =
    rawTab === "games" || rawTab === "overview" || rawTab === "study"
      ? rawTab
      : stateObj?.tab === "games" ||
          stateObj?.tab === "overview" ||
          stateObj?.tab === "study"
        ? stateObj.tab
        : "overview";

  const section: OverviewSectionTab =
    rawSection && VALID_SECTIONS.has(rawSection as OverviewSectionTab)
      ? (rawSection as OverviewSectionTab)
      : stateObj?.section && VALID_SECTIONS.has(stateObj.section)
        ? stateObj.section
        : "summary";

  let gameId: number | null = null;
  if (rawGame !== null && /^\d+$/.test(rawGame)) {
    const parsed = Number.parseInt(rawGame, 10);
    if (Number.isFinite(parsed) && parsed > 0) {
      gameId = parsed;
    }
  } else if (typeof stateObj?.gameId === "number" && stateObj.gameId > 0) {
    gameId = stateObj.gameId;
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
    (tab === "study" ? parseStudyGuideSlug(stateObj?.studyGuide) : null);

  return {
    tab,
    section,
    gameId,
    mobileView,
    drilldown,
    studyPhase,
    studyGuide,
  };
}

export function buildUrlForNavState(state: AppNavState): string {
  const params = new URLSearchParams();
  if (state.tab === "overview") {
    if (state.section !== "summary") {
      params.set("tab", "overview");
      params.set("section", state.section);
    }
  } else if (state.tab === "study") {
    params.set("tab", "study");
    if (state.studyPhase && state.studyPhase !== "all") {
      params.set("phase", state.studyPhase);
    }
    if (state.studyGuide) {
      params.set("guide", state.studyGuide);
    }
  } else {
    params.set("tab", "games");
    if (state.gameId !== null) {
      params.set("game", String(state.gameId));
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
    a.gameId === b.gameId &&
    a.mobileView === b.mobileView &&
    (a.drilldown?.label ?? null) === (b.drilldown?.label ?? null) &&
    (a.studyPhase ?? "all") === (b.studyPhase ?? "all") &&
    (a.studyGuide ?? null) === (b.studyGuide ?? null)
  );
}
