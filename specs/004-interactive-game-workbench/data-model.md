# Data Model: Spec 004 — Interactive Game Workbench

**Feature**: `004-interactive-game-workbench`  
**Date**: 2026-12-06

## Database Schema Impact

**No database migrations required.** Spec 004 reads exclusively from existing Spec 001–003 persisted tables (`games`, `game_plies`, `game_analysis_summaries`) and adds a stateless on-demand local position evaluation endpoint plus session-scoped frontend workbench state.

---

## Backend Request / Response Entities (`backend/app/schemas.py`)

### `EvaluatePositionRequest`
- `root_fen`: `str | None = None` — Optional starting FEN (`None` or omitted uses standard starting position). Must parse cleanly and pass `chess.Board.is_valid()`.
- `moves_uci`: `list[str] = Field(default_factory=list, max_length=600)` — Ordered sequence of UCI moves from `root_fen` (`0..600` half-moves). Every move must be legal in sequence on the board (and no moves may follow an automatic terminal state).
- `depth`: `int = Field(default=14, ge=8, le=20)` — Interactive local Stockfish search depth.
- `multipv`: `int = Field(default=3, ge=1, le=5)` — Requested candidate lines (internally capped to `min(multipv, legal_moves_count)`).

### `EvaluatePositionResponse`
- `fen`: `str` — Resulting board FEN after replaying `moves_uci` from `root_fen`.
- `side_to_move`: `Literal["white", "black"]` — Active side to move in the resulting position.
- `eval_cp`: `int | None` — Canonical White-perspective centipawn evaluation (`+cp` favors White, `-cp` favors Black; `null` on forced mate or delivered checkmate).
- `eval_mate`: `int | None` — Canonical White-perspective mate distance (`+M` White mates in `M`, `-M` Black mates in `|M|`, `0` delivered checkmate; `null` when non-mate).
- `eval_win_prob_white`: `float` — Canonical White win probability in `[0.0, 100.0]` (`100.0` White delivered mate, `0.0` Black delivered mate, `50.0` automatic draw, otherwise Spec 002 sigmoid formula).
- `is_terminal`: `bool` — `true` iff position is one of the 5 automatic terminal states (`checkmate`, `stalemate`, `insufficient material`, `fivefold repetition`, `75-move rule`).
- `terminal_reason`: `Literal["checkmate", "stalemate", "insufficient_material", "fivefold_repetition", "seventyfive_moves"] | None = None` — Exact reason when `is_terminal` is `true`.
- `engine_name`: `str` — Resolved local UCI engine name (e.g., `"Stockfish 17.1"`).
- `depth`: `int` — Search depth used (`0` for automatic terminal positions, otherwise requested interactive depth).
- `top_pvs`: `list[TopPvLineRead]` — Ranked MultiPV lines (`[]` on terminal positions; each item has `rank`, `move_uci`, `move_san`, `san_line` capped at `<= 8` half-moves, `eval_cp`, `eval_mate`, `eval_win_prob_white`).

---

## Frontend Session Workbench Entities (`frontend/src/workbench/`)

### `VariationNode`
- `id`: `string` — Unique deterministic session ID (`"v-1"`, `"v-2"`, …).
- `parentType`: `"main" | "variation"` — Whether anchored directly to a main-line ply or nested inside a parent variation.
- `parentMainLinePly`: `number` — Main-line anchor ply (`0..N`) when `parentType === "main"` (also retained as root branch anchor for quick `Back to game`).
- `parentNodeId`: `string | null` — Parent `VariationNode.id` when `parentType === "variation"`.
- `uci`: `string` — Played UCI move (e.g., `"e2e4"`, `"e7e8q"`).
- `san`: `string` — Standard algebraic notation (e.g., `"Rxh7+"`, `"e8=Q#"`).
- `fen`: `string` — Resulting board FEN after playing `uci`.
- `sideToMove`: `"white" | "black"` — Side that **played** this move.
- `moveNumber`: `number` — Full move number (`>= 1`, honoring `initial_fen` fullmove counter).
- `children`: `string[]` — Ordered child `VariationNode.id` list (`children[0]` is primary continuation for `ArrowRight` / `End`).

### `WorkbenchCursor`
- `mode`: `"main" | "variation"`
- `mainLinePly`: `number` (`0..N`) — Active main-line ply when `mode === "main"`, or branch anchor main-line ply when `mode === "variation"`.
- `variationNodeId`: `string | null` — Active `VariationNode.id` when `mode === "variation"`, else `null`.

### `WorkbenchVariationState`
- `nodes`: `Record<string, VariationNode>` — Flat lookup map of all session variation nodes for the active game.
- `mainLineChildren`: `Record<number, string[]>` — Ordered root variation node IDs attached to main-line ply `m` (`0..N`).
- `cursor`: `WorkbenchCursor`
- `nextId`: `number` — Monotonic ID counter for deterministic testing.

### `PositionEvaluationSnapshot`
- `source`: `"stored" | "live"`
- `evalCp`: `number | null`
- `evalMate`: `number | null`
- `evalWinProbWhite`: `number | null`
- `isTerminal`: `boolean`
- `engineName`: `string | null`
- `depth`: `number | null`
- `topPvs`: `TopPvLine[]` — Ranked candidate continuations **from the currently displayed position** (`[]` on terminal positions or un-evaluated `m == N`).

### `PhaseBreakdownItem`
- `phase`: `"opening" | "middlegame" | "endgame"`
- `label`: `"Opening" | "Middlegame" | "Endgame"`
- `accuracy`: `number | null` — Persisted linked-player accuracy (`null` when unreached).
- `playerMoves`: `number` — Count of linked-player moves (`side_to_move === player_color`) in this phase.
- `firstPly`: `number | null` — First recorded main-line ply (`1..N`, either side) tagged with this phase (`null` when unreached).
- `clickable`: `boolean` — `true` iff `playerMoves > 0` and `accuracy !== null` and `firstPly !== null`.

### `DeepLinkTarget`
- `targetPly`: `number` (`0..N`)
- `reasonCode`: `"winning_slip" | "winning_breakthrough" | "defense_drop" | "defense_low_point" | "time_trouble_blunder" | "time_trouble_mistake" | "time_trouble_critical" | "time_trouble_move" | "phase_turning_point" | "opening_turning_point" | "critical_moment" | "fallback_final"`
- `contextHint`: `string | null` — Understated one-line hint (e.g., `"Move 24 — Winning advantage slipped"`; `null` on Rule 8 fallback).

### `ClockChartPoint`
- `plyNumber`: `number` (`1..N`)
- `moveNumber`: `number`
- `side`: `"white" | "black"`
- `san`: `string`
- `timeSpentSec`: `number | null` (`null` on ply 1–2 or missing clock delta; `>= 0` when recorded, including `0.0` premoves).
- `clockRemainingSec`: `number | null`
- `isTimeTrouble`: `boolean` (`false` when unanalyzed or non-time-trouble).

### `EvalChartPoint`
- `plyNumber`: `number` (`0..N`)
- `label`: `string` (`"Start"` for `0`, else `"14. Nf3"` / `"14… Re8"`)
- `winProbWhite`: `number` (`0..100`)
- `evalCp`: `number | null`
- `evalMate`: `number | null`
- `isCritical`: `boolean` (both White & Black `is_critical === true`)
- `classification`: `MoveClassification | null`
