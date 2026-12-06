import { describe, expect, it } from "vitest";
import type { GameDetail, GamePly } from "../../api/types";
import {
  buildClockMovePairs,
  buildClockSeries,
  buildEvalSeries,
  buildPhaseBreakdown,
  computeClockHighlights,
  computeEvalHighlights,
  getCriticalPlies,
  getCriticalStepperState,
  pickNiceClockScale,
} from "../gameMetrics";

function makePly(
  plyNumber: number,
  overrides: Partial<GamePly> = {}
): GamePly {
  return {
    ply_number: plyNumber,
    side_to_move: plyNumber % 2 === 1 ? "white" : "black",
    san: "e4",
    uci: "e2e4",
    fen: "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
    clock_remaining_sec: 180,
    time_spent_sec: plyNumber <= 2 ? null : 4,
    eval_cp: 25,
    eval_mate: null,
    eval_win_prob_white: 53,
    win_prob_loss: 1,
    phase: "opening",
    classification: "good",
    is_critical: false,
    is_time_trouble: false,
    ...overrides,
  };
}

function makeDetail(
  plies: GamePly[],
  overrides: Partial<GameDetail> = {}
): GameDetail {
  return {
    id: 1,
    platform: "chesscom",
    external_game_id: "g-1",
    external_url: "https://chess.com/game/1",
    played_at: "2026-12-01T12:00:00Z",
    time_class: "blitz",
    time_control: "180+0",
    rated: true,
    rules: "chess",
    initial_fen: null,
    player_color: "white",
    white_username: "hero",
    white_rating: 1550,
    black_username: "opp",
    black_rating: 1550,
    opponent_username: "opp",
    opponent_rating: 1550,
    player_rating: 1550,
    player_result: "win",
    termination: "resigned",
    eco_code: "C50",
    opening_name: "Italian Game",
    ply_count: plies.length,
    move_count: Math.ceil(plies.length / 2),
    analysis_status: "analyzed",
    pgn: "",
    plies,
    analysis_summary: {
      engine_name: "Stockfish 17.1",
      analysis_depth: 14,
      multipv_count: 3,
      analyzed_at: "2026-12-01T12:05:00Z",
      initial_eval_cp: 20,
      initial_eval_mate: null,
      initial_eval_win_prob_white: 52,
      player_accuracy: 84.5,
      opponent_accuracy: 80.1,
      opening_accuracy: 91.2,
      middlegame_accuracy: 78.4,
      endgame_accuracy: null,
      player_acpl: 25,
      best_count: 2,
      good_count: 1,
      inaccuracy_count: 0,
      mistake_count: 0,
      blunder_count: 0,
      missed_opportunity_count: 0,
      critical_moments_count: 1,
      time_trouble_moves_count: 1,
      peak_win_prob: 90,
      worst_win_prob: 40,
      peak_advantage_cp: 300,
      worst_deficit_cp: -50,
    },
    ...overrides,
  };
}

