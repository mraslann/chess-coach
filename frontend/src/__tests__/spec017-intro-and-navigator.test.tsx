import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { getCoachNextSteps } from "../api/client";
import { AppIntroModal } from "../components/AppIntroModal";
import { OnboardingView } from "../components/OnboardingView";
import { TopStudioBar } from "../components/TopStudioBar";

afterEach(() => {
  vi.unstubAllGlobals();
});

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Spec 017 — Newcomer App Intro & Trend-Driven Coach Navigation", () => {
  it("renders a quiet workspace overview on OnboardingView for newcomers", () => {
    const html = renderToStaticMarkup(
      createElement(OnboardingView, {
        userAgentConfigured: true,
        onConnect: async () => {},
      })
    );
    expect(html).toContain("Inside your study workspace");
    expect(html).toContain("Repertoire Tree");
    expect(html).toContain("7-piece Syzygy tablebases");
  });

  it("wires getCoachNextSteps with active overview slice filters", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(
      jsonResponse({
        summary_line: "Based on your last 30 games, here's where to focus next.",
        steps: [
          {
            id: "train-hung_piece",
            category: "train",
            title: "Drill Hanging Pieces from your games",
            reason: "You have 4 due drills.",
            metric_badge: "4 due",
            action: {
              kind: "train_theme",
              label: "Open Train · Hanging Pieces",
              theme_key: "hung_piece",
            },
          },
        ],
      })
    );
    vi.stubGlobal("fetch", fetchMock);

    const res = await getCoachNextSteps({
      platform: "all",
      time_class: "rapid",
      color: "white",
      rated: "rated_only",
      window: "last_30_games",
      rating_time_class: null,
    });
    expect(res.steps).toHaveLength(1);
    expect(res.steps[0].action.kind).toBe("train_theme");
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/overview/next-steps?"),
      expect.anything()
    );
  });

  it("keeps TopStudioBar rendering cleanly when onOpenAppGuide is provided", () => {
    const html = renderToStaticMarkup(
      createElement(TopStudioBar, {
        account: {
          id: 1,
          platform: "chesscom",
          normalized_username: "demo",
          display_username: "Demo",
          platform_profile_url: null,
          last_synced_at: null,
          games_count: 10,
          active_sync: false,
          latest_sync_run: null,
        },
        activeTab: "overview",
        onSelectTab: () => {},
        latestSync: null,
        health: null,
        healthError: null,
        userAgentConfigured: true,
        railOpen: false,
        analysisStatus: null,
        analysisBusy: false,
        analysisError: null,
        onBrandClick: () => {},
        onToggleRail: () => {},
        onTriggerSync: async () => {},
        onRequestUnlink: () => {},
        onUpdateAnalysisSettings: async () => {},
        onEnqueueBatchAnalysis: async () => {},
        onOpenAppGuide: () => {},
      })
    );
    expect(html).toContain("Demo");
    expect(html).toContain('data-tour-target="tab-overview"');
    expect(html).toContain('data-tour-target="tab-games"');
    expect(html).toContain('data-tour-target="tab-study"');
    expect(html).toContain('data-tour-target="tab-train"');
    expect(html).toContain('data-tour-target="tab-analyze"');

    const tourHtml = renderToStaticMarkup(
      createElement(AppIntroModal, { open: true, onClose: () => {} })
    );
    expect(tourHtml).toContain("Step 1 of 6");
    expect(tourHtml).toContain("Overview");
  });
});
