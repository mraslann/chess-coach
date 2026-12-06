import { describe, expect, it } from "vitest";
import {
  applyMove,
  applySanLine,
  getBoardLegalityState,
  isPromotionMove,
} from "../chessRules";

describe("chessRules", () => {
  it("computes legal moves for standard start, castling, en passant, and pins", () => {
    const start = getBoardLegalityState(null, []);
    expect(start.turnColor).toBe("white");
    expect(start.isTerminal).toBe(false);
    expect(start.dests.get("e2")).toEqual(["e3", "e4"]);

    // Castling available (e1 -> g1)
    const castlingFen = "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1";
    const castling = getBoardLegalityState(castlingFen, []);
    expect(castling.dests.get("e1")).toContain("g1");
    expect(castling.dests.get("e1")).toContain("c1");
    const castled = applyMove(castlingFen, [], "e1", "g1");
    expect(castled?.san).toBe("O-O");

    // En passant capture
    const epMoves = ["e2e4", "a7a6", "e4e5", "d7d5"];
    const epState = getBoardLegalityState(null, epMoves);
    expect(epState.dests.get("e5")).toContain("d6");
    const epApplied = applyMove(null, epMoves, "e5", "d6");
    expect(epApplied?.san).toBe("exd6");

    // Absolute pin blocks moving pinned piece off file
    const pinFen = "4r1k1/8/8/8/8/8/4R3/4K3 w - - 0 1";
    const pinned = getBoardLegalityState(pinFen, []);
    expect(pinned.dests.get("e2")).not.toContain("d2");
    expect(pinned.dests.get("e2")).toContain("e8");
  });

  it("detects and applies pawn promotions cleanly", () => {
    const promoFen = "4k3/P7/8/8/8/8/8/4K3 w - - 0 1";
    expect(isPromotionMove(promoFen, [], "a7", "a8")).toBe(true);
    expect(isPromotionMove(promoFen, [], "e1", "e2")).toBe(false);

    const knightPromo = applyMove(promoFen, [], "a7", "a8", "n");
    expect(knightPromo?.uci).toBe("a7a8n");
    expect(knightPromo?.san).toBe("a8=N");
  });

  it("treats all 5 automatic terminal states as game-over with empty dests", () => {
    // 1. Checkmate (Fool's mate)
    const mate = getBoardLegalityState(null, ["f2f3", "e7e5", "g2g4", "d8h4"]);
    expect(mate.isTerminal).toBe(true);
    expect(mate.terminalReason).toBe("checkmate");
    expect(mate.dests.size).toBe(0);

    // 2. Stalemate
    const stale = getBoardLegalityState("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1", []);
    expect(stale.isTerminal).toBe(true);
    expect(stale.terminalReason).toBe("stalemate");
    expect(stale.dests.size).toBe(0);

    // 3. Insufficient material
    const insuff = getBoardLegalityState("4k3/8/8/8/8/8/8/4K3 w - - 0 1", []);
    expect(insuff.isTerminal).toBe(true);
    expect(insuff.terminalReason).toBe("insufficient_material");
    expect(insuff.dests.size).toBe(0);
    expect(applyMove("4k3/8/8/8/8/8/8/4K3 w - - 0 1", [], "e1", "e2")).toBeNull();

    // 4. Fivefold repetition
    const cycle = ["g1f3", "g8f6", "f3g1", "f6g8"];
    const fivefold = getBoardLegalityState(null, [
      ...cycle,
      ...cycle,
      ...cycle,
      ...cycle,
    ]);
    expect(fivefold.isTerminal).toBe(true);
    expect(fivefold.terminalReason).toBe("fivefold_repetition");
    expect(fivefold.dests.size).toBe(0);

    // 5. 75-move rule
    const seventyFive = getBoardLegalityState(
      "4k3/8/8/8/8/8/R7/4K3 w - - 150 90",
      []
    );
    expect(seventyFive.isTerminal).toBe(true);
    expect(seventyFive.terminalReason).toBe("seventyfive_moves");
    expect(seventyFive.dests.size).toBe(0);
  });

  it("handles custom initial_fen starting on Black move > 1 and replays SAN lines", () => {
    const customFen = "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 2 12";
    const applied = applySanLine(customFen, [], ["Nf6", "Bb5", "a6"]);
    expect(applied).toHaveLength(3);
    expect(applied[0]).toMatchObject({
      san: "Nf6",
      sideToMove: "black",
      moveNumber: 12,
    });
    expect(applied[1]).toMatchObject({
      san: "Bb5",
      sideToMove: "white",
      moveNumber: 13,
    });
  });
});
