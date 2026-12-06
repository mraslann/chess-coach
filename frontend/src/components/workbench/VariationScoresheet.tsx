import type { MutableRefObject } from "react";
import { RefreshCw, X } from "lucide-react";
import type { GamePly } from "../../api/types";
import {
  getClassificationMeta,
  isNoteworthyClassification,
  type MovePairRow,
} from "../../utils/format";
import type {
  VariationNode,
  WorkbenchVariationState,
} from "../../workbench/variationTree";

export interface VariationScoresheetProps {
  movePairRows: MovePairRow[];
  variationState: WorkbenchVariationState;
  hasEvaluationData: boolean;
  detailLoading: boolean;
  detailError: string | null;
  hasMatchedDetail: boolean;
  activeMoveRef: MutableRefObject<HTMLButtonElement | null>;
  onRetryDetail: () => void;
  onJumpMainLine: (ply: number) => void;
  onJumpVariation: (nodeId: string) => void;
  onDeleteVariation: (nodeId: string) => void;
}

function formatVariationMoveLabel(
  node: VariationNode,
  forceMoveNumber: boolean
): string {
  if (node.sideToMove === "white") {
    return `${node.moveNumber}. ${node.san}`;
  }
  if (forceMoveNumber) {
    return `${node.moveNumber}… ${node.san}`;
  }
  return node.san;
}

