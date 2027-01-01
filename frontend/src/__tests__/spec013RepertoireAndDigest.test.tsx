import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  getRepertoireTree,
  getUserPreferences,
  getWeeklyDigest,
  sendTestWeeklyDigest,
  triggerAutoSync,
  updateUserPreferences,
} from "../api/client";
import type { OpeningRepertoire } from "../api/types";
import { OpeningsSection } from "../components/overview/OpeningsSection";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const EMPTY_OPENINGS: OpeningRepertoire = {
  white: [],
  black: [],
};

describe("Spec 013 OpeningsSection", () => {
  it("renders side switcher and Open Opening Trainer CTA cleanly", () => {
    const html = renderToStaticMarkup(
      createElement(OpeningsSection, {
        openings: EMPTY_OPENINGS,
        colorFilter: "both",
        onDrilldown: () => {},
        onOpenOpeningTrainer: () => {},
      })
    );
    expect(html).toContain("Open Opening Trainer");
    expect(html).toContain("As White");
    expect(html).toContain("As Black");
  });
});

describe("Spec 013 API client requests", () => {
  it("calls repertoire-tree, auto-sync, weekly-digest, preferences, and send-test endpoints", async () => {
    const calls: { url: string; method: string }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? "GET";
        calls.push({ url, method });
        return new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      })
    );

    await getRepertoireTree({
      color: "white",
      moves_uci: ["e2e4", "e7e5"],
      platform: "lichess",
      time_class: "blitz",
      rated: "rated_only",
      recency: "last_90_days",
    });
    await triggerAutoSync();
    await getWeeklyDigest();
    await getUserPreferences();
    await updateUserPreferences({
      auto_sync_enabled: true,
      weekly_digest_enabled: true,
      weekly_digest_day: 0,
    });
    await sendTestWeeklyDigest();

    expect(calls[0].method).toBe("GET");
    expect(calls[0].url).toContain("/api/overview/repertoire-tree?");
    expect(calls[0].url).toContain("color=white");
    expect(calls[0].url).toContain("moves_uci=e2e4%2Ce7e5");
    expect(calls[0].url).toContain("platform=lichess");
    expect(calls[0].url).toContain("recency=last_90_days");

    expect(calls[1]).toEqual({ url: "/api/accounts/auto-sync", method: "POST" });
    expect(calls[2]).toEqual({ url: "/api/overview/weekly-digest", method: "GET" });
    expect(calls[3]).toEqual({ url: "/api/account/preferences", method: "GET" });
    expect(calls[4]).toEqual({ url: "/api/account/preferences", method: "PATCH" });
    expect(calls[5]).toEqual({
      url: "/api/account/weekly-digest/send-test",
      method: "POST",
    });
  });
});
