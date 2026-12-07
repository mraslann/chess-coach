/**
 * Pure immutable session-scoped variation tree, cursor navigation & PV preview logic
 * (FR-003, FR-004, FR-005).
 */

import type { GameDetail, PlayerColor } from "../api/types";
import { STANDARD_START_FEN } from "../utils/format";
import {
  applyMove,
  applySanLine,
  type PromotionPiece,
  uciToSquares,
} from "./chessRules";

export interface VariationNode {
  id: string;
  parentType: "main" | "variation";
  /** Main-line ply (0..N) from which this variation (or its ancestor root) branches. */
  parentMainLinePly: number;
  parentNodeId: string | null;
  uci: string;
  san: string;
  fen: string;
  /** Side that played this move. */
  sideToMove: PlayerColor;
  moveNumber: number;
  children: string[];
}

export interface WorkbenchCursor {
  mode: "main" | "variation";
  /** Active main-line ply when mode==='main', or branch anchor main-line ply when mode==='variation'. */
  mainLinePly: number;
  variationNodeId: string | null;
}

export interface WorkbenchVariationState {
  nodes: Record<string, VariationNode>;
  mainLineChildren: Record<number, string[]>;
  cursor: WorkbenchCursor;
  nextId: number;
}

export type VariationAnchor =
  | { type: "main"; mainLinePly: number }
  | { type: "variation"; nodeId: string };

export function createInitialVariationState(
  initialMainLinePly: number,
  totalPlies: number
): WorkbenchVariationState {
  const clamped = Math.max(0, Math.min(initialMainLinePly, totalPlies));
  return {
    nodes: {},
    mainLineChildren: {},
    cursor: {
      mode: "main",
      mainLinePly: clamped,
      variationNodeId: null,
    },
    nextId: 1,
  };
}

export function hasAnyVariations(state: WorkbenchVariationState): boolean {
  return Object.keys(state.nodes).length > 0;
}

export function getActiveVariationNode(
  state: WorkbenchVariationState
): VariationNode | null {
  if (state.cursor.mode !== "variation" || !state.cursor.variationNodeId) {
    return null;
  }
  return state.nodes[state.cursor.variationNodeId] ?? null;
}

export function getVariationPathNodes(
  state: WorkbenchVariationState,
  nodeId: string
): VariationNode[] {
  const chain: VariationNode[] = [];
  let current: VariationNode | undefined = state.nodes[nodeId];
  while (current) {
    chain.push(current);
    if (current.parentType === "variation" && current.parentNodeId) {
      current = state.nodes[current.parentNodeId];
    } else {
      break;
    }
  }
  chain.reverse();
  return chain;
}

export function getMovesUciAtAnchor(
  state: WorkbenchVariationState,
  detail: GameDetail,
  anchor: VariationAnchor
): string[] {
  if (anchor.type === "main") {
    const count = Math.max(0, Math.min(anchor.mainLinePly, detail.plies.length));
    return detail.plies.slice(0, count).map((p) => p.uci);
  }
  const target = state.nodes[anchor.nodeId];
  if (!target) {
    return [];
  }
  const chain = getVariationPathNodes(state, anchor.nodeId);
  const rootMainPly = chain[0]?.parentMainLinePly ?? target.parentMainLinePly;
  const baseMoves = detail.plies
    .slice(0, Math.max(0, Math.min(rootMainPly, detail.plies.length)))
    .map((p) => p.uci);
  return [...baseMoves, ...chain.map((n) => n.uci)];
}

export function getActiveLineMovesUci(
  state: WorkbenchVariationState,
  detail: GameDetail
): string[] {
  if (state.cursor.mode === "variation" && state.cursor.variationNodeId) {
    return getMovesUciAtAnchor(state, detail, {
      type: "variation",
      nodeId: state.cursor.variationNodeId,
    });
  }
  return getMovesUciAtAnchor(state, detail, {
    type: "main",
    mainLinePly: state.cursor.mainLinePly,
  });
}

export function getPositionCacheKey(
  rootFen: string | null | undefined,
  movesUci: string[]
): string {
  const base = rootFen?.trim() || STANDARD_START_FEN;
  return `${base}|${movesUci.join(" ")}`;
}

