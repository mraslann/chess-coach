/**
 * FEN & PGN parsing and serialization helpers for the Analysis Lab (Spec 014).
 */

import { Chess } from "chess.js";
import { STANDARD_START_FEN } from "../utils/format";

export interface ParsedLabPosition {
  ok: true;
  rootFen: string;
  movesUci: string[];
  source: "fen" | "pgn";
  label: string;
}

export interface ParsedLabError {
  ok: false;
  error: string;
}

export type ParseLabInputResult = ParsedLabPosition | ParsedLabError;

function looksLikeFen(trimmed: string): boolean {
  if (trimmed.includes("\n") || trimmed.startsWith("[")) {
    return false;
  }
  const fields = trimmed.split(/\s+/);
  if (fields.length < 2 || fields.length > 6) {
    return false;
  }
  return fields[0].split("/").length === 8;
}

function normalizeFenCandidate(trimmed: string): string {
  const parts = trimmed.split(/\s+/);
  if (parts.length === 4) {
    return `${parts.join(" ")} 0 1`;
  }
  if (parts.length === 5) {
    return `${parts.join(" ")} 1`;
  }
  return trimmed;
}

/**
 * Parse a user-pasted FEN string, full PGN (with headers/comments/setup FEN),
 * or bare SAN move sequence (e.g. "1. e4 e5 2. Nf3 Nc6") into a validated
 * rootFen + movesUci sequence.
 */
export function parseLabInput(raw: string): ParseLabInputResult {
  const trimmed = raw.trim();
  if (!trimmed) {
    return { ok: false, error: "Paste a FEN position or PGN moves to load." };
  }

  // 1. Try FEN first when the text matches FEN placement syntax
  if (looksLikeFen(trimmed)) {
    const candidate = normalizeFenCandidate(trimmed);
    try {
      const board = new Chess(candidate);
      return {
        ok: true,
        rootFen: board.fen(),
        movesUci: [],
        source: "fen",
        label: "Custom FEN",
      };
    } catch {
      return {
        ok: false,
        error: "Invalid FEN position — check piece placement, side to move, and kings.",
      };
    }
  }

  // 2. Try PGN (handles full PGNs, [FEN "..."] setups, comments, NAGs, and bare move lists)
  try {
    const chess = new Chess();
    chess.loadPgn(trimmed);
    const verboseMoves = chess.history({ verbose: true });
    const headers = chess.getHeaders();
    const headerFen = headers["FEN"]?.trim();

    let rootFen = STANDARD_START_FEN;
    if (headerFen) {
      const checkBoard = new Chess(headerFen);
      rootFen = checkBoard.fen();
    }

    if (verboseMoves.length === 0 && !headerFen) {
      return {
        ok: false,
        error: "Could not find any legal chess moves or a valid FEN.",
      };
    }

    const movesUci = verboseMoves.map(
      (mv) => `${mv.from}${mv.to}${mv.promotion ?? ""}`
    );

    const white = headers["White"]?.trim();
    const black = headers["Black"]?.trim();
    const label =
      white && black && white !== "?" && black !== "?"
        ? `${white} vs ${black}`
        : headerFen
          ? "Custom PGN position"
          : `Loaded PGN (${Math.ceil(movesUci.length / 2)} ${
              Math.ceil(movesUci.length / 2) === 1 ? "move" : "moves"
            })`;

    return {
      ok: true,
      rootFen,
      movesUci,
      source: "pgn",
      label,
    };
  } catch {
    return {
      ok: false,
      error: "Could not parse input as a valid FEN or PGN move list.",
    };
  }
}

/**
 * Serialize the current Analysis Lab line into a standards-compliant PGN string.
 */
export function buildLabPgn(
  rootFen: string,
  movesUci: string[],
  title?: string
): string {
  const normalizedRoot = rootFen.trim() || STANDARD_START_FEN;
  const isCustomRoot = normalizedRoot !== STANDARD_START_FEN;
  const chess = new Chess(normalizedRoot);

  chess.setHeader("Event", title?.trim() || "Chess Study Room Analysis Lab");
  chess.setHeader("Site", "Chess Study Room");
  if (isCustomRoot) {
    chess.setHeader("SetUp", "1");
    chess.setHeader("FEN", normalizedRoot);
  }

  for (const rawUci of movesUci) {
    const cleaned = rawUci.trim().toLowerCase();
    if (cleaned.length < 4) break;
    const from = cleaned.slice(0, 2);
    const to = cleaned.slice(2, 4);
    const promotion = cleaned.length >= 5 ? cleaned[4] : undefined;
    try {
      const applied = chess.move({ from, to, promotion });
      if (!applied) break;
    } catch {
      break;
    }
  }

  return chess.pgn({ newline: "\n" }).trim() + "\n";
}
