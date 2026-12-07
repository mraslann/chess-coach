---
description: "Dependency-ordered task list for Spec 005 — Provider-Agnostic AI Coach & Model Evaluation Harness"
---

# Tasks: Provider-Agnostic AI Coach & Model Evaluation Harness

**Input**: Design documents from `/specs/005-ai-coach-and-eval/`  
**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, `contracts/coach-api.md`, `quickstart.md`

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Maps to User Story (`[US1]`, `[US2]`, `[US3]`, `[US4]`)

---

## Phase 1: Setup (Dependencies & Environment Configuration)

- [x] T001 Add `google-genai` dependency to `backend/pyproject.toml` and pass optional `LLM_PROVIDER`, `GEMINI_API_KEY`, `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `TABLEBASE_ENABLED`, and `TABLEBASE_TIMEOUT_SEC` environment variables in `docker-compose.yml` and `.env.example`
- [x] T002 [P] Extend `Settings` in `backend/app/config.py` with provider resolution (`disabled`, `gemini`, `openai_compatible`, `auto`), timeout/round budgets, tablebase toggle/timeout (`<= 2.5s`), and safe non-secret `coach_status_info()` helper

---

## Phase 2: Foundational (Persistence Schema, ORM Models & Migration `0004`)

**⚠️ CRITICAL**: Must complete before user story persistence & API tasks.

- [x] T003 Add ORM models `GameCoachingReview`, `OverviewCoachBrief`, `CoachingThread`, and `CoachingMessage` in `backend/app/models.py` honoring all constraints in `data-model.md` (`GameCoachingReview.user_id`, `GameCoachingReview.linked_account_id`, `GameCoachingReview.game_id`, `GameCoachingReview.analysis_depth_snapshot`, `GameCoachingReview.provider_label`, `GameCoachingReview.model_name`, `GameCoachingReview.review_json`, `GameCoachingReview.audit_json`; `OverviewCoachBrief.user_id`, `OverviewCoachBrief.linked_account_id`, `OverviewCoachBrief.slice_key`, `OverviewCoachBrief.time_class`, `OverviewCoachBrief.color`, `OverviewCoachBrief.rated`, `OverviewCoachBrief.window`, `OverviewCoachBrief.snapshot_overall_games`, `OverviewCoachBrief.snapshot_analyzed_games`, `OverviewCoachBrief.brief_json`, `OverviewCoachBrief.audit_json`; `CoachingThread.user_id`, `CoachingThread.linked_account_id`, `CoachingThread.scope`, `CoachingThread.game_id`, `CoachingThread.slice_key`, `CoachingThread.title`; `CoachingMessage.thread_id`, `CoachingMessage.user_id`, `CoachingMessage.linked_account_id`, `CoachingMessage.role`, `CoachingMessage.content`, `CoachingMessage.anchor_ply`, `CoachingMessage.anchor_label`, `CoachingMessage.anchor_fen`, `CoachingMessage.variation_moves_uci`, `CoachingMessage.attachments_json`, `CoachingMessage.audit_json`) with `ON DELETE CASCADE` on `users.id`, `linked_accounts.id`, and `games.id`
- [x] T004 Create reversible Alembic migration `backend/alembic/versions/0004_ai_coach_persistence.py` (revising `0003_player_overview_trends`) creating all 4 tables, check constraints, unique constraints, and indexes from `data-model.md`
- [x] T005 [P] Add Spec 005 Pydantic request/response schemas and extend `HealthResponse` (`ai_provider`, `ai_model`) in `backend/app/schemas.py` and `backend/app/api/health.py` per `contracts/coach-api.md`

**Checkpoint**: Database schema, migration `0004`, settings, and health status contract ready.

---

## Phase 3: User Story 1 — Provider-Agnostic Coaching Layer, 5 Deterministic Tools & Zero-Key Baseline (Priority: P1) 🎯 MVP

**Goal**: Deliver the 2-adapter LLM interface, all 5 read-only deterministic chess tools, bounded single tool-calling loop, pre-delivery legality/index/drill-down verification gate, and zero-key baseline.

**Independent Test**: Run `pytest backend/tests/test_coaching_domain.py backend/tests/test_coaching_providers.py` verifying zero-key mode, both provider adapters, error classification, all 5 deterministic tools, and pre-delivery illegal-move stripping.

- [x] T006 [P] [US1] Implement deterministic 6-category endgame classifier (`Non-endgame`, `Pawn` incl. bare `K vs K`, `Rook`, `Minor-piece`, `Rook+Minor`, `Queen`) and monotonic game endgame entry (`B_{k-1}`) / final (`B_N`) classifier in `backend/app/coaching/endgame.py`
- [x] T007 [P] [US1] Implement deterministic clock diagnostics (`avg_think_sec`, long-think flags with Bullet `5s`/Blitz `15s`/Rapid `30s` floors, `B_{k-1}` legal-move count, `sharpness_gap` `None` when `>1` legal moves & `<2` stored PVs, Move-1 `None` exclusion, and 5 mutually exclusive think-quality tags with Bullet `1s/2s`, Blitz `2s/5s`, Rapid `3s/10s` rushed caps) in `backend/app/coaching/clock_diagnostics.py`
- [x] T008 [P] [US1] Curate bundled offline CC0 Lichess `chess-openings` ECO catalog in `backend/app/coaching/data/cc0_openings.json` and implement `< 50ms` offline opening/counter-line lookup in `backend/app/coaching/opening_book.py`
- [x] T009 [P] [US1] Implement strictly disjoint 4-mode repertoire classifier (`Revise & Counter` → `Double Down` → `Hidden Gems [3..9]` + `New Openings to Try` with engine + archive-only style fallback, `unclassified` exclusion, `played`/`faced`/`mutual` tags, single-color filter awareness) in `backend/app/coaching/repertoire_modes.py`
- [x] T010 [P] [US1] Implement optional `<= 7`-piece Lichess Syzygy tablebase lookup (`<= 2.5s` timeout, compliant `User-Agent`, skips `> 7` pieces immediately) with automatic local Stockfish 17.1 fallback in `backend/app/coaching/tablebase.py`
- [x] T011 [P] [US1] Implement thin `CoachLLMProvider` protocol, message/tool types, and typed `CoachProviderError` in `backend/app/coaching/providers/base.py`, plus `GeminiProvider` (`google-genai`) in `backend/app/coaching/providers/gemini.py` and `OpenAICompatibleProvider` (`httpx`) in `backend/app/coaching/providers/openai_compatible.py`
- [x] T012 [US1] Implement read-only 5-tool registry (`evaluate_position`, `analyze_candidate_line`, `get_game_context` supporting both analyzed & unanalyzed games, `query_player_patterns`, `lookup_opening_or_tablebase`) strictly scoped to `(user_id, linked_account_id)` in `backend/app/coaching/tools.py`
- [x] T013 [US1] Implement deterministic pre-delivery verification gate (exact half-move index `0..N` + human `24. Nf3`/`24… Qxd5` labels, `SAN` line legality replay from anchor/variation/start, Overview drill-down whitelist validation, raw pre-strip snapshot retention) in `backend/app/coaching/verifier.py`
- [x] T014 [US1] Implement ~1500 rating-calibrated prompt builders with untrusted-data framing in `backend/app/coaching/prompts.py` and single bounded tool-calling loop (`<= 6` rounds / `<= 12` calls, timeouts, JSON parsing, audit recording) in `backend/app/coaching/orchestrator.py`
- [x] T015 [US1] Write comprehensive tests in `backend/tests/test_coaching_domain.py` and `backend/tests/test_coaching_providers.py` covering all 5 tools, monotonic endgame preservation, clock edge cases, disjoint 4-mode openings, offline CC0 book, tablebase fallback, Gemini + OpenAI-compatible adapters, error modes, prompt-injection scoping, and pre-delivery verification stripping

**Checkpoint**: Provider-agnostic AI coaching foundation & 5 deterministic chess tools pass 100% of unit tests.

---

## Phase 4: User Story 2 — Balanced Game-by-Game AI Coaching Review & Interactive Move/Variation Q&A (Priority: P1)

**Goal**: Deliver persisted Game Coaching Review, persistent Move/Variation Q&A with reload-safe variation reconstruction, concurrent-unlink guards, and desktop/mobile (`375px`+) `Moves | Coach` study panel integration.

**Independent Test**: Run backend `test_coaching_api.py` (game review/Q&A/unlink/zero-key) and frontend `coach.test.tsx`, plus verify `Moves | Coach` panel and Hero board interaction on desktop and `375px` mobile.

- [x] T016 [US2] Implement persistence & concurrent-unlink-guarded coaching service methods (`get_game_review`, `generate_game_review`, `list_game_threads`, `create_game_thread`, `ask_game_coach`, plus in-flight concurrency guards) in `backend/app/coaching/service.py`
- [x] T017 [US2] Implement `/api/coach/status`, `/api/coach/games/{game_id}/review`, `/api/coach/games/{game_id}/threads`, and `/api/coach/games/{game_id}/ask` endpoints in `backend/app/api/coach.py` and wire into `backend/app/main.py`
- [x] T018 [P] [US2] Add variation-path reconstruction helper (`insertContinuationWithAnchorVariation`) in `frontend/src/workbench/variationTree.ts` so clicking verified `SAN` attachments on persisted variation-anchored Q&A turns reconstructs the full anchor path after reload (`FR-011`)
- [x] T019 [P] [US2] Add Spec 005 TypeScript contracts in `frontend/src/api/types.ts` and typed API client functions in `frontend/src/api/client.ts`
- [x] T020 [P] [US2] Create calm Warm Study Room zero-key setup component in `frontend/src/components/coach/CoachSetupPrompt.tsx`
- [x] T021 [US2] Implement `GameCoachPanel` (`Review | Ask coach` sub-tabs, balanced sections, clickable human move links, clickable verified variation previews, quick prompts with clock-prompt contextual guard, thread selector + `New thread`, draft-preserving error/retry banner, stale-request isolation across game switches) in `frontend/src/components/coach/GameCoachPanel.tsx`
- [x] T022 [US2] Integrate quiet `Moves | Coach` tablist into right study panel of `frontend/src/components/BoardStage.tsx` (preserving Hero board above the fold at `1280×800`, `ArrowLeft`/`ArrowRight` tablist keyboard isolation per `FR-017`, composer keyboard isolation, and mobile `375px` smooth scroll-into-view on Coach move/variation taps per `FR-012`) and wire `coachStatus` from `frontend/src/App.tsx`

---

## Phase 5: User Story 3 — Trend-Level & 4-Mode Repertoire Coaching on Overview (Priority: P1)

**Goal**: Deliver slice-scoped persisted Overview Coach Brief (Balanced Phase Priority + 4-Mode Repertoire + snapshot drill-downs + follow-up Q&A) and restrained interactive CC0 Opening Book Preview modal reusing isolated `<ChessBoard />`.

**Independent Test**: Run `test_coaching_api.py` (overview brief/slice scoping/archive-only/single-color/unlink) and frontend `coach.test.tsx`, plus verify interactive CC0 book preview modal & Overview drill-downs in Playwright.

- [x] T023 [US3] Implement slice-scoped Overview Coach Brief & follow-up Q&A service methods (`get_overview_brief_state`, `generate_overview_brief`, `ask_overview_coach`, canonical 4-dim slice key excluding `rating_time_class`, generation-time snapshot drill-down preservation, concurrent-unlink guard) in `backend/app/coaching/service.py`
- [x] T024 [US3] Add `/api/coach/overview/brief` (`GET`/`POST`) and `/api/coach/overview/ask` (`POST`) endpoints in `backend/app/api/coach.py`
- [x] T025 [P] [US3] Create restrained interactive CC0 Opening Book Preview modal reusing isolated `<ChessBoard />` (oriented by default to recommended side, `Flip` control, forward/backward stepping, `Escape` dismissal & focus management) in `frontend/src/components/coach/OpeningBookPreviewModal.tsx`
- [x] T026 [US3] Implement `OverviewCoachBrief` (Balanced Phase Priority with verified drill-down links, 4 honestly labeled Opening Recommendation Modes with exact `n` and confidence/experiment badges, clickable CC0 book previews, optional slice-scoped follow-up Q&A, stale-request isolation across filter switches, zero-key setup prompt, empty/archive-only states) in `frontend/src/components/coach/OverviewCoachBrief.tsx` and integrate cleanly into `frontend/src/components/overview/OverviewView.tsx`
- [x] T027 [US3] Write comprehensive backend API & persistence tests (zero-key, game review/Q&A, overview brief/Q&A, slice scoping, archive-only fallback, concurrent unlink cascade & zero orphans) in `backend/tests/test_coaching_api.py` and frontend variation-replay unit tests in `frontend/src/workbench/__tests__/coachVariationReplay.test.ts` (plus real browser Playwright E2E for zero-key, keyboard/tablist isolation, and book preview modal)

---

## Phase 6: User Story 4 — Repeatable 25–30 Scenario Coaching Evaluation Harness (Priority: P2)

**Goal**: Deliver curated 28-scenario ~1500 coaching suite (`>= 3` per all 7 categories), all 4 automated hard pass/fail gates evaluated strictly on raw pre-strip model output, offline + live CLI runner, and reproducible JSON + Markdown benchmark reports.

**Independent Test**: Run `pytest backend/tests/test_coaching_evals.py` and `python -m app.coaching.evals.runner --mode offline --output-dir /tmp/spec005-eval-report`, verifying 28 scenarios across 7 categories, 100% violation catch rate on fault-injected outputs, and valid JSON + Markdown reports.

- [x] T028 [P] [US4] Author `28` curated ~1500 coaching scenarios (`>= 3` in each of the 7 required categories: Endgames/tablebase, Middlegame tactics/plans, Winning Conversion & Defense, Clock/Long-Think, all 4 Opening Modes, Low-Sample Honesty Traps, Hallucination/Illegal-Move Traps) in `backend/app/coaching/evals/scenarios.py`
- [x] T029 [P] [US4] Implement all 4 automated hard pass/fail gates evaluated strictly on **raw pre-strip candidate output** (`0%` illegal moves, `0%` fabricated stats with `±0` counts / `<= 0.5pp` / `<= 0.5s`, `0%` White/Black symmetric polarity inversions at `|eval|>=150cp` or `>=65%` WP or tablebase win/loss, `100%` low-sample honesty) + structured rubric scorer in `backend/app/coaching/evals/gates.py`
- [x] T030 [US4] Implement repeatable offline & live multi-model CLI benchmark runner (`python -m app.coaching.evals.runner`) exporting reproducible JSON + Markdown reports in `backend/app/coaching/evals/runner.py`
- [x] T031 [US4] Write automated harness tests in `backend/tests/test_coaching_evals.py` validating all 28 scenarios, 100% detection of deliberately injected violations on all 4 hard gates, and JSON + Markdown report generation

---

## Phase 7: Polish, Full Verification & Gate 2 Evidence

- [x] T032 Run full backend verification (`pytest -v`, `ruff check .`, offline evaluation harness CLI, and optional live Gemini smoke check inside isolated container without exposing secrets)
- [x] T033 Run live Postgres 16 Alembic reversibility (`upgrade head → downgrade 0003_player_overview_trends → upgrade head`) and linked-account cascade delete verification on isolated `chesscoach-spec005` stack (`5438`/`8014`/`4178`)
- [x] T034 Run frontend verification (`npm test`, `npm run typecheck`, `npm run build`, and full Warm Study Room anti-vibe-code hygiene grep)
- [x] T035 Run Playwright E2E + capture & visually inspect all 7 required screenshots (desktop `1280×800`, tablet `768×1024`, mobile `375×812`, zero-key mode + deterministic mock OpenAI-compatible provider mode), tear down ONLY `chesscoach-spec005`, confirm live `chesscoach-*` stack untouched, and commit cleanly on `005-ai-coach-and-eval`

---

## Dependencies & Execution Order

- **Phase 1 → Phase 2**: Must complete first (config, models, Alembic `0004`).
- **Phase 3 (US1)**: Pure domain modules (`T006`–`T011`) execute in parallel; `T012`–`T015` assemble tools, verifier, orchestrator, and tests.
- **Phase 4 (US2) & Phase 5 (US3)**: Depend on Phase 3; backend service/API (`T016`/`T017`/`T023`/`T024`) and frontend UI (`T018`–`T022`, `T025`–`T026`) can progress cleanly in parallel once contracts are frozen.
- **Phase 6 (US4)**: Depends on Phase 3 (`tools.py`, `verifier.py`, `orchestrator.py`, `providers/`); `T028` and `T029` execute in parallel.
- **Phase 7**: Final fresh verification & Playwright visual evidence before stopping at Gate 2.