export function getActiveBoardSnapshot(
  state: WorkbenchVariationState,
  detail: GameDetail
): {
  fen: string;
  lastMove?: [string, string];
} {
  if (state.cursor.mode === "variation" && state.cursor.variationNodeId) {
    const node = state.nodes[state.cursor.variationNodeId];
    if (node) {
      const sq = uciToSquares(node.uci);
      return { fen: node.fen, lastMove: sq ?? undefined };
    }
  }

  const plyIdx = Math.max(
    0,
    Math.min(state.cursor.mainLinePly, detail.plies.length)
  );
  if (plyIdx === 0 || detail.plies.length === 0) {
    return {
      fen: detail.initial_fen || STANDARD_START_FEN,
      lastMove: undefined,
    };
  }
  const targetPly = detail.plies[plyIdx - 1];
  const sq = uciToSquares(targetPly.uci);
  return {
    fen: targetPly.fen || detail.initial_fen || STANDARD_START_FEN,
    lastMove: sq ?? undefined,
  };
}

export function jumpToMainLinePly(
  state: WorkbenchVariationState,
  totalPlies: number,
  nextPly: number
): WorkbenchVariationState {
  const clamped = Math.max(0, Math.min(nextPly, totalPlies));
  return {
    ...state,
    cursor: {
      mode: "main",
      mainLinePly: clamped,
      variationNodeId: null,
    },
  };
}

export function jumpToVariationNode(
  state: WorkbenchVariationState,
  nodeId: string
): WorkbenchVariationState {
  const node = state.nodes[nodeId];
  if (!node) return state;
  return {
    ...state,
    cursor: {
      mode: "variation",
      mainLinePly: node.parentMainLinePly,
      variationNodeId: node.id,
    },
  };
}

export function backToMainLine(
  state: WorkbenchVariationState,
  totalPlies: number
): WorkbenchVariationState {
  return jumpToMainLinePly(state, totalPlies, state.cursor.mainLinePly);
}

/**
 * Insert or reuse a single already-validated move at `anchor`, returning updated state and new anchor.
 * Implements FR-003 smart main-line matching and existing-child deduplication.
 */
function commitValidatedMoveAtAnchor(
  state: WorkbenchVariationState,
  detail: GameDetail,
  anchor: VariationAnchor,
  move: {
    uci: string;
    san: string;
    fen: string;
    sideToMove: PlayerColor;
    moveNumber: number;
  }
): { state: WorkbenchVariationState; nextAnchor: VariationAnchor } {
  const normalizedUci = move.uci.toLowerCase();

  if (anchor.type === "main") {
    const m = anchor.mainLinePly;
    // Smart main-line match: advance along main line without creating duplicate branch
    if (m < detail.plies.length) {
      const nextMainPly = detail.plies[m];
      if (nextMainPly.uci.trim().toLowerCase() === normalizedUci) {
        const nextPly = m + 1;
        return {
          state: {
            ...state,
            cursor: {
              mode: "main",
              mainLinePly: nextPly,
              variationNodeId: null,
            },
          },
          nextAnchor: { type: "main", mainLinePly: nextPly },
        };
      }
    }

    // Existing child variation match at main-line ply m
    const existingIds = state.mainLineChildren[m] ?? [];
    for (const childId of existingIds) {
      const child = state.nodes[childId];
      if (child && child.uci.toLowerCase() === normalizedUci) {
        return {
          state: {
            ...state,
            cursor: {
              mode: "variation",
              mainLinePly: m,
              variationNodeId: child.id,
            },
          },
          nextAnchor: { type: "variation", nodeId: child.id },
        };
      }
    }

    // Create new side variation anchored at main-line ply m
    const newId = `v-${state.nextId}`;
    const newNode: VariationNode = {
      id: newId,
      parentType: "main",
      parentMainLinePly: m,
      parentNodeId: null,
      uci: normalizedUci,
      san: move.san,
      fen: move.fen,
      sideToMove: move.sideToMove,
      moveNumber: move.moveNumber,
      children: [],
    };
    return {
      state: {
        nodes: { ...state.nodes, [newId]: newNode },
        mainLineChildren: {
          ...state.mainLineChildren,
          [m]: [...existingIds, newId],
        },
        cursor: {
          mode: "variation",
          mainLinePly: m,
          variationNodeId: newId,
        },
        nextId: state.nextId + 1,
      },
      nextAnchor: { type: "variation", nodeId: newId },
    };
  }

  // Anchor is inside an existing variation node
  const parentNode = state.nodes[anchor.nodeId];
  if (!parentNode) {
    return { state, nextAnchor: anchor };
  }

  for (const childId of parentNode.children) {
    const child = state.nodes[childId];
    if (child && child.uci.toLowerCase() === normalizedUci) {
      return {
        state: {
          ...state,
          cursor: {
            mode: "variation",
            mainLinePly: child.parentMainLinePly,
            variationNodeId: child.id,
          },
        },
        nextAnchor: { type: "variation", nodeId: child.id },
      };
    }
  }

  const newId = `v-${state.nextId}`;
  const newNode: VariationNode = {
    id: newId,
    parentType: "variation",
    parentMainLinePly: parentNode.parentMainLinePly,
    parentNodeId: parentNode.id,
    uci: normalizedUci,
    san: move.san,
    fen: move.fen,
    sideToMove: move.sideToMove,
    moveNumber: move.moveNumber,
    children: [],
  };
  return {
    state: {
      ...state,
      nodes: {
        ...state.nodes,
        [parentNode.id]: {
          ...parentNode,
          children: [...parentNode.children, newId],
        },
        [newId]: newNode,
      },
      cursor: {
        mode: "variation",
        mainLinePly: parentNode.parentMainLinePly,
        variationNodeId: newId,
      },
      nextId: state.nextId + 1,
    },
    nextAnchor: { type: "variation", nodeId: newId },
  };
}

