import { useEffect } from "react";
import type { PlayerColor } from "../../api/types";
import type { PromotionPiece } from "../../workbench/chessRules";

interface PromotionPickerProps {
  color: PlayerColor;
  targetSquare: string;
  orientation: PlayerColor;
  onSelect: (piece: PromotionPiece) => void;
  onCancel: () => void;
}

const FILES = "abcdefgh";

const PROMOTION_OPTIONS: Array<{
  piece: PromotionPiece;
  label: string;
  cssClass: string;
}> = [
  { piece: "q", label: "Queen", cssClass: "queen" },
  { piece: "r", label: "Rook", cssClass: "rook" },
  { piece: "b", label: "Bishop", cssClass: "bishop" },
  { piece: "n", label: "Knight", cssClass: "knight" },
];

export function PromotionPicker({
  color,
  targetSquare,
  orientation,
  onSelect,
  onCancel,
}: PromotionPickerProps) {
  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        onCancel();
      }
    }
    window.addEventListener("keydown", handleKeyDown, true);
    return () => window.removeEventListener("keydown", handleKeyDown, true);
  }, [onCancel]);

  const fileIdx = Math.max(0, FILES.indexOf(targetSquare[0]?.toLowerCase() ?? "e"));
  const col = orientation === "white" ? fileIdx : 7 - fileIdx;
  const rank = Number.parseInt(targetSquare[1] ?? "8", 10);
  const anchorAtTop =
    (orientation === "white" && rank === 8) ||
    (orientation === "black" && rank === 1);

  const orderedOptions = anchorAtTop
    ? PROMOTION_OPTIONS
    : [...PROMOTION_OPTIONS].reverse();

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Choose promotion piece"
      data-promotion-picker="true"
      className="absolute inset-0 z-30 bg-[#121110]/55"
      onClick={onCancel}
    >
      <div
        className="absolute w-[12.5%] bg-[#1A1916] border border-[#C89B54]/70 rounded-[4px] shadow-[0_10px_28px_rgba(0,0,0,0.65)] overflow-hidden flex flex-col"
        style={{
          left: `${col * 12.5}%`,
          top: anchorAtTop ? "0%" : undefined,
          bottom: anchorAtTop ? undefined : "0%",
        }}
        onClick={(e) => e.stopPropagation()}
      >
        {orderedOptions.map((opt) => (
          <button
            key={opt.piece}
            type="button"
            aria-label={`Promote to ${opt.label}`}
            title={`Promote to ${opt.label}`}
            onClick={() => onSelect(opt.piece)}
            className="w-full aspect-square flex items-center justify-center hover:bg-[#2A261F] focus:bg-[#2A261F] focus:outline-none transition-colors border-b last:border-b-0 border-[#2B2823]"
          >
            <span
              aria-hidden="true"
              className={`cc-promo-piece ${opt.cssClass} ${color} block w-[86%] h-[86%] pointer-events-none`}
            />
          </button>
        ))}
      </div>
    </div>
  );
}
