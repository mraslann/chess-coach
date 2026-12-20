import { describe, expect, it } from "vitest";
import { safeChessComHref } from "../safeUrl";

describe("safeChessComHref", () => {
  it("accepts clean https Chess.com URLs", () => {
    expect(safeChessComHref("https://www.chess.com/game/live/12345")).toBe(
      "https://www.chess.com/game/live/12345"
    );
    expect(safeChessComHref("https://chess.com/member/alice")).toBe(
      "https://chess.com/member/alice"
    );
  });

  it("rejects javascript, data, http, foreign hosts, and credentialed URLs", () => {
    expect(safeChessComHref("javascript:alert(1)")).toBeNull();
    expect(safeChessComHref("data:text/html,<script>alert(1)</script>")).toBeNull();
    expect(safeChessComHref("http://www.chess.com/game/live/12345")).toBeNull();
    expect(safeChessComHref("https://evil.example/chess.com")).toBeNull();
    expect(safeChessComHref("https://notchess.com/game/1")).toBeNull();
    expect(safeChessComHref("https://user:pass@www.chess.com/game/1")).toBeNull();
    expect(safeChessComHref("")).toBeNull();
    expect(safeChessComHref(null)).toBeNull();
  });
});