export function playMoveAtCursor(
  state: WorkbenchVariationState,
  detail: GameDetail,
  from: string,
  to: string,
  promotion?: PromotionPiece
): WorkbenchVariationState {
  const anchor: VariationAnchor =
    state.cursor.mode === "variation" && state.cursor.variationNodeId
      ? { type: "variation", nodeId: state.cursor.variationNodeId }
      : { type: "main", mainLinePly: state.cursor.mainLinePly };

  const movesUci = getMovesUciAtAnchor(state, detail, anchor);
  const applied = applyMove(detail.initial_fen, movesUci, from, to, promotion);
  if (!applied) {
    return state;
  }
  return commitValidatedMoveAtAnchor(state, detail, anchor, applied).state;
}

/**
 * FR-005: Insert a SAN PV continuation from `anchor` into the tree (reusing main-line / existing
 * variation nodes without duplication) and land deterministically on `landMoveIndex`
 * (0 = first move of continuation; j = clicked token j).
 */
export function insertContinuationAtAnchor(
  state: WorkbenchVariationState,
  detail: GameDetail,
  anchor: VariationAnchor,
  sanMoves: string[],
  landMoveIndex = 0
): WorkbenchVariationState {
  if (sanMoves.length === 0) return state;
  const movesUci = getMovesUciAtAnchor(state, detail, anchor);
  const appliedMoves = applySanLine(detail.initial_fen, movesUci, sanMoves);
  if (appliedMoves.length === 0) return state;

  let workingState = state;
  let workingAnchor = anchor;
  const targetIdx = Math.max(
    0,
    Math.min(landMoveIndex, appliedMoves.length - 1)
  );
  let landingAnchor: VariationAnchor = anchor;

  for (let i = 0; i < appliedMoves.length; i += 1) {
    const step = commitValidatedMoveAtAnchor(
      workingState,
      detail,
      workingAnchor,
      appliedMoves[i]
    );
    workingState = step.state;
    workingAnchor = step.nextAnchor;
    if (i === targetIdx) {
      landingAnchor = step.nextAnchor;
    }
  }

  if (landingAnchor.type === "main") {
    return jumpToMainLinePly(
      workingState,
      detail.plies.length,
      landingAnchor.mainLinePly
    );
  }
  return jumpToVariationNode(workingState, landingAnchor.nodeId);
}

