# Tasks: Interactive Game Workbench

**Input**: Design documents from `specs/004-interactive-game-workbench/`  
**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, `contracts/position-eval-api.md`, `quickstart.md`

**Tests**: Automated TDD tests are included per Constitution Principle VI (backend `pytest` + real Stockfish 17.1 integration tests, frontend `vitest` unit tests for pure chess/variation/deep-link/chart logic, and Playwright E2E + 7 visual viewport screenshots).

**Organization**: Tasks are grouped by user story (`US1`–`US4`) in execution order so each story builds cleanly on shared foundational utilities and is independently verifiable.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Maps task to its user story (`[US1]`, `[US2]`, `[US3]`, `[US4]`)
- Exact file paths included in every task

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Install frontend chess legality & unit-testing packages and configure backend interactive engine settings.

- [ ] T001 Add `chess.js` dependency and `vitest` devDependency (`"test": "vitest run"`) in `frontend/package.json` and install dependencies cleanly
- [ ] T002 [P] Add interactive Stockfish settings (`stockfish_interactive_depth` default `14`, `stockfish_interactive_timeout_ms` default `5000`, `stockfish_interactive_threads` default `1`, `stockfish_interactive_hash_mb` default `64`) in `backend/app/config.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Shared typed schemas, pure chess rule wrapper, and API client contract required across multiple user stories.

- [ ] T003 [P] Add `EvaluatePositionRequest` (citing `data-model.md`: `EvaluatePositionRequest.root_fen`, `EvaluatePositionRequest.moves_uci`, `EvaluatePositionRequest.depth`, `EvaluatePositionRequest.multipv`) and `EvaluatePositionResponse` (citing `data-model.md`: `EvaluatePositionResponse.fen`, `EvaluatePositionResponse.side_to_move`, `EvaluatePositionResponse.eval_cp`, `EvaluatePositionResponse.eval_mate`, `EvaluatePositionResponse.eval_win_prob_white`, `EvaluatePositionResponse.is_terminal`, `EvaluatePositionResponse.terminal_reason`, `EvaluatePositionResponse.engine_name`, `EvaluatePositionResponse.depth`, `EvaluatePositionResponse.top_pvs`) in `backend/app/schemas.py`
- [ ] T004 [P] Add `EvaluatePositionRequest`, `EvaluatePositionResponse`, and `TerminalReason` TypeScript types in `frontend/src/api/types.ts` and `evaluatePosition(payload, signal)` client function in `frontend/src/api/client.ts`
- [ ] T005 [P] Write failing unit tests for `chessRules` (standard legality, castling, en passant, pins, pawn promotions, custom `initial_fen`, SAN/UCI line replay, and all 5 automatic terminal states) in `frontend/src/workbench/__tests__/chessRules.test.ts`
- [ ] T006 Implement pure `chess.js` rules wrapper (including explicit 5-fold repetition & 75-move halfmove-clock terminal detection matching backend `evaluate_terminal_position`) in `frontend/src/workbench/chessRules.ts` (depends on T001, T005)

**Checkpoint**: Foundation ready — backend schemas, frontend API client, and pure chess rules verified.

---

## Phase 3: User Story 1 - Interactive "What-If" Move Exploration & Variation Trees on the Hero Board (Priority: P1) 🎯 MVP

**Goal**: Enable full-legality drag-and-drop and click-to-move play on the encapsulated `<ChessBoard />` with smooth reduced-motion-safe piece glide, inline `Q`/`R`/`B`/`N` pawn promotion picker, pure session-scoped nested variation trees, inline scoresheet variations, one-click `"Better:"` / PV continuation preview, and `Back to game` / delete / `Clear variations` controls.

**Independent Test**: Verify via `vitest` (`variationTree.test.ts`) and browser interaction on analyzed, unanalyzed, custom-FEN, promotion, and 0-move games that dragging/clicking plays legal moves, smart-matches main line and existing children without duplication, supports nested branches, cancels promotion on `Escape`, lands PV previews on move 1 or clicked token `j`, steps `ArrowLeft`/`ArrowRight`/`Home`/`End` (including `children[0]`, staying at `N` on final main-line, and 0-move variations), displays `—` clocks off main line, and deletes/clears variations cleanly.

### Tests for User Story 1 ⚠️

- [ ] T007 [P] [US1] Write failing unit tests for `variationTree` (citing `data-model.md`: `VariationNode`, `WorkbenchCursor`, `WorkbenchVariationState` — covering main-line match, child dedup, nested sub-variations, `ArrowLeft`/`ArrowRight`/`Home`/`End`, `children[0]`, final-ply `m == N` stop, 0-move variation stepping, `Back to game`, delete branch, `Clear variations`, and `FR-005` PV preview landing on move 1 vs clicked token `j`) in `frontend/src/workbench/__tests__/variationTree.test.ts`

### Implementation for User Story 1

- [ ] T008 [US1] Implement pure immutable `VariationNode` / `WorkbenchCursor` / `WorkbenchVariationState` operations (citing `data-model.md`: `VariationNode.id`, `VariationNode.parentType`, `VariationNode.parentMainLinePly`, `VariationNode.parentNodeId`, `VariationNode.uci`, `VariationNode.san`, `VariationNode.fen`, `VariationNode.sideToMove`, `VariationNode.moveNumber`, `VariationNode.children`, `WorkbenchCursor.mode`, `WorkbenchCursor.mainLinePly`, `WorkbenchCursor.variationNodeId`, `WorkbenchVariationState.nodes`, `WorkbenchVariationState.mainLineChildren`, `WorkbenchVariationState.cursor`, `WorkbenchVariationState.nextId`) in `frontend/src/workbench/variationTree.ts` (depends on T006, T007)
- [ ] T009 [P] [US1] Upgrade encapsulated `<ChessBoard />` (`ADR-006`) with interactive `turnColor`/`dests`/`inCheck`/`onMove` props, smooth reduced-motion-safe `180ms` piece glide (`animate` prop snapping cleanly on game switches), and Warm Study Room legal-move dot/check styles in `frontend/src/components/board/ChessBoard.tsx` and `frontend/src/components/board/chessboard.css`
- [ ] T010 [P] [US1] Create accessible inline `Q`/`R`/`B`/`N` pawn promotion picker (matching Staunton SVG pieces, anchored to destination square, `Escape` and outside-click cancellation) in `frontend/src/components/board/PromotionPicker.tsx`
- [ ] T011 [P] [US1] Create `VariationScoresheet` component rendering the two-column recorded main line + recessed `#171614` inline variation and nested sub-variation blocks (zero colored left-edge stripes, accurate `14… Re8` move numbers, clickable moves, per-variation delete button, auto-scroll) in `frontend/src/components/workbench/VariationScoresheet.tsx` (depends on T008)

