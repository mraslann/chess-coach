---

description: "Actionable, dependency-ordered task list for Spec 001 — Project Foundation & Chess.com Ingestion"
---

# Tasks: Project Foundation & Chess.com Ingestion

**Input**: Design documents from `/specs/001-foundation-chesscom-ingestion/`

**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/api.md](./contracts/api.md), [quickstart.md](./quickstart.md)

**Tests**: Required per Constitution Principle VI (TDD for domain logic, API contracts, deterministic `SC-005` fixtures, Docker Compose boot, and Playwright visual/E2E verification).

**Organization**: Tasks are grouped by user story (`US1`–`US5`) to enable independent implementation and verification.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Maps to User Stories in `spec.md` (`[US1]`–`[US5]`)

---

## Phase 1: Setup (Shared Project Infrastructure)

**Purpose**: Establish containerized 12-factor project scaffolding for backend, frontend, and PostgreSQL.

- [X] T001 Create root environment template, container ignore rules, and Compose stack in `.env.example`, `.dockerignore`, and `docker-compose.yml` (`db`, `backend`, `frontend` services)
- [X] T002 [P] Initialize Python backend package, Ruff/Pytest config, and Docker image with native Debian `stockfish` in `backend/pyproject.toml` and `backend/Dockerfile`
- [X] T003 [P] Initialize Vite + React + TypeScript + Tailwind + Radix UI frontend workspace and Docker image in `frontend/package.json`, `frontend/tsconfig.json`, `frontend/vite.config.ts`, `frontend/tailwind.config.ts`, `frontend/postcss.config.js`, `frontend/index.html`, and `frontend/Dockerfile`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Core configuration, database engine, canonical `user_id`-scoped ORM models, baseline Alembic migration, and FastAPI application bootstrap.

**⚠️ CRITICAL**: Must complete before User Story phases begin.

- [X] T004 Implement 12-factor settings loader and `CHESSCOM_USER_AGENT` placeholder/contact validator in `backend/app/config.py`
- [X] T005 Implement SQLAlchemy 2.0 engine, `SessionLocal`, `Base`, and `get_db` dependency in `backend/app/db.py`
- [X] T006 Implement canonical ORM models in `backend/app/models.py` matching all field types, nullability, ranges, enums, FKs, and uniqueness constraints defined in `data-model.md`: `User` (`User.id`, `User.slug`, `User.display_name`, `User.created_at`), `LinkedAccount` (`LinkedAccount.id`, `LinkedAccount.user_id`, `LinkedAccount.platform`, `LinkedAccount.normalized_username`, `LinkedAccount.display_username`, `LinkedAccount.platform_profile_url`, `LinkedAccount.last_synced_at`, `LinkedAccount.created_at`, `LinkedAccount.updated_at`), `ArchiveSyncState` (`ArchiveSyncState.id`, `ArchiveSyncState.linked_account_id`, `ArchiveSyncState.archive_url`, `ArchiveSyncState.year`, `ArchiveSyncState.month`, `ArchiveSyncState.etag`, `ArchiveSyncState.last_modified`, `ArchiveSyncState.last_checked_at`, `ArchiveSyncState.last_synced_at`, `ArchiveSyncState.games_count`), `SyncRun` (`SyncRun.id`, `SyncRun.user_id`, `SyncRun.linked_account_id`, `SyncRun.mode`, `SyncRun.status`, `SyncRun.started_at`, `SyncRun.finished_at`, `SyncRun.archives_total`, `SyncRun.archives_processed`, `SyncRun.archives_unchanged`, `SyncRun.games_imported`, `SyncRun.games_skipped_duplicate`, `SyncRun.games_skipped_variant`, `SyncRun.games_failed`, `SyncRun.error_message`), `Game` (`Game.id`, `Game.user_id`, `Game.linked_account_id`, `Game.platform`, `Game.external_game_id`, `Game.external_url`, `Game.played_at`, `Game.time_class`, `Game.time_control`, `Game.rated`, `Game.rules`, `Game.initial_fen`, `Game.player_color`, `Game.white_username`, `Game.white_rating`, `Game.black_username`, `Game.black_rating`, `Game.player_result`, `Game.termination`, `Game.eco_code`, `Game.opening_name`, `Game.ply_count`, `Game.pgn`, `Game.analysis_status`, `Game.created_at`), and `GamePly` (`GamePly.id`, `GamePly.game_id`, `GamePly.ply_number`, `GamePly.side_to_move`, `GamePly.san`, `GamePly.uci`, `GamePly.fen`, `GamePly.clock_remaining_sec`, `GamePly.time_spent_sec`)
- [X] T007 Configure Alembic and author baseline migration `0001_initial_foundation` with all tables, cascading FKs, unique constraints, and pagination/filter indexes from `data-model.md` in `backend/alembic.ini`, `backend/alembic/env.py`, `backend/alembic/script.py.mako`, and `backend/alembic/versions/0001_initial_foundation.py`
- [X] T008 [P] Define Pydantic request/response schemas matching `contracts/api.md` in `backend/app/schemas.py`
- [X] T009 [P] Create shared pytest fixtures (`db_session`, FastAPI `TestClient`, isolated test DB) in `backend/tests/conftest.py` and curated golden Chess.com fixture datasets in `backend/tests/fixtures/chesscom_payloads.py`
- [X] T010 Implement FastAPI app shell, CORS middleware, lifespan default local `User` provisioning (`User.slug = "local"` per `data-model.md`), and stale `SyncRun` startup reconciliation (`SyncRun.status`, `SyncRun.finished_at`, `SyncRun.error_message` per `data-model.md`) in `backend/app/main.py`

