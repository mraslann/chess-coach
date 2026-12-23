import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { getRepertoireDrill, getTablebaseLookup } from "../api/client";
import {
  BoardSetupEditor,
  buildEditorFen,
  parseFenToEditorState,
  validateEditorPosition,
} from "../components/board/BoardSetupEditor";
import { RepertoireTreeView } from "../components/overview/RepertoireTreeView";
import { AnalysisLabView } from "../components/train/AnalysisLabView";
import {
  countFenPieces,
  isTablebaseEligibleFen,
} from "../components/workbench/TablebasePanel";
import { STANDARD_START_FEN } from "../utils/format";

afterEach(() => {
  vi.unstubAllGlobals();
});

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Spec 016 — Active Repertoire Trainer, Board Setup Editor & 7-Piece Tablebase", () => {
  it("parses, builds, and validates custom board editor FEN positions", () => {
    const start = parseFenToEditorState(STANDARD_START_FEN);
    expect(Object.keys(start.squares)).toHaveLength(32);
    expect(buildEditorFen(start.squares, "w", start.castling)).toBe(
      STANDARD_START_FEN
    );

    // Adjacent kings -> rejected
    const adjSquares = {
      e4: { color: "w" as const, type: "k" as const },
      e5: { color: "b" as const, type: "k" as const },
    };
    const adjFen = buildEditorFen(adjSquares, "w", {
      K: false,
      Q: false,
      k: false,
      q: false,
    });
    expect(validateEditorPosition(adjSquares, adjFen).valid).toBe(false);

    // Pawn on 8th rank -> rejected
    const badPawnSquares = {
      e1: { color: "w" as const, type: "k" as const },
      e8: { color: "b" as const, type: "k" as const },
      a8: { color: "w" as const, type: "p" as const },
    };
    const badPawnFen = buildEditorFen(badPawnSquares, "w", {
      K: false,
      Q: false,
      k: false,
      q: false,
    });
    expect(validateEditorPosition(badPawnSquares, badPawnFen).valid).toBe(
      false
    );

    // Valid 3-piece K+P vs K endgame (auto-prunes impossible castling rights)
    const kpSquares = {
      e6: { color: "w" as const, type: "k" as const },
      e7: { color: "w" as const, type: "p" as const },
      e1: { color: "b" as const, type: "k" as const },
    };
    const kpFen = buildEditorFen(kpSquares, "w", {
      K: true,
      Q: true,
      k: true,
      q: true,
    });
    expect(kpFen).toBe("8/4P3/4K3/8/8/8/8/4k3 w - - 0 1");
    expect(validateEditorPosition(kpSquares, kpFen).valid).toBe(true);
  });

  it("enforces <=7 piece and no-castling eligibility for Syzygy tablebase lookups", () => {
    expect(countFenPieces(STANDARD_START_FEN)).toBe(32);
    expect(isTablebaseEligibleFen(STANDARD_START_FEN)).toBe(false);
    expect(
      isTablebaseEligibleFen("4k2r/8/8/8/8/8/8/4K2R w Kk - 0 1")
    ).toBe(false);
    expect(
      isTablebaseEligibleFen("8/4P3/4K3/8/8/8/8/4k3 w - - 0 1")
    ).toBe(true);
  });

  it("renders BoardSetupEditor, Set up position CTA in Analyze & Drill this line CTA in RepertoireTreeView", () => {
    const editorHtml = renderToStaticMarkup(
      createElement(BoardSetupEditor, {
        initialFen: "8/4P3/4K3/8/8/8/8/4k3 w - - 0 1",
        orientation: "white",
        onApply: () => {},
        onCancel: () => {},
      })
    );
    expect(editorHtml).toContain("data-board-setup-editor");
    expect(editorHtml).toContain("7-piece tablebase eligible");
    expect(editorHtml).toContain("Analyze position");

    const labHtml = renderToStaticMarkup(
      createElement(AnalysisLabView, {
        activeBand: "club",
        activeBandLabel: "Club (1400–1799)",
        engineName: "Stockfish 17",
      })
    );
    expect(labHtml).toContain("Set up position");

    const repHtml = renderToStaticMarkup(
      createElement(RepertoireTreeView, {
        color: "white",
        overviewFilters: {
          platform: "all",
          time_class: "all",
          color: "both",
          rated: "rated_only",
          window: "last_30_games",
          rating_time_class: null,
        },
      })
    );
    expect(repHtml).toContain("Drill this line");
  });

  it("calls Spec 016 repertoire-drill and tablebase API endpoints cleanly", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse({
          color: "white",
          mode: "line",
          platform: "all",
          time_class: "all",
          rated: "rated_only",
          recency: "all",
          total_matching_games: 12,
          lines: [],
        })
      )
      .mockResolvedValueOnce(
        jsonResponse({
          fen: "8/4P3/4K3/8/8/8/8/4k3 w - - 0 1",
          eligible: true,
          available: true,
          piece_count: 3,
          reason: null,
          category: "win",
          dtz: 1,
          dtm: 11,
          checkmate: false,
          stalemate: false,
          insufficient_material: false,
          moves: [],
        })
      );
    vi.stubGlobal("fetch", fetchMock);

    const drill = await getRepertoireDrill({
      color: "white",
      moves_uci: ["e2e4", "c7c5"],
      mode: "line",
    });
    expect(drill.total_matching_games).toBe(12);

    const tb = await getTablebaseLookup("8/4P3/4K3/8/8/8/8/4k3 w - - 0 1");
    expect(tb.available).toBe(true);
    expect(tb.category).toBe("win");
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