**Checkpoint**: User Story 1 pure logic, interactive board adapter, promotion picker, and variation scoresheet ready.

---

## Phase 4: User Story 2 - Live On-Demand Local Engine Evaluation, Best-Move Arrow & Board Flip (Priority: P1)

**Goal**: Deliver local server-side on-demand Stockfish 17.1 evaluation (`POST /api/analysis/evaluate-position`) with bounded serialization, full move-history replay, instant 5-terminal-state handling, strict validation, smooth eased `EvalBar` live feedback, compact `EngineLinesStrip`, toggleable `#C89B54` brass Best-Move Arrow strictly from the currently displayed position, and synchronized Flip Board (`F`).

**Independent Test**: Verify via `pytest` (`test_interactive_eval.py`) against both fake and real Stockfish 17.1 (covering White-POV cp/mate signs, all 5 automatic terminal states with `depth=0` and `top_pvs=[]`, threefold-repetition move history, validation errors for bad FEN / illegal move / >600 moves / out-of-range depth & multipv, concurrency & timeout recovery) plus frontend live variation evaluation, debouncing/cancellation, `m == N` non-auto-firing protection, brass Best-Move Arrow toggle, and `F` flip sync.

### Tests for User Story 2 ⚠️

- [ ] T012 [P] [US2] Write failing backend unit and real Stockfish 17.1 integration tests for `InteractivePositionEvaluator` and `POST /api/analysis/evaluate-position` (validating `data-model.md`: `EvaluatePositionRequest.root_fen`, `EvaluatePositionRequest.moves_uci`, `EvaluatePositionRequest.depth`, `EvaluatePositionRequest.multipv`, `EvaluatePositionResponse.eval_cp`, `EvaluatePositionResponse.eval_mate`, `EvaluatePositionResponse.eval_win_prob_white`, `EvaluatePositionResponse.is_terminal`, `EvaluatePositionResponse.terminal_reason`, `EvaluatePositionResponse.depth`, `EvaluatePositionResponse.top_pvs`, repetition history, timeout/503 recovery, and serialized concurrency) in `backend/tests/test_interactive_eval.py`