/**
 * Spec 005 FR-011: Reconstruct a persisted variation anchor path (`anchorVariationUci`)
 * starting from `anchorPly` (even after page reload or cleared session variations),
 * then insert `sanMoves` cleanly from that reconstructed anchor and land on move `landMoveIndex`.
 */
export function insertContinuationWithAnchorVariation(
  state: WorkbenchVariationState,
  detail: GameDetail,
  anchorPly: number,
  anchorVariationUci: string[],
  sanMoves: string[],
  landMoveIndex = 0
): WorkbenchVariationState {
  const clampedPly = Math.max(0, Math.min(anchorPly, detail.plies.length));
  let workingState = state;
  let workingAnchor: VariationAnchor = { type: "main", mainLinePly: clampedPly };

  if (anchorVariationUci.length > 0) {
    for (const rawUci of anchorVariationUci) {
      const uci = rawUci.trim().toLowerCase();
      if (uci.length < 4) return state;
      const movesSoFar = getMovesUciAtAnchor(workingState, detail, workingAnchor);
      const from = uci.slice(0, 2);
      const to = uci.slice(2, 4);
      const promotion = (
        uci.length >= 5 ? uci.slice(4, 5) : undefined
      ) as PromotionPiece | undefined;
      const applied = applyMove(
        detail.initial_fen,
        movesSoFar,
        from,
        to,
        promotion
      );
      if (!applied) return state;
      const committed = commitValidatedMoveAtAnchor(
        workingState,
        detail,
        workingAnchor,
        applied
      );
      workingState = committed.state;
      workingAnchor = committed.nextAnchor;
    }
  }

  if (sanMoves.length === 0) {
    if (workingAnchor.type === "main") {
      return jumpToMainLinePly(
        workingState,
        detail.plies.length,
        workingAnchor.mainLinePly
      );
    }
    return jumpToVariationNode(workingState, workingAnchor.nodeId);
  }

  return insertContinuationAtAnchor(
    workingState,
    detail,
    workingAnchor,
    sanMoves,
    landMoveIndex
  );
}

/**
 * Return the ordered UCI move list branched off the main line from `cursor.mainLinePly`
 * to the currently active variation node (empty array when on the main line).
 */
export function getActiveVariationBranchUci(
  state: WorkbenchVariationState
): string[] {
  if (state.cursor.mode !== "variation" || !state.cursor.variationNodeId) {
    return [];
  }
  const branch: string[] = [];
  let curr: VariationNode | undefined = state.nodes[state.cursor.variationNodeId];
  while (curr) {
    branch.push(curr.uci);
    curr =
      curr.parentType === "variation" && curr.parentNodeId
        ? state.nodes[curr.parentNodeId]
        : undefined;
  }
  branch.reverse();
  return branch;
}

export function canStepBackward(
  state: WorkbenchVariationState
): boolean {
  if (state.cursor.mode === "variation" && state.cursor.variationNodeId) {
    return Boolean(state.nodes[state.cursor.variationNodeId]);
  }
  return state.cursor.mainLinePly > 0;
}

export function canStepForward(
  state: WorkbenchVariationState,
  totalPlies: number
): boolean {
  if (state.cursor.mode === "variation" && state.cursor.variationNodeId) {
    const node = state.nodes[state.cursor.variationNodeId];
    return Boolean(node && node.children.length > 0);
  }
  return state.cursor.mainLinePly < totalPlies;
}

export function stepBackward(
  state: WorkbenchVariationState,
  totalPlies: number
): WorkbenchVariationState {
  if (state.cursor.mode === "variation" && state.cursor.variationNodeId) {
    const node = state.nodes[state.cursor.variationNodeId];
    if (!node) {
      return jumpToMainLinePly(state, totalPlies, state.cursor.mainLinePly);
    }
    if (node.parentType === "variation" && node.parentNodeId) {
      return jumpToVariationNode(state, node.parentNodeId);
    }
    return jumpToMainLinePly(state, totalPlies, node.parentMainLinePly);
  }
  if (state.cursor.mainLinePly <= 0) return state;
  return jumpToMainLinePly(state, totalPlies, state.cursor.mainLinePly - 1);
}