**Checkpoint**: Database schema, baseline migration, app bootstrap, and test harness are operational.

---

## Phase 3: User Story 1 - Local Workspace Boot & System Health Verification (Priority: P1) 🎯 MVP

**Goal**: Single-command local startup with zero AI keys configured, reporting healthy across app, PostgreSQL, and bundled Stockfish UCI runtime, with non-fatal `User-Agent` placeholder warning.

**Independent Test**: Boot local stack with `.env.example` copied directly; verify `GET /api/health` returns `status: "ok"`, `database.ok: true`, `engine.ok: true` with Stockfish version, `ai_configured: false`, and `chesscom_user_agent.warning` populated.

### Tests for User Story 1

- [X] T011 [P] [US1] Write unit tests for `CHESSCOM_USER_AGENT` placeholder detection (empty, `example.com`, `your-email`, valid contact) in `backend/tests/unit/test_config_user_agent.py`
- [X] T012 [P] [US1] Write unit tests for Stockfish UCI readiness probe (success with engine name/version, missing binary failure) in `backend/tests/unit/test_stockfish_health.py`

### Implementation for User Story 1

- [X] T013 [US1] Implement native Stockfish UCI health check (`STOCKFISH_PATH` with `shutil.which` fallback, UCI handshake returning engine name/version) in `backend/app/engine/health.py`
- [X] T014 [US1] Implement `GET /api/health` endpoint checking database connectivity, Stockfish readiness, `CHESSCOM_USER_AGENT` warning state, and `ai_configured` status per `contracts/api.md` in `backend/app/api/health.py` and wire into `backend/app/main.py`

**Checkpoint**: User Story 1 is independently functional and verifiable via unit tests and `GET /api/health`.

---

## Phase 4: User Story 2 - Connect Chess.com Account & Sync Game History (Priority: P1)

**Goal**: Validate Chess.com username, link account under `user_id`, download monthly archives serially newest-to-oldest with polite pacing and custom `User-Agent`, and deterministically parse moves, FENs (including custom `initial_fen`), clocks, exact `time_spent_sec`, ECO/opening, and winner/loser terminations while skipping non-standard variants.

**Independent Test**: Connect a mocked/fixture-backed Chess.com account via `POST /api/accounts/chesscom`, run background sync, and verify every `SC-005` deterministic parsing rule and persisted `Game`/`GamePly`/`SyncRun` record.

### Tests for User Story 2