### Implementation for User Story 2

- [ ] T013 [US2] Implement `InteractivePositionEvaluator` (board/move replay validator, 5-terminal-state instant resolution with `terminal_reason`, serialized `asyncio.Lock` over dedicated `Threads=1` `UCIEngineAnalyzer` with `game=object()` isolation, `<= 5.0s` timeout cap, clean crash recovery & `close()`) in `backend/app/engine/interactive_evaluator.py` (depends on T002, T003, T012)
- [ ] T014 [US2] Wire `InteractivePositionEvaluator` into FastAPI `create_app` state + lifespan shutdown in `backend/app/main.py` and expose `POST /api/analysis/evaluate-position` (with client-disconnect guard, HTTP `422` validation errors, and HTTP `503` unavailable handling) in `backend/app/api/analysis.py` (depends on T013)
- [ ] T015 [P] [US2] Add toggleable Warm Study Room brass (`#C89B54`, zero gradients) Best-Move Arrow SVG overlay inside `<ChessBoard />` respecting `orientation` cleanly in `frontend/src/components/board/ChessBoard.tsx` (depends on T009)
- [ ] T016 [P] [US2] Upgrade `EvalBar` with smooth eased `300ms` cubic-bezier height transition (`motion-reduce:transition-none`) and subtle live/evaluating indicator in `frontend/src/components/EvalBar.tsx`
- [ ] T017 [P] [US2] Create `EngineLinesStrip` component displaying stored line(s) on analyzed `0..N-1`, live MultiPV lines (up to 3) on variations / explicit evaluations, explicit `Evaluate position` button on unanalyzed or non-terminal `m == N` positions, clickable whole-line and individual move tokens (`FR-005`), paused state, and graceful error/retry note (citing `data-model.md`: `PositionEvaluationSnapshot.source`, `PositionEvaluationSnapshot.evalCp`, `PositionEvaluationSnapshot.evalMate`, `PositionEvaluationSnapshot.evalWinProbWhite`, `PositionEvaluationSnapshot.isTerminal`, `PositionEvaluationSnapshot.engineName`, `PositionEvaluationSnapshot.depth`, `PositionEvaluationSnapshot.topPvs`) in `frontend/src/components/workbench/EngineLinesStrip.tsx` (depends on T004)

**Checkpoint**: Backend local interactive Stockfish API and frontend board arrow, eased EvalBar, and candidate lines strip complete.

---

## Phase 5: User Story 3 - Per-Game Evaluation Graph & Clock Usage Chart (Priority: P1)

**Goal**: Provide compact, zero-gradient, interactive underline-tabbed `Evaluation | Clock usage` SVG charts tucked cleanly beneath the Hero stage with click-to-jump navigation, hover/keyboard inspection readouts, White+Black critical-moment markers, live clocked chart rendering even before Stockfish analysis completes, safe `0.0s` premove scaling, graceful `null` opening-move handling, and honest Daily / clockless / 1–2 ply / unanalyzed states.

**Independent Test**: Verify via `vitest` (`gameMetrics.test.ts`) and browser tests on analyzed live clocked games (with premoves and time trouble), unanalyzed live clocked games, Daily/clockless/1–2 ply games, and `Re-analyze` in-progress games.

### Tests for User Story 3 ⚠️

- [ ] T018 [P] [US3] Write failing unit tests for `gameMetrics` (covering `buildEvalSeries`, `buildClockSeries` with Daily/clockless/1–2 ply/all-zero premoves/unanalyzed live clocks, `getCriticalPlies` White+Black parity, and `buildPhaseBreakdown` unreached phases and first-move indices) in `frontend/src/workbench/__tests__/gameMetrics.test.ts`

### Implementation for User Story 3

