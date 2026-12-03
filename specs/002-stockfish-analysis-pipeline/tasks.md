---

description: "Actionable, dependency-ordered task list for Spec 002 — Deterministic Stockfish Analysis Pipeline & Move-by-Move Replay"
---

# Tasks: Deterministic Stockfish Analysis Pipeline & Move-by-Move Replay

**Input**: Design documents from `/specs/002-stockfish-analysis-pipeline/`
**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, `contracts/api.md`, `quickstart.md`

**Tests**: TDD tests are explicitly required by Constitution Principle VI (`FR-008`–`FR-014`, `SC-002`, `SC-003`, `SC-004`).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Maps task to user story (`[US1]`, `[US2]`, `[US3]`, `[US4]`)

---

## Phase 1: Setup (Shared 12-Factor Config & Container Composition)

**Purpose**: Externalize Stockfish depth preset & worker settings and add the dedicated `worker` service to Docker Compose.

- [ ] T001 Add 12-factor engine, depth preset (`STOCKFISH_THREADS`, `STOCKFISH_HASH_MB`, `STOCKFISH_MULTIPV`, `STOCKFISH_STANDARD_DEPTH`, `STOCKFISH_STANDARD_TIMEOUT_MS`, `STOCKFISH_DEEP_DEPTH`, `STOCKFISH_DEEP_TIMEOUT_MS`), auto-analysis (`AUTO_ANALYZE_INITIAL_LIMIT`), and worker (`ANALYSIS_WORKER_POLL_INTERVAL_SEC`, `ANALYSIS_LEASE_TIMEOUT_SEC`, `ANALYSIS_MAX_ATTEMPTS`) settings to `backend/app/config.py` and `.env.example`
- [ ] T002 [P] Add dedicated `worker` service (`python -m app.worker`) reusing `./backend` image and environment settings in `docker-compose.yml`

---

## Phase 2: Foundational (Schema, Models, Pluggable UCI Engine Boundary)

**Purpose**: Establish canonical Spec 002 schema, ORM models, Pydantic schemas, and pluggable UCI engine boundary before user story implementation.

