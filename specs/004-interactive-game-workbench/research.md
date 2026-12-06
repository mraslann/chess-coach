# Research & Architectural Decisions: Spec 004 — Interactive Game Workbench

**Feature**: `004-interactive-game-workbench`  
**Date**: 2026-12-06

## 1. Local On-Demand Stockfish Isolation & Concurrency

- **Decision**: Run interactive on-demand position evaluation inside the `backend` API service via a dedicated `InteractivePositionEvaluator` wrapping the existing pluggable `UCIEngineAnalyzer` (`ADR-005`, `ADR-011`), configured with `Threads=1` and `Hash=64 MB`, serialized by an `asyncio.Lock` + client-disconnect check before search execution, with a `5.0s` default interactive timeout (`8.0s` hard ceiling) and automatic subprocess cleanup/respawn on timeout or error.
- **Rationale**:
  - Background batch analysis runs in the separate `worker` container (`python -m app.worker`), so running interactive evaluation in `backend` with `Threads=1` guarantees zero lock contention and never starves or deadlocks the PostgreSQL job queue.
  - Using `game=object()` per request triggers UCI `ucinewgame` cleanly between unrelated positions while preserving full `board.move_stack` replay from `root_fen + moves_uci` so threefold repetition and fifty-move rules evaluate accurately.
  - Checking `await request.is_disconnected()` immediately after acquiring the lock ensures requests cancelled by the browser's `AbortController` during rapid move scrubbing never consume engine CPU.
  - Automatic terminal states (`evaluate_terminal_position`) short-circuit before acquiring the lock or starting the engine subprocess.
- **Alternatives Considered**:
  - *Browser Stockfish WASM*: Rejected per `ADR-005` (unnecessary cross-origin isolation complexity when native Stockfish 17.1 already runs locally).
  - *Routing interactive eval through PostgreSQL job queue*: Rejected due to polling latency (`1.0–1.8s` overhead) and risk of queueing behind batch jobs.
  - *Pool of multiple persistent UCI engines*: Rejected per Constitution Principle IV (Simplicity First); a single `Threads=1` engine for a personal local workbench handles serialized interactive moves in `~150–600ms` at depth 14 with minimal memory/CPU footprint.

## 2. Frontend Chess Rules & 5-Terminal-State Parity

- **Decision**: Add `chess.js` to `frontend/package.json` and encapsulate it inside a pure TypeScript module (`frontend/src/workbench/chessRules.ts`) that enforces standard legality, custom `initial_fen` positions, promotion detection, SAN/UCI conversion, and all **5 automatic terminal states** (`checkmate`, `stalemate`, `insufficient material`, `fivefold repetition`, and `75-move rule`).
- **Rationale**:
  - Re-implementing castling rights, en passant pin edge cases, and SAN disambiguation from scratch is error-prone; `chess.js` is compact, zero-dependency, and well-tested.
  - Explicit fivefold repetition (`position count >= 5` on normalized board/turn/castling/ep key) and 75-move rule (`halfmove clock >= 150`) checks guarantee 100% parity with backend `python-chess` `evaluate_terminal_position()` (`FR-001` & `FR-006`).
- **Alternatives Considered**:
  - *Server round-trip for legal move destinations*: Rejected because board interaction must feel instantaneous (`<16ms`) and work even if Stockfish is busy or unavailable.
  - *Custom hand-rolled move generator*: Rejected due to high bug risk on en passant horizontal pins and FEN parsing.

## 3. Encapsulated `chessground` Board Interactivity, Brass Arrow & Motion

- **Decision**: Keep `chessground` strictly isolated inside `frontend/src/components/board/ChessBoard.tsx` (`ADR-006`). Extend its typed props with `turnColor`, `dests`, `inCheck`, `bestMoveArrow`, `animate`, and `onMove`. Render the Warm Study Room brass (`#C89B54`) best-move arrow as a crisp pointer-events-none SVG overlay inside `<ChessBoard />` (respecting `orientation` cleanly, zero gradients, zero Chess.com green/orange brushes), and enable `chessground` native piece glide (`animation: { enabled: animate && !prefersReducedMotion, duration: 180 }`) that automatically disables for one frame/update when switching games so 32 pieces snap cleanly instead of flying across unrelated games.
- **Rationale**:
  - Preserves the GPLv3 swap boundary (`ADR-006`) — application components never import `chessground` types or DOM classes.
  - A dedicated internal SVG arrow overlay inside `<ChessBoard />` guarantees exact `#C89B54` brass color and crisp geometry without leaking `chessground`'s built-in green/blue/yellow palette.
  - Smooth `180ms` piece glide and `300ms` eased `EvalBar` transitions (`cubic-bezier(0.22, 1, 0.36, 1)`) satisfy the user's approved visual polish request while strictly honoring `prefers-reduced-motion: reduce`.
- **Alternatives Considered**:
  - *Using `chessground` built-in `drawable.autoShapes`*: Requires custom SVG `<marker>` CSS overrides that vary across `chessground` versions and still leave default brush colors in DOM; an internal overlay inside `<ChessBoard />` is simpler, cleaner, and 100% deterministic.

## 4. Client-Side Variation Tree & Cursor Architecture

- **Decision**: Model session-scoped variations as a pure immutable TypeScript tree (`frontend/src/workbench/variationTree.ts`) anchored to `mainLinePly: 0..N` or parent `VariationNode` IDs, with a canonical `WorkbenchCursor` (`mode: "main" | "variation"`, `mainLinePly`, `variationNodeId`, `anchorMainLinePly`).
- **Rationale**:
  - Keeps recorded main-line `GameDetail.plies` 100% immutable.
  - Pure functions make smart main-line matching, existing-child deduplication, nested branching, `ArrowRight` (`children[0]` on variations, stop at `N` on final main-line), 0-move game variation stepping, `Back to game`, per-branch deletion, and `FR-005` PV continuation preview landing (`first move` vs. `clicked move j`) trivially unit-testable with `vitest`.
- **Alternatives Considered**:
  - *Mutating a single unified tree copying all main-line plies*: Unnecessary complexity and complicates preserving live background `Re-analyze` refreshes when `GameDetail` updates in place.

## 5. Interactive Charts & Zero-Vibe-Code Craft

- **Decision**: Build compact, accessible, zero-gradient SVG charts (`WorkbenchCharts.tsx` with underline tabs `Evaluation | Clock usage`) and `PhaseBreakdown.tsx` directly with pure deterministic data builders (`gameMetrics.ts`), matching the approved `spec-004-workbench-preview.html` layout tucked cleanly below the Hero stage so the `~500px` chessboard stays primary and above the fold at `1280×800`.
- **Rationale**:
  - Zero external charting library bloat (Constitution Principle IV) and 100% control over Warm Study Room tokens (`#161513`, `#2B2823`, `#EFECE6`, `#C89B54`, `#CA6C6C`), zero `<linearGradient>`, zero monospace fonts, keyboard focusability, and safe handling of `0.0s` premoves and `null` opening clock entries.
- **Alternatives Considered**:
  - *Adding Recharts/Chart.js*: Rejected as unnecessary bundle weight and harder to keep strictly aligned with custom chess move-index click/keyboard precision and zero-gradient editorial styling.
