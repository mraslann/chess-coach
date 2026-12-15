import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type {
  GameQuizItem,
  LinkedAccountSummary,
  MoveGradeResponse,
  TrainingImpactResponse,
} from "../../../api/types";
import { TopStudioBar } from "../../TopStudioBar";
import { GameQuizPanel } from "../GameQuizPanel";
import { VerifiedImpactSection } from "../VerifiedImpactSection";

const MOCK_ACCOUNT: LinkedAccountSummary = {
  id: 1,
  platform: "chesscom",
  normalized_username: "player1",
  display_username: "PlayerOne",
  platform_profile_url: null,
  last_synced_at: null,
  games_count: 120,
  active_sync: false,
  latest_sync_run: null,
};

const MOCK_QUIZ_ITEM: GameQuizItem = {
  index: 0,
  ply_number: 27,
  move_number: 14,
  fen_before: "r1bq1rk1/ppp2ppp/2n2n2/3pp3/1b1PP3/2N2N2/PPP2PPP/R1BQKB1R w KQ - 0 7",
  side_to_move: "white",
  last_move_uci: "f8e8",
  last_move_san: "Re8",
  phase: "middlegame",
  classification_hint: "blunder",
  theme_key: "hung_piece",
  theme_label: "Hung piece",
  theme_cue: "Check which pieces are undefended before committing.",
  hint_origin_square: "c3",
};

