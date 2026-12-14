import { describe, expect, it } from "vitest";
import type {
  GameDetail,
  GameDrilldownDescriptor,
  GamePly,
  PlayerColor,
} from "../../api/types";
import { playerWinProb, resolveDeepLinkTarget } from "../deepLinkTarget";

function makePly(
  plyNumber: number,
  overrides: Partial<GamePly> = {}
): GamePly {
  return {
    ply_number: plyNumber,
    side_to_move: plyNumber % 2 === 1 ? "white" : "black",
    san: "Nf3",
    uci: "g1f3",
    fen: "rnbqkbnr/pppppppp/8/8/8/5N2/PPPPPPPP/RNBQKB1R b KQkq - 1 1",
    clock_remaining_sec: 300,
    time_spent_sec: 5,
    eval_cp: 0,
    eval_mate: null,
    eval_win_prob_white: 50,
    win_prob_loss: 0,
    cpl: 0,
    phase: "middlegame",
    classification: "good",
    is_critical: false,
    is_time_trouble: false,
    ...overrides,
  };
}

function makeGame(
  plies: GamePly[],
  overrides: Partial<GameDetail> = {}
): GameDetail {
  return {
    id: 10,
    platform: "chesscom",
    external_game_id: "g-10",
    external_url: "https://chess.com/game/10",
    played_at: "2026-12-01T12:00:00Z",
    time_class: "rapid",
    time_control: "600",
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
    player_result: "loss",
    termination: "resigned",
    eco_code: "C50",
    opening_name: "Italian Game",
    ply_count: plies.length,
    move_count: Math.ceil(plies.length / 2),
    analysis_status: "analyzed",
    pgn: "",
    plies,
    ...overrides,
  };
}

function makeDrilldown(
  overrides: Partial<GameDrilldownDescriptor> = {}
): GameDrilldownDescriptor {
  return {
    label: "Test drilldown",
    expected_count: 1,
    time_class: null,
    color: null,
    rated: true,
    window_slice: "overall",
    snapshot_max_played_at: null,
    snapshot_max_game_id: null,
    window_min_played_at: null,
    window_min_game_id: null,
    window_before_played_at: null,
    window_before_game_id: null,
    played_from: null,
    played_before: null,
    opening_family: null,
    result: null,
    termination_category: null,
    analyzed_only: false,
    has_player_moves: false,
    phase_present: null,
    conversion_bucket: null,
    defense_bucket: null,
    time_trouble_only: false,
    ...overrides,
  };
}

