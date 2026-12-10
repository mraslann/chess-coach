# Tasks: Interactive Phase Study Guides & Rating-Adaptive Coaching (Spec 007)

**Input**: Design documents from `/specs/007-interactive-study-guides/`

**Prerequisites**: `spec.md`, `plan.md`, `research.md`, `data-model.md`, `contracts/study-guides-api.md`, `quickstart.md`

**Tests**: Test-First Discipline (Constitution Principle VI) applies to all domain logic, classifiers, catalog legality, API contracts, Postgres 16 migration reversibility, and UI verification.

---

## Phase 1: Setup & Shared Scaffolding

**Purpose**: Prepare module boundaries and verify baseline worktree test suite health before schema/domain changes.

- [ ] T001 Verify clean baseline backend (`pytest`, `ruff check .`) and frontend (`npm test`, `npm run typecheck`) inside `.worktrees/007-interactive-study-guides`
- [ ] T002 [P] Create `frontend/src/components/study/` directory scaffold and shared Study TypeScript interfaces in `frontend/src/api/types.ts` (including `WorkspaceTab = "overview" | "games" | "study"`, `CoachingBand`, `CoachingLevelSetting`, `CoachingLevelProfile`, `TacticalMotifLiteral`, `StudyGuideSummary`, `PhaseStudyGuideDetail`, `OpeningStudyGuideDetail`, `GameSummary.opening_family_key`, and `GameDrilldownDescriptor.tactical_motif` per `data-model.md`)

---

## Phase 2: Foundational (Blocking Schema, Constraints & Core Plumbing)

**Purpose**: Reversible database schema updates, ORM constraints, and core Pydantic contracts that all user stories build upon.

**⚠️ CRITICAL**: Complete Phase 2 before implementing user story services or endpoints.

- [ ] T003 Update ORM models in `backend/app/models.py`: add `AnalysisSettings.coaching_level` (with `ck_analysis_settings_coaching_level`), widen `GameErrorPattern.pattern_kind` & `GameErrorPattern.pattern_key` check constraints to allow `'tactical_motif'` and the 4 tactical keys, and widen `CoachingThread.scope` & `CoachingThread.slice_key` check constraints to allow `'study'` per `data-model.md`
- [ ] T004 Add Pydantic schemas in `backend/app/schemas.py` for `CoachingLevelProfileRead`, extended `AnalysisSettingsUpdateRequest` & `AnalysisStatusResponse`, `TacticalBreakdownRead`, `StudyGuideSummaryRead`, `PhaseStudyGuideRead`, `OpeningStudyGuideRead`, `StudyHubResponse`, `AskStudyCoachRequest`, `GameSummary.opening_family_key`, `GameErrorPatternRead.pattern_kind`, and `GameDrilldownDescriptor.tactical_motif` per `data-model.md` and `contracts/study-guides-api.md`
- [ ] T005 Author reversible Alembic migration `backend/alembic/versions/0007_study_guides_tactics.py` (revision ID `0007_study_guides_tactics`, `down_revision = "0006_strategic_leak_severity"`, `<= 32` chars) implementing `AnalysisSettings.coaching_level`, widened `GameErrorPattern.pattern_kind`/`pattern_key` and `CoachingThread.scope`/`slice_key` constraints, Core-table-isolated zero-Stockfish `backfill_game_patterns_and_endgames(conn, target_version=3)`, and safe delete-before-narrow `downgrade()` per `data-model.md` §1.4
- [ ] T006 [P] Expose `GameSummary.opening_family_key` in `_to_game_summary()` and wire optional `tactical_motif` query parameter (indexed `EXISTS` on `game_error_patterns`) in `backend/app/api/games.py` and `backend/app/analytics/partitioning.py` (`build_drilldown_descriptor`)

**Checkpoint**: Database schema, migration `0007_study_guides_tactics`, and shared API contracts ready.

---

## Phase 3: User Story 1 - Rating-Adaptive Coaching Level & Personalized Study Hub (Priority: P1) 🎯 MVP

