import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { ShortcutsModal } from "../components/ShortcutsModal";
import { AnalysisLabView } from "../components/train/AnalysisLabView";
import { SparringOverlay } from "../components/train/SparringOverlay";
import { TrainView } from "../components/train/TrainView";
import {
  buildUrlForNavState,
  DEFAULT_APP_NAV_STATE,
  parseNavStateFromLocation,
} from "../utils/navigation";
import { STANDARD_START_FEN } from "../utils/format";
import { buildLabPgn, parseLabInput } from "../workbench/labPgn";

describe("Spec 014 — labPgn parser and serializer", () => {
  it("parses standard and custom endgame FEN strings", () => {
    const res = parseLabInput("4k3/8/8/8/8/8/4P3/4K3 w - - 0 1");
    expect(res.ok).toBe(true);
    if (res.ok) {
      expect(res.source).toBe("fen");
      expect(res.rootFen).toBe("4k3/8/8/8/8/8/4P3/4K3 w - - 0 1");
      expect(res.movesUci).toEqual([]);
    }
  });

  it("parses bare SAN move lists and full PGN with headers & comments", () => {
    const bare = parseLabInput("1. e4 e5 2. Nf3 Nc6 3. Bb5");
    expect(bare.ok).toBe(true);
    if (bare.ok) {
      expect(bare.source).toBe("pgn");
      expect(bare.rootFen).toBe(STANDARD_START_FEN);
      expect(bare.movesUci).toEqual(["e2e4", "e7e5", "g1f3", "b8c6", "f1b5"]);
    }

    const fullPgn = `[Event "Club Game"]
[White "Alice"]
[Black "Bob"]

1. d4 {Queen pawn} d5 2. c4 e6 *`;
    const parsed = parseLabInput(fullPgn);
    expect(parsed.ok).toBe(true);
    if (parsed.ok) {
      expect(parsed.label).toBe("Alice vs Bob");
      expect(parsed.movesUci).toEqual(["d2d4", "d7d5", "c2c4", "e7e6"]);
    }
  });

  it("parses PGN with custom starting [FEN] header", () => {
    const customFen = "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1";
    const pgn = `[SetUp "1"]\n[FEN "${customFen}"]\n\n1. e4 Ke7 *`;
    const parsed = parseLabInput(pgn);
    expect(parsed.ok).toBe(true);
    if (parsed.ok) {
      expect(parsed.rootFen).toBe(customFen);
      expect(parsed.movesUci).toEqual(["e2e4", "e8e7"]);
    }
  });

  it("rejects malformed FEN or gibberish gracefully", () => {
    const bad = parseLabInput("not-a-fen-or-pgn zzz 999");
    expect(bad.ok).toBe(false);
    if (!bad.ok) {
      expect(bad.error.length).toBeGreaterThan(5);
    }
  });

  it("serializes standard and custom-root Lab lines to valid PGN", () => {
    const stdPgn = buildLabPgn(STANDARD_START_FEN, ["e2e4", "c7c5"]);
    expect(stdPgn).toContain("1. e4 c5");
    expect(stdPgn).not.toContain("[SetUp");

    const customFen = "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1";
    const customPgn = buildLabPgn(customFen, ["e2e4", "e8e7"]);
    expect(customPgn).toContain('[SetUp "1"]');
    expect(customPgn).toContain(`[FEN "${customFen}"]`);
    expect(customPgn).toContain("1. e4 Ke7");
  });
});

describe("Spec 014 — Free Board URL navigation", () => {
  it("round-trips Practice Free Board and maps legacy ?tab=analyze and ?tab=train&trainMode=lab to practice board", () => {
    const url = buildUrlForNavState({
      ...DEFAULT_APP_NAV_STATE,
      tab: "practice",
      practiceMode: "board",
    });
    expect(url).toBe("/?tab=practice&mode=board");

    const parsed = parseNavStateFromLocation("?tab=analyze");
    expect(parsed.tab).toBe("practice");
    expect(parsed.practiceMode).toBe("board");

    const legacy = parseNavStateFromLocation("?tab=train&trainMode=lab");
    expect(legacy.tab).toBe("practice");
    expect(legacy.practiceMode).toBe("board");
  });
});

describe("Spec 014 — SparringOverlay free_play mode", () => {
  it("renders color switch, take back, and Open in Lab controls in free_play mode", () => {
    const html = renderToStaticMarkup(
      <SparringOverlay
        startingFen={STANDARD_START_FEN}
        playerColor="white"
        startWpPlayer={50}
        activeBand="club"
        activeBandLabel="Club (1400–1799)"
        mode="free_play"
        allowColorSwitch
        onExit={vi.fn()}
        onAnalyzePosition={vi.fn()}
      />
    );
    expect(html).toContain("Practice vs. Stockfish");
    expect(html).toContain("Play as");
    expect(html).toContain("Take back");
    expect(html).toContain("Restart position");
    expect(html).toContain("Open in Lab");
    expect(html).toContain("Stop practicing");
  });
});

describe("Spec 014 — AnalysisLabView and unified TrainView", () => {
  it("renders Analyze studio header, Load FEN / PGN, Export menu, Practice vs. Stockfish, and Ask coach", () => {
    const html = renderToStaticMarkup(
      <AnalysisLabView
        activeBand="club"
        activeBandLabel="Club (1400–1799)"
        engineName="Stockfish 17.1"
        onAskCoachLab={vi.fn()}
      />
    );
    expect(html).toContain("White to move");
    expect(html).toContain("Load FEN / PGN");
    expect(html).toContain("Export");
    expect(html).toContain("Practice vs. Stockfish");
    expect(html).toContain("Ask coach about position");
  });

  it("renders clean unified TrainView without double-stacked mode tabs", () => {
    const html = renderToStaticMarkup(
      <TrainView
        category="all"
        theme={null}
        refreshNonce={0}
        analysisBusy={false}
        onSelectCategory={vi.fn()}
        onSelectTheme={vi.fn()}
        onAnalyzeLatest50={vi.fn(async () => {})}
        onOpenStudyTab={vi.fn()}
        onOpenStudyGuide={vi.fn()}
        onOpenGameAtPly={vi.fn()}
        onDrilldown={vi.fn()}
        onAskCoachDrill={vi.fn()}
      />
    );
    expect(html).toContain("Train");
    expect(html).toContain("All due");
    expect(html).not.toContain("Train workspace mode");
  });

  it("renders ShortcutsModal cleanly without throwing", () => {
    const html = renderToStaticMarkup(
      <ShortcutsModal open={false} onOpenChange={vi.fn()} />
    );
    expect(typeof html).toBe("string");
  });
});
