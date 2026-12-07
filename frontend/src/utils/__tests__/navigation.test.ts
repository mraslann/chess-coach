import { describe, expect, it } from "vitest";
import type { GameDrilldownDescriptor } from "../../api/types";
import {
  buildUrlForNavState,
  isSameNavLocation,
  parseNavStateFromLocation,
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
      "?tab=weird&section=unknown&game=abc&view=nope"
    );
    expect(parsed.tab).toBe("overview");
    expect(parsed.section).toBe("summary");
    expect(parsed.gameId).toBeNull();
    expect(parsed.mobileView).toBe("list");
  });
});