**Goal**: Auto-detect the player's rating band (`beginner`, `improver`, `club`, `advanced`) from recent rated live games with clean daily/unrated fallbacks, persist manual `coaching_level` overrides, adapt all AI Coach prompts dynamically, and add the quiet 3rd Top Studio Bar tab (`Study`) + Account popover level selector.

**Independent Test**: Verify rating-band auto-detection across all 4 bands + daily-only + unrated profiles, persist manual overrides via `PATCH /api/analysis/settings`, confirm band-calibrated AI Coach prompts in `prompts.py`/`service.py`, and verify `?tab=study` URL navigation & synchronized level selectors in Account popover and Study header.

### Tests for User Story 1 ⚠️

- [ ] T007 [P] [US1] Write unit & API tests in `backend/tests/test_rating_profile.py` covering boundary ratings (`899/900/1399/1400/1799/1800`), primary live-pool selection & `rapid -> blitz -> bullet` tie-break, 10-game median outlier resistance, `daily_fallback`, `unrated_default`, `PATCH /api/analysis/settings` `coaching_level` validation/persistence, `GET /api/study/profile`, and band-calibrated prompt builders
- [ ] T008 [P] [US1] Write frontend History/URL routing unit tests in `frontend/src/workbench/__tests__/navigation.test.ts` covering `?tab=study`, `?tab=study&phase=endgame&guide=endgame-rook`, invalid phase/guide fallback, and browser Back/Forward round-trips

### Implementation for User Story 1

- [ ] T009 [P] [US1] Implement deterministic rating-band resolver in `backend/app/coaching/rating_profile.py` returning `CoachingLevelProfile` (`CoachingLevelProfile.coaching_level`, `active_band`, `detected_band`, `detected_rating`, `rating_source`, `source_time_class`, `sample_games`, `is_override`, `band_label`, `band_summary` per `data-model.md`)
- [ ] T010 [P] [US1] Extend `backend/app/analysis/queue.py` (`get_or_create_analysis_settings`, `update_analysis_settings`, `get_analysis_status`) and `backend/app/api/analysis.py` (`PATCH /api/analysis/settings`) to persist and return `AnalysisSettings.coaching_level` and `active_coaching_band` per `data-model.md` and `contracts/study-guides-api.md`
- [ ] T011 [US1] Refactor `backend/app/coaching/prompts.py` into band-calibrated builders (`build_base_coach_rules`, `build_game_review_prompt`, `build_game_qa_prompt`, `build_overview_brief_prompt`, `build_overview_qa_prompt`, `build_study_qa_prompt`) keeping default `"club"` module constants for Spec 005 eval backward compatibility, and wire `active_band` lookup (outside LLM network calls) into `backend/app/coaching/service.py`
- [ ] T012 [US1] Create `backend/app/api/study.py` with `GET /api/study/profile` and mount `study_router` in `backend/app/main.py`
- [ ] T013 [P] [US1] Extend `frontend/src/utils/navigation.ts` (`StudyPhaseTab`, `AppNavState.studyPhase`, `AppNavState.studyGuide`, `?tab=study&phase=...&guide=...`) and `frontend/src/api/client.ts` (`getStudyProfile`, `coaching_level` in `updateAnalysisSettings`)
- [ ] T014 [US1] Update `frontend/src/components/TopStudioBar.tsx` to add the quiet 3rd primary tab (`Overview | Games | Study`, mobile-`375px` safe) and the quiet `Coaching level` selector inside the Account popover, wired in `frontend/src/App.tsx`

**Checkpoint**: Rating-band calibration, manual level override, dynamic AI Coach prompts, and 3-tab Studio navigation work end-to-end.

---

## Phase 4: User Story 2 - Interactive Multi-Response Opening Study Guides Everywhere (Priority: P1)

**Goal**: Enrich all 34 bundled CC0 openings with strategic takeaways, 4-band level focus, and `3–4` `python-chess`-validated opponent responses; provide graceful synthesized fallback for any played opening outside the 34 curated entries; expose contextual `Guide` / `Opening guide` triggers in `Overview → Openings`, `Games`, `Overview → Coach`, and `Study`.