- [X] T015 [P] [US2] Write comprehensive deterministic unit tests covering all `SC-005` PGN/clock/termination/FEN rules (live clocks, `"180+2"` increment, Ply 1–2 `null`, `[-1.0, 0)` clamp to `0.0`, `< -1.0` to `null`, daily `time_spent_sec = null`, custom `initial_fen`, winner/loser termination mapping, draw & unknown termination fallback, ECO/opening extraction, missing/zero-move/malformed PGN, unmatched username) in `backend/tests/unit/test_pgn_parser.py`

### Implementation for User Story 2

- [X] T016 [P] [US2] Define platform-neutral `PlatformAdapter` protocol and canonical parsed dataclasses (`ParsedGame`, `ParsedPly`, `ArchiveSummary`, `ArchiveFetchResult`) ready for Spec 007 in `backend/app/ingestion/base.py`
- [X] T017 [US2] Implement deterministic `python-chess` parser for Chess.com game objects (`Game.external_game_id`, `Game.played_at`, `Game.time_class`, `Game.time_control`, `Game.rated`, `Game.rules`, `Game.initial_fen`, `Game.player_color`, `Game.player_result`, `Game.termination`, `Game.eco_code`, `Game.opening_name`, `Game.ply_count`, `Game.pgn`, `Game.analysis_status`, `GamePly.ply_number`, `GamePly.side_to_move`, `GamePly.san`, `GamePly.uci`, `GamePly.fen`, `GamePly.clock_remaining_sec`, `GamePly.time_spent_sec` per `data-model.md`) in `backend/app/ingestion/pgn_parser.py`
- [X] T018 [US2] Implement respectful `ChessComAdapter` (compliant `User-Agent` enforcement, username validation, archive index fetch, serial rate-limit pacing, conditional `If-None-Match`/`If-Modified-Since`, `304 Not Modified`, bounded `429`/5xx exponential backoff respecting `Retry-After`) in `backend/app/ingestion/chesscom.py`
- [X] T019 [US2] Implement `SyncManager` background orchestrator (newest-to-oldest ordering, per-archive checkpoint commits for `ArchiveSyncState`, in-batch & cross-run deduplication, live `SyncRun` counters, single-flight protection, and `LinkedAccount.last_synced_at` updates per `data-model.md`) in `backend/app/ingestion/sync_service.py`
- [X] T020 [US2] Implement account connection, listing, sync trigger, and latest sync-run polling endpoints (`GET /api/accounts`, `POST /api/accounts/chesscom`, `POST /api/accounts/{account_id}/sync`, `GET /api/accounts/{account_id}/sync-runs/latest`) per `contracts/api.md` in `backend/app/api/accounts.py` and register in `backend/app/main.py`

**Checkpoint**: Account connection and initial newest-to-oldest deterministic Chess.com ingestion work end-to-end.

---

## Phase 5: User Story 4 & User Story 5 - Incremental Re-Sync, Error Recovery & Account Unlink (Priority: P2)

**Goal**: Routine incremental sync skips closed historical months strictly older than the previous UTC month, conditionally validates rollover months (`304`), supports explicit Full Refresh, preserves completed archives on partial `429`/network failure, blocks unconfigured `User-Agent` outbound calls, and blocks account unlink during active syncs while cleanly cascading deletes when idle.

**Independent Test**: Run `pytest` integration tests against mocked Chess.com HTTP transport covering closed-month skip, `304`, new game arrival, `429` partial preservation + resume, single-flight duplicate trigger, placeholder `User-Agent` block, and `409 Conflict` unlink during active sync vs. `204` unlink when idle.

### Tests for User Stories 4 & 5

- [X] T021 [P] [US4] Write integration tests for closed-month skipping, rollover window `304 Not Modified`, Full Refresh mode, incremental new-game import without duplication, in-archive duplicates, and single-flight concurrency protection in `backend/tests/integration/test_chesscom_sync.py`
- [X] T022 [P] [US5] Write integration tests for placeholder `User-Agent` request blocking, invalid/404 username rejection, `429` backoff + partial sync preservation & resume, stale `running` run recovery on startup, `409 Conflict` unlink during active sync, and clean cascade `DELETE /api/accounts/{id}` in `backend/tests/integration/test_api_endpoints.py`

### Implementation for User Stories 4 & 5