describe("deepLinkTarget (FR-013)", () => {
  it("computes playerWinProb accurately for White and Black POV", () => {
    expect(playerWinProb(88, "white")).toBe(88);
    expect(playerWinProb(12, "black")).toBe(88);
    expect(playerWinProb(null, "white")).toBeNull();
  });

  it("Rule 1: winning_unconverted jumps to earliest winning-slip move (Black POV too)", () => {
    // Player is Black -> winning when eval_win_prob_white <= 15 (player_win_prob >= 85)
    const game = makeGame(
      [
        makePly(1, { eval_win_prob_white: 50 }),
        makePly(2, { eval_win_prob_white: 10, win_prob_loss: 0 }), // Black reaches 90%
        makePly(3, { eval_win_prob_white: 12 }), // White moves, Black still 88%
        makePly(4, { eval_win_prob_white: 45, win_prob_loss: 33 }), // Black slips to 55%
        makePly(5, { eval_win_prob_white: 95 }),
      ],
      { player_color: "black", player_result: "loss" }
    );
    const target = resolveDeepLinkTarget(
      game,
      makeDrilldown({ conversion_bucket: "winning_unconverted" })
    );
    expect(target.targetPly).toBe(4);
    expect(target.reasonCode).toBe("winning_slip");
    expect(target.contextHint).toContain("Move 2");
  });

  it("Rule 2: winning_converted jumps to breakthrough; winning_all uses Rule 1 on loss/draw", () => {
    const wonGame = makeGame(
      [
        makePly(1, { eval_win_prob_white: 60 }),
        makePly(2, { eval_win_prob_white: 88 }),
        makePly(3, { eval_win_prob_white: 95 }),
      ],
      { player_result: "win" }
    );
    const wonTarget = resolveDeepLinkTarget(
      wonGame,
      makeDrilldown({ conversion_bucket: "winning_converted" })
    );
    expect(wonTarget.targetPly).toBe(2);
    expect(wonTarget.reasonCode).toBe("winning_breakthrough");

    const drawnGame = makeGame(
      [
        makePly(1, { eval_win_prob_white: 90 }),
        makePly(2, { eval_win_prob_white: 88 }),
        makePly(3, { eval_win_prob_white: 50, win_prob_loss: 38 }),
      ],
      { player_result: "draw" }
    );
    const allDrawTarget = resolveDeepLinkTarget(
      drawnGame,
      makeDrilldown({ conversion_bucket: "winning_all" })
    );
    expect(allDrawTarget.targetPly).toBe(3);
    expect(allDrawTarget.reasonCode).toBe("winning_slip");
  });

  it("Rule 3: defense_bucket worse_lost and worse_all-on-loss jump to first <=20%, NOT final 0% checkmate; worse_saved jumps to min", () => {
    const lostGame = makeGame(
      [
        makePly(1, { eval_win_prob_white: 45 }),
        makePly(2, { eval_win_prob_white: 18 }), // first drop <= 20%
        makePly(3, { eval_win_prob_white: 10 }),
        makePly(4, { eval_win_prob_white: 0 }), // final mate
      ],
      { player_color: "white", player_result: "loss" }
    );
    const lostTarget = resolveDeepLinkTarget(
      lostGame,
      makeDrilldown({ defense_bucket: "worse_all" })
    );
    expect(lostTarget.targetPly).toBe(2);
    expect(lostTarget.reasonCode).toBe("defense_drop");

    const savedGame = makeGame(
      [
        makePly(1, { eval_win_prob_white: 18 }),
        makePly(2, { eval_win_prob_white: 5 }), // defensive low point
        makePly(3, { eval_win_prob_white: 5 }), // tie -> earliest wins (ply 2)
        makePly(4, { eval_win_prob_white: 50 }),
      ],
      { player_color: "white", player_result: "draw" }
    );
    const savedTarget = resolveDeepLinkTarget(
      savedGame,
      makeDrilldown({ defense_bucket: "worse_saved" })
    );
    expect(savedTarget.targetPly).toBe(2);
    expect(savedTarget.reasonCode).toBe("defense_low_point");
  });

  it("Rule 4: time_trouble_only follows 4-tier fallback (blunder -> mistake -> critical -> move)", () => {
    const g1 = makeGame([
      makePly(1, { is_time_trouble: true, classification: "mistake" }),
      makePly(3, { is_time_trouble: true, classification: "blunder" }),
    ]);
    expect(
      resolveDeepLinkTarget(g1, makeDrilldown({ time_trouble_only: true }))
        .targetPly
    ).toBe(3);

    const g2 = makeGame([
      makePly(1, { is_time_trouble: true, classification: "good", is_critical: true }),
      makePly(3, { is_time_trouble: true, classification: "mistake" }),
    ]);
    expect(
      resolveDeepLinkTarget(g2, makeDrilldown({ time_trouble_only: true }))
        .targetPly
    ).toBe(3);

    const g3 = makeGame([
      makePly(1, { is_time_trouble: true, classification: "good", is_critical: false }),
      makePly(3, { is_time_trouble: true, classification: "good", is_critical: true }),
    ]);
    expect(
      resolveDeepLinkTarget(g3, makeDrilldown({ time_trouble_only: true }))
        .targetPly
    ).toBe(3);
  });

  it("Rule 5: phase_present picks worst critical player move with earliest tie-break", () => {
    const game = makeGame([
      makePly(1, { phase: "opening", is_critical: true, win_prob_loss: 20 }),
      makePly(2, { phase: "endgame", side_to_move: "black", is_critical: true, win_prob_loss: 50 }),
      makePly(3, { phase: "endgame", side_to_move: "white", is_critical: true, win_prob_loss: 25 }),
      makePly(5, { phase: "endgame", side_to_move: "white", is_critical: true, win_prob_loss: 25 }),
    ]);
    const target = resolveDeepLinkTarget(
      game,
      makeDrilldown({ phase_present: "endgame" })
    );
    expect(target.targetPly).toBe(3);
    expect(target.reasonCode).toBe("phase_turning_point");
  });

  it("Rule 6: opening_family runs BEFORE analyzed_only (never shadowed) and falls through on 0 opening moves", () => {
    const game = makeGame([
      makePly(1, { phase: "opening", win_prob_loss: 2 }),
      makePly(3, { phase: "opening", win_prob_loss: 14 }),
      makePly(5, { phase: "middlegame", is_critical: true, win_prob_loss: 40 }),
    ]);
    const target = resolveDeepLinkTarget(
      game,
      makeDrilldown({ opening_family: "italian-game", analyzed_only: true })
    );
    expect(target.targetPly).toBe(3);
    expect(target.reasonCode).toBe("opening_turning_point");

    // Custom FEN game with 0 opening moves -> falls through cleanly to Rule 8 (final, no hint)
    const noOpening = makeGame([
      makePly(1, { phase: "middlegame" }),
      makePly(2, { phase: "endgame" }),
    ]);
    const fallback = resolveDeepLinkTarget(
      noOpening,
      makeDrilldown({ opening_family: "italian-game", analyzed_only: true })
    );
    expect(fallback).toEqual({
      targetPly: 2,
      reasonCode: "fallback_final",
      contextHint: null,
    });
  });

  it("Rule 7 & Rule 8: handles 1-ply opponent-only analyzed game and unanalyzed fallback cleanly", () => {
    // 1-ply analyzed game where player is Black (0 linked-player moves, 0 critical moments) -> Rule 8
    const onePlyBlack = makeGame(
      [makePly(1, { side_to_move: "white", is_critical: false })],
      { player_color: "black" as PlayerColor }
    );
    expect(
      resolveDeepLinkTarget(
        onePlyBlack,
        makeDrilldown({ analyzed_only: true })
      )
    ).toEqual({
      targetPly: 1,
      reasonCode: "fallback_final",
      contextHint: null,
    });

    // Unanalyzed game -> Rule 8 final position, no hint
    const unanalyzed = makeGame([makePly(1), makePly(2)], {
      analysis_status: "pending",
      analysis_summary: null,
    });
    expect(
      resolveDeepLinkTarget(
        unanalyzed,
        makeDrilldown({ conversion_bucket: "winning_unconverted" })
      )
    ).toEqual({
      targetPly: 2,
      reasonCode: "fallback_final",
      contextHint: null,
    });
  });

  it("Spec 006 Rule 0a & 0b: strategic_motif and error_nature jump to highest-loss matching move", () => {
    const game = makeGame(
      [
        makePly(1, { side_to_move: "white", win_prob_loss: 6 }),
        makePly(3, { side_to_move: "white", win_prob_loss: 11 }),
        makePly(5, { side_to_move: "white", win_prob_loss: 19 }),
      ],
      {
        error_patterns: [
          {
            ply_number: 1,
            pattern_kind: "strategic_motif",
            pattern_key: "gave_up_bishop_pair_open",
            phase: "middlegame",
            win_prob_loss: 6,
          },
          {
            ply_number: 3,
            pattern_kind: "strategic_motif",
            pattern_key: "gave_up_bishop_pair_open",
            phase: "middlegame",
            win_prob_loss: 11,
          },
          {
            ply_number: 5,
            pattern_kind: "error_nature",
            pattern_key: "one_move_tactical_oversight",
            phase: "middlegame",
            win_prob_loss: 19,
          },
        ],
      }
    );

    const motifTarget = resolveDeepLinkTarget(
      game,
      makeDrilldown({
        strategic_motif: "gave_up_bishop_pair_open",
        analyzed_only: true,
      })
    );
    expect(motifTarget.targetPly).toBe(3);
    expect(motifTarget.reasonCode).toBe("strategic_motif");
    expect(motifTarget.contextHint).toContain("bishop pair");

    const natureTarget = resolveDeepLinkTarget(
      game,
      makeDrilldown({
        error_nature: "one_move_tactical_oversight",
        analyzed_only: true,
      })
    );
    expect(natureTarget.targetPly).toBe(5);
    expect(natureTarget.reasonCode).toBe("error_nature");
    expect(natureTarget.contextHint).toContain("One-move tactical oversight");
  });

  it("Spec 006 Rule 0c (P1-3): winning_unconverted checks pre-move B_{k-1} entry WP >= 85%", () => {
    // Player entered Rook endgame on ply 3 ALREADY winning (B_2 eval_win_prob_white = 90%),
    // and immediately threw it away on ply 3 (dropping to 52% with loss = 38%)!
    const game = makeGame(
      [
        makePly(1, { phase: "middlegame", eval_win_prob_white: 55 }),
        makePly(2, {
          phase: "middlegame",
          side_to_move: "black",
          eval_win_prob_white: 90,
        }),
        makePly(3, {
          phase: "endgame",
          side_to_move: "white",
          eval_win_prob_white: 52,
          win_prob_loss: 38,
        }),
        makePly(4, {
          phase: "endgame",
          side_to_move: "black",
          eval_win_prob_white: 48,
        }),
      ],
      {
        player_color: "white",
        player_result: "draw",
        analysis_summary: {
          engine_name: "Stockfish 17.1",
          analysis_depth: 14,
          multipv_count: 3,
          analyzed_at: "2026-12-08T10:00:00Z",
          initial_eval_cp: 0,
          initial_eval_mate: null,
          initial_eval_win_prob_white: 50,
          player_accuracy: 80,
          opponent_accuracy: 80,
          opening_accuracy: null,
          middlegame_accuracy: 85,
          endgame_accuracy: 62,
          player_acpl: 40,
          best_count: 2,
          good_count: 0,
          inaccuracy_count: 0,
          mistake_count: 0,
          blunder_count: 1,
          missed_opportunity_count: 0,
          critical_moments_count: 1,
          time_trouble_moves_count: 0,
          peak_win_prob: 90,
          worst_win_prob: 48,
          peak_advantage_cp: 400,
          worst_deficit_cp: -20,
          endgame_entry_type: "Rook",
          endgame_final_type: "Rook",
          endgame_entry_ply: 3,
          endgame_peak_wp: 90,
          endgame_worst_wp: 48,
        },
      }
    );

    const target = resolveDeepLinkTarget(
      game,
      makeDrilldown({
        endgame_type: "Rook",
        endgame_conversion_bucket: "winning_unconverted",
        analyzed_only: true,
      })
    );
    expect(target.targetPly).toBe(3);
    expect(target.reasonCode).toBe("endgame_type_slip");
    expect(target.contextHint).toContain("Rook endgame advantage slipped");
  });

  it("Spec 006 Rule 7 (P1-3): tilt_bucket / session_bucket jumps to critical moment on analyzed games and final on unanalyzed", () => {
    const analyzedTilt = makeGame([
      makePly(1, { side_to_move: "white", is_critical: false }),
      makePly(3, { side_to_move: "white", is_critical: true, win_prob_loss: 24 }),
      makePly(5, { side_to_move: "white", is_critical: false }),
    ]);
    const target = resolveDeepLinkTarget(
      analyzedTilt,
      makeDrilldown({ tilt_bucket: "after_2_plus_losses" })
    );
    expect(target.targetPly).toBe(3);
    expect(target.reasonCode).toBe("critical_moment");

    const unanalyzedSession = makeGame([makePly(1), makePly(2)], {
      analysis_status: "pending",
      analysis_summary: null,
    });
    const fallback = resolveDeepLinkTarget(
      unanalyzedSession,
      makeDrilldown({ session_bucket: "game_6_plus" })
    );
    expect(fallback.targetPly).toBe(2);
    expect(fallback.reasonCode).toBe("fallback_final");
  });

  it("Spec 007 Rule 0b-tactical: tactical_motif jumps to highest-loss matching tactical motif ply", () => {
    const game = makeGame(
      [
        makePly(1, { side_to_move: "white", win_prob_loss: 8 }),
        makePly(3, { side_to_move: "white", win_prob_loss: 22 }),
        makePly(5, { side_to_move: "white", win_prob_loss: 34 }),
      ],
      {
        error_patterns: [
          {
            ply_number: 1,
            pattern_kind: "tactical_motif",
            pattern_key: "hung_piece",
            phase: "middlegame",
            win_prob_loss: 8,
          },
          {
            ply_number: 3,
            pattern_kind: "tactical_motif",
            pattern_key: "hung_piece",
            phase: "middlegame",
            win_prob_loss: 22,
          },
          {
            ply_number: 5,
            pattern_kind: "tactical_motif",
            pattern_key: "back_rank_weakness",
            phase: "endgame",
            win_prob_loss: 34,
          },
        ],
      }
    );

    const hungTarget = resolveDeepLinkTarget(
      game,
      makeDrilldown({
        tactical_motif: "hung_piece",
        analyzed_only: true,
      })
    );
    expect(hungTarget.targetPly).toBe(3);
    expect(hungTarget.reasonCode).toBe("tactical_motif");
    expect(hungTarget.contextHint).toContain("Undefended piece");

    const backRankTarget = resolveDeepLinkTarget(
      game,
      makeDrilldown({
        tactical_motif: "back_rank_weakness",
        analyzed_only: true,
      })
    );
    expect(backRankTarget.targetPly).toBe(5);
    expect(backRankTarget.reasonCode).toBe("tactical_motif");
    expect(backRankTarget.contextHint).toContain("Back-rank");
  });
});