**Independent Test**: Verify 100% `python-chess` legality of all 34 enriched openings (3–4 responses each), test `GET /api/study/openings/{family_key}` for both curated openings and rare non-catalog played openings (zero 404s), and verify contextual modal triggers from Openings, Games, Coach, and Study.

### Tests for User Story 2 ⚠️

- [ ] T015 [P] [US2] Write catalog validation tests in `backend/tests/test_study_catalog.py` (opening portion) asserting every one of the 34 entries in `cc0_openings.json` has `3–4` legal `python-chess`-verified `responses`, non-empty `goal`/`pawn_structure`/`piece_squares`/`pitfall`, all 4 `level_focus` bands, and zero banned jargon (`plies`/`cp`/`ACPL`/`Game Review`)
- [ ] T016 [P] [US2] Write opening guide API & fallback tests in `backend/tests/test_study_api.py` covering `GET /api/study/openings/{family_key}` for curated openings with player archive stats, non-catalog played openings (`is_curated = false`, extracted player lines, zero 404s), unplayed non-catalog slugs, and malformed slug `422`

### Implementation for User Story 2

- [ ] T017 [US2] Enrich all 34 curated entries in `backend/app/coaching/data/cc0_openings.json` with `OpeningCatalogEntry.goal`, `pawn_structure`, `piece_squares`, `level_focus` (4 bands), and `3–4` `OpeningResponseLine` entries (`id`, `label`, `opponent_move_hint`, `san_moves`, `plan`, `key_break` per `data-model.md`)
- [ ] T018 [US2] Update `backend/app/coaching/opening_book.py` to compile and `python-chess`-validate every `OpeningResponseLine` (`san_moves` -> `uci_moves`) and expose all enriched `OpeningCatalogEntry` fields at load time per `data-model.md`
- [ ] T019 [US2] Implement opening guide lookup, player-archive opening stats aggregation, and non-catalog graceful fallback synthesis in `backend/app/coaching/study_service.py` and expose `GET /api/study/openings/{family_key}` in `backend/app/api/study.py` per `contracts/study-guides-api.md`
- [ ] T020 [P] [US2] Add `getOpeningStudyGuide()` in `frontend/src/api/client.ts` and add contextual `Guide` / `Opening guide` triggers in `frontend/src/components/overview/OpeningsSection.tsx`, `frontend/src/components/BoardStage.tsx`, and `frontend/src/components/coach/OverviewCoachBrief.tsx` (wired through `OverviewView.tsx` and `App.tsx`)

**Checkpoint**: Every played opening (curated or rare) opens a rich, legal, multi-response Opening Study Guide from Openings, Games, Coach, and Study with zero 404s.

---

## Phase 5: User Story 3 - Tactical & Checkmate Pattern Breakdown in Habits (Zero-Stockfish Backfill) (Priority: P2)

**Goal**: Extend `patterns.py` (`PATTERNS_VERSION = 3`) with 4 strictly guarded `tactical_motif` detectors (`missed_or_allowed_mate`, `back_rank_weakness`, `hung_piece`, `fork_or_double_attack`), backfill existing analyzed games with zero Stockfish calls, surface counts + `"Review N games"` + `"Study guide"` links in `Overview → Habits`, and wire Coach tools/verifier + move-level deep links.

**Independent Test**: Run `test_tactical_motifs.py` covering positive cases, false-positive guard traps, `k == N` parity, migration v2→v3 backfill parity, `GET /api/overview/habits` vs. `GET /api/games?tactical_motif=...` 100% count parity, and `deepLinkTarget.ts` move-level landing.

### Tests for User Story 3 ⚠️

- [ ] T021 [P] [US3] Write deterministic classifier, false-positive trap, live-vs-backfill parity, and Habits/Games API parity tests in `backend/tests/test_tactical_motifs.py` covering `missed_or_allowed_mate`, `back_rank_weakness`, `hung_piece`, `fork_or_double_attack`, equal trade (`B×N` `net_opp_gain == 0`), open-luft checks, pre-existing mate, non-winning double-looks, `k == N` final ply, and `PATTERNS_VERSION = 3` backfill
- [ ] T022 [P] [US3] Add `tactical_motif` deep-link landing tests (Rule `0b-tactical`) in `frontend/src/workbench/__tests__/deepLinkTarget.test.ts`

