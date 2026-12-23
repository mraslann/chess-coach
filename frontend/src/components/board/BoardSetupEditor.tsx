import { useMemo, useState } from "react";
import { Chess } from "chess.js";
import { Eraser, Hand, RotateCcw, Trash2 } from "lucide-react";
import { STANDARD_START_FEN } from "../../utils/format";
import "./chessboard.css";

type PieceColorCode = "w" | "b";
type PieceTypeCode = "k" | "q" | "r" | "b" | "n" | "p";

export interface EditorPiece {
  color: PieceColorCode;
  type: PieceTypeCode;
}

type EditorBrush =
  | { kind: "move" }
  | { kind: "erase" }
  | { kind: "piece"; color: PieceColorCode; type: PieceTypeCode };

interface CastlingRights {
  K: boolean;
  Q: boolean;
  k: boolean;
  q: boolean;
}

const FILES = ["a", "b", "c", "d", "e", "f", "g", "h"] as const;
const RANKS_WHITE = [8, 7, 6, 5, 4, 3, 2, 1] as const;
const RANKS_BLACK = [1, 2, 3, 4, 5, 6, 7, 8] as const;

const PIECE_TYPES: { code: PieceTypeCode; role: string; label: string }[] = [
  { code: "k", role: "king", label: "King" },
  { code: "q", role: "queen", label: "Queen" },
  { code: "r", role: "rook", label: "Rook" },
  { code: "b", role: "bishop", label: "Bishop" },
  { code: "n", role: "knight", label: "Knight" },
  { code: "p", role: "pawn", label: "Pawn" },
];

const ROLE_BY_CODE: Record<PieceTypeCode, string> = {
  k: "king",
  q: "queen",
  r: "rook",
  b: "bishop",
  n: "knight",
  p: "pawn",
};

export function parseFenToEditorState(fen: string): {
  squares: Record<string, EditorPiece>;
  sideToMove: PieceColorCode;
  castling: CastlingRights;
} {
  const parts = (fen || STANDARD_START_FEN).trim().split(/\s+/);
  const placement = parts[0] || STANDARD_START_FEN.split(" ")[0];
  const sideToMove: PieceColorCode = parts[1] === "b" ? "b" : "w";
  const castlingStr = parts[2] || "-";

  const squares: Record<string, EditorPiece> = {};
  const rows = placement.split("/");
  for (let r = 0; r < Math.min(8, rows.length); r += 1) {
    const rankNum = 8 - r;
    let fileIdx = 0;
    for (const ch of rows[r]) {
      if (ch >= "1" && ch <= "8") {
        fileIdx += Number.parseInt(ch, 10);
      } else if (fileIdx < 8) {
        const lower = ch.toLowerCase() as PieceTypeCode;
        if (lower in ROLE_BY_CODE) {
          const sq = `${FILES[fileIdx]}${rankNum}`;
          squares[sq] = {
            color: ch === ch.toUpperCase() ? "w" : "b",
            type: lower,
          };
        }
        fileIdx += 1;
      }
    }
  }

  return {
    squares,
    sideToMove,
    castling: {
      K: castlingStr.includes("K"),
      Q: castlingStr.includes("Q"),
      k: castlingStr.includes("k"),
      q: castlingStr.includes("q"),
    },
  };
}

