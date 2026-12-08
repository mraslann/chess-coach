import type { GameDrilldownDescriptor, WorkspaceTab } from "../api/types";

export type OverviewSectionTab =
  | "summary"
  | "openings"
  | "performance"
  | "habits"
  | "coach";

const VALID_SECTIONS = new Set<OverviewSectionTab>([
  "summary",
  "openings",
  "performance",
  "habits",
  "coach",
]);

export interface AppNavState {
  tab: WorkspaceTab;
  section: OverviewSectionTab;
  gameId: number | null;
  mobileView: "list" | "board";
  drilldown?: GameDrilldownDescriptor | null;
}

export const DEFAULT_APP_NAV_STATE: AppNavState = {
  tab: "overview",
  section: "summary",
  gameId: null,
  mobileView: "list",
  drilldown: null,
};

export function parseNavStateFromLocation(
  search: string,
  historyState?: unknown
): AppNavState {
  const params = new URLSearchParams(search);
  const rawTab = params.get("tab");
  const rawSection = params.get("section");
  const rawGame = params.get("game");
  const rawView = params.get("view");

  const stateObj =
    historyState && typeof historyState === "object"
      ? (historyState as Partial<AppNavState>)
      : null;

  const tab: WorkspaceTab =
    rawTab === "games" || rawTab === "overview"
      ? rawTab
      : stateObj?.tab === "games" || stateObj?.tab === "overview"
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

  return {
    tab,
    section,
    gameId,
    mobileView,
    drilldown,
  };
}

export function buildUrlForNavState(state: AppNavState): string {
  const params = new URLSearchParams();
  if (state.tab === "overview") {
    if (state.section !== "summary") {
      params.set("tab", "overview");
      params.set("section", state.section);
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
    (a.drilldown?.label ?? null) === (b.drilldown?.label ?? null)
  );
}
