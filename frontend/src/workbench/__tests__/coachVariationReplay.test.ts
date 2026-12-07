import { describe, expect, it } from "vitest";
import type { GameDetail } from "../../api/types";
import { STANDARD_START_FEN } from "../../utils/format";
import { applySanLine } from "../chessRules";
import {
  clearAllVariations,
  createInitialVariationState,
  getActiveBoardSnapshot,
  getActiveVariationBranchUci,
  insertContinuationWithAnchorVariation,
  playMoveAtCursor,
} from "../variationTree";

function makeSampleGameDetail(): GameDetail {
  const moves = applySanLine(STANDARD_START_FEN, [], ["d4", "d5", "Bf4", "Nf6"]);
  return {
    id: 42,
    platform: "chesscom",
    external_game_id: "g-42",
    external_url: "https://www.chess.com/game/live/42",
    played_at: "2026-12-07T00:00:00Z",
    time_class: "rapid",
    time_control: "600",
    rated: true,
    rules: "chess",
    initial_fen: null,
    player_color: "white",
    white_username: "LocalPlayer",
    white_rating: 1520,
    black_username: "ClubOpp",
    black_rating: 1510,
    opponent_username: "ClubOpp",
    opponent_rating: 1510,
    player_rating: 1520,
    player_result: "win",
    termination: "resigned",
    eco_code: "D02",
    opening_name: "London System",
    ply_count: moves.length,
    move_count: 2,
    analysis_status: "analyzed",
    player_accuracy: 85.0,
    analysis_depth: 14,
    pgn: "1. d4 d5 2. Bf4 Nf6 *",
    plies: moves.map((m, idx) => ({
      ply_number: idx + 1,
      side_to_move: m.sideToMove,
      san: m.san,
      uci: m.uci,
      fen: m.fen,
      clock_remaining_sec: 580,
      time_spent_sec: idx >= 2 ? 12 : null,
      eval_cp: 25,
      eval_mate: null,
      eval_win_prob_white: 52,
      win_prob_loss: 0,
      cpl: 0,
      best_move_uci: m.uci,
      best_move_san: m.san,
      top_pvs: null,
      phase: "opening",
      classification: "best",
      is_critical: false,
      is_time_trouble: false,
    })),
    analysis_summary: null,
    analysis_error: null,
    analysis_target_depth: null,
  };
}

describe("Spec 005 Coach Variation Replay & Anchor Reconstruction", () => {
  it("extracts ordered variation branch UCI moves and reconstructs them after reload", () => {
    const detail = makeSampleGameDetail();
    // Start at ply 2 (after 1. d4 d5) and play custom variation 2. c4 e6
    let state = createInitialVariationState(2, detail.plies.length);
    expect(getActiveVariationBranchUci(state)).toEqual([]);

    state = playMoveAtCursor(state, detail, "c2", "c4");
    state = playMoveAtCursor(state, detail, "e7", "e6");
    const savedBranchUci = getActiveVariationBranchUci(state);
    expect(savedBranchUci).toEqual(["c2c4", "e7e6"]);

    // Simulate page reload / cleared variations
    const freshAfterReload = clearAllVariations(state, detail.plies.length);
    expect(Object.keys(freshAfterReload.nodes)).toHaveLength(0);

    // Click verified coach variation attachment anchored at (ply=2, branch=["c2c4","e7e6"]) -> ["Nc3", "Nf6"]
    const replayed = insertContinuationWithAnchorVariation(
      freshAfterReload,
      detail,
      2,
      savedBranchUci,
      ["Nc3", "Nf6"],
      0
    );
    expect(replayed.cursor.mode).toBe("variation");
    expect(replayed.cursor.mainLinePly).toBe(2);
    // Landing on move 0 of continuation ("Nc3") after reconstructed ["c2c4", "e7e6"]
    expect(getActiveVariationBranchUci(replayed)).toEqual([
      "c2c4",
      "e7e6",
      "b1c3",
    ]);
    const snap = getActiveBoardSnapshot(replayed, detail);
    expect(snap.lastMove).toEqual(["b1", "c3"]);
  });

  it("replays verified CC0 opening book lines cleanly from start", () => {
    const alapin = applySanLine(STANDARD_START_FEN, [], [
      "e4",
      "c5",
      "c3",
      "Nf6",
      "e5",
      "Nd5",
    ]);
    expect(alapin).toHaveLength(6);
    expect(alapin[5].san).toBe("Nd5");

    const slav = applySanLine(STANDARD_START_FEN, [], [
      "d4",
      "d5",
      "c4",
      "c6",
      "Nf3",
      "Nf6",
    ]);
    expect(slav).toHaveLength(6);
    expect(slav[5].san).toBe("Nf6");
  });
});