- [X] T023 [US4] Finalize closed-month skip logic (`mode == "incremental"` skips synced archives older than previous UTC month; `mode == "full"` re-validates all via conditional headers) and `ArchiveSyncState.etag`/`ArchiveSyncState.last_modified`/`ArchiveSyncState.last_checked_at`/`ArchiveSyncState.last_synced_at` updates per `data-model.md` in `backend/app/ingestion/sync_service.py`
- [X] T024 [US5] Implement `DELETE /api/accounts/{account_id}` with active `SyncRun` (`queued`/`running`) `409 Conflict` guard and cascading removal of `LinkedAccount`, `ArchiveSyncState`, `SyncRun`, `Game`, and `GamePly` in `backend/app/api/accounts.py`

**Checkpoint**: Incremental sync, Full Refresh, rate-limit resilience, startup crash recovery, and safe account management are verified.

---

## Phase 6: User Story 3 - Browse, Filter, and Search the Game Library & Editorial Web Shell (Priority: P1)

**Goal**: Deliver the paginated, multi-filter Game Library API + read-only single-game detail contract, and build the Board-First Studio Workspace (`docs/BRAND.md`, `ADR-010`) with Sightline Knight brand mark, `52px` Top Studio Bar, collapsible 2-line Game Rail + on-demand Filter Popover, hero `chessground` board + two-column proportional scoresheet, Focus Mode (`L`), and explicit Chess.com non-affiliation notices.

**Independent Test**: Verify `GET /api/games` filtering/pagination/`422` invalid date range and `GET /api/games/{id}` plies retrieval in pytest; verify all UI flows, empty/loading/error/warning states, and 1280px/768px/375px responsive layouts in Playwright.

### Backend Games API & Tests

- [X] T025 [P] [US3] Write integration tests for `GET /api/games` (reverse chronological ordering by `Game.played_at`, pagination, time_class/color/result/inclusive UTC date range/search filters, `422` when `date_from > date_to`, 1,000-game performance check) and `GET /api/games/{id}` (canonical metadata + ordered `GamePly` list, `404` missing) in `backend/tests/integration/test_api_endpoints.py`
- [X] T026 [US3] Implement `GET /api/games` (filtering on `Game.time_class`, `Game.player_color`, `Game.player_result`, inclusive UTC `Game.played_at`, case-insensitive search on `Game.opening_name`/`Game.eco_code`/`Game.white_username`/`Game.black_username`, deterministic ordering) and `GET /api/games/{id}` (ordered `GamePly` records per `data-model.md` & `contracts/api.md`) in `backend/app/api/games.py` and register in `backend/app/main.py`

### Editorial Frontend Implementation (Board-First Studio Workspace — `docs/BRAND.md`, `ADR-010`)

- [X] T027 [P] [US3] Update Warm Study Room tokens (`#121110`, `#161513`, `#EFECE6`, `#C89B54`), Sightline Knight SVG favicon, `<title>ChessCoach</title>`, and self-hosted `@fontsource/figtree` zero-monospace styles in `frontend/index.html`, `frontend/tailwind.config.ts`, `frontend/src/index.css`, and `frontend/src/components/BrandMark.tsx`
- [X] T028 [P] [US3] Maintain strict TypeScript API contracts (`GameDetail`, `GamePly`, `getGameDetail`) and add factual termination/outcome summary helper (`formatOutcomeSummary`) in `frontend/src/api/types.ts`, `frontend/src/api/client.ts`, and `frontend/src/utils/format.ts`
- [X] T029 [P] [US3] Update strictly isolated `chessground` wrapper (`ChessBoard.tsx`) and bespoke warm birch (`#DFD5C5`) / oiled walnut (`#8C6F55`) + last-move (`#D6C68E` / `#A1894F`) edge-to-edge CSS in `frontend/src/components/board/ChessBoard.tsx` and `frontend/src/components/board/chessboard.css`
- [X] T030 [US3] Replace `SidebarRail.tsx` and `UpcomingOverview.tsx` with `TopStudioBar.tsx` (`52px` top bar, `Games (N)` Focus Mode toggle, quick `Sync` + `2px` brass progress hairline, `<username> ▾` Account/Workspace Radix Popover with sync summary, Stockfish readiness, actions, and non-affiliation notice), focused `OnboardingView.tsx` (`36px` Sightline Knight), and `UnlinkAccountDialog.tsx`
- [X] T031 [US3] Implement collapsible `GameRail.tsx` (2-line scannable rows with `2px` outcome edge bar + `W`/`L`/`D`, click + `↑`/`↓` selection, minimal flush pagination) and on-demand `FilterPopover.tsx` (Speed, Side, Result, inclusive UTC `From`/`To` dates with `from > to` validation, brass active-count pill, Reset/Done)
- [X] T032 [US3] Upgrade `BoardStage.tsx` into the Hero Chess Study Stage (clean game header + `Open on Chess.com ↗`, hero `~480–520px` `<ChessBoard />` + aligned player/clock bars, side-by-side full-height two-column proportional scoresheet with factual outcome footer and zero `"Coming next"` copy, plus `< 900px` `← Games` back control)
- [X] T033 [US3] Wire Board-First Studio layout, `L` Focus Mode shortcut, `↑`/`↓` keyboard nav, `< 900px` full-width list ↔ board switching, non-fatal `CHESSCOM_USER_AGENT` strip, transient partial/failed sync inline banner, and live sync polling in `frontend/src/App.tsx` and `frontend/src/main.tsx`

