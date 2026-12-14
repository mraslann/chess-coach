import { describe, expect, it } from "vitest";
import type { GameDrilldownDescriptor } from "../../api/types";
import {
  apiCategoryToStudyPhase,
  buildUrlForNavState,
  isSameNavLocation,
  parseNavStateFromLocation,
  studyPhaseToApiCategory,
  type AppNavState,
} from "../navigation";

describe("browser history navigation helpers", () => {
  it("defaults root URL cleanly to Overview Summary", () => {
    const parsed = parseNavStateFromLocation("");
    expect(parsed).toEqual({
      tab: "overview",
      section: "summary",
      gameId: null,
      mobileView: "list",
      drilldown: null,
      studyPhase: "all",
      studyGuide: null,
    });
    expect(buildUrlForNavState(parsed)).toBe("/");
  });

  it("round-trips Overview section tabs cleanly", () => {
    const state: AppNavState = {
      tab: "overview",
      section: "coach",
      gameId: null,
      mobileView: "list",
      drilldown: null,
      studyPhase: "all",
      studyGuide: null,
    };
    const url = buildUrlForNavState(state);
    expect(url).toBe("/?tab=overview&section=coach");
    expect(parseNavStateFromLocation(url.slice(1))).toEqual(state);
  });

  it("round-trips Games tab, selected game, mobile board view, and drilldown state", () => {
    const mockDrilldown = {
      label: "33 Réti Opening games as Black",
      expected_count: 33,
    } as GameDrilldownDescriptor;
    const state: AppNavState = {
      tab: "games",
      section: "openings",
      gameId: 5441,
      mobileView: "board",
      drilldown: mockDrilldown,
    };
    const url = buildUrlForNavState(state);
    expect(url).toBe("/?tab=games&game=5441&view=board");
    const parsed = parseNavStateFromLocation(url.slice(1), state);
    expect(parsed.tab).toBe("games");
    expect(parsed.gameId).toBe(5441);
    expect(parsed.mobileView).toBe("board");
    expect(parsed.drilldown?.label).toBe("33 Réti Opening games as Black");
    expect(isSameNavLocation(state, parsed)).toBe(true);
  });

  it("ignores invalid query parameters gracefully", () => {
    const parsed = parseNavStateFromLocation(
      "?tab=weird&section=unknown&game=abc&view=nope&phase=bogus&guide=INVALID!!"
    );
    expect(parsed.tab).toBe("overview");
    expect(parsed.section).toBe("summary");
    expect(parsed.gameId).toBeNull();
    expect(parsed.mobileView).toBe("list");
    expect(parsed.studyPhase).toBe("all");
    expect(parsed.studyGuide).toBeNull();
  });

  it("round-trips Study tab, phase=tactics <-> tactics_checkmates, and guide slugs", () => {
    const state: AppNavState = {
      tab: "study",
      section: "summary",
      gameId: null,
      mobileView: "list",
      drilldown: null,
      studyPhase: "tactics",
      studyGuide: "back-rank-mate",
    };
    const url = buildUrlForNavState(state);
    expect(url).toBe("/?tab=study&phase=tactics&guide=back-rank-mate");
    const parsed = parseNavStateFromLocation(url.slice(1));
    expect(parsed).toEqual(state);
    expect(isSameNavLocation(state, parsed)).toBe(true);

    expect(studyPhaseToApiCategory("tactics")).toBe("tactics_checkmates");
    expect(apiCategoryToStudyPhase("tactics_checkmates")).toBe("tactics");
    expect(studyPhaseToApiCategory("all")).toBe("all");
  });

  it("supports ?tab=study&guide=<slug> cleanly when phase is omitted (P2-2)", () => {
    const parsed = parseNavStateFromLocation("?tab=study&guide=endgame-rook");
    expect(parsed.tab).toBe("study");
    expect(parsed.studyPhase).toBe("all");
    expect(parsed.studyGuide).toBe("endgame-rook");
    expect(buildUrlForNavState(parsed)).toBe("/?tab=study&guide=endgame-rook");
  });
});