- [ ] T019 [US3] Implement pure deterministic `gameMetrics` builders (citing `data-model.md`: `EvalChartPoint.plyNumber`, `EvalChartPoint.label`, `EvalChartPoint.winProbWhite`, `EvalChartPoint.evalCp`, `EvalChartPoint.evalMate`, `EvalChartPoint.isCritical`, `EvalChartPoint.classification`, `ClockChartPoint.plyNumber`, `ClockChartPoint.moveNumber`, `ClockChartPoint.side`, `ClockChartPoint.san`, `ClockChartPoint.timeSpentSec`, `ClockChartPoint.clockRemainingSec`, `ClockChartPoint.isTimeTrouble`, `PhaseBreakdownItem.phase`, `PhaseBreakdownItem.label`, `PhaseBreakdownItem.accuracy`, `PhaseBreakdownItem.playerMoves`, `PhaseBreakdownItem.firstPly`, `PhaseBreakdownItem.clickable`) in `frontend/src/workbench/gameMetrics.ts` (depends on T018)
- [ ] T020 [US3] Create `WorkbenchCharts` component with clean underline tabs (`Evaluation` | `Clock usage`), zero-gradient Warm Study Room SVG plotting, critical-moment brass dots, active/anchor cursor, keyboard-focusable & clickable jump-to-move points, hover readout, `Re-analyze` preservation, and honest Daily / clockless / 1–2 ply / unanalyzed states in `frontend/src/components/workbench/WorkbenchCharts.tsx` (depends on T019)

**Checkpoint**: Evaluation Graph and Clock Usage Chart independently verified.

---

## Phase 6: User Story 4 - Critical-Moment Stepper, Per-Game Phase Breakdown & Overview-to-Move Deep Links (Priority: P1)

**Goal**: Deliver the White+Black `is_critical` Critical-Moment Stepper (`Prev` / `i of K` / `Next` + `[` / `]`), Per-Game `Accuracy by phase` panel with click-to-jump and `—` unreached phases, deterministic 8-rule `FR-013` Overview-to-Move target selector with understated inline context hint, and full `BoardStage` + `App` integration matching the approved Warm Study Room layout and strict `Games`-only keyboard isolation.

**Independent Test**: Verify via `vitest` (`deepLinkTarget.test.ts`) across all 8 `FR-013` rules (White & Black POV, `worse_all` loss vs save, `opening_family` ahead of `analyzed_only`, tie-breaks, empty-match fallthroughs) and full Playwright E2E across desktop/tablet/mobile viewports.

### Tests for User Story 4 ⚠️

- [ ] T021 [P] [US4] Write failing unit tests for `deepLinkTarget` covering all 8 `FR-013` rules (citing `data-model.md`: `DeepLinkTarget.targetPly`, `DeepLinkTarget.reasonCode`, `DeepLinkTarget.contextHint` — White & Black POV, `winning_unconverted`, `winning_converted`/`winning_all`, `worse_lost`, `worse_saved`, `worse_all` on loss vs win/draw, `time_trouble_only` 4-step fallback, `phase_present` tie-breaks, `opening_family + analyzed_only` precedence & 0-opening-move fallthrough, `has_player_moves`/`analyzed_only` & 1-ply opponent-only fallthrough, unanalyzed/0-move Rule 8 fallback) in `frontend/src/workbench/__tests__/deepLinkTarget.test.ts`

### Implementation for User Story 4

- [ ] T022 [US4] Implement pure deterministic 8-rule `resolveDeepLinkTarget` in `frontend/src/workbench/deepLinkTarget.ts` (depends on T021)
- [ ] T023 [P] [US4] Create `PhaseBreakdown` component (`Accuracy by phase` — Opening, Middlegame, Endgame accuracies + linked-player `"moves"` counts, solid progress bars, non-clickable `—` unreached phases, click-to-jump to first move of reached phases, `Re-analyze` preservation, honest unanalyzed note) in `frontend/src/components/workbench/PhaseBreakdown.tsx` (depends on T019)
- [ ] T024 [US4] Integrate full Interactive Game Workbench into `frontend/src/components/BoardStage.tsx` matching approved `spec-004-workbench-preview.html` (Hero `~504px` board + `EvalBar` + swapped player/clock bars + `Flip | Best arrow | Live engine` + `Critical Prev i of K Next` above the fold at `1280×800`; right panel with `EngineLinesStrip`, `VariationScoresheet`, `Back to game`/`Clear variations`, `"Better:"` preview, transport controls & footer; below-the-fold 12-col `WorkbenchCharts` + `PhaseBreakdown`; understated inline deep-link context hint; debounced/cancellable live Stockfish fetch with `m == N` protection & session position cache; `Re-analyze` preservation; and strict `Games`-only keyboard shortcuts `F`, `ArrowLeft`/`ArrowRight`, `Home`, `End`, `[`, `]` with `Ctrl`/`Cmd`/`Alt` and input/dialog/popover/promotion-picker guards) (depends on T008, T010, T011, T015, T016, T017, T020, T022, T023)
- [ ] T025 [US4] Pass `activeDrilldown` from `frontend/src/App.tsx` into `BoardStage`, ensure `App.tsx` global shortcuts (`L`, `ArrowUp`, `ArrowDown`) strictly respect `Ctrl`/`Cmd`/`Alt` modifiers and active promotion picker overlays, and preserve scroll/focus hygiene on game switching (depends on T024)