export function buildEditorFen(
  squares: Record<string, EditorPiece>,
  sideToMove: PieceColorCode,
  castling: CastlingRights
): string {
  const rows: string[] = [];
  for (let rankNum = 8; rankNum >= 1; rankNum -= 1) {
    let rowStr = "";
    let empty = 0;
    for (let fileIdx = 0; fileIdx < 8; fileIdx += 1) {
      const piece = squares[`${FILES[fileIdx]}${rankNum}`];
      if (!piece) {
        empty += 1;
      } else {
        if (empty > 0) {
          rowStr += String(empty);
          empty = 0;
        }
        rowStr +=
          piece.color === "w"
            ? piece.type.toUpperCase()
            : piece.type.toLowerCase();
      }
    }
    if (empty > 0) rowStr += String(empty);
    rows.push(rowStr);
  }

  // Only emit castling rights that are structurally consistent with King/Rook squares
  const wKingHome =
    squares.e1?.color === "w" && squares.e1?.type === "k";
  const bKingHome =
    squares.e8?.color === "b" && squares.e8?.type === "k";
  let castlingField = "";
  if (
    castling.K &&
    wKingHome &&
    squares.h1?.color === "w" &&
    squares.h1?.type === "r"
  ) {
    castlingField += "K";
  }
  if (
    castling.Q &&
    wKingHome &&
    squares.a1?.color === "w" &&
    squares.a1?.type === "r"
  ) {
    castlingField += "Q";
  }
  if (
    castling.k &&
    bKingHome &&
    squares.h8?.color === "b" &&
    squares.h8?.type === "r"
  ) {
    castlingField += "k";
  }
  if (
    castling.q &&
    bKingHome &&
    squares.a8?.color === "b" &&
    squares.a8?.type === "r"
  ) {
    castlingField += "q";
  }
  if (!castlingField) castlingField = "-";

  return `${rows.join("/")} ${sideToMove} ${castlingField} - 0 1`;
}

export function validateEditorPosition(
  squares: Record<string, EditorPiece>,
  fen: string
): { valid: boolean; error: string | null } {
  let whiteKings = 0;
  let blackKings = 0;
  let wKingCoords: [number, number] | null = null;
  let bKingCoords: [number, number] | null = null;

  for (const [sq, piece] of Object.entries(squares)) {
    const fileIdx = FILES.indexOf(sq[0] as (typeof FILES)[number]);
    const rankNum = Number.parseInt(sq[1], 10);
    if (piece.type === "p" && (rankNum === 1 || rankNum === 8)) {
      return { valid: false, error: "Pawns cannot sit on the 1st or 8th rank." };
    }
    if (piece.type === "k") {
      if (piece.color === "w") {
        whiteKings += 1;
        wKingCoords = [fileIdx, rankNum];
      } else {
        blackKings += 1;
        bKingCoords = [fileIdx, rankNum];
      }
    }
  }

  if (whiteKings !== 1 || blackKings !== 1) {
    return {
      valid: false,
      error: "Place exactly one White King and one Black King.",
    };
  }
  if (
    wKingCoords &&
    bKingCoords &&
    Math.abs(wKingCoords[0] - bKingCoords[0]) <= 1 &&
    Math.abs(wKingCoords[1] - bKingCoords[1]) <= 1
  ) {
    return { valid: false, error: "Kings cannot stand on adjacent squares." };
  }

  try {
    const chess = new Chess(fen);
    // Ensure opponent king is not already left in check
    const parts = chess.fen().split(" ");
    const oppTurn = parts[1] === "w" ? "b" : "w";
    const oppBoard = new Chess(`${parts[0]} ${oppTurn} - - 0 1`);
    if (oppBoard.inCheck()) {
      return {
        valid: false,
        error: `${oppTurn === "w" ? "White" : "Black"} is already in check with ${parts[1] === "w" ? "White" : "Black"} to move.`,
      };
    }
    return { valid: true, error: null };
  } catch {
    return { valid: false, error: "Position is not legal." };
  }
}

export interface BoardSetupEditorProps {
  initialFen: string;
  orientation: "white" | "black";
  onApply: (fen: string) => void;
  onCancel: () => void;
}