describe("Spec 008 UI components", () => {
  it("renders the 4th top-level Train tab in TopStudioBar", () => {
    const html = renderToStaticMarkup(
      createElement(TopStudioBar, {
        account: MOCK_ACCOUNT,
        activeTab: "train",
        onSelectTab: () => {},
        latestSync: null,
        health: null,
        healthError: null,
        userAgentConfigured: true,
        railOpen: true,
        analysisStatus: null,
        analysisBusy: false,
        analysisError: null,
        onBrandClick: () => {},
        onToggleRail: () => {},
        onTriggerSync: async () => {},
        onRequestUnlink: () => {},
        onUpdateAnalysisSettings: async () => {},
        onEnqueueBatchAnalysis: async () => {},
      })
    );

    expect(html).toContain("Overview");
    expect(html).toContain("Games");
    expect(html).toContain("Study");
    expect(html).toContain("Train");
    expect(html).toContain('aria-current="page"');
  });

  it("renders spoiler-free GameQuizPanel prompt, 1st-miss nudge, and playable retry/accept states", () => {
    const promptHtml = renderToStaticMarkup(
      createElement(GameQuizPanel, {
        items: [MOCK_QUIZ_ITEM],
        currentIndex: 0,
        priorPlies: [],
        grade: null,
        gradingBusy: false,
        gradeError: null,
        hintShown: false,
        finished: false,
        fixedOnFirstTryCount: 0,
        fixedTotalCount: 0,
        missedIndices: [],
        onRequestHint: () => {},
        onRevealAnswer: () => {},
        onAcceptPlayable: () => {},
        onRetryPlayable: () => {},
        onNextMistake: () => {},
        onRetryMissed: () => {},
        onExitQuiz: () => {},
      })
    );
    expect(promptHtml).toContain("Mistake 1 of 1");
    expect(promptHtml).toContain("Find a stronger move for White");
    expect(promptHtml).toContain("Future moves hidden");
    expect(promptHtml).toContain("Exit quiz");
    expect(promptHtml).not.toContain("Game Review");

    const missGrade: MoveGradeResponse = {
      verdict: "missed",
      resolved: false,
      is_exact_best: false,
      repeated_game_blunder: false,
      candidate_uci: "d4e5",
      candidate_san: "dxe5",
      loss_vs_best_wp: 18.5,
      grading_source: "live_engine",
      feedback_title: "Not quite — try once more",
      feedback_body: "dxe5 gives up the initiative.",
      nudge: "Look again for a forcing response.",
      best_move_uci: null,
      best_move_san: null,
      played_game_uci: null,
      played_game_san: null,
      best_line_san: [],
      visual_shapes: [],
      sparring_start_fen: null,
      sparring_start_wp_player: null,
    };

    const missHtml = renderToStaticMarkup(
      createElement(GameQuizPanel, {
        items: [MOCK_QUIZ_ITEM],
        currentIndex: 0,
        priorPlies: [],
        grade: missGrade,
        gradingBusy: false,
        gradeError: null,
        hintShown: false,
        finished: false,
        fixedOnFirstTryCount: 0,
        fixedTotalCount: 0,
        missedIndices: [],
        onRequestHint: () => {},
        onRevealAnswer: () => {},
        onAcceptPlayable: () => {},
        onRetryPlayable: () => {},
        onNextMistake: () => {},
        onRetryMissed: () => {},
        onExitQuiz: () => {},
      })
    );
    expect(missHtml).toContain("Not quite — try once more");
    expect(missHtml).toContain("Reveal");

    const playableGrade: MoveGradeResponse = {
      ...missGrade,
      verdict: "playable",
      resolved: false,
      loss_vs_best_wp: 5.5,
      feedback_title: "Playable move — a sharper option exists",
      feedback_body: "Your move keeps a workable position, though a cleaner reply is available.",
      nudge: null,
    };
    const playableHtml = renderToStaticMarkup(
      createElement(GameQuizPanel, {
        items: [MOCK_QUIZ_ITEM],
        currentIndex: 0,
        priorPlies: [],
        grade: playableGrade,
        gradingBusy: false,
        gradeError: null,
        hintShown: false,
        finished: false,
        fixedOnFirstTryCount: 0,
        fixedTotalCount: 0,
        missedIndices: [],
        onRequestHint: () => {},
        onRevealAnswer: () => {},
        onAcceptPlayable: () => {},
        onRetryPlayable: () => {},
        onNextMistake: () => {},
        onRetryMissed: () => {},
        onExitQuiz: () => {},
      })
    );
    expect(playableHtml).toContain("Try for sharper");
    expect(playableHtml).toContain("Accept &amp; see best");

    const finishedHtml = renderToStaticMarkup(
      createElement(GameQuizPanel, {
        items: [MOCK_QUIZ_ITEM],
        currentIndex: 0,
        priorPlies: [],
        grade: null,
        gradingBusy: false,
        gradeError: null,
        hintShown: false,
        finished: true,
        fixedOnFirstTryCount: 1,
        fixedTotalCount: 1,
        missedIndices: [],
        onRequestHint: () => {},
        onRevealAnswer: () => {},
        onAcceptPlayable: () => {},
        onRetryPlayable: () => {},
        onNextMistake: () => {},
        onRetryMissed: () => {},
        onExitQuiz: () => {},
      })
    );
    expect(finishedHtml).toContain("Quiz complete");
    expect(finishedHtml).toContain("Fixed 1 of 1 mistakes");
  });

  it("renders honest VerifiedImpactSection states (collecting vs verified vs steady)", () => {
    const impactData: TrainingImpactResponse = {
      min_games_required: 10,
      analyzed_games_total: 85,
      practiced_themes_count: 3,
      mastered_drills_total: 11,
      themes: [
        {
          theme_key: "hung_piece",
          label: "Hung piece",
          category: "tactics",
          metric_kind: "motif_game_rate_pct",
          higher_is_better: false,
          drills_total: 12,
          drills_practiced: 8,
          drills_mastered: 3,
          attempts_total: 14,
          clean_solve_rate_pct: 71.4,
          first_practiced_at: "2026-10-01T00:00:00Z",
          n_before: 35,
          n_after: 4,
          before_value: 28.6,
          after_value: null,
          delta: null,
          status: "collecting",
          confidence: "insufficient",
          verdict: "collecting",
          verdict_label: "Collecting live games (4/10)",
          status_note: "Play and analyze 6 more games to verify improvement.",
          study_guide_slug: "hanging-pieces",
          drilldown: null,
        },
        {
          theme_key: "back_rank_weakness",
          label: "Back-rank vulnerability",
          category: "tactics",
          metric_kind: "motif_game_rate_pct",
          higher_is_better: false,
          drills_total: 10,
          drills_practiced: 10,
          drills_mastered: 6,
          attempts_total: 18,
          clean_solve_rate_pct: 83.3,
          first_practiced_at: "2026-09-01T00:00:00Z",
          n_before: 40,
          n_after: 18,
          before_value: 22.5,
          after_value: 11.1,
          delta: -11.4,
          status: "ok",
          confidence: "moderate",
          verdict: "improving",
          verdict_label: "Verified improvement",
          status_note: "Down 11.4% across 18 analyzed games since drilling.",
          study_guide_slug: "back-rank-mate",
          drilldown: null,
        },
        {
          theme_key: "endgame:Rook",
          label: "Rook endgames",
          category: "endgames",
          metric_kind: "phase_accuracy_pct",
          higher_is_better: true,
          drills_total: 9,
          drills_practiced: 7,
          drills_mastered: 2,
          attempts_total: 11,
          clean_solve_rate_pct: 63.6,
          first_practiced_at: "2026-09-15T00:00:00Z",
          n_before: 20,
          n_after: 12,
          before_value: 74.0,
          after_value: 75.1,
          delta: 1.1,
          status: "ok",
          confidence: "low",
          verdict: "steady",
          verdict_label: "Holding steady",
          status_note: "Within normal fluctuation across 12 post-drill games.",
          study_guide_slug: "endgame-rook",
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
        onRetry: () => {},
        onDrillTheme: () => {},
        onDrilldown: () => {},
      })
    );

    expect(html).toContain("Verified improvement");
    expect(html).toContain("Collecting live games (4/10)");
    expect(html).toContain("Holding steady");
    expect(html).toContain("n=35");
    expect(html).toContain("n=18");
    expect(html).not.toContain("ACPL");
    expect(html).not.toContain("pp");
  });
});
