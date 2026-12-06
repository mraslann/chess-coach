import { describe, expect, it } from "vitest";
import type { GameDetail } from "../../api/types";
import { applySanLine } from "../chessRules";
import {
  backToMainLine,
  canStepBackward,
  canStepForward,
  clearAllVariations,
  createInitialVariationState,
  deleteVariation,
  getActiveLineMovesUci,
  hasAnyVariations,
  insertContinuationAtAnchor,
  jumpToEnd,
  jumpToMainLinePly,
  jumpToStart,
  playMoveAtCursor,
  stepBackward,
  stepForward,
} from "../variationTree";

function makeGameDetail(
  sanMoves: string[],
  overrides: Partial<GameDetail> = {}
): GameDetail {
  const applied = applySanLine(overrides.initial_fen ?? null, [], sanMoves);
  return {
    id: 1,
    platform: "chesscom",
    external_game_id: "g-1",
    external_url: "https://chess.com/game/1",
    played_at: "2026-12-01T12:00:00Z",
    time_class: "rapid",
    time_control: "600",
    rated: true,
    rules: "chess",
    initial_fen: overrides.initial_fen ?? null,
    player_color: "white",
    white_username: "hero",
    white_rating: 1550,
    black_username: "opp",
    black_rating: 1540,
    opponent_username: "opp",
    opponent_rating: 1540,
    player_rating: 1550,
    player_result: "win",
    termination: "resigned",
    eco_code: "C50",
    opening_name: "Italian Game",
    ply_count: applied.length,
    move_count: Math.ceil(applied.length / 2),
    analysis_status: "analyzed",
    pgn: "",
    plies: applied.map((m, i) => ({
      ply_number: i + 1,
      side_to_move: m.sideToMove,
      san: m.san,
      uci: m.uci,
      fen: m.fen,
      clock_remaining_sec: 550 - i * 5,
      time_spent_sec: i >= 2 ? 5 : null,
    })),
    ...overrides,
  };
}