/**
 * FR-004 deterministic ArrowRight:
 * - Main line m < N -> m + 1
 * - Final main line m == N -> stay at N (never auto-enter attached side variation)
 * - Variation node with children -> children[0]
 */
export function stepForward(
  state: WorkbenchVariationState,
  totalPlies: number
): WorkbenchVariationState {
  if (state.cursor.mode === "variation" && state.cursor.variationNodeId) {
    const node = state.nodes[state.cursor.variationNodeId];
    if (!node || node.children.length === 0) return state;
    return jumpToVariationNode(state, node.children[0]);
  }
  if (state.cursor.mainLinePly >= totalPlies) return state;
  return jumpToMainLinePly(state, totalPlies, state.cursor.mainLinePly + 1);
}

/** FR-004 Home: always jumps to main-line start position (ply 0). */
export function jumpToStart(
  state: WorkbenchVariationState,
  totalPlies: number
): WorkbenchVariationState {
  return jumpToMainLinePly(state, totalPlies, 0);
}

/**
 * FR-004 End:
 * - Main line -> final ply N
 * - Variation -> follow children[0] repeatedly to leaf of active variation branch
 */
export function jumpToEnd(
  state: WorkbenchVariationState,
  totalPlies: number
): WorkbenchVariationState {
  if (state.cursor.mode === "variation" && state.cursor.variationNodeId) {
    let curr = state.nodes[state.cursor.variationNodeId];
    if (!curr) return state;
    while (curr.children.length > 0) {
      const next = state.nodes[curr.children[0]];
      if (!next) break;
      curr = next;
    }
    return jumpToVariationNode(state, curr.id);
  }
  return jumpToMainLinePly(state, totalPlies, totalPlies);
}

export function deleteVariation(
  state: WorkbenchVariationState,
  nodeId: string
): WorkbenchVariationState {
  const target = state.nodes[nodeId];
  if (!target) return state;

  // Collect target + all descendants
  const toDelete = new Set<string>();
  const stack = [nodeId];
  while (stack.length > 0) {
    const id = stack.pop()!;
    if (toDelete.has(id)) continue;
    toDelete.add(id);
    const n = state.nodes[id];
    if (n) {
      for (const childId of n.children) {
        stack.push(childId);
      }
    }
  }

  const nextNodes: Record<string, VariationNode> = {};
  for (const [id, node] of Object.entries(state.nodes)) {
    if (toDelete.has(id)) continue;
    if (node.id === target.parentNodeId) {
      nextNodes[id] = {
        ...node,
        children: node.children.filter((cid) => !toDelete.has(cid)),
      };
    } else {
      nextNodes[id] = node;
    }
  }

  const nextMainLineChildren: Record<number, string[]> = {
    ...state.mainLineChildren,
  };
  if (target.parentType === "main") {
    const list = (nextMainLineChildren[target.parentMainLinePly] ?? []).filter(
      (cid) => !toDelete.has(cid)
    );
    if (list.length > 0) {
      nextMainLineChildren[target.parentMainLinePly] = list;
    } else {
      delete nextMainLineChildren[target.parentMainLinePly];
    }
  }

  let nextCursor = state.cursor;
  if (
    state.cursor.mode === "variation" &&
    state.cursor.variationNodeId &&
    toDelete.has(state.cursor.variationNodeId)
  ) {
    if (target.parentType === "variation" && target.parentNodeId) {
      nextCursor = {
        mode: "variation",
        mainLinePly: target.parentMainLinePly,
        variationNodeId: target.parentNodeId,
      };
    } else {
      nextCursor = {
        mode: "main",
        mainLinePly: target.parentMainLinePly,
        variationNodeId: null,
      };
    }
  }

  return {
    ...state,
    nodes: nextNodes,
    mainLineChildren: nextMainLineChildren,
    cursor: nextCursor,
  };
}

export function clearAllVariations(
  state: WorkbenchVariationState,
  totalPlies: number
): WorkbenchVariationState {
  const anchorPly = Math.max(0, Math.min(state.cursor.mainLinePly, totalPlies));
  return {
    nodes: {},
    mainLineChildren: {},
    cursor: {
      mode: "main",
      mainLinePly: anchorPly,
      variationNodeId: null,
    },
    nextId: state.nextId,
  };
}