export function BoardSetupEditor({
  initialFen,
  orientation,
  onApply,
  onCancel,
}: BoardSetupEditorProps) {
  const initial = useMemo(() => parseFenToEditorState(initialFen), [initialFen]);
  const [squares, setSquares] = useState<Record<string, EditorPiece>>(
    initial.squares
  );
  const [sideToMove, setSideToMove] = useState<PieceColorCode>(
    initial.sideToMove
  );
  const [castling, setCastling] = useState<CastlingRights>(initial.castling);
  const [boardOrientation, setBoardOrientation] = useState<"white" | "black">(
    orientation
  );
  const [brush, setBrush] = useState<EditorBrush>({ kind: "move" });
  const [selectedSquare, setSelectedSquare] = useState<string | null>(null);

  const builtFen = useMemo(
    () => buildEditorFen(squares, sideToMove, castling),
    [squares, sideToMove, castling]
  );

  const validation = useMemo(
    () => validateEditorPosition(squares, builtFen),
    [squares, builtFen]
  );

  const pieceCount = Object.keys(squares).length;

  function placePieceOnSquare(
    sq: string,
    color: PieceColorCode,
    type: PieceTypeCode
  ) {
    setSquares((prev) => {
      const next = { ...prev };
      const existing = next[sq];
      // Clicking a square that already holds the exact same brush piece removes it
      if (existing && existing.color === color && existing.type === type) {
        delete next[sq];
        return next;
      }
      // Enforce single king per side automatically for effortless setup
      if (type === "k") {
        for (const [kSq, p] of Object.entries(next)) {
          if (p.color === color && p.type === "k") {
            delete next[kSq];
          }
        }
      }
      next[sq] = { color, type };
      return next;
    });
  }

  function handleSquareClick(sq: string) {
    if (brush.kind === "erase") {
      setSquares((prev) => {
        if (!prev[sq]) return prev;
        const next = { ...prev };
        delete next[sq];
        return next;
      });
      setSelectedSquare(null);
      return;
    }

    if (brush.kind === "piece") {
      placePieceOnSquare(sq, brush.color, brush.type);
      setSelectedSquare(null);
      return;
    }

    // Move brush: pick up a piece or drop it on target square
    if (selectedSquare === null) {
      if (squares[sq]) {
        setSelectedSquare(sq);
      }
      return;
    }
    if (selectedSquare === sq) {
      setSelectedSquare(null);
      return;
    }
    setSquares((prev) => {
      const moving = prev[selectedSquare];
      if (!moving) return prev;
      const next = { ...prev };
      delete next[selectedSquare];
      next[sq] = moving;
      return next;
    });
    setSelectedSquare(null);
  }

  function handleSquareRightClick(sq: string) {
    setSquares((prev) => {
      if (!prev[sq]) return prev;
      const next = { ...prev };
      delete next[sq];
      return next;
    });
    if (selectedSquare === sq) setSelectedSquare(null);
  }

  function handleClearBoard() {
    setSquares({
      e1: { color: "w", type: "k" },
      e8: { color: "b", type: "k" },
    });
    setCastling({ K: false, Q: false, k: false, q: false });
    setSelectedSquare(null);
  }

  function handleStartingPosition() {
    const start = parseFenToEditorState(STANDARD_START_FEN);
    setSquares(start.squares);
    setSideToMove("w");
    setCastling({ K: true, Q: true, k: true, q: true });
    setSelectedSquare(null);
  }

  const ranks = boardOrientation === "white" ? RANKS_WHITE : RANKS_BLACK;
  const files = boardOrientation === "white" ? FILES : [...FILES].reverse();

  return (
    <div
      data-board-setup-editor="true"
      className="grid grid-cols-1 lg:grid-cols-[minmax(0,512px)_minmax(0,1fr)] gap-8 xl:gap-11 items-start"
    >
      {/* Left: Interactive 8x8 Setup Board */}
      <div className="space-y-3">
        <div
          role="grid"
          aria-label="Board setup editor"
          className="w-full aspect-square rounded-[4px] overflow-hidden border border-[#342F28] grid grid-cols-8 grid-rows-8 select-none shadow-[0_12px_36px_rgba(0,0,0,0.4)]"
        >
          {ranks.map((rank, rIdx) =>
            files.map((file, fIdx) => {
              const sq = `${file}${rank}`;
              const isLight = (FILES.indexOf(file) + rank) % 2 === 1;
              const piece = squares[sq];
              const isSelected = selectedSquare === sq;
              return (
                <button
                  key={sq}
                  type="button"
                  aria-label={`Square ${sq}${piece ? ` ${piece.color === "w" ? "white" : "black"} ${ROLE_BY_CODE[piece.type]}` : ""}`}
                  onClick={() => handleSquareClick(sq)}
                  onContextMenu={(e) => {
                    e.preventDefault();
                    handleSquareRightClick(sq);
                  }}
                  className="relative w-full h-full flex items-center justify-center focus:outline-none cursor-pointer"
                  style={{
                    backgroundColor: isSelected
                      ? "#C89B54"
                      : isLight
                        ? "#DFD5C5"
                        : "#8C6F55",
                  }}
                >
                  {piece && (
                    <span
                      className={`cc-promo-piece ${ROLE_BY_CODE[piece.type]} ${
                        piece.color === "w" ? "white" : "black"
                      } w-full h-full block`}
                    />
                  )}
                  {fIdx === 0 && (
                    <span
                      className={`pointer-events-none absolute top-0.5 left-1 text-[9.5px] font-bold leading-none ${
                        isLight ? "text-[#7A6048]" : "text-[#E5DBC9]"
                      }`}
                    >
                      {rank}
                    </span>
                  )}
                  {rIdx === 7 && (
                    <span
                      className={`pointer-events-none absolute bottom-0.5 right-1 text-[9.5px] font-bold leading-none ${
                        isLight ? "text-[#7A6048]" : "text-[#E5DBC9]"
                      }`}
                    >
                      {file}
                    </span>
                  )}
                </button>
              );
            })
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 text-[12px] text-[#8E887E]">
          <span>
            Click squares to place · right-click any square to erase
          </span>
          <button
            type="button"
            onClick={() =>
              setBoardOrientation((o) => (o === "white" ? "black" : "white"))
            }
            className="hover:text-[#EFECE6] cursor-pointer"
          >
            Flip board
          </button>
        </div>
      </div>

      {/* Right: Piece Palette, Side to Move, Castling & Validation */}
      <div className="min-w-0 space-y-5">
        <div className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-[13px] font-semibold text-[#EFECE6]">
              Piece palette
            </h2>
            <span className="text-[11.5px] text-[#7D776E] tabular">
              {pieceCount} {pieceCount === 1 ? "piece" : "pieces"}
              {pieceCount <= 7 && " · 7-piece tablebase eligible"}
            </span>
          </div>

          {/* Tools row: Pointer / Eraser */}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setBrush({ kind: "move" });
                setSelectedSquare(null);
              }}
              className={`h-8 px-3 rounded-[4px] border text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer ${
                brush.kind === "move"
                  ? "bg-[#26221C] border-[#C89B54] text-[#EFECE6]"
                  : "bg-[#161513] border-[#2A2722] text-[#9A948A] hover:text-[#EFECE6]"
              }`}
            >
              <Hand className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Move piece</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setBrush({ kind: "erase" });
                setSelectedSquare(null);
              }}
              className={`h-8 px-3 rounded-[4px] border text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer ${
                brush.kind === "erase"
                  ? "bg-[#2A1D1D] border-[#CA6C6C] text-[#EFECE6]"
                  : "bg-[#161513] border-[#2A2722] text-[#9A948A] hover:text-[#EFECE6]"
              }`}
            >
              <Eraser className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Erase</span>
            </button>
          </div>

          {/* White & Black piece selectors */}
          {(
            [
              ["w", "White pieces"],
              ["b", "Black pieces"],
            ] as const
          ).map(([colorCode, groupLabel]) => (
            <div key={colorCode} className="space-y-1.5">
              <div className="text-[11.5px] text-[#8E887E]">{groupLabel}</div>
              <div className="grid grid-cols-6 gap-1.5">
                {PIECE_TYPES.map((p) => {
                  const active =
                    brush.kind === "piece" &&
                    brush.color === colorCode &&
                    brush.type === p.code;
                  return (
                    <button
                      key={`${colorCode}-${p.code}`}
                      type="button"
                      aria-label={`Select ${colorCode === "w" ? "White" : "Black"} ${p.label}`}
                      onClick={() => {
                        setBrush({
                          kind: "piece",
                          color: colorCode,
                          type: p.code,
                        });
                        setSelectedSquare(null);
                      }}
                      className={`h-11 rounded-[4px] border flex items-center justify-center transition-colors cursor-pointer ${
                        active
                          ? "bg-[#30281E] border-[#C89B54]"
                          : "bg-[#1A1815] border-[#292621] hover:border-[#3D3831]"
                      }`}
                    >
                      <span
                        className={`cc-promo-piece ${p.role} ${
                          colorCode === "w" ? "white" : "black"
                        } w-8 h-8 block`}
                      />
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </div>

        {/* Presets */}
        <div className="pt-4 border-t border-[#23201C] flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleStartingPosition}
            className="h-8 px-3 rounded-[4px] border border-[#2B2822] bg-[#161513] hover:bg-[#1E1C19] text-xs text-[#D6D1C7] inline-flex items-center gap-1.5 cursor-pointer"
          >
            <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Starting position</span>
          </button>
          <button
            type="button"
            onClick={handleClearBoard}
            className="h-8 px-3 rounded-[4px] border border-[#2B2822] bg-[#161513] hover:bg-[#1E1C19] text-xs text-[#D6D1C7] inline-flex items-center gap-1.5 cursor-pointer"
          >
            <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Kings only</span>
          </button>
        </div>

        {/* Side to move & Castling */}
        <div className="pt-4 border-t border-[#23201C] grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div className="space-y-1.5">
            <span className="block text-[11.5px] font-medium text-[#9A948A]">
              Side to move
            </span>
            <div className="grid grid-cols-2 gap-1.5">
              {(
                [
                  ["w", "White"],
                  ["b", "Black"],
                ] as const
              ).map(([code, label]) => (
                <button
                  key={code}
                  type="button"
                  onClick={() => setSideToMove(code)}
                  className={`h-8 rounded-[4px] border text-xs font-medium cursor-pointer ${
                    sideToMove === code
                      ? "bg-[#26221C] border-[#C89B54] text-[#EFECE6]"
                      : "bg-[#161513] border-[#2A2722] text-[#8E887E] hover:text-[#EFECE6]"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div className="space-y-1.5">
            <span className="block text-[11.5px] font-medium text-[#9A948A]">
              Castling rights
            </span>
            <div className="flex flex-wrap items-center gap-2 text-xs text-[#D6D1C7]">
              {(
                [
                  ["K", "W O-O"],
                  ["Q", "W O-O-O"],
                  ["k", "B O-O"],
                  ["q", "B O-O-O"],
                ] as const
              ).map(([key, label]) => (
                <label
                  key={key}
                  className="inline-flex items-center gap-1.5 cursor-pointer select-none"
                >
                  <input
                    type="checkbox"
                    checked={castling[key]}
                    onChange={(e) =>
                      setCastling((prev) => ({
                        ...prev,
                        [key]: e.target.checked,
                      }))
                    }
                    className="h-3.5 w-3.5 accent-[#C89B54]"
                  />
                  <span>{label}</span>
                </label>
              ))}
            </div>
          </div>
        </div>

        {/* Live FEN readout & Validation */}
        <div className="pt-4 border-t border-[#23201C] space-y-2">
          <div className="text-[11px] uppercase tracking-wider text-[#78726A] font-semibold">
            FEN preview
          </div>
          <code className="block px-2.5 py-2 rounded-[4px] bg-[#151412] border border-[#26231E] text-[11.5px] font-mono text-[#B6B0A6] break-all">
            {builtFen}
          </code>
          {validation.error && (
            <p role="alert" className="text-xs text-[#E39A9A]">
              {validation.error}
            </p>
          )}
        </div>

        {/* Actions */}
        <div className="pt-2 flex flex-wrap items-center gap-3">
          <button
            type="button"
            disabled={!validation.valid}
            onClick={() => onApply(builtFen)}
            className="h-9 px-4 rounded-[4px] bg-[#C89B54] hover:bg-[#D5A963] disabled:bg-[#2A2621] disabled:text-[#6E6961] text-[#141311] text-[13px] font-semibold transition-colors cursor-pointer disabled:cursor-not-allowed"
          >
            Analyze position
          </button>
          <button
            type="button"
            onClick={onCancel}
            className="h-9 px-3 rounded-[4px] text-[13px] text-[#8E887E] hover:text-[#EFECE6] cursor-pointer"
          >
            Cancel
          </button>
        </div>
      </div>
    </div>
  );
}
