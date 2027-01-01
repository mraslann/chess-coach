import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type {
  GameQuizItem,
  MoveGradeResponse,
  TrainingDrillCard,
} from "../../../api/types";
import { DrillBoardStage } from "../DrillBoardStage";
import { GameQuizPanel } from "../GameQuizPanel";

const SAMPLE_QUIZ_ITEM: GameQuizItem = {
  index: 0,
  ply_number: 15,
  move_number: 8,
  fen_before: "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
  side_to_move: "white",
  last_move_uci: null,
  last_move_san: null,
  phase: "middlegame",
  classification_hint: "blunder",
  theme_key: "hanging_piece",
  theme_label: "Hanging Pieces",
  theme_cue: "Check undefended pieces before committing.",
  hint_origin_square: "d2",
};

const SAMPLE_DRILL: TrainingDrillCard = {
  id: 99,
  game_id: 10,
  ply_number: 15,
  move_number: 8,
  side_to_move: "white",
  phase: "middlegame",
  category: "tactics",
  primary_theme: "hanging_piece",
  theme_label: "Hanging Pieces",
  theme_cue: "Check undefended pieces before committing.",
  training_tags: [],
  fen_before: "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
  last_move_uci: null,
  last_move_san: null,
  hint_origin_square: "d2",
  is_multi_move: false,
  expected_steps: 1,
  status: "new",
  due_at: "2027-01-01T00:00:00Z",
  interval_days: 0,
  repetitions: 0,
  attempts_count: 0,
  clean_solves_count: 0,
  last_practiced_at: null,
  opponent_username: "Opponent1",
  game_played_at: "2027-01-01T00:00:00Z",
  opening_name: "Italian Game",
  priority_reason: "Recent blunder",
  study_guide_slug: null,
};

function makeGrade(overrides: Partial<MoveGradeResponse> = {}): MoveGradeResponse {
  return {
    verdict: "missed",
    resolved: false,
    is_exact_best: false,
    repeated_game_blunder: false,
    candidate_uci: "e2e4",
    candidate_san: "e4",
    loss_vs_best_wp: 18.4,
    grading_source: "live_engine",
    feedback_title: "Incorrect: e4",
    feedback_body: "e4 allows d5, hitting your center immediately.",
    nudge: "e4 allows d5, hitting your center immediately.",
    best_move_uci: null,
    best_move_san: null,
    played_game_uci: null,
    played_game_san: null,
    refutation_move_uci: "d7d5",
    refutation_move_san: "d5",
    best_line_san: [],
    visual_shapes: [],
    sparring_start_fen: null,
    sparring_start_wp_player: null,
    ...overrides,
  };
}

describe("Prominent Verdict Banners for Mistake Drills and Quiz Me", () => {
  it("renders crimson 1st-miss Verdict Banner with opponent refutation cue in GameQuizPanel", () => {
    const html = renderToStaticMarkup(
      createElement(GameQuizPanel, {
        items: [SAMPLE_QUIZ_ITEM],
        currentIndex: 0,
        priorPlies: [],
        grade: makeGrade(),
        gradingBusy: false,
        gradeError: null,
        hintShown: false,
        awaitingRetryReset: true,
        finished: false,
        fixedOnFirstTryCount: 0,
        fixedTotalCount: 0,
        missedIndices: [],
        onResetToTryAgain: () => {},
        onRequestHint: () => {},
        onRevealAnswer: () => {},
        onAcceptPlayable: () => {},
        onRetryPlayable: () => {},
        onNextMistake: () => {},
        onRetryMissed: () => {},
        onExitQuiz: () => {},
      })
    );
    expect(html).toContain('data-quiz-verdict-banner="desktop"');
    expect(html).toContain("Incorrect: e4");
    expect(html).toContain("e4 allows d5, hitting your center immediately.");
    expect(html).toContain("Red arrow shows the reply (d5).");
  });

  it("renders brass Playable Verdict Banner and sage Solved Verdict Banner in GameQuizPanel", () => {
    const playableHtml = renderToStaticMarkup(
      createElement(GameQuizPanel, {
        items: [SAMPLE_QUIZ_ITEM],
        currentIndex: 0,
        priorPlies: [],
        grade: makeGrade({
          verdict: "playable",
          resolved: false,
          feedback_title: "Playable: d4",
          feedback_body: "d4 is solid, though there is a sharper tactical try.",
          nudge: null,
          refutation_move_uci: null,
          refutation_move_san: null,
        }),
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
    expect(playableHtml).toContain("Playable: d4");
    expect(playableHtml).toContain("border-l-[#C89B54]");

    const solvedHtml = renderToStaticMarkup(
      createElement(GameQuizPanel, {
        items: [SAMPLE_QUIZ_ITEM],
        currentIndex: 0,
        priorPlies: [],
        grade: makeGrade({
          verdict: "solved",
          resolved: true,
          is_exact_best: true,
          feedback_title: "Correct: Nf3",
          feedback_body: "Nf3 develops with tempo and defends e5.",
          best_move_uci: "g1f3",
          best_move_san: "Nf3",
          played_game_san: "h3",
        }),
        gradingBusy: false,
        gradeError: null,
        hintShown: false,
        finished: false,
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
    expect(solvedHtml).toContain("Correct: Nf3");
    expect(solvedHtml).toContain("border-l-[#68A27E]");
    expect(solvedHtml).toContain("Nf3 develops with tempo and defends e5.");
  });

  it("renders DrillBoardStage cleanly with initial prompt before any move is attempted", () => {
    const html = renderToStaticMarkup(
      createElement(DrillBoardStage, {
        drill: SAMPLE_DRILL,
        queuePositionLabel: "1 of 5",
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
    expect(html).toContain("Find a stronger move for White");
    expect(html).not.toContain('data-drill-verdict-banner="mobile"');
  });
});