export function VariationScoresheet({
  movePairRows,
  variationState,
  hasEvaluationData,
  detailLoading,
  detailError,
  hasMatchedDetail,
  activeMoveRef,
  onRetryDetail,
  onJumpMainLine,
  onJumpVariation,
  onDeleteVariation,
}: VariationScoresheetProps) {
  const { cursor, nodes, mainLineChildren } = variationState;

  function renderVariationLine(
    startNodeId: string,
    depth: number
  ): JSX.Element | null {
    const startNode = nodes[startNodeId];
    if (!startNode) return null;

    // Walk primary continuation (children[0]), collecting inline sub-branches (children[1..])
    const segments: Array<{
      node: VariationNode;
      forceMoveNumber: boolean;
      subBranches: string[];
    }> = [];

    let curr: VariationNode | undefined = startNode;
    let isFirst = true;
    while (curr) {
      const subBranches = curr.children.slice(1);
      segments.push({
        node: curr,
        forceMoveNumber: isFirst || segments.length > 0 && segments[segments.length - 1].subBranches.length > 0,
        subBranches,
      });
      isFirst = false;
      const nextId: string | undefined = curr.children[0];
      curr = nextId ? nodes[nextId] : undefined;
    }

    return (
      <div
        key={startNodeId}
        className={`rounded-[3px] bg-[#171614] text-xs ${
          depth === 0 ? "my-1 px-2 py-1.5" : "mt-1 pl-2.5 pr-1.5 py-1 bg-[#1B1A17]"
        }`}
      >
        <div className="flex items-start justify-between gap-1.5">
          <div className="flex flex-wrap items-center gap-x-1 gap-y-0.5 tabular min-w-0">
            {segments.map((seg) => {
              const isActive =
                cursor.mode === "variation" &&
                cursor.variationNodeId === seg.node.id;
              return (
                <span key={seg.node.id} className="inline-flex items-center">
                  <button
                    type="button"
                    ref={isActive ? activeMoveRef : undefined}
                    onClick={() => onJumpVariation(seg.node.id)}
                    aria-current={isActive ? "step" : undefined}
                    className={`px-1 py-0.5 rounded-[3px] transition-colors cursor-pointer ${
                      isActive
                        ? "bg-[#2A261F] text-[#EFECE6] font-semibold"
                        : seg.node.sideToMove === "white"
                          ? "text-[#D5D0C7] hover:bg-[#22201C] hover:text-[#EFECE6]"
                          : "text-[#9A948A] hover:bg-[#22201C] hover:text-[#EFECE6]"
                    }`}
                  >
                    {formatVariationMoveLabel(seg.node, seg.forceMoveNumber)}
                  </button>
                </span>
              );
            })}
          </div>
          <button
            type="button"
            aria-label={`Delete variation starting with ${startNode.san}`}
            title="Delete variation"
            onClick={() => onDeleteVariation(startNodeId)}
            className="text-[#78726A] hover:text-[#EFECE6] p-0.5 rounded-[2px] shrink-0 transition-colors cursor-pointer"
          >
            <X className="w-3 h-3" aria-hidden="true" />
          </button>
        </div>

        {/* Render any nested sub-variations cleanly underneath without colored left-edge bars */}
        {segments.some((s) => s.subBranches.length > 0) && (
          <div className="mt-1 space-y-1">
            {segments.flatMap((s) =>
              s.subBranches.map((subId) => renderVariationLine(subId, depth + 1))
            )}
          </div>
        )}
      </div>
    );
  }

  function renderMoveCell(ply: GamePly | null, isWhiteCell: boolean) {
    if (!ply) {
      return (
        <span className="px-1.5 py-1 text-[#5A554E] select-none">
          {isWhiteCell ? "…" : ""}
        </span>
      );
    }

    const isActive =
      cursor.mode === "main" && cursor.mainLinePly === ply.ply_number;
    const clsMeta =
      hasEvaluationData && isNoteworthyClassification(ply.classification)
        ? getClassificationMeta(ply.classification)
        : null;
    const isCritical = Boolean(hasEvaluationData && ply.is_critical);

    let moveToneClass: string;
    if (isActive) {
      moveToneClass = "bg-[#27241F] text-[#EFECE6]";
    } else if (isWhiteCell) {
      moveToneClass = "text-[#EFECE6] hover:bg-[#1B1A17]";
    } else {
      moveToneClass = "text-[#BDB7AD] hover:bg-[#1B1A17] hover:text-[#EFECE6]";
    }

    return (
      <button
        type="button"
        ref={isActive ? activeMoveRef : undefined}
        onClick={() => onJumpMainLine(ply.ply_number)}
        aria-current={isActive ? "step" : undefined}
        className={`w-full text-left px-1.5 py-1 rounded-[3px] font-semibold transition-colors flex items-center gap-1 min-w-0 ${moveToneClass}`}
      >
        <span className="truncate">{ply.san}</span>
        {clsMeta && clsMeta.symbol && (
          <span
            title={clsMeta.label}
            style={{ color: clsMeta.ink }}
            className="text-[11px] font-bold shrink-0 leading-none"
          >
            {clsMeta.symbol}
          </span>
        )}
        {isCritical && (
          <span
            aria-label="Critical moment"
            title="Critical moment"
            className="w-1.5 h-1.5 rounded-full bg-[#C89B54] shrink-0 ml-auto"
          />
        )}
      </button>
    );
  }

  if (detailError && !hasMatchedDetail) {
    return (
      <div
        role="alert"
        className="mt-2 bg-[#1A1916] border border-[#5A2B2B] rounded-[4px] px-3 py-3 text-xs text-[#E39A9A] space-y-2"
      >
        <p className="leading-snug">{detailError}</p>
        <button
          type="button"
          onClick={onRetryDetail}
          className="inline-flex items-center gap-1.5 font-semibold text-[#EFECE6] hover:text-[#C89B54] transition-colors"
        >
          <RefreshCw className="w-3 h-3" aria-hidden="true" />
          <span>Retry</span>
        </button>
      </div>
    );
  }

  if (detailLoading && !hasMatchedDetail) {
    return (
      <div className="divide-y divide-[#1C1A17] animate-pulse">
        {Array.from({ length: 8 }).map((_, idx) => (
          <div
            key={idx}
            className="grid grid-cols-[34px_1fr_1fr] items-center py-2 px-1 gap-1.5"
          >
            <div className="h-3 w-5 rounded-[2px] bg-[#22201C]" />
            <div className="h-3 w-12 rounded-[2px] bg-[#25231F]" />
            <div className="h-3 w-12 rounded-[2px] bg-[#22201C]" />
          </div>
        ))}
      </div>
    );
  }

  const rootStartVariations = mainLineChildren[0] ?? [];

  if (movePairRows.length === 0 && rootStartVariations.length === 0) {
    return (
      <div className="py-6 text-xs text-[#7D776E] text-center">
        No moves recorded for this game. Play on the board to explore lines.
      </div>
    );
  }

  return (
    <div
      aria-label="Game scoresheet"
      className="divide-y divide-[#1C1A17] text-[13px]"
    >
      {/* Variations anchored at Start (ply 0) */}
      {rootStartVariations.length > 0 && (
        <div className="py-1 space-y-1">
          {rootStartVariations.map((nodeId) => renderVariationLine(nodeId, 0))}
        </div>
      )}

      {movePairRows.map((row) => {
        // Variations branching after White's move or replacing Black's move attach at row.white.ply_number;
        // variations branching after Black's move attach at row.black.ply_number.
        const whiteVars = row.white
          ? mainLineChildren[row.white.ply_number] ?? []
          : [];
        const blackVars = row.black
          ? mainLineChildren[row.black.ply_number] ?? []
          : [];
        const rowVars = [...whiteVars, ...blackVars];

        return (
          <div key={row.moveNumber}>
            <div className="grid grid-cols-[34px_1fr_1fr] items-center py-0.5 gap-1">
              <span className="tabular text-xs text-[#68635B] pl-1 select-none">
                {row.moveNumber}.
              </span>
              {renderMoveCell(row.white, true)}
              {renderMoveCell(row.black, false)}
            </div>
            {rowVars.length > 0 && (
              <div className="pb-1 space-y-1">
                {rowVars.map((nodeId) => renderVariationLine(nodeId, 0))}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