- [ ] T003 Add ORM models and constraints in `backend/app/models.py` matching `data-model.md`: `AnalysisSettings` (`AnalysisSettings.user_id`, `AnalysisSettings.background_paused`, `AnalysisSettings.default_depth_preset`, `AnalysisSettings.updated_at`), `AnalysisJob` (`AnalysisJob.user_id`, `AnalysisJob.game_id`, `AnalysisJob.priority`, `AnalysisJob.depth_preset`, `AnalysisJob.target_depth`, `AnalysisJob.status`, `AnalysisJob.attempts`, `AnalysisJob.max_attempts`, `AnalysisJob.locked_at`, `AnalysisJob.started_at`, `AnalysisJob.finished_at`, `AnalysisJob.error_message`, `AnalysisJob.created_at` plus `uq_analysis_jobs_one_active_per_game` and `ix_analysis_jobs_claim_order`), `GameAnalysisSummary` (`GameAnalysisSummary.game_id`, `GameAnalysisSummary.engine_name`, `GameAnalysisSummary.analysis_depth`, `GameAnalysisSummary.multipv_count`, `GameAnalysisSummary.analyzed_at`, `GameAnalysisSummary.initial_eval_cp`, `GameAnalysisSummary.initial_eval_mate`, `GameAnalysisSummary.initial_eval_win_prob_white`, `GameAnalysisSummary.player_accuracy`, `GameAnalysisSummary.opponent_accuracy`, `GameAnalysisSummary.opening_accuracy`, `GameAnalysisSummary.middlegame_accuracy`, `GameAnalysisSummary.endgame_accuracy`, `GameAnalysisSummary.player_acpl`, `GameAnalysisSummary.best_count`, `GameAnalysisSummary.good_count`, `GameAnalysisSummary.inaccuracy_count`, `GameAnalysisSummary.mistake_count`, `GameAnalysisSummary.blunder_count`, `GameAnalysisSummary.missed_opportunity_count`, `GameAnalysisSummary.critical_moments_count`, `GameAnalysisSummary.time_trouble_moves_count`, `GameAnalysisSummary.peak_win_prob`, `GameAnalysisSummary.worst_win_prob`, `GameAnalysisSummary.peak_advantage_cp`, `GameAnalysisSummary.worst_deficit_cp`), enriched `GamePly` (`GamePly.eval_cp`, `GamePly.eval_mate`, `GamePly.eval_win_prob_white`, `GamePly.win_prob_loss`, `GamePly.cpl`, `GamePly.best_move_uci`, `GamePly.best_move_san`, `GamePly.top_pvs`, `GamePly.phase`, `GamePly.classification`, `GamePly.is_critical`, `GamePly.is_time_trouble`), and `Game` index `ix_games_user_analysis_status` (`Game.analysis_status`)
- [ ] T004 Create reversible Alembic migration `backend/alembic/versions/0002_stockfish_analysis_pipeline.py` (revises `0001_initial_foundation`) creating `analysis_settings`, `analysis_jobs`, `game_analysis_summaries`, adding enriched `game_plies` columns/checks, and adding `ix_games_user_analysis_status`
- [ ] T005 [P] Add Pydantic request/response schemas in `backend/app/schemas.py` matching `contracts/api.md` (`TopPvLineRead`, `GameAnalysisSummaryRead`, enriched `GameSummary`/`GamePlyRead`/`GameDetail`, `AnalysisStatusResponse`, `AnalysisSettingsUpdateRequest`, `EnqueueGameAnalysisRequest`, `EnqueueGameAnalysisResponse`, `BatchEnqueueRequest`, `BatchEnqueueResponse`)
- [ ] T006 [P] Implement pluggable `EngineAnalyzer` protocol and `UCIEngineAnalyzer` (persistent UCI process, `Threads`/`Hash` config, cumulative move-history board evaluation, exact 5 automatic terminal states, max 8-ply SAN PV lines, `multipv=1` on final position) in `backend/app/engine/uci_analyzer.py`

**Checkpoint**: Migration, models, schemas, and pluggable UCI engine boundary ready.

---

## Phase 3: User Story 2 - Deterministic Per-Ply Evaluation, Classification & Game Summary Metrics (Priority: P1)

**Goal**: Implement 100% deterministic chess scoring, classification, monotonic phases, critical moments, time trouble, and game-level summaries verified by golden tests before wiring the worker pipeline.

**Independent Test**: `pytest backend/tests/test_analysis_scoring.py backend/tests/test_stockfish_integration.py` passes 100% of deterministic math, boundary, custom-FEN, 0-move, 1-ply, and real Stockfish 17.1 UCI tests.

### Tests for User Story 2 (TDD First)

- [ ] T007 [P] [US2] Write comprehensive deterministic scoring unit tests in `backend/tests/test_analysis_scoring.py` covering `FR-008`–`FR-014` (White-perspective sign convention, delivered checkmate `eval_mate=0`, 5 automatic terminal states, win-prob curve, sharpness gap, played-best-move & single-legal-move guards, all 6 move classifications including tightened `missed_opportunity`, non-vacuous monotonic phases across queenless middlegames & promotions, critical moments, Bullet/Blitz/Rapid/Daily/clockless/zero-base time trouble with increment watermark, 0-move & 1-ply game summaries, and mate-to-`±1000` cp extremes)
- [ ] T008 [P] [US2] Write real native Stockfish 17.1 UCI integration tests in `backend/tests/test_stockfish_integration.py` verifying cumulative move-history threefold-repetition detection, custom `initial_fen` Black-to-move evaluation, MultiPV line truncation (`<= 8` plies), and bit-for-bit fixed-depth reproducibility at `Threads=1`

### Implementation for User Story 2

- [ ] T009 [US2] Implement pure deterministic scoring, classification, monotonic phase, critical-moment, time-trouble, and summary aggregation functions in `backend/app/analysis/scoring.py` (with `backend/app/analysis/__init__.py`)
- [ ] T010 [US2] Implement game-level Stockfish orchestration and atomic persistence (with commit-time existence check for concurrent unlink safety and 0-move short-circuit) in `backend/app/analysis/pipeline.py`

