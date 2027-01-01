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

describe("browser history navigation helpers (4-tab IA + legacy redirects)", () => {
  it("defaults root URL cleanly to Coach home", () => {
    const parsed = parseNavStateFromLocation("");
    expect(parsed).toEqual({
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
    });
    expect(buildUrlForNavState(parsed)).toBe("/");
    expect(parseNavStateFromLocation("?tab=today").tab).toBe("coach");
  });

  it("round-trips Coach and Insights section tabs and maps legacy ?tab=overview cleanly", () => {
    const coachState: AppNavState = {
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
    const coachUrl = buildUrlForNavState(coachState);
    expect(coachUrl).toBe("/");
    expect(parseNavStateFromLocation(coachUrl.slice(1))).toEqual(coachState);

    // Legacy ?tab=overview&section=coach and ?tab=insights&section=coach map to top-level Coach tab
    expect(parseNavStateFromLocation("?tab=overview&section=coach").tab).toBe(
      "coach"
    );
    expect(parseNavStateFromLocation("?tab=insights&section=coach").tab).toBe(
      "coach"
    );

    // Insights section round-trip + legacy ?tab=overview&section=habits
    const insightsState: AppNavState = {
      ...coachState,
      tab: "insights",
      section: "habits",
    };
    const insightsUrl = buildUrlForNavState(insightsState);
    expect(insightsUrl).toBe("/?tab=insights&section=habits");
    expect(parseNavStateFromLocation(insightsUrl.slice(1))).toEqual(
      insightsState
    );

    const legacy = parseNavStateFromLocation("?tab=overview&section=habits");
    expect(legacy.tab).toBe("insights");
    expect(legacy.section).toBe("habits");
  });

  it("round-trips Games tab, selected game, ply, mobile board view, and drilldown state", () => {
    const mockDrilldown = {
      label: "33 Réti Opening games as Black",
      expected_count: 33,
    } as GameDrilldownDescriptor;
    const state: AppNavState = {
      tab: "games",
      section: "openings",
      practiceMode: "drills",
      gameId: 5441,
      gamePly: 19,
      mobileView: "board",
      drilldown: mockDrilldown,
    };
    const url = buildUrlForNavState(state);
    expect(url).toBe("/?tab=games&game=5441&ply=19&view=board");
    const parsed = parseNavStateFromLocation(url.slice(1), state);
    expect(parsed.tab).toBe("games");
    expect(parsed.gameId).toBe(5441);
    expect(parsed.gamePly).toBe(19);
    expect(parsed.mobileView).toBe("board");
    expect(parsed.drilldown?.label).toBe("33 Réti Opening games as Black");
    expect(isSameNavLocation(state, parsed)).toBe(true);
  });

  it("maps legacy Study, Train, and Analyze URLs cleanly into Practice modes", () => {
    const studyParsed = parseNavStateFromLocation(
      "?tab=study&phase=tactics&guide=back-rank-mate"
    );
    expect(studyParsed.tab).toBe("practice");
    expect(studyParsed.practiceMode).toBe("guides");
    expect(studyParsed.studyPhase).toBe("tactics");
    expect(studyParsed.studyGuide).toBe("back-rank-mate");
    expect(buildUrlForNavState(studyParsed)).toBe(
      "/?tab=practice&mode=guides&phase=tactics&guide=back-rank-mate"
    );

    const trainParsed = parseNavStateFromLocation(
      "?tab=train&theme=hung_piece"
    );
    expect(trainParsed.tab).toBe("practice");
    expect(trainParsed.practiceMode).toBe("drills");
    expect(trainParsed.trainTheme).toBe("hung_piece");
    expect(buildUrlForNavState(trainParsed)).toBe(
      "/?tab=practice&theme=hung_piece"
    );

    const analyzeParsed = parseNavStateFromLocation("?tab=analyze");
    expect(analyzeParsed.tab).toBe("practice");
    expect(analyzeParsed.practiceMode).toBe("board");
    expect(buildUrlForNavState(analyzeParsed)).toBe(
      "/?tab=practice&mode=board"
    );

    const openingsParsed = parseNavStateFromLocation(
      "?tab=practice&mode=openings"
    );
    expect(openingsParsed.tab).toBe("practice");
    expect(openingsParsed.practiceMode).toBe("openings");
    expect(buildUrlForNavState(openingsParsed)).toBe(
      "/?tab=practice&mode=openings"
    );
  });

  it("ignores invalid query parameters gracefully", () => {
    const parsed = parseNavStateFromLocation(
      "?tab=weird&section=unknown&game=abc&view=nope&phase=bogus&guide=INVALID!!&category=bogus&theme=bad!!&ply=-5"
    );
    expect(parsed.tab).toBe("coach");
    expect(parsed.section).toBe("summary");
    expect(parsed.practiceMode).toBe("drills");
    expect(parsed.gameId).toBeNull();
    expect(parsed.gamePly).toBeNull();
    expect(parsed.mobileView).toBe("list");
    expect(parsed.studyPhase).toBe("all");
    expect(parsed.studyGuide).toBeNull();
    expect(parsed.trainCategory).toBe("all");
    expect(parsed.trainTheme).toBeNull();

    expect(studyPhaseToApiCategory("tactics")).toBe("tactics_checkmates");
    expect(apiCategoryToStudyPhase("tactics_checkmates")).toBe("tactics");
    expect(studyPhaseToApiCategory("all")).toBe("all");
  });
});