### Implementation for User Story 3

- [ ] T023 [US3] Implement `PATTERNS_VERSION = 3` and the 4 strictly guarded `tactical_motif` detectors (`missed_or_allowed_mate`, `back_rank_weakness`, `hung_piece`, `fork_or_double_attack`) on `one_move_tactical_oversight` plies in `backend/app/analysis/patterns.py` with 100% live-vs-backfill parity
- [ ] T024 [P] [US3] Add `TACTICAL_MOTIF_CATALOG` and `study_guide_slug` mappings (for tactical motifs, strategic motifs, and reachable endgame types) in `backend/app/analytics/endgame_playbook.py`
- [ ] T025 [US3] Aggregate `tactical_breakdown` and attach `study_guide_slug` on `strategic_leaks` and `endgame_playbook` items in `backend/app/analytics/habits_service.py` (strictly via existing `JOIN games` patterns query — zero `game_plies` scans)
- [ ] T026 [P] [US3] Expose `tactical_breakdown` and `tactical_motif` drill-downs in `backend/app/coaching/tools.py` (`query_player_patterns`, `get_game_context`, `_extract_drilldowns`) and whitelist `tactical_motif` in `backend/app/coaching/verifier.py`
- [ ] T027 [P] [US3] Add Rule `0b-tactical` to `frontend/src/workbench/deepLinkTarget.ts` and serialize `tactical_motif` in `frontend/src/api/client.ts` (`getGames`)
- [ ] T028 [US3] Render the **Tactical & checkmate breakdown** section (with `"Review N games"` and `"Study guide"` actions) plus `"Study guide"` links on Recurring Strategic Leaks in `frontend/src/components/overview/HabitsView.tsx`

**Checkpoint**: Habits surfaces concrete checkmate/tactical pattern counts with 100% drill-down parity, move-level landing, and direct Study Guide links — zero Stockfish re-runs.

---

## Phase 6: User Story 4 - Interactive Checkmates, Tactics, Middlegame & Endgame Study Guides (Priority: P2)

**Goal**: Ship the 18-guide offline `study_guides.json` catalog (6 Checkmates & Tactics, 6 Middlegame Plans & Position Evaluation, 6 Endgames including Basic Checkmates + 5 practical endgame families), personalize ranking & `"Review my N games"` drill-downs by rating band + analyzed archive leaks, build the `StudyView` hub, and upgrade `Habits → Endgame Playbook` rows with a live `"Study"` launcher.

**Independent Test**: Verify 100% `python-chess` legality of all 18 guides (`2–4` scenarios each), test `GET /api/study/guides` & `GET /api/study/guides/{slug}` personalization and `< 300ms` latency on 5,000+ games, and verify `Habits → Endgame Playbook` launches live Endgame Study Guides while keeping inline `Rules`.

### Tests for User Story 4 ⚠️

- [ ] T029 [P] [US4] Extend `backend/tests/test_study_catalog.py` to validate all 18 guides in `study_guides.json` (6 `tactics_checkmates`, 6 `middlegame`, 6 `endgame`), every scenario FEN & `san_moves` legality via `python-chess`, all 4 `level_focus` & `band_priority` keys, and copy hygiene
- [ ] T030 [P] [US4] Extend `backend/tests/test_study_api.py` to cover `GET /api/study/guides` personalization (`recommended`, archive `matching_games_count`, exact `drilldown` parity), `GET /api/study/guides/{slug}` (200 & 404), and `< 1.0s` latency benchmark on a 5,000-game archive

### Implementation for User Story 4