describe("variationTree", () => {
  it("matches exact main-line move without creating duplicate branch (FR-003)", () => {
    const game = makeGameDetail(["e4", "e5", "Nf3", "Nc6"]);
    let state = createInitialVariationState(1, game.plies.length);
    state = playMoveAtCursor(state, game, "e7", "e5");
    expect(state.cursor).toEqual({
      mode: "main",
      mainLinePly: 2,
      variationNodeId: null,
    });
    expect(hasAnyVariations(state)).toBe(false);
  });

  it("branches into side variations, deduplicates existing children, and nests sub-variations", () => {
    const game = makeGameDetail(["e4", "e5", "Nf3", "Nc6"]);
    let state = createInitialVariationState(1, game.plies.length);

    // Branch 1: 1... c5 instead of 1... e5
    state = playMoveAtCursor(state, game, "c7", "c5");
    expect(state.cursor.mode).toBe("variation");
    expect(state.cursor.mainLinePly).toBe(1);
    const c5Id = state.cursor.variationNodeId!;
    expect(state.nodes[c5Id].san).toBe("c5");

    // Continue inside branch: 2. Nf3
    state = playMoveAtCursor(state, game, "g1", "f3");
    const nf3Id = state.cursor.variationNodeId!;
    expect(state.nodes[nf3Id].parentNodeId).toBe(c5Id);

    // Step back to c5 and create nested sub-variation 2. Nc3
    state = stepBackward(state, game.plies.length);
    expect(state.cursor.variationNodeId).toBe(c5Id);
    state = playMoveAtCursor(state, game, "b1", "c3");
    const nc3Id = state.cursor.variationNodeId!;
    expect(state.nodes[c5Id].children).toEqual([nf3Id, nc3Id]);

    // Playing 2. Nf3 again from c5 jumps to existing child without duplication
    state = stepBackward(state, game.plies.length);
    state = playMoveAtCursor(state, game, "g1", "f3");
    expect(state.cursor.variationNodeId).toBe(nf3Id);
    expect(state.nodes[c5Id].children).toHaveLength(2);

    // FR-004: ArrowRight & End from multi-child node follow children[0]
    state = stepBackward(state, game.plies.length);
    expect(stepForward(state, game.plies.length).cursor.variationNodeId).toBe(
      nf3Id
    );
    expect(jumpToEnd(state, game.plies.length).cursor.variationNodeId).toBe(
      nf3Id
    );

    // ArrowLeft past first move of branch returns cleanly to main line ply 1
    state = stepBackward(state, game.plies.length);
    expect(state.cursor).toEqual({
      mode: "main",
      mainLinePly: 1,
      variationNodeId: null,
    });
  });

  it("stays at final main-line ply N on ArrowRight even when variations attach to N (FR-004)", () => {
    const game = makeGameDetail(["e4", "e5"]);
    let state = createInitialVariationState(2, game.plies.length);
    state = playMoveAtCursor(state, game, "g1", "f3");
    expect(state.cursor.mode).toBe("variation");

    state = backToMainLine(state, game.plies.length);
    expect(state.cursor).toEqual({
      mode: "main",
      mainLinePly: 2,
      variationNodeId: null,
    });
    expect(canStepForward(state, game.plies.length)).toBe(false);
    const afterRight = stepForward(state, game.plies.length);
    expect(afterRight.cursor).toEqual({
      mode: "main",
      mainLinePly: 2,
      variationNodeId: null,
    });
  });

  it("supports stepping inside variations branched from move 0 of a 0-move game (FR-004)", () => {
    const emptyGame = makeGameDetail([]);
    let state = createInitialVariationState(0, 0);
    expect(canStepBackward(state)).toBe(false);
    expect(canStepForward(state, 0)).toBe(false);

    state = playMoveAtCursor(state, emptyGame, "d2", "d4");
    const d4Id = state.cursor.variationNodeId!;
    state = playMoveAtCursor(state, emptyGame, "d7", "d5");
    const d5Id = state.cursor.variationNodeId!;

    expect(canStepBackward(state)).toBe(true);
    expect(canStepForward(state, 0)).toBe(false);

    state = stepBackward(state, 0);
    expect(state.cursor.variationNodeId).toBe(d4Id);
    expect(canStepBackward(state)).toBe(true);
    expect(canStepForward(state, 0)).toBe(true);

    state = jumpToEnd(state, 0);
    expect(state.cursor.variationNodeId).toBe(d5Id);

    state = jumpToStart(state, 0);
    expect(state.cursor).toEqual({
      mode: "main",
      mainLinePly: 0,
      variationNodeId: null,
    });
  });

  it("inserts PV continuations landing on move 1 or clicked token j (FR-005)", () => {
    const game = makeGameDetail(["e4", "e5", "Nf3", "Nc6"]);
    let state = createInitialVariationState(2, game.plies.length);

    // Clicking "Better:" / whole PV line lands on first move (index 0: Bc4)
    state = insertContinuationAtAnchor(
      state,
      game,
      { type: "main", mainLinePly: 2 },
      ["Bc4", "Bc5", "c3"],
      0
    );
    expect(state.cursor.mode).toBe("variation");
    expect(state.nodes[state.cursor.variationNodeId!].san).toBe("Bc4");
    // And stepping right advances through Bc5 -> c3
    const next1 = stepForward(state, game.plies.length);
    expect(state.nodes[next1.cursor.variationNodeId!].san).toBe("Bc5");

    // Clicking token j=2 ("c3") lands directly on c3 without duplicating Bc4/Bc5
    const landed = insertContinuationAtAnchor(
      state,
      game,
      { type: "main", mainLinePly: 2 },
      ["Bc4", "Bc5", "c3"],
      2
    );
    expect(landed.nodes[landed.cursor.variationNodeId!].san).toBe("c3");
    expect(landed.mainLineChildren[2]).toHaveLength(1);
    expect(getActiveLineMovesUci(landed, game)).toEqual([
      "e2e4",
      "e7e5",
      "f1c4",
      "f8c5",
      "c2c3",
    ]);
  });

  it("deletes individual variation cleanly and clears all variations", () => {
    const game = makeGameDetail(["e4", "e5", "Nf3", "Nc6"]);
    let state = createInitialVariationState(2, game.plies.length);
    state = playMoveAtCursor(state, game, "f1", "c4");
    const bc4Id = state.cursor.variationNodeId!;
    state = playMoveAtCursor(state, game, "g8", "f6");

    // Delete bc4 while inside its child -> returns cleanly to main line ply 2
    state = deleteVariation(state, bc4Id);
    expect(state.cursor).toEqual({
      mode: "main",
      mainLinePly: 2,
      variationNodeId: null,
    });
    expect(hasAnyVariations(state)).toBe(false);

    // Clear all variations from a branch
    state = jumpToMainLinePly(state, game.plies.length, 1);
    state = playMoveAtCursor(state, game, "c7", "c5");
    expect(hasAnyVariations(state)).toBe(true);
    state = clearAllVariations(state, game.plies.length);
    expect(hasAnyVariations(state)).toBe(false);
    expect(state.cursor).toEqual({
      mode: "main",
      mainLinePly: 1,
      variationNodeId: null,
    });
  });
});