**Checkpoint**: All 4 User Stories integrated end-to-end.

---

## Phase 7: Polish, Verification & Cross-Cutting Craft Audit

**Purpose**: Run full automated test suites, linting, typecheck, production build, craft/vibe-code hygiene audit, isolated Docker Compose live Stockfish & Playwright E2E + 7 visual viewport screenshots, teardown isolated containers cleanly, and commit for Gate 2.

- [ ] T026 [P] Run frontend verification suite (`npm test`, `npm run typecheck`, `npm run build`) and strict Warm Study Room craft/anti-vibe-code grep audit (zero monospace, zero uppercase eyebrows, zero sparkles, zero gradients, zero trademarks, zero `"(UTC)"`, zero user-facing `"plies"`) in `frontend/`
- [ ] T027 Boot isolated `chesscoach-spec004` Docker Compose stack (`POSTGRES_PORT=5437 BACKEND_PORT=8013 FRONTEND_PORT=4177`) and run full backend `pytest -v` (including real Stockfish 17.1 integration tests, `0` failures, `0` skipped) and `ruff check .` (`0` errors)
- [ ] T028 Run Playwright E2E + responsive visual verification against isolated `http://localhost:4177` (seeding analyzed, unanalyzed, Daily, promotion, and Overview drill-down games into `chesscoach-spec004` Postgres `5437`), capture and visually inspect all 7 required screenshots under `/home/mohamed-raslan/.gemini/antigravity/brain/8ac359d8-33a7-4de1-add4-d28e9c9c0fe7/scratch/spec004-screenshots/` (and verify `0` console errors, `0` horizontal overflow across `1280×800`, `768×1024`, `375×812`)
- [ ] T029 Run `code-simplifier` / cleanup review on modified files if needed, re-run affected tests, tear down ONLY `chesscoach-spec004` (`docker compose -p chesscoach-spec004 down -v`), verify live `chesscoach-*` containers are untouched, and commit cleanly on `004-interactive-game-workbench`

---

## Dependencies & Execution Order

### Phase Dependencies
- **Phase 1 (Setup)**: T001, T002 can run in parallel immediately.
- **Phase 2 (Foundational)**: T003, T004, T005 can run in parallel; T006 depends on T001 + T005.
- **Phase 3 (US1)**: T007–T011 build on T006; T009 and T010 can run in parallel with T007/T008.
- **Phase 4 (US2)**: Backend T012 → T013 → T014 can run in parallel with Phase 3 frontend work; frontend T015, T016, T017 can run in parallel once T004/T009 complete.
- **Phase 5 (US3)**: T018 → T019 → T020 can run in parallel with Phase 3/4.
- **Phase 6 (US4)**: T021 → T022 and T023 can run in parallel; T024 integrates Phases 3–6; T025 wires `App.tsx`.
- **Phase 7 (Polish & Verification)**: T026 → T027 → T028 → T029.

### Parallel Opportunities
- Backend live Stockfish service (`T002`, `T003`, `T012`, `T013`, `T014`) is 100% independent of frontend pure workbench modules (`T005`, `T006`, `T007`, `T008`, `T018`, `T019`, `T021`, `T022`) and can be implemented in parallel!
- UI leaf components (`T009`, `T010`, `T011`, `T015`, `T016`, `T017`, `T020`, `T023`) operate on separate files and can be authored concurrently before `BoardStage.tsx` integration (`T024`).