**Checkpoint**: Complete end-to-end backend + editorial web interface is functional.

---

## Phase 7: Polish, Simplification & End-to-End Verification

**Purpose**: Verify code simplicity, linting, typechecking, containerized stack boot (`SC-001`), and Playwright visual/E2E checks (`SC-008`, `NFR-003`).

- [X] T034 Run `code-simplifier` review across newly created backend and frontend modules to eliminate redundancy and maintain crisp readability
- [X] T035 Run full backend verification suite (`pytest -v`, `ruff check app tests`) and frontend verification (`npm run typecheck`, `npm run build`)
- [X] T036 Execute full Docker Compose verification (`cp .env.example .env`, `docker compose up -d --build`, verify Alembic migration on fresh DB, verify `/api/health` JSON with Stockfish version + placeholder `User-Agent` warning, verify web UI serves cleanly)
- [X] T037 Execute Playwright E2E and visual craft verification across desktop (`1280x800`), tablet (`768x1024`), and mobile (`375x812`) viewports covering onboarding, `User-Agent` banner, populated Board-First Studio workspace (White & Black orientations), `L` Focus Mode, `↑`/`↓` keyboard navigation, Account & Filter popovers, invalid date range (`from > to`), pagination, `< 900px` list ↔ board back flow, unlink guard/confirmation, non-affiliation disclaimer, and zero horizontal overflow; clean up untracked artifacts and stop Docker Compose cleanly (`docker compose down -v`)

---

## Dependencies & Execution Order

### Phase Dependencies
- **Phase 1 (Setup)** → **Phase 2 (Foundational)** → blocks all User Story phases.
- **Phase 3 (US1 Health)**, **Phase 4 (US2 Ingestion)**, and **Phase 6 Backend/Frontend Shell** can progress smoothly in sequence or parallel once Phase 2 is done.
- **Phase 5 (US4/US5 Incremental + Resilience)** builds directly on Phase 4 (`chesscom.py`, `sync_service.py`, `accounts.py`).
- **Phase 7 (Polish & Verification)** runs after all User Story phases are complete.

### Parallel Execution Examples
- **Phase 1**: `T002` (backend scaffold) and `T003` (frontend scaffold) in parallel after `T001`.
- **Phase 2**: `T008` (schemas) and `T009` (pytest fixtures) in parallel with `T007` (Alembic migration).
- **Phase 3–4**: `T011`, `T012`, `T015` (unit tests) written first in parallel (TDD).
- **Phase 6**: Backend games API (`T025`–`T026`) and frontend tokens/client/shell (`T027`–`T029`) in parallel via specialist subagents.

### MVP Scope
- Completing **Phases 1–4 + Phase 6** delivers the complete core workflow (local Docker boot + health-verified Stockfish + Chess.com account sync + editorial Game Library), immediately reinforced by **Phase 5** (closed-month incremental sync + error recovery + safe unlink) and **Phase 7** (containerized & Playwright verification).
