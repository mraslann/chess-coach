import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { TrainingImpactResponse, TrainingSummary } from "../../../api/types";
import { DailyGoalStrip } from "../DailyGoalStrip";
import { DrillBoardStage } from "../DrillBoardStage";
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

  it("DrillBoardStage clearly distinguishes returning saved reviews from fresh game drills", () => {
    const baseDrill = {
      id: 44,
      game_id: 101,
      ply_number: 17,
      move_number: 9,
      fen_before: "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
      side_to_move: "black" as const,
      last_move_uci: "e2e4",
      last_move_san: "e4",
      phase: "middlegame" as const,
      category: "tactics" as const,
      primary_theme: "hung_piece",
      theme_label: "Hanging pieces",
      theme_cue: "Check undefended pieces.",
      hint_origin_square: "e7",
      study_guide_slug: null,
      is_multi_move: false,
      expected_steps: 1,
      status: "review" as const,
      due_at: "2026-12-29T20:43:14Z",
      interval_days: 4,
      repetitions: 2,
      attempts_count: 2,
      clean_solves_count: 2,
      last_practiced_at: "2026-12-26T20:43:14Z",
      opponent_username: "Opp1",
      game_played_at: "2026-12-09T18:55:13Z",
      opening_name: "Italian Game",
      priority_reason: "Due for review",
    };

    const reviewHtml = renderToStaticMarkup(
      createElement(DrillBoardStage, {
        drill: baseDrill,
        queuePositionLabel: "Drill 1 of 25",
        activeBand: "club",
        activeBandLabel: "Club (1400–1799)",
        onResolved: () => {},
        onNext: () => {},
        onSkip: () => {},
        onDismissed: () => {},
        onOpenInGames: () => {},
        onAskCoach: () => {},
      })
    );
    expect(reviewHtml).toContain("Review (solved 2×)");

    const newHtml = renderToStaticMarkup(
      createElement(DrillBoardStage, {
        drill: {
          ...baseDrill,
          status: "new" as const,
          attempts_count: 0,
          clean_solves_count: 0,
          last_practiced_at: null,
          game_played_at: "2026-12-30T14:27:50Z",
        },
        queuePositionLabel: "Drill 2 of 25",
        activeBand: "club",
        activeBandLabel: "Club (1400–1799)",
        onResolved: () => {},
        onNext: () => {},
        onSkip: () => {},
        onDismissed: () => {},
        onOpenInGames: () => {},
        onAskCoach: () => {},
      })
    );
    expect(newHtml).toContain("New · Game");
  });
});
