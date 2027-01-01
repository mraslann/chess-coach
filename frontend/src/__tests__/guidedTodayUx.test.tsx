import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type {
  LinkedAccountSummary,
  TodayPlanResponse,
  TodayPlanStep,
} from "../api/types";
import { GuidedSessionStrip } from "../components/today/GuidedSessionStrip";
import { TodayView } from "../components/today/TodayView";

const MOCK_ACCOUNT: LinkedAccountSummary = {
  id: 1,
  platform: "chesscom",
  normalized_username: "raslaan",
  display_username: "raslaan",
  platform_profile_url: null,
  games_count: 5500,
  last_synced_at: "2027-01-01T10:00:00Z",
  active_sync: false,
  latest_sync_run: null,
};

function makePlan(overrides: Partial<TodayPlanResponse> = {}): TodayPlanResponse {
  const steps: TodayPlanStep[] = [
    {
      step_number: 1,
      step_key: "review_game",
      status: "pending",
      title: "Review your latest game",
      subtitle: "vs. Opp1 (Dec 30) · 2 key mistakes found",
      cta_label: "Review game",
      progress_current: null,
      progress_target: null,
      action: {
        kind: "open_game",
        game_id: 101,
        ply_number: 15,
        theme_key: null,
        color: null,
        moves_uci: [],
        guide_slug: null,
        include_upcoming: false,
      },
    },
    {
      step_number: 2,
      step_key: "mistake_drills",
      status: "pending",
      title: "Practice 5 mistake drills",
      subtitle: "Focused on hanging pieces & recent games · 2 of 5 done today",
      cta_label: "Start drills",
      progress_current: 2,
      progress_target: 5,
      action: {
        kind: "practice_drills",
        game_id: null,
        ply_number: null,
        theme_key: null,
        color: null,
        moves_uci: [],
        guide_slug: null,
        include_upcoming: false,
      },
    },
    {
      step_number: 3,
      step_key: "opening_leak",
      status: "pending",
      title: "Fix 1 opening leak",
      subtitle: "Sicilian Defense (White) · avoid Bc4 (played in 4 games)",
      cta_label: "Drill opening",
      progress_current: null,
      progress_target: null,
      action: {
        kind: "practice_openings",
        game_id: null,
        ply_number: null,
        theme_key: null,
        color: "white",
        moves_uci: ["e2e4", "c7c5"],
        guide_slug: null,
        include_upcoming: false,
      },
    },
  ];
  return {
    local_date: "2027-01-01",
    total_games: 5500,
    analyzed_games: 5500,
    rating_label: "Rapid 1,503",
    completed_steps_count: 0,
    total_steps_count: 3,
    all_completed: false,
    top_pattern_line: "Top pattern from your recent games: Hanging pieces",
    steps,
    ...overrides,
  };
}

describe("Guided Today UX & Session Hand-off Strip", () => {
  it("TodayView renders the calm 3-step plan with Up next on the first pending step", () => {
    const html = renderToStaticMarkup(
      createElement(TodayView, {
        account: MOCK_ACCOUNT,
        displayName: "Mohamed",
        plan: makePlan(),
        loading: false,
        error: null,
        isSyncing: false,
        analysisStatus: null,
        analysisBusy: false,
        onRetry: () => {},
        onSyncNow: () => {},
        onStartStep: () => {},
        onOpenInsights: () => {},
        onOpenPracticeDrills: () => {},
      })
    );
    expect(html).toContain("Mohamed");
    expect(html).toContain("0 of 3 done");
    expect(html).toContain("Review your latest game");
    expect(html).toContain("Practice 5 mistake drills");
    expect(html).toContain("Fix 1 opening leak");
    expect(html).toContain("Up next");
    expect(html).toContain("View full insights");
  });

  it("TodayView renders locked Step 2 cleanly when games are unanalyzed and empty card when 0 games", () => {
    const unanalyzedPlan = makePlan({
      analyzed_games: 0,
      steps: [
        {
          ...makePlan().steps[0],
          step_key: "analyze_games",
          title: "Analyze your recent games",
          cta_label: "Analyze latest 50",
        },
        {
          ...makePlan().steps[1],
          status: "locked",
          cta_label: "Waiting on analysis",
        },
        {
          ...makePlan().steps[2],
          step_key: "study_guide",
          title: "Walk through 1 short study guide",
        },
      ],
    });
    const html = renderToStaticMarkup(
      createElement(TodayView, {
        account: MOCK_ACCOUNT,
        plan: unanalyzedPlan,
        loading: false,
        error: null,
        isSyncing: false,
        analysisStatus: null,
        analysisBusy: false,
        onRetry: () => {},
        onSyncNow: () => {},
        onStartStep: () => {},
        onOpenInsights: () => {},
        onOpenPracticeDrills: () => {},
      })
    );
    expect(html).toContain("Waiting on analysis");
    expect(html).toContain('data-today-step-status="locked"');

    const emptyHtml = renderToStaticMarkup(
      createElement(TodayView, {
        account: MOCK_ACCOUNT,
        plan: makePlan({ total_games: 0, analyzed_games: 0, total_steps_count: 0, steps: [] }),
        loading: false,
        error: null,
        isSyncing: true,
        analysisStatus: null,
        analysisBusy: false,
        onRetry: () => {},
        onSyncNow: () => {},
        onStartStep: () => {},
        onOpenInsights: () => {},
        onOpenPracticeDrills: () => {},
      })
    );
    expect(emptyHtml).toContain("Importing your games");
  });

  it("TodayView renders calm completion state when all 3 steps are done", () => {
    const doneSteps = makePlan().steps.map((s) => ({
      ...s,
      status: "completed" as const,
    }));
    const html = renderToStaticMarkup(
      createElement(TodayView, {
        account: MOCK_ACCOUNT,
        plan: makePlan({
          completed_steps_count: 3,
          all_completed: true,
          steps: doneSteps,
        }),
        loading: false,
        error: null,
        isSyncing: false,
        analysisStatus: null,
        analysisBusy: false,
        onRetry: () => {},
        onSyncNow: () => {},
        onStartStep: () => {},
        onOpenInsights: () => {},
        onOpenPracticeDrills: () => {},
      })
    );
    expect(html).toContain("session is complete");
    expect(html).toContain("Keep practicing");
  });

  it("GuidedSessionStrip transitions from in-progress to Continue to next step on completion", () => {
    const plan = makePlan();
    const activeHtml = renderToStaticMarkup(
      createElement(GuidedSessionStrip, {
        plan,
        activeStepNumber: 1,
        canMarkDone: true,
        hasInteracted: true,
        onBackToToday: () => {},
        onMarkStepDone: () => {},
        onContinueNextStep: () => {},
        onFinishSession: () => {},
      })
    );
    expect(activeHtml).toContain("Step 1 of 3");
    expect(activeHtml).toContain("Done reviewing");

    const donePlan = makePlan({
      completed_steps_count: 1,
      steps: plan.steps.map((s) =>
        s.step_number === 1 ? { ...s, status: "completed" as const } : s
      ),
    });
    const handoffHtml = renderToStaticMarkup(
      createElement(GuidedSessionStrip, {
        plan: donePlan,
        activeStepNumber: 1,
        onBackToToday: () => {},
        onContinueNextStep: () => {},
        onFinishSession: () => {},
      })
    );
    expect(handoffHtml).toContain("Step 1 complete");
    expect(handoffHtml).toContain("Continue to Step 2");
  });
});