- [ ] T031 [US4] Author `backend/app/coaching/data/study_guides.json` containing all 18 curated guides (6 Checkmates & Tactics, 6 Middlegame Plans & Position Evaluation, 6 Endgames: Basic Checkmates + Rook, Pawn, Minor-piece, Rook+Minor, Queen) with all `PhaseStudyGuide` and `StudyScenario` constrained fields per `data-model.md` §3.2 & §4
- [ ] T032 [US4] Implement `@lru_cache(maxsize=1)` loader & `python-chess` validator in `backend/app/coaching/study_catalog.py` compiling every `StudyScenario` (`fen`, `san_moves` -> `uci_moves`) per `data-model.md`
- [ ] T033 [US4] Implement personalized Study Hub ranking, archive pattern/endgame counts, and `"Review my N games"` drill-down attachment in `backend/app/coaching/study_service.py` and expose `GET /api/study/guides` & `GET /api/study/guides/{slug}` in `backend/app/api/study.py` per `contracts/study-guides-api.md`
- [ ] T034 [P] [US4] Add `getStudyGuides()` and `getStudyGuideDetail()` in `frontend/src/api/client.ts`
- [ ] T035 [US4] Build `frontend/src/components/study/StudyView.tsx` (level selector header, `"Recommended for you"` strip, phase tabs `All | Openings | Tactics & Mates | Middlegame | Endgames`, search/side filter for Played & Curated Openings, and inline Study Guide stage) and mount in `frontend/src/App.tsx`
- [ ] T036 [US4] Upgrade `frontend/src/components/overview/HabitsView.tsx` Endgame Playbook rows to add a quiet `"Study"` button opening the live interactive Endgame Study Guide directly to that endgame family while keeping inline `"Rules"` scannable

**Checkpoint**: Full 3-phase Study Hub and contextual Endgame Playbook upgrades live and zero-key functional.

---

## Phase 7: User Story 5 - Free-Move "What-If" Board Exploration & 1-Click Coach Handoff (Priority: P2)

**Goal**: Deliver the encapsulated `<InteractiveStudyBoard />` + `<StudyGuideModal />` supporting curated line navigation AND free-move *"what if opponent plays X?"* exploration backed by `POST /api/analysis/evaluate-position`, plus dedicated `POST /api/coach/study/ask` + `GET /api/coach/study/threads` integrated seamlessly into `FloatingCoachDrawer`.

**Independent Test**: Drag/click legal deviating moves (including pawn promotion) inside any Study Guide, verify debounced Stockfish plain-pawn evaluation + clickable best reply + brass best-move arrow + `"Back to guide"` reset, click `"Ask coach about this position"` to verify `POST /api/coach/study/ask` persists `scope = 'study'` threads with verified board-playable variations (and degrades cleanly with zero LLM keys).

### Tests for User Story 5 ⚠️

- [ ] T037 [P] [US5] Write Study Coach backend tests in `backend/tests/test_study_coach_api.py` covering `GET /api/coach/study/threads`, `POST /api/coach/study/ask` with curated & custom `root_fen` + `moves_uci`, invalid FEN/illegal move `400`, verified board-playable variation attachments (stripping illegal lines), active rating-band prompt calibration, concurrent-unlink `409`, and zero-key `503`

### Implementation for User Story 5

- [ ] T038 [US5] Add `verify_study_variation_attachment()` (FEN-anchored `verify_san_line_from_board`) in `backend/app/coaching/verifier.py`, add `list_study_threads()` and `ask_study_coach()` (persisting `CoachingThread.scope = 'study'` & `CoachingThread.slice_key = "study:<guide_type>:<slug>"` per `data-model.md`, releasing DB before LLM call, unlink check before commit) in `backend/app/coaching/service.py`, and expose `GET /api/coach/study/threads` & `POST /api/coach/study/ask` in `backend/app/api/coach.py`
- [ ] T039 [P] [US5] Add `getStudyCoachThreads()` and `askStudyCoach()` in `frontend/src/api/client.ts`
- [ ] T040 [US5] Build `frontend/src/components/study/InteractiveStudyBoard.tsx` wrapping isolated `<ChessBoard />` (`ADR-006`) + `<PromotionPicker />` + `getBoardLegalityState()` with response/scenario tabs, clickable move chips, keyboard shortcuts (`ArrowLeft`/`ArrowRight`/`Home`/`End`/`F`, guarded when inputs focused), free-move exploration, debounced `AbortController`-protected `POST /api/analysis/evaluate-position` plain-pawn readout + clickable best reply + toggleable brass arrow, `"Back to guide"` reset, `"Review my N games"` button, and 1-click `"Ask coach about this position"` trigger
- [ ] T041 [US5] Build `frontend/src/components/study/StudyGuideModal.tsx` (accessible dialog with Escape/focus management, `"Open in Study tab"` link, supporting both Opening and Phase Study Guides via `<InteractiveStudyBoard />`) and wire contextual opening/guide triggers across `App.tsx`
- [ ] T042 [US5] Extend `frontend/src/components/coach/FloatingCoachDrawer.tsx` to accept `studyContext: LiveStudyCoachContext | null` (plus programmatic `openWithStudyContext` trigger from `"Ask coach about this position"`), display Study-specific quick prompts & header context, call `getStudyCoachThreads` / `askStudyCoach`, and let clicking verified assistant variations play directly on `<InteractiveStudyBoard />`

