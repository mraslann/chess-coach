import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { TrainingImpactResponse, TrainingSummary } from "../../../api/types";
import { DailyGoalStrip } from "../DailyGoalStrip";
import { VerifiedImpactSection } from "../VerifiedImpactSection";

function makeSummary(overrides: Partial<TrainingSummary> = {}): TrainingSummary {
  return {
    due_count: 3732,
    total_due_count: 3732,
    review_due_count: 42,
    new_count: 3690,
    learning_count: 10,
    review_count: 32,
    mastered_count: 18,
    practiced_today_count: 0,
    daily_goal: 10,
    daily_goal_target: 10,
    practiced_today_drill_ids: [],
    clean_solve_rate_pct: 72.5,
    ...overrides,
  };
}

describe("Pre-beta Fix 1: Honest impact labels & neutral early-trend styling", () => {
  it("uses neutral heading and neutral styling for Early trend and Early dip, never contradicting confidence", () => {
    const impactData: TrainingImpactResponse = {
      min_games_required: 10,
      analyzed_games_total: 122,
      practiced_themes_count: 3,
      mastered_drills_total: 4,
      themes: [
        {
          theme_key: "hung_piece",
          label: "Undefended piece",
          category: "tactics",
          metric_kind: "motif_game_rate_pct",
          higher_is_better: false,
          drills_total: 100,
          drills_practiced: 3,
          drills_mastered: 0,
          attempts_total: 3,
          clean_solve_rate_pct: 66.7,
          first_practiced_at: "2026-12-15T00:00:00Z",
          n_before: 100,
          n_after: 22,
          before_value: 58.0,
          after_value: 54.5,
          delta: -3.5,
          status: "ok",
          confidence: "low",
          verdict: "early_trend",
          verdict_label: "Early trend",
          status_note: "58.0% (n=100) → 54.5% (n=22, -3.5%) since Dec 15.",
          study_guide_slug: null,
          drilldown: null,
        },
        {
          theme_key: "quiet_positional",
          label: "Quiet positional leaks",
          category: "strategic",
          metric_kind: "motif_game_rate_pct",
          higher_is_better: false,
          drills_total: 50,
          drills_practiced: 1,
          drills_mastered: 0,
          attempts_total: 1,
          clean_solve_rate_pct: 0.0,
          first_practiced_at: "2026-12-15T00:00:00Z",
          n_before: 100,
          n_after: 22,
          before_value: 93.0,
          after_value: 95.5,
          delta: 2.5,
          status: "ok",
          confidence: "low",
          verdict: "early_dip",
          verdict_label: "Early dip",
          status_note: "93.0% (n=100) → 95.5% (n=22, +2.5%) since Dec 15.",
          study_guide_slug: null,
          drilldown: null,
        },
        // Stale cached payload holding old 'Verified improvement' despite only 3 attempts
        {
          theme_key: "fork",
          label: "Missed fork",
          category: "tactics",
          metric_kind: "motif_game_rate_pct",
          higher_is_better: false,
          drills_total: 40,
          drills_practiced: 3,
          drills_mastered: 0,
          attempts_total: 3,
          clean_solve_rate_pct: 100.0,
          first_practiced_at: "2026-12-15T00:00:00Z",
          n_before: 100,
          n_after: 22,
          before_value: 40.0,
          after_value: 35.0,
          delta: -5.0,
          status: "ok",
          confidence: "moderate",
          verdict: "improving",
          verdict_label: "Verified improvement",
          status_note: "40.0% (n=100) → 35.0% (n=22, -5.0%) since Dec 15.",
          study_guide_slug: null,
          drilldown: null,
        },
      ],
      suggested_themes: [],
    };

    const html = renderToStaticMarkup(
      createElement(VerifiedImpactSection, {
        impact: impactData,
        loading: false,
        error: null,
        defaultExpanded: true,
        onRetry: () => {},
        onDrillTheme: () => {},
        onDrilldown: () => {},
      })
    );

    expect(html).toContain("Progress in live games");
    expect(html).not.toContain("Verified improvement in live games");
    expect(html).toContain("Early trend");
    expect(html).toContain("Early dip");
    // Stale 3-attempt item must NOT render green Verified improvement or contradicting moderate confidence
    expect(html).not.toContain("Verified improvement");
    expect(html).not.toContain("moderate confidence");
    expect(html).not.toContain("bg-[#142119]");
    expect(html).not.toContain("bg-[#221616]");
  });
});

describe("Pre-beta Fix 2: Calm Daily Goal strip states", () => {
  it("renders 0 done, partly done, goal met, and fewer-than-10 states cleanly", () => {
    const htmlZero = renderToStaticMarkup(
      createElement(DailyGoalStrip, { summary: makeSummary({ practiced_today_count: 0 }) })
    );
    expect(htmlZero).toContain("Today: 0 of 10 drills");
    expect(htmlZero).toContain("3,732 in backlog");

    const htmlPart = renderToStaticMarkup(
      createElement(DailyGoalStrip, { summary: makeSummary({ practiced_today_count: 3 }) })
    );
    expect(htmlPart).toContain("Today: 3 of 10 drills");

    const htmlDone = renderToStaticMarkup(
      createElement(DailyGoalStrip, { summary: makeSummary({ practiced_today_count: 10 }) })
    );
    expect(htmlDone).toContain("Daily goal complete");
    expect(htmlDone).toContain("10 of 10 drills");
    expect(htmlDone).toContain("keep going");

    const htmlSmallPool = renderToStaticMarkup(
      createElement(DailyGoalStrip, {
        summary: makeSummary({
          due_count: 2,
          total_due_count: 2,
          practiced_today_count: 2,
          daily_goal_target: 4,
        }),
      })
    );
    expect(htmlSmallPool).toContain("Today: 2 of 4 drills");
  });
});
