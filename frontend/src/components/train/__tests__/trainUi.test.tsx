import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type {
  GamePly,
  GameQuizItem,
  LinkedAccountSummary,
  MoveGradeResponse,
  TrainingDrillCard,
  TrainingImpactResponse,
} from "../../../api/types";
import { TopStudioBar } from "../../TopStudioBar";
import { DrillBoardStage } from "../DrillBoardStage";
import { GameQuizPanel } from "../GameQuizPanel";
import { TrainView } from "../TrainView";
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
  it("renders the 4 streamlined top-level tabs in TopStudioBar", () => {
    const html = renderToStaticMarkup(
      createElement(TopStudioBar, {
        account: MOCK_ACCOUNT,
        activeTab: "practice",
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

    expect(html).toContain("Coach");
    expect(html).toContain("Practice");
    expect(html).toContain("Games");
    expect(html).toContain("Insights");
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
          attempts_total: 24,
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
        defaultExpanded: true,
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

  it("merges Black-to-move into a single row with brass highlight strictly on Black (P1-4)", () => {
    const blackItem: GameQuizItem = {
      ...MOCK_QUIZ_ITEM,
      ply_number: 28,
      move_number: 14,
      side_to_move: "black",
    };
    const priorPlies: GamePly[] = [
      {
        ply_number: 25,
        side_to_move: "white",
        uci: "e4e5",
        san: "e5",
        fen: blackItem.fen_before,
        clock_remaining_sec: null,
        time_spent_sec: null,
      },
      {
        ply_number: 26,
        side_to_move: "black",
        uci: "f6d7",
        san: "Nd7",
        fen: blackItem.fen_before,
        clock_remaining_sec: null,
        time_spent_sec: null,
      },
      {
        ply_number: 27,
        side_to_move: "white",
        uci: "f2f4",
        san: "f4",
        fen: blackItem.fen_before,
        clock_remaining_sec: null,
        time_spent_sec: null,
      },
    ];
    const html = renderToStaticMarkup(
      createElement(GameQuizPanel, {
        items: [blackItem],
        currentIndex: 0,
        priorPlies,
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
    // Move 14 cell (>14.<) must appear ONCE (merged "14. f4 Your turn…"), never duplicated!
    const move14Matches = html.match(/>14\.</g) ?? [];
    expect(move14Matches.length).toBe(1);
    expect(html).toContain(">f4<");
    expect(html).toContain('text-[#C89B54] font-semibold">Your turn…');
    expect(html).not.toContain("Future moves hidden");
  });

  it("renders DrillBoardStage and TrainView core states cleanly without forbidden jargon", () => {
    const mockDrill: TrainingDrillCard = {
      id: 77,
      game_id: 12,
      ply_number: 49,
      move_number: 25,
      fen_before: "3r2k1/5ppp/8/8/8/8/4RPPP/4R1K1 w - - 0 25",
      side_to_move: "white",
      last_move_uci: "d6d8",
      last_move_san: "Rd8",
      phase: "middlegame",
      category: "tactics",
      primary_theme: "missed_or_allowed_mate",
      theme_label: "Missed or allowed mate",
      theme_cue: "Scan checks and back-rank weaknesses first.",
      hint_origin_square: "e2",
      study_guide_slug: "back-rank-mate",
      is_multi_move: true,
      expected_steps: 2,
      status: "new",
      due_at: "2026-12-15T00:00:00Z",
      interval_days: 0,
      repetitions: 0,
      attempts_count: 0,
      opponent_username: "RivalClub",
      game_played_at: "2026-12-10T00:00:00Z",
      opening_name: "Italian Game",
      priority_reason: "Active recent habit",
    };

    const drillHtml = renderToStaticMarkup(
      createElement(DrillBoardStage, {
        drill: mockDrill,
        queuePositionLabel: "Drill 1 of 4",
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
    expect(drillHtml).toContain("Drill 1 of 4");
    expect(drillHtml).toContain("Missed or allowed mate");
    expect(drillHtml).toContain("Find a stronger move for White");
    expect(drillHtml).toContain("Hint (piece)");
    expect(drillHtml).toContain("Reveal answer");
    expect(drillHtml).not.toContain("Game Review");

    const trainHtml = renderToStaticMarkup(
      createElement(TrainView, {
        category: "endgames",
        theme: null,
        refreshNonce: 0,
        analysisBusy: false,
        onSelectCategory: () => {},
        onSelectTheme: () => {},
        onAnalyzeLatest50: async () => {},
        onOpenStudyTab: () => {},
        onOpenStudyGuide: () => {},
        onOpenGameAtPly: () => {},
        onDrilldown: () => {},
        onAskCoachDrill: () => {},
      })
    );
    expect(trainHtml).toContain("Train from your games");
    expect(trainHtml).toContain("All due");
    expect(trainHtml).toContain("Endgames");
  });
});