**Checkpoint**: All 5 user stories complete — interactive board-first Study Guides with live Stockfish what-if exploration and grounded Study Coach Q&A across every phase and rating band.

---

## Phase 8: Polish, Migration Verification & Multi-Viewport QA

**Purpose**: Verify Postgres 16 reversibility, full test suites, Warm Study Room brand hygiene, code clarity, and desktop/tablet/mobile visual perfection.

- [ ] T043 Verify live PostgreSQL 16 migration reversibility (`alembic upgrade head` -> `alembic downgrade 0006_strategic_leak_severity` -> `alembic upgrade head`) and `ON DELETE CASCADE` on account unlink including `scope = 'study'` threads and `pattern_kind = 'tactical_motif'` rows
- [ ] T044 Run full backend test suite (`pytest -v`), linter (`ruff check .`), frontend unit tests (`npm test`), `npm run typecheck`, and production build (`npm run build`) with zero warnings/errors
- [ ] T045 [P] Audit all new/modified frontend & catalog files for Warm Study Room brand hygiene (`docs/BRAND.md`, `ADR-010`: zero `plies`/`cp`/`ACPL`/`pp`, zero `Game Review`/`Brilliant`, zero `border-l-2`, zero monospace, zero gradients/sparkles, zero ALL-CAPS eyebrows)
- [ ] T046 Run Playwright E2E & visual QA across desktop (`1280×800`), tablet (`768×1024`), and mobile (`375×812`) verifying 3-tab Top Studio Bar, Account & Study level selectors, contextual Study Guide modals from Openings/Habits/Coach/Games, free-move Stockfish evaluation, `"Ask coach about this position"` handoff, zero console errors, and zero horizontal overflow
- [ ] T047 Run `code-simplifier` pass on newly added/modified modules and re-run final verification before Gate 2 report

---

## Dependencies & Execution Strategy

- **Dependency Order**: `Phase 1 (Setup)` → `Phase 2 (Foundational)` → `Phase 3 (US1 Rating Band & Study Nav)` & `Phase 4 (US2 Multi-Response Openings)` can proceed in parallel after Phase 2 → `Phase 5 (US3 Tactical Motifs)` & `Phase 6 (US4 18 Phase Guides)` can proceed in parallel (sharing `study_service.py` / `HabitsView.tsx` cleanly at integration points) → `Phase 7 (US5 Interactive Free-Move Board & Study Coach)` integrates cleanly with US2 + US4 → `Phase 8 (Polish & Verification)`.
- **MVP Increment**: Phases 1–4 deliver full rating-band calibration, dynamic AI Coach prompts, 3-tab navigation, and all 34 multi-response Opening Study Guides (+ non-catalog fallback) everywhere.
- **Parallel Opportunities**: Backend domain/catalog/test modules (`rating_profile.py`, `cc0_openings.json`, `study_guides.json`, `patterns.py`) and frontend utility/API modules (`types.ts`, `navigation.ts`, `deepLinkTarget.ts`, `client.ts`) have disjoint file ownership and can be dispatched in parallel subagent batches during implementation.