describe("gameMetrics", () => {
  it("counts BOTH White and Black critical moves with exact i of K & Prev/Next (FR-011)", () => {
    const game = makeDetail([
      makePly(1, { is_critical: false }),
      makePly(2, { side_to_move: "black", is_critical: true }),
      makePly(3, { side_to_move: "white", is_critical: false }),
      makePly(4, { side_to_move: "black", is_critical: false }),
      makePly(5, { side_to_move: "white", is_critical: true }),
    ]);
    const crits = getCriticalPlies(game);
    expect(crits).toEqual([2, 5]); // Includes both Black ply 2 and White ply 5

    expect(getCriticalStepperState(crits, 2, false)).toEqual({
      criticalPlies: [2, 5],
      total: 2,
      currentIndex: 1,
      prevPly: null,
      nextPly: 5,
    });
    // From inside a variation anchored at ply 5: Prev jumps strictly < 5 (ply 2), currentIndex null
    expect(getCriticalStepperState(crits, 5, true)).toEqual({
      criticalPlies: [2, 5],
      total: 2,
      currentIndex: null,
      prevPly: 2,
      nextPly: null,
    });
  });

  it("builds PhaseBreakdown with honest non-clickable unreached phases and first-move jump (FR-012)", () => {
    const game = makeDetail([
      makePly(1, { phase: "opening", side_to_move: "white" }),
      makePly(2, { phase: "opening", side_to_move: "black" }),
      makePly(3, { phase: "middlegame", side_to_move: "white" }),
      makePly(4, { phase: "middlegame", side_to_move: "black" }),
    ]);
    const phases = buildPhaseBreakdown(game);
    expect(phases[0]).toMatchObject({
      phase: "opening",
      accuracy: 91.2,
      playerMoves: 1,
      firstPly: 1,
      clickable: true,
    });
    expect(phases[1]).toMatchObject({
      phase: "middlegame",
      accuracy: 78.4,
      playerMoves: 1,
      firstPly: 3,
      clickable: true,
    });
    expect(phases[2]).toMatchObject({
      phase: "endgame",
      accuracy: null,
      playerMoves: 0,
      firstPly: null,
      clickable: false,
    });
  });

  it("builds ClockChart on unanalyzed live games, handles 0.0s premoves & Daily/1-2 ply unavailable states (FR-010)", () => {
    // Unanalyzed live game with recorded time_spent_sec -> available immediately!
    const unanalyzedLive = makeDetail(
      [
        makePly(1, { time_spent_sec: null }),
        makePly(2, { time_spent_sec: null }),
        makePly(3, { time_spent_sec: 0, is_time_trouble: true }),
        makePly(4, { time_spent_sec: 0 }),
      ],
      { analysis_status: "pending", analysis_summary: null }
    );
    const clockUnanalyzed = buildClockSeries(unanalyzedLive);
    expect(clockUnanalyzed.available).toBe(true);
    expect(clockUnanalyzed.maxTimeSpentSec).toBe(1); // Safe non-zero floor for all-0 premove game
    expect(clockUnanalyzed.points[2].isTimeTrouble).toBe(false); // No time-trouble highlight before analysis

    // 2-ply live game where ply 1..2 have null time_spent_sec -> unavailable
    const twoPly = makeDetail([
      makePly(1, { time_spent_sec: null }),
      makePly(2, { time_spent_sec: null }),
    ]);
    expect(buildClockSeries(twoPly)).toMatchObject({
      available: false,
      reason: "no_clock_data",
    });

    // Daily game -> not applicable
    const daily = makeDetail([makePly(1, { time_spent_sec: 1200 })], {
      time_class: "daily",
    });
    expect(buildClockSeries(daily)).toMatchObject({
      available: false,
      reason: "daily",
    });
  });

  it("preserves EvalSeries during Re-analyze upgrade when analysis_summary exists (FR-009)", () => {
    const reanalyzing = makeDetail(
      [
        makePly(1, { eval_win_prob_white: 55, is_critical: false }),
        makePly(2, { eval_win_prob_white: 72, is_critical: true }),
      ],
      { analysis_status: "running" }
    );
    const series = buildEvalSeries(reanalyzing);
    expect(series).toHaveLength(3); // Start + 2 plies
    expect(series[0].label).toBe("Start");
    expect(series[2].isCritical).toBe(true);
    expect(series[2].moveNumber).toBe(1);

    // Custom initial_fen starting at Move 40 preserves exact moveNumber for right-axis label
    const customFenGame = makeDetail(
      [
        makePly(1, { side_to_move: "white", eval_win_prob_white: 92 }),
        makePly(2, { side_to_move: "black", eval_win_prob_white: 95 }),
        makePly(3, { side_to_move: "white", eval_win_prob_white: 98 }),
      ],
      { initial_fen: "4k3/P7/8/8/8/8/6PP/4K3 w - - 0 40" }
    );
    const customSeries = buildEvalSeries(customFenGame);
    expect(customSeries[customSeries.length - 1].moveNumber).toBe(41);
  });

  it("computes Eval peak, worst, and biggest-swing highlights across White and Black perspectives", () => {
    const detail = makeDetail(
      [
        makePly(1, { eval_win_prob_white: 54, eval_cp: 30 }),
        makePly(2, { eval_win_prob_white: 88, eval_cp: 420 }),
        makePly(3, { eval_win_prob_white: 45, eval_cp: -40, is_critical: true }),
        makePly(4, { eval_win_prob_white: 18, eval_cp: -380 }),
      ],
      { player_color: "black" }
    );
    const series = buildEvalSeries(detail);
    const hl = computeEvalHighlights(series, "black");
    expect(hl.whitePeak?.plyNumber).toBe(2);
    expect(hl.blackPeak?.plyNumber).toBe(4);
    expect(hl.playerPeak?.plyNumber).toBe(4); // Black's peak = lowest White win prob
    expect(hl.playerWorst?.plyNumber).toBe(2); // Black's worst = highest White win prob
    expect(hl.biggestSwing?.point.plyNumber).toBe(3);
  });

  it("groups mirrored clock move pairs and highlights longest think and long-think errors", () => {
    expect(pickNiceClockScale(7)).toBe(10);
    expect(pickNiceClockScale(52)).toBe(60);
    expect(pickNiceClockScale(82)).toBe(90);

    const detail = makeDetail(
      [
        makePly(1, { side_to_move: "white", time_spent_sec: null }),
        makePly(2, { side_to_move: "black", time_spent_sec: null }),
        makePly(3, { side_to_move: "white", time_spent_sec: 8 }),
        makePly(4, { side_to_move: "black", time_spent_sec: 10 }),
        makePly(5, { side_to_move: "white", time_spent_sec: 12 }),
        makePly(6, { side_to_move: "black", time_spent_sec: 14 }),
        makePly(7, {
          side_to_move: "white",
          time_spent_sec: 64,
          classification: "mistake",
        }),
        makePly(8, { side_to_move: "black", time_spent_sec: 12 }),
      ],
      { player_color: "white" }
    );
    const clockSeries = buildClockSeries(detail);
    const pairs = buildClockMovePairs(clockSeries.points);
    expect(pairs).toHaveLength(4);
    expect(pairs[3].white?.plyNumber).toBe(7);
    expect(pairs[3].black?.plyNumber).toBe(8);

    const hl = computeClockHighlights(clockSeries, "white");
    expect(hl.niceScaleMaxSec).toBe(90);
    expect(hl.playerLongest?.plyNumber).toBe(7);
    expect(hl.worstLongThinkError?.plyNumber).toBe(7);
  });
});