**Checkpoint**: Pure scoring & real Stockfish pipeline verified deterministically.

---

## Phase 4: User Story 1 & User Story 4 - Background Queue, Smart Auto-Analysis, Preemption, Depth Presets & API (Priority: P1/P2)

**Goal**: Deliver PostgreSQL `SKIP LOCKED` queueing, smart auto-enqueue on sync completion, priority preemption, depth presets (`Standard` D14 / `Deep` D20), Pause/Resume persistence, batch triggers, stale-lease recovery, standalone worker loop, and REST API endpoints.

**Independent Test**: `pytest backend/tests/test_analysis_queue_and_worker.py backend/tests/test_analysis_api.py` passes all auto-enqueue cap, preemption, pause/resume, stale-lease recovery, unlink safety, Standard→Deep upgrade, and API contract tests.

### Tests for User Stories 1 & 4 (TDD First)

- [ ] T011 [P] [US1] Write queue, worker, lease-recovery, unlink-safety, auto-enqueue cap, preemption, pause/resume, and Standard→Deep upgrade tests in `backend/tests/test_analysis_queue_and_worker.py`
- [ ] T012 [P] [US4] Write API contract tests for `/api/analysis/*` and enriched `/api/games/*` endpoints in `backend/tests/test_analysis_api.py`

### Implementation for User Stories 1 & 4

- [ ] T013 [US1] Implement relational job queue, settings persistence, status aggregation, smart auto-enqueue (`FR-003`), single-flight preemption/depth-upgrade (`FR-004`), batch enqueue (`FR-005`), `SKIP LOCKED` claim with pause filtering, and stale-lease recovery synchronizing `AnalysisJob.status` and `Game.analysis_status` (`FR-006`) in `backend/app/analysis/queue.py`
- [ ] T014 [US1] Implement standalone low-impact background worker loop (`python -m app.worker`) with zero DB connections held during Stockfish searches, periodic lease heartbeats, and graceful shutdown in `backend/app/worker.py`
- [ ] T015 [US1] Wire smart auto-enqueue hook on sync completion (including partial syncs with newly imported games) into `backend/app/ingestion/sync_service.py` and `backend/app/main.py`
- [ ] T016 [US4] Implement `/api/analysis/status`, `/api/analysis/settings`, `/api/analysis/games/{game_id}`, and `/api/analysis/batch` endpoints in `backend/app/api/analysis.py`, mount in `backend/app/main.py`, and enrich `GET /api/games` and `GET /api/games/{game_id}` in `backend/app/api/games.py`

**Checkpoint**: Full backend pipeline, worker, and API complete and passing `pytest` + `ruff`.

---

## Phase 5: User Story 3 & User Story 4 UI - Move-by-Move Replay, Slim Eval Bar, Restrained Annotations & Popover Controls (Priority: P1/P2)

**Goal**: Deliver main-line move-by-move replay (`ply 0..N`), Warm Study Room slim evaluation bar, restrained algebraic markers, best-move hint strip, per-game `Analyze` / `Deep analyze` / `Retry analysis`, `selectedPly` preservation across live completion, and Account Popover analysis controls.

**Independent Test**: `npm run typecheck && npm run build` passes cleanly, hygiene greps return `0` violations, and Playwright E2E verifies all desktop (`1280×800`), tablet (`768×1024`), and mobile (`375×812`) flows with `0` console errors and `0` horizontal overflow.

### Implementation for User Stories 3 & 4 (Frontend)

