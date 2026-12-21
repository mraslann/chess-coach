import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  connectLichess,
  deleteUploadedGame,
  getGames,
  getOverview,
  getOverviewHabits,
  importPgn,
} from "../api/client";
import {
  DEFAULT_OVERVIEW_FILTERS,
  EMPTY_GAME_FILTERS,
  type GameListItem,
  type LinkedAccountSummary,
} from "../api/types";
import { GameRail } from "../components/GameRail";
import { OnboardingView } from "../components/OnboardingView";
import { safeExternalGameHref, safeLichessHref } from "../utils/safeUrl";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const SAMPLE_ACCOUNT: LinkedAccountSummary = {
  id: 1,
  platform: "chesscom",
  normalized_username: "raslaan",
  display_username: "Raslaan",
  platform_profile_url: "https://www.chess.com/member/raslaan",
  last_synced_at: "2026-12-20T12:00:00Z",
  games_count: 10,
  active_sync: false,
  latest_sync_run: null,
};

function makeGame(overrides: Partial<GameListItem>): GameListItem {
  return {
    id: 1,
    platform: "chesscom",
    external_game_id: "g1",
    external_url: "https://www.chess.com/game/live/1",
    played_at: "2026-12-20T10:00:00Z",
    time_class: "blitz",
    time_control: "180+2",
    rated: true,
    rules: "chess",
    initial_fen: null,
    player_color: "white",
    white_username: "Raslaan",
    white_rating: 1450,
    black_username: "Opp",
    black_rating: 1440,
    opponent_username: "Opp",
    opponent_rating: 1440,
    player_rating: 1450,
    player_result: "win",
    termination: "win",
    eco_code: "C50",
    opening_name: "Italian Game",
    ply_count: 40,
    move_count: 20,
    analysis_status: "pending",
    ...overrides,
  };
}

describe("Spec 012 multi-source URL guards", () => {
  it("accepts valid HTTPS Chess.com and Lichess URLs and blocks unsafe schemes/hosts", () => {
    expect(safeLichessHref("https://lichess.org/abcd1234")).toBe(
      "https://lichess.org/abcd1234"
    );
    expect(safeExternalGameHref("https://lichess.org/@/Alice")).toBe(
      "https://lichess.org/@/Alice"
    );
    expect(safeExternalGameHref("https://www.chess.com/game/live/123")).toBe(
      "https://www.chess.com/game/live/123"
    );
    expect(safeExternalGameHref("http://lichess.org/abcd1234")).toBeNull();
    expect(safeExternalGameHref("https://evil.lichess.org/abcd1234")).toBeNull();
    expect(safeExternalGameHref("javascript:alert(1)")).toBeNull();
    expect(safeExternalGameHref("https://user:pass@lichess.org/abcd")).toBeNull();
    expect(safeExternalGameHref("")).toBeNull();
  });
});

describe("Spec 012 Onboarding & GameRail rendering", () => {
  it("renders Chess.com and Lichess onboarding tabs without PGN onboarding", () => {
    const html = renderToStaticMarkup(
      createElement(OnboardingView, {
        userAgentConfigured: true,
        onConnect: async () => {},
      })
    );
    expect(html).toContain("Chess.com");
    expect(html).toContain("Lichess");
    expect(html).not.toContain("Upload PGN or OTB games");
  });

  it("renders subtle Lichess and PGN source tags and upload trigger in GameRail", () => {
    const games: GameListItem[] = [
      makeGame({ id: 1, platform: "chesscom", opponent_username: "CCOpp" }),
      makeGame({
        id: 2,
        platform: "lichess",
        external_url: "https://lichess.org/abc12345",
        opponent_username: "LiOpp",
      }),
      makeGame({
        id: 3,
        platform: "pgn",
        external_url: "",
        rated: false,
        opponent_username: "OTBOpp",
      }),
    ];
    const html = renderToStaticMarkup(
      createElement(GameRail, {
        account: SAMPLE_ACCOUNT,
        games,
        selectedGameId: 1,
        onSelectGame: () => {},
        filters: EMPTY_GAME_FILTERS,
        activeDrilldown: null,
        onClearDrilldown: () => {},
        onFiltersChange: () => {},
        onResetFilters: () => {},
        activeFilterCount: 0,
        total: 3,
        page: 1,
        pageSize: 25,
        totalPages: 1,
        loading: false,
        refreshing: false,
        error: null,
        isSyncing: false,
        onPageChange: () => {},
        onRetryLoad: () => {},
        onSyncNow: () => {},
        onOpenUploadPgn: () => {},
      })
    );
    expect(html).toContain("Upload PGN games");
    expect(html).toContain("Lichess");
    expect(html).toContain("PGN");
  });
});

describe("Spec 012 API client requests", () => {
  it("calls Lichess connect, PGN import/delete, and passes platform filter params", async () => {
    const calls: { url: string; method: string }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? "GET";
        calls.push({ url, method });
        if (method === "DELETE") {
          return new Response(null, { status: 204 });
        }
        return new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      })
    );

    await connectLichess("DrNykterstein");
    await importPgn({
      pgn: "1. e4 e5 1-0",
      player_side_mode: "white",
      default_time_class: "rapid",
      rated: false,
    });
    await deleteUploadedGame(42);
    await getGames({
      filters: { ...EMPTY_GAME_FILTERS, platform: "lichess" },
      page: 1,
    });
    await getOverview({ ...DEFAULT_OVERVIEW_FILTERS, platform: "lichess" });
    await getOverviewHabits({ ...DEFAULT_OVERVIEW_FILTERS, platform: "pgn" });

    expect(calls[0]).toEqual({ url: "/api/accounts/lichess", method: "POST" });
    expect(calls[1]).toEqual({ url: "/api/games/import-pgn", method: "POST" });
    expect(calls[2]).toEqual({ url: "/api/games/42", method: "DELETE" });
    expect(calls[3].url).toContain("platform=lichess");
    expect(calls[4].url).toContain("platform=lichess");
    expect(calls[5].url).toContain("platform=pgn");
  });
});
