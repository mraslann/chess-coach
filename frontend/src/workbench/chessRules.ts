/**
 * Pure deterministic chess legality, promotion, SAN/UCI replay & 5-terminal-state wrapper
 * backed by chess.js (matching backend python-chess evaluate_terminal_position 1:1).
 */

import { Chess, type Move } from "chess.js";
import type { PlayerColor, TerminalReason } from "../api/types";
import { STANDARD_START_FEN } from "../utils/format";

export type PromotionPiece = "q" | "r" | "b" | "n";

export interface AppliedMoveResult {
  uci: string;
  san: string;
  fen: string;
  sideToMove: PlayerColor;
  moveNumber: number;
}

export interface BoardLegalityState {
  fen: string;
  turnColor: PlayerColor;
  inCheck: boolean;
  isTerminal: boolean;
  terminalReason: TerminalReason | null;
  dests: Map<string, string[]>;
}

function getHalfmoveClock(fen: string): number {
  const parts = fen.trim().split(/\s+/);
  if (parts.length < 5) return 0;
  const parsed = Number.parseInt(parts[4], 10);
  return Number.isFinite(parsed) ? parsed : 0;
}

function replayBoardWithHistory(
  rootFen: string | null | undefined,
  movesUci: string[]
): { chess: Chess; positionCounts: Map<string, number> } | null {
  const startFen = rootFen?.trim() || STANDARD_START_FEN;
  let chess: Chess;
  try {
    chess = new Chess(startFen);
  } catch {
    return null;
  }

  const positionCounts = new Map<string, number>();
  const bump = (hash: string) => {
    positionCounts.set(hash, (positionCounts.get(hash) ?? 0) + 1);
  };
  bump(chess.hash());

  for (const rawUci of movesUci) {
    const uci = rawUci.trim().toLowerCase();
    if (uci.length < 4) return null;
    const from = uci.slice(0, 2);
    const to = uci.slice(2, 4);
    const promotion = uci.length >= 5 ? uci.slice(4, 5) : undefined;
    try {
      const moved = chess.move({ from, to, promotion });
      if (!moved) return null;
      bump(chess.hash());
    } catch {
      return null;
    }
  }

  return { chess, positionCounts };
}

export function detectTerminalReasonFromState(
  chess: Chess,
  positionCounts: Map<string, number>
): TerminalReason | null {
  if (chess.isCheckmate()) {
    return "checkmate";
  }
  if (chess.isStalemate()) {
    return "stalemate";
  }
  if (chess.isInsufficientMaterial()) {
    return "insufficient_material";
  }
  const currentCount = positionCounts.get(chess.hash()) ?? 0;
  if (currentCount >= 5) {
    return "fivefold_repetition";
  }
  if (getHalfmoveClock(chess.fen()) >= 150) {
    return "seventyfive_moves";
  }
  return null;
}

export function getBoardLegalityState(
  rootFen: string | null | undefined,
  movesUci: string[]
): BoardLegalityState {
  const replayed = replayBoardWithHistory(rootFen, movesUci);
  if (!replayed) {
    return {
      fen: rootFen?.trim() || STANDARD_START_FEN,
      turnColor: "white",
      inCheck: false,
      isTerminal: true,
      terminalReason: null,
      dests: new Map(),
    };
  }

  const { chess, positionCounts } = replayed;
  const turnColor: PlayerColor = chess.turn() === "w" ? "white" : "black";
  const terminalReason = detectTerminalReasonFromState(chess, positionCounts);
  const isTerminal = terminalReason !== null;
  const dests = new Map<string, string[]>();

  if (!isTerminal) {
    const legalMoves = chess.moves({ verbose: true }) as Move[];
    for (const move of legalMoves) {
      const list = dests.get(move.from);
      if (list) {
        if (!list.includes(move.to)) {
          list.push(move.to);
        }
      } else {
        dests.set(move.from, [move.to]);
      }
    }
  }

  return {
    fen: chess.fen(),
    turnColor,
    inCheck: chess.inCheck(),
    isTerminal,
    terminalReason,
    dests,
  };
}

export function isPromotionMove(
  rootFen: string | null | undefined,
  movesUci: string[],
  from: string,
  to: string
): boolean {
  const replayed = replayBoardWithHistory(rootFen, movesUci);
  if (!replayed) return false;
  const { chess, positionCounts } = replayed;
  if (detectTerminalReasonFromState(chess, positionCounts) !== null) {
    return false;
  }

  const legalMoves = chess.moves({ verbose: true }) as Move[];
  return legalMoves.some(
    (m) => m.from === from && m.to === to && Boolean(m.promotion)
  );
}

export function applyMove(
  rootFen: string | null | undefined,
  movesUci: string[],
  from: string,
  to: string,
  promotion?: PromotionPiece
): AppliedMoveResult | null {
  const replayed = replayBoardWithHistory(rootFen, movesUci);
  if (!replayed) return null;
  const { chess, positionCounts } = replayed;
  if (detectTerminalReasonFromState(chess, positionCounts) !== null) {
    return null;
  }

  const sideToMove: PlayerColor = chess.turn() === "w" ? "white" : "black";
  const moveNumber = chess.moveNumber();

  try {
    const move = chess.move({
      from,
      to,
      promotion: promotion ?? undefined,
    });
    if (!move) return null;
    const uci = `${move.from}${move.to}${move.promotion ?? ""}`;
    return {
      uci,
      san: move.san,
      fen: chess.fen(),
      sideToMove,
      moveNumber,
    };
  } catch {
    return null;
  }
}

export function applySanLine(
  rootFen: string | null | undefined,
  movesUci: string[],
  sanMoves: string[]
): AppliedMoveResult[] {
  const replayed = replayBoardWithHistory(rootFen, movesUci);
  if (!replayed) return [];
  const { chess, positionCounts } = replayed;

  const results: AppliedMoveResult[] = [];
  for (const rawSan of sanMoves) {
    if (detectTerminalReasonFromState(chess, positionCounts) !== null) {
      break;
    }
    const san = rawSan.trim();
    if (!san) break;
    const sideToMove: PlayerColor = chess.turn() === "w" ? "white" : "black";
    const moveNumber = chess.moveNumber();
    try {
      const move = chess.move(san);
      if (!move) break;
      positionCounts.set(chess.hash(), (positionCounts.get(chess.hash()) ?? 0) + 1);
      results.push({
        uci: `${move.from}${move.to}${move.promotion ?? ""}`,
        san: move.san,
        fen: chess.fen(),
        sideToMove,
        moveNumber,
      });
    } catch {
      break;
    }
  }
  return results;
}

export function uciToSquares(
  uci: string | null | undefined
): [string, string] | null {
  const trimmed = uci?.trim().toLowerCase() ?? "";
  if (trimmed.length < 4) return null;
  return [trimmed.slice(0, 2), trimmed.slice(2, 4)];
}