- [ ] T017 [P] [US3] Extend TypeScript domain types (`DepthPreset`, `MoveClassification`, `TopPvLine`, `GameAnalysisSummary`, `AnalysisStatus`, enriched `GameListItem`/`GamePly`/`GameDetail`) in `frontend/src/api/types.ts` and add analysis API client methods (`getAnalysisStatus`, `updateAnalysisSettings`, `enqueueGameAnalysis`, `enqueueBatchAnalysis`) in `frontend/src/api/client.ts`
- [ ] T018 [P] [US3] Add pure replay & formatting helpers (position/lastMove/clocks at arbitrary `ply 0..N`, signed eval readout `+1.4`/`-0.8`/`+M3`/`-M3`/`#`, short PV continuation formatter, non-Chess.com classification display metadata) in `frontend/src/utils/format.ts`
- [ ] T019 [P] [US3] Create slim Warm Study Room vertical evaluation bar (`EvalBar`) oriented to `player_color` (alabaster/obsidian tones, crisp hairline border, signed readout, calm neutral state when unanalyzed or 0-ply) in `frontend/src/components/EvalBar.tsx`
- [ ] T020 [US3] Upgrade `frontend/src/components/BoardStage.tsx` with main-line move-by-move replay (`ply 0..N`), clickable scoresheet moves, `|< < > >|` controls, guarded `←`/`→`/`Home`/`End` keyboard navigation (inputs, selects, dialogs, popovers, hidden mobile list view), `selectedPly` preservation across live analysis completion, `EvalBar` integration, restrained classical annotations & critical hairline tick, best-move hint strip on error plies, compact accuracy + `Depth N` readout, and quiet `Analyze` / `Deep analyze` / `Retry analysis` actions
- [ ] T021 [US4] Add quiet Analysis control block (`Analyzed X of Y`, `Standard (D14)` / `Deep (D20)` toggle, `Pause` / `Resume`, `Analyze latest 50`, `Analyze all remaining`) inside the Account/Workspace Popover in `frontend/src/components/TopStudioBar.tsx`
- [ ] T022 [US3] Wire live analysis status polling, active-game detail refresh without dropping `selectedPly`, cache invalidation on completion/unlink, and stage/popover analysis callbacks in `frontend/src/App.tsx`

**Checkpoint**: Complete frontend replay, evaluation bar, annotations, and popover controls compiling cleanly.

---

## Phase 6: Polish, Code Simplification & Live End-to-End Verification

**Purpose**: Simplify code, verify migrations on live PostgreSQL 16, run live 4-service Docker Compose Stockfish analysis, and complete Playwright E2E + visual craft verification.

- [ ] T023 Run `code-simplifier` pass across all modified backend and frontend files and fix any lint/style issues (`ruff check app tests`, `npm run typecheck`, `npm run build`, hygiene greps)
- [ ] T024 Run full backend test suite (`pytest -v` including all Spec 001 + Spec 002 + real Stockfish 17.1 integration tests) and verify live PostgreSQL 16 migration reversibility (`alembic downgrade 0001_initial_foundation && alembic upgrade head`) inside isolated Docker stack (`COMPOSE_PROJECT_NAME=chesscoach-spec002`)
- [ ] T025 Run live 4-service Docker Compose E2E verification (auto-analysis via `worker`, Pause/Resume, single-game priority preemption, Standard→Deep re-analysis) and Playwright visual/functional verification capturing fresh screenshots at `1280×800`, `768×1024`, and `375×812` (`0` console errors, `0` horizontal overflow), then cleanly tear down `chesscoach-spec002`

---

## Dependencies & Execution Order

- **Phase 1 (T001–T002)** → **Phase 2 (T003–T006)** blocks all user stories.
- **Phase 3 (US2: T007–T010)** establishes deterministic scoring and pipeline first so **Phase 4 (US1/US4: T011–T016)** executes real scoring cleanly.
- **Phase 5 (US3/US4 UI: T017–T022)** can begin in parallel with Phase 3/4 once `contracts/api.md` is locked (`T017`–`T019` parallelizable, then `T020`–`T022`).
- **Phase 6 (T023–T025)** runs after backend and frontend phases are green.

## Implementation Strategy

- **MVP Slice**: Phases 1–4 deliver a fully working automated Stockfish pipeline + API (`US1`, `US2`, `US4` backend); Phase 5 delivers the Board-First Studio replay, evaluation bar, annotations, and popover controls (`US3`, `US4` UI); Phase 6 validates the complete live 4-service system end-to-end.
