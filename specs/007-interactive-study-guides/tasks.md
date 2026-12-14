# Tasks: Interactive Phase Study Guides & Rating-Adaptive Coaching (Spec 007)

**Input**: Design documents from `/specs/007-interactive-study-guides/`

**Prerequisites**: `spec.md`, `plan.md`, `research.md`, `data-model.md`, `contracts/study-guides-api.md`, `quickstart.md`

**Tests**: Test-First Discipline (Constitution Principle VI) applies to all domain logic, classifiers, catalog legality, API contracts, Postgres 16 migration reversibility, and UI verification.

---

## Phase 1: Setup & Shared Scaffolding

**Purpose**: Prepare module boundaries and verify baseline worktree test suite health before schema/domain changes.

- [X] T001 Verify clean baseline backend (`pytest`, `ruff check .`) and frontend (`npm test`, `npm run typecheck`) inside `.worktrees/007-interactive-study-guides`
- [X] T002 [P] Create `frontend/src/components/study/` directory scaffold and shared Study TypeScript interfaces in `frontend/src/api/types.ts` (including `WorkspaceTab = "overview" | "games" | "study"`, `CoachingBand`, `CoachingLevelSetting`, `CoachingLevelProfile`, `TacticalMotifLiteral`, `StudyGuideSummary`, `PhaseStudyGuideDetail`, `OpeningStudyGuideDetail`, `CoachingThreadRead.scope` widened to `"game" | "overview" | "study"`, `VerifiedVariationAttachment.anchor_fen`, `GameSummary.opening_family_key`, `GameErrorPatternRead.pattern_kind`, and `GameDrilldownDescriptor.tactical_motif` per `data-model.md`)

---

## Phase 2: Foundational (Blocking Classifier Guard, Schema, Migration & Core Plumbing)

**Purpose**: Implement `patterns.py` v3 and the `backfill_patterns.py` `target_version < 3` guard BEFORE creating/running Alembic migration `0007_study_guides_tactics.py` (P0-1, P1-1), along with ORM models, widened Pydantic schemas, and shared drill-down plumbing.

**⚠️ CRITICAL**: Complete Phase 2 in order (`T003`–`T005` BEFORE `T007`) so `alembic upgrade head` never stamps `patterns_version = 3` without `tactical_motif` rows and multi-step `0004 -> 0007` / `0005 -> 0007` upgrades never violate earlier check constraints.

- [X] T003 Implement `PATTERNS_VERSION = 3`, align Step 1 (`one_move_tactical_oversight`) to include verified non-capture double attacks (`_pv_has_double_attack`), and implement the 4 strictly guarded `tactical_motif` detectors (`missed_or_allowed_mate` with `k == N` pre-existing-mate guard, `back_rank_weakness` evaluating boxed-in escape rank on `board_after_reply`, `hung_piece` subtracting `_move_material_gain` for promotions, and `fork_or_double_attack` requiring `m2` not checkmate, `m2.to_square != m1.to_square`, `m2.from_square == m0.to_square`, `>= 2` high-value attacked targets, and `_see_gain_for_capture >= 2`) in `backend/app/analysis/patterns.py` with 100% live-vs-backfill parity
- [X] T004 Add `target_version < 3` compatibility guard in `backend/app/analysis/backfill_patterns.py` so `pat.pattern_kind == "tactical_motif"` rows are skipped whenever `target_version < 3` (ensuring `0004 -> 0007` and `0005 -> 0007` upgrades on DBs with pre-seeded analyzed games never fail `ck_game_error_patterns_pattern_kind` per `data-model.md` §1.2)
- [X] T005 Update ORM models in `backend/app/models.py`: add `AnalysisSettings.coaching_level` (with `ck_analysis_settings_coaching_level`), widen `GameErrorPattern.pattern_kind` & `GameErrorPattern.pattern_key` check constraints to allow `'tactical_motif'` and the 4 tactical keys, and widen `CoachingThread.scope` & `CoachingThread.slice_key` check constraints to allow `'study'` per `data-model.md`
- [X] T006 Add Pydantic schemas in `backend/app/schemas.py` for `CoachingLevelProfileRead`, extended `AnalysisSettingsUpdateRequest` & `AnalysisStatusResponse`, `TacticalBreakdownRead`, `StudyGuideSummaryRead`, `PhaseStudyGuideRead`, `OpeningStudyGuideRead`, `StudyHubResponse`, `AskStudyCoachRequest` (exact field bounds: `guide_slug` `^[a-z0-9-]{1,96}$`, `guide_title`/`scenario_label` `<= 160`, `root_fen` `<= 128`, `moves_uci` `<= 200`, `question` `1..2000`), widened `CoachingThreadRead.scope` (`"game" | "overview" | "study"`), `VerifiedVariationAttachment.anchor_fen`, `GameSummary.opening_family_key`, `GameErrorPatternRead.pattern_kind`, and `GameDrilldownDescriptor.tactical_motif` per `data-model.md` and `contracts/study-guides-api.md`
- [X] T007 Author reversible Alembic migration `backend/alembic/versions/0007_study_guides_tactics.py` (revision ID `0007_study_guides_tactics`, `down_revision = "0006_strategic_leak_severity"`, `<= 32` chars; depends on T003, T004, T005) implementing `AnalysisSettings.coaching_level`, widened `GameErrorPattern.pattern_kind`/`pattern_key` and `CoachingThread.scope`/`slice_key` constraints, Core-table-isolated zero-Stockfish `backfill_game_patterns_and_endgames(conn, target_version=3)`, and safe delete-before-narrow `downgrade()` per `data-model.md` §1.4
- [X] T008 [P] Expose `GameSummary.opening_family_key` in `_to_game_summary()` and wire optional `tactical_motif` query parameter (indexed `EXISTS` on `game_error_patterns`) in `backend/app/api/games.py` and `backend/app/analytics/partitioning.py` (`build_drilldown_descriptor`)

**Checkpoint**: Classifier v3, backfill `target_version < 3` guard, database schema, migration `0007_study_guides_tactics`, and shared API contracts ready.

---

## Phase 3: User Story 1 - Rating-Adaptive Coaching Level & Personalized Study Hub (Priority: P1) 🎯 MVP

**Goal**: Auto-detect the player's rating band (`beginner`, `improver`, `club`, `advanced`) from recent rated live games with clean daily/unrated fallbacks, persist manual `coaching_level` overrides, adapt all AI Coach prompts dynamically, and add the quiet 3rd Top Studio Bar tab (`Study`) + Account popover level selector.

**Independent Test**: Verify rating-band auto-detection across all 4 bands + daily-only + unrated profiles, persist manual overrides via `PATCH /api/analysis/settings`, confirm band-calibrated AI Coach prompts in `prompts.py`/`service.py`, and verify `?tab=study` URL navigation & synchronized level selectors in Account popover and Study header.

### Tests for User Story 1 ⚠️

- [X] T009 [P] [US1] Write unit & API tests in `backend/tests/test_rating_profile.py` covering boundary ratings (`899/900/1399/1400/1799/1800`), SQL non-null & `> 0` pre-filter before `LIMIT 30`, primary live-pool selection & `rapid -> blitz -> bullet` tie-break, `int(round(statistics.median(ratings)))` outlier resistance, `daily_fallback`, `unrated_default`, `PATCH /api/analysis/settings` `coaching_level` validation/persistence, `get_analysis_status()` short-circuit when `coaching_level != "auto"`, `GET /api/study/profile`, and band-calibrated prompt builders
- [X] T010 [P] [US1] Write frontend History/URL routing unit tests in `frontend/src/utils/__tests__/navigation.test.ts` covering `?tab=study`, `?tab=study&phase=endgame&guide=endgame-rook`, `?tab=study&phase=tactics` ↔ `tactics_checkmates`, omitted-`phase` `?tab=study&guide=<slug>`, invalid phase/guide fallback, and browser Back/Forward round-trips

### Implementation for User Story 1

- [X] T011 [P] [US1] Implement deterministic rating-band resolver in `backend/app/coaching/rating_profile.py` filtering strictly in SQL for non-null positive player ratings (`> 0`) BEFORE `LIMIT 30`, computing `int(round(statistics.median(ratings)))`, and returning `CoachingLevelProfile` (`CoachingLevelProfile.coaching_level`, `active_band`, `detected_band`, `detected_rating`, `rating_source`, `source_time_class`, `sample_games`, `is_override`, `band_label`, `band_summary` per `data-model.md` §2.1)
- [X] T012 [P] [US1] Extend `backend/app/analysis/queue.py` (`get_or_create_analysis_settings`, `update_analysis_settings`, `get_analysis_status` with rating-query short-circuit when `prefs.coaching_level != "auto"`) and `backend/app/api/analysis.py` (`PATCH /api/analysis/settings`) to persist and return `AnalysisSettings.coaching_level` and `active_coaching_band` per `data-model.md` and `contracts/study-guides-api.md`
- [X] T013 [US1] Refactor `backend/app/coaching/prompts.py` into band-calibrated builders (`build_base_coach_rules`, `build_game_review_prompt`, `build_game_qa_prompt`, `build_overview_brief_prompt`, `build_overview_qa_prompt`, `build_study_qa_prompt` with strict JSON schema `{"answer", "variations": [{"san_moves"}]}`) keeping default `"club"` module constants for Spec 005 eval backward compatibility, and wire `active_band` lookup (outside LLM network calls) into `backend/app/coaching/service.py`
- [X] T014 [US1] Create `backend/app/api/study.py` with `GET /api/study/profile` and mount `study_router` in `backend/app/main.py`
- [X] T015 [P] [US1] Extend `frontend/src/utils/navigation.ts` (`StudyPhaseTab`, `AppNavState.studyPhase`, `AppNavState.studyGuide`, `?tab=study&phase=...&guide=...`, `phase=tactics` ↔ `tactics_checkmates` mapping, and omitted-`phase` guide support) and `frontend/src/api/client.ts` (`getStudyProfile`, `coaching_level` in `updateAnalysisSettings`)
- [X] T016 [US1] Update `frontend/src/components/TopStudioBar.tsx` to add the quiet 3rd primary tab (`Overview | Games | Study`) with mobile `< sm` spacing tightened (`px-2 sm:px-3` tabs, `pl-2 sm:pl-3` nav, `gap-2 sm:gap-4` left group, `max-w-[96px] sm:max-w-[164px]` account trigger for `375px` fit) and the quiet `Coaching level` selector inside the Account popover; update `frontend/src/App.tsx` so the root container uses `min-h-screen` for `activeTab === "overview" || activeTab === "study"`, renders the 3-way `<StudyView />` branch, and immediately syncs `coaching_level` changes between Account popover and Study header

**Checkpoint**: Rating-band calibration, manual level override, dynamic AI Coach prompts, and 3-tab Studio navigation work end-to-end.

---

## Phase 4: User Story 2 - Interactive Multi-Response Opening Study Guides Everywhere (Priority: P1)

**Goal**: Enrich all 34 bundled CC0 openings with strategic takeaways, 4-band level focus, and `3–4` `python-chess`-validated opponent responses; provide graceful bounded-query synthesized fallback for any played opening outside the 34 curated entries; expose contextual `Guide` / `Opening guide` triggers in `Overview → Openings`, `Games`, `Overview → Coach`, and `Study`.

**Independent Test**: Verify 100% `python-chess` legality of all 34 enriched openings (3–4 responses each), test `GET /api/study/openings/{family_key}` for both curated openings and rare non-catalog played openings (bounded `LIMIT 6` + `ply_number <= 10`, zero 404s), and verify contextual modal triggers from Openings, Games, Coach, and Study.

### Tests for User Story 2 ⚠️

- [X] T017 [P] [US2] Write catalog validation tests in `backend/tests/test_study_catalog.py` (opening portion) asserting every one of the 34 entries in `cc0_openings.json` has `3–4` legal `python-chess`-verified `responses`, non-empty `goal`/`pawn_structure`/`piece_squares`/`pitfall`, all 4 `level_focus` bands, and zero banned jargon (`plies`/`cp`/`ACPL`/`Game Review`)
- [X] T018 [P] [US2] Write opening guide API & fallback tests in `backend/tests/test_study_api.py` covering `GET /api/study/openings/{family_key}` for curated openings with player archive stats, non-catalog played openings (`is_curated = false`, bounded `LIMIT 6` / `ply_number <= 10` extracted player lines, zero 404s), unplayed non-catalog slugs, and malformed slug `422`

### Implementation for User Story 2

- [X] T019 [US2] Enrich all 34 curated entries in `backend/app/coaching/data/cc0_openings.json` with `OpeningCatalogEntry.goal`, `pawn_structure`, `piece_squares`, `level_focus` (4 bands), and `3–4` `OpeningResponseLine` entries (`id`, `label`, `opponent_move_hint`, `san_moves`, `plan`, `key_break` per `data-model.md`)
- [X] T020 [US2] Update `backend/app/coaching/opening_book.py` to compile and `python-chess`-validate every `OpeningResponseLine` (`san_moves` -> `uci_moves`) and expose all enriched `OpeningCatalogEntry` fields at load time per `data-model.md`
- [X] T021 [US2] Implement opening guide lookup, player-archive opening stats aggregation, and strictly bounded non-catalog graceful fallback synthesis (`LIMIT 6` recent `Game` rows via `ix_games_user_opening_family` with `initial_fen IS NULL AND ply_count >= 4`, then `game_plies` with `game_id IN (<= 6 ids) AND ply_number <= 10` via `uq_game_plies_game_ply_number`, zero PGN parsing) in `backend/app/coaching/study_service.py` and expose `GET /api/study/openings/{family_key}` in `backend/app/api/study.py` per `contracts/study-guides-api.md`
- [X] T022 [P] [US2] Add `getOpeningStudyGuide()` in `frontend/src/api/client.ts` and add contextual `Guide` / `Opening guide` triggers in `frontend/src/components/overview/OpeningsSection.tsx`, `frontend/src/components/BoardStage.tsx`, and `frontend/src/components/coach/OverviewCoachBrief.tsx` (opening `StudyGuideModal` for repertoire cards with `family_key`, while retaining `OpeningBookPreviewModal` for ad-hoc Q&A `VerifiedBookLineAttachment` buttons without `family_key`; wired through `OverviewView.tsx` and `App.tsx`)

**Checkpoint**: Every played opening (curated or rare) opens a rich, legal, multi-response Opening Study Guide from Openings, Games, Coach, and Study with zero 404s.

---

## Phase 5: User Story 3 - Tactical & Checkmate Pattern Breakdown in Habits (Zero-Stockfish Backfill) (Priority: P2)

**Goal**: Surface the 4 deterministic `tactical_motif` patterns (`missed_or_allowed_mate`, `back_rank_weakness`, `hung_piece`, `fork_or_double_attack`) in `Overview → Habits` with `"Review N games"` drill-downs + `"Study guide"` links, wire Coach tools/verifier (including active coaching level/band/rating exposure in `query_player_patterns`), and wire move-level deep-link landing in **Games**.

**Independent Test**: Run `test_tactical_motifs.py` covering positive cases, false-positive guard traps (equal trades, promotion trades, open-luft checks on `board_after_reply`, pre-existing mate on `k == N`, back-rank interposition checkmates `1...Re1+ 2. Bf1 Rxf1#`, non-winning double-looks), live-vs-backfill parity, `GET /api/overview/habits` vs. `GET /api/games?tactical_motif=...` 100% count parity, and `deepLinkTarget.ts` move-level landing.

### Tests for User Story 3 ⚠️

- [X] T023 [P] [US3] Write deterministic classifier, false-positive trap, live-vs-backfill parity, and Habits/Games API parity tests in `backend/tests/test_tactical_motifs.py` covering `missed_or_allowed_mate`, `back_rank_weakness` (including `board_after_reply` luft test), `hung_piece` (including equal `B×N` trade AND net-positive pawn promotion trade), `fork_or_double_attack` (including Step 1 non-capture double-attack alignment, `1...Re1+ 2. Bf1 Rxf1#` interposition checkmate exclusion, `m2.to_square == m1.to_square` exclusion, `SEE < 2` exclusion), `k == N` final-ply pre-existing mate guard, `backfill_patterns.py` `target_version < 3` skip guard, and Habits/Games 100% count parity
- [X] T024 [P] [US3] Add `tactical_motif` deep-link landing tests (Rule `0b-tactical`) in `frontend/src/workbench/__tests__/deepLinkTarget.test.ts`

### Implementation for User Story 3

- [X] T025 [P] [US3] Add `TACTICAL_MOTIF_CATALOG` and `study_guide_slug` mappings (for tactical motifs, strategic motifs, and reachable endgame types) in `backend/app/analytics/endgame_playbook.py`
- [X] T026 [US3] Aggregate `tactical_breakdown` and attach `study_guide_slug` on `strategic_leaks` and `endgame_playbook` items in `backend/app/analytics/habits_service.py` (strictly via existing `JOIN games` patterns query — zero `game_plies` scans)
- [X] T027 [P] [US3] Expose `tactical_breakdown`, `tactical_motif` drill-downs, AND active `coaching_level` / `active_band` / `detected_rating` in `backend/app/coaching/tools.py` (`query_player_patterns`, `get_game_context`, `_extract_drilldowns`) and whitelist `tactical_motif` in `backend/app/coaching/verifier.py`
- [X] T028 [P] [US3] Add Rule `0b-tactical` to `frontend/src/workbench/deepLinkTarget.ts` and serialize `tactical_motif` in `frontend/src/api/client.ts` (`getGames`)
- [X] T029 [US3] Render the **Tactical & checkmate breakdown** section (with `"Review N games"` and `"Study guide"` actions) plus `"Study guide"` links on Recurring Strategic Leaks in `frontend/src/components/overview/HabitsView.tsx`

**Checkpoint**: Habits surfaces concrete checkmate/tactical pattern counts with 100% drill-down parity, move-level landing, and direct Study Guide links — zero Stockfish re-runs.

---

## Phase 6: User Story 4 - Interactive Checkmates, Tactics, Middlegame & Endgame Study Guides (Priority: P2)

**Goal**: Ship the 18-guide offline `study_guides.json` catalog (6 Checkmates & Tactics, 6 Middlegame Plans & Position Evaluation, 6 Endgames including Basic Checkmates + 5 practical endgame families), personalize ranking & deterministic single-filter `"Review N games: <pattern>"` drill-downs (100% count parity on multi-motif guides), build `StudyView`, and upgrade `Habits → Endgame Playbook` rows with a live `"Study"` launcher.

**Independent Test**: Verify 100% `python-chess` legality of all 18 guides (`2–4` scenarios each), test `GET /api/study/guides` & `GET /api/study/guides/{slug}` personalization, verify 100% single-filter count parity against `GET /api/games` for multi-motif guides (`trade-discipline`, `back-rank-mate`, `checks-captures-threats`, `pins-skewers-removing-defender`), verify `< 300ms` latency on 5,000+ games, and verify `Habits → Endgame Playbook` launches live Endgame Study Guides while keeping inline `Rules`.

### Tests for User Story 4 ⚠️

- [X] T030 [P] [US4] Extend `backend/tests/test_study_catalog.py` to validate all 18 guides in `study_guides.json` (6 `tactics_checkmates`, 6 `middlegame`, 6 `endgame`), every scenario FEN & `san_moves` legality via `python-chess`, all 4 `level_focus` & `band_priority` keys, and copy hygiene
- [X] T031 [P] [US4] Extend `backend/tests/test_study_api.py` to cover `GET /api/study/guides` personalization (`recommended`, single-filter highest-count drill-down selection on multi-motif guides verifying `matching_games_count === drilldown.expected_count === GET /api/games total` with `rated=None, analyzed_only=True`), `GET /api/study/guides/{slug}` (200 & 404), and `< 1.0s` latency benchmark on a 5,000-game archive

### Implementation for User Story 4

- [X] T032 [US4] Author `backend/app/coaching/data/study_guides.json` containing all 18 curated guides (6 Checkmates & Tactics, 6 Middlegame Plans & Position Evaluation, 6 Endgames: Basic Checkmates + Rook, Pawn, Minor-piece, Rook+Minor, Queen) with all `PhaseStudyGuide` and `StudyScenario` constrained fields per `data-model.md` §3.2 & §4
- [X] T033 [US4] Implement `@lru_cache(maxsize=1)` loader & `python-chess` validator in `backend/app/coaching/study_catalog.py` compiling every `StudyScenario` (`fen`, `san_moves` -> `uci_moves`) per `data-model.md`
- [X] T034 [US4] Implement personalized Study Hub ranking and deterministic single-filter highest-count drill-down attachment (`matching_games_count == drilldown.expected_count`, `rated = None`, `analyzed_only = True`, honest pattern-specific label per `data-model.md` §3.2 & `contracts/study-guides-api.md` §1.2) in `backend/app/coaching/study_service.py` and expose `GET /api/study/guides` & `GET /api/study/guides/{slug}` in `backend/app/api/study.py`
- [X] T035 [P] [US4] Add `getStudyGuides()` and `getStudyGuideDetail()` in `frontend/src/api/client.ts`
- [X] T036 [US4] Build `frontend/src/components/study/StudyView.tsx` (level selector header synced with Account popover, `"Recommended for you"` strip, phase tabs `All | Openings | Tactics & Mates | Middlegame | Endgames`, omitted-`phase` `?tab=study&guide=<slug>` resolution, search/side filter for Played & Curated Openings, and inline Study Guide stage) and wire in `frontend/src/App.tsx`
- [X] T037 [US4] Upgrade `frontend/src/components/overview/HabitsView.tsx` Endgame Playbook rows to add a quiet `"Study"` button opening the live interactive Endgame Study Guide directly to that endgame family while keeping inline `"Rules"` scannable

**Checkpoint**: Full 3-phase Study Hub and contextual Endgame Playbook upgrades live and zero-key functional with 100% drill-down parity.

---

## Phase 7: User Story 5 - Free-Move "What-If" Board Exploration & 1-Click Coach Handoff (Priority: P2)

**Goal**: Deliver the encapsulated `<InteractiveStudyBoard />` + `<StudyGuideModal />` (`z-40`) supporting curated line navigation AND free-move *"what if opponent plays X?"* exploration backed by `POST /api/analysis/evaluate-position`, plus dedicated `POST /api/coach/study/ask` + `GET /api/coach/study/threads` integrated seamlessly into `FloatingCoachDrawer` (`z-50`) with cross-scenario `anchor_fen` playback.

**Independent Test**: Drag/click legal deviating moves (including pawn promotion) inside any Study Guide, verify debounced Stockfish plain-pawn evaluation + clickable best reply + brass best-move arrow + `"Back to guide"` reset, click `"Ask coach about this position"` to verify `POST /api/coach/study/ask` persists `scope = 'study'` threads (truncating `anchor_label <= 64`, `title <= 160`, sanitizing prose, verifying `anchor_fen`-tagged variations), test cross-scenario `"Play on board"` snapping cleanly to `anchor_fen`, test layered `Escape` (`FloatingCoachDrawer` first, then `StudyGuideModal`), and verify clean degradation with zero LLM keys.

### Tests for User Story 5 ⚠️

- [X] T038 [P] [US5] Write Study Coach backend tests in `backend/tests/test_study_coach_api.py` covering `GET /api/coach/study/threads` (including `404` when no account linked), `POST /api/coach/study/ask` with curated & custom `root_fen` + `moves_uci`, invalid FEN/illegal move `400`, `_sanitize_coach_prose()` enforcement, `CoachingMessage.anchor_label <= 64` & `CoachingThread.title <= 160` truncation (including on live Postgres 16), verified `anchor_fen`-tagged board-playable variation attachments (stripping illegal lines), active rating-band prompt calibration, concurrent-unlink `409`, and zero-key `503`

### Implementation for User Story 5

- [X] T039 [US5] Add `verify_study_variation_attachment()` (FEN-anchored `verify_san_line_from_board` setting `VerifiedVariationAttachment.anchor_fen = displayed_fen`) in `backend/app/coaching/verifier.py`, add `list_study_threads()` and `ask_study_coach()` (persisting `CoachingThread.scope = 'study'`, `CoachingThread.slice_key = "study:<guide_type>:<slug>"`, truncating `CoachingMessage.anchor_label <= 64` & `CoachingThread.title <= 160`, sanitizing answer prose via `_sanitize_coach_prose()`, releasing DB before LLM call, unlink check before commit per `data-model.md` §1.3 & `contracts/study-guides-api.md` §3.2) in `backend/app/coaching/service.py`, and expose `GET /api/coach/study/threads` & `POST /api/coach/study/ask` in `backend/app/api/coach.py`
- [X] T040 [P] [US5] Add `getStudyCoachThreads()` and `askStudyCoach()` in `frontend/src/api/client.ts`
- [X] T041 [US5] Build `frontend/src/components/study/InteractiveStudyBoard.tsx` wrapping isolated `<ChessBoard />` (`ADR-006`) + `<PromotionPicker />` + `getBoardLegalityState()` with response/scenario tabs, clickable move chips, keyboard shortcuts (`ArrowLeft`/`ArrowRight`/`Home`/`End`/`F`, suppressed ONLY when focus is inside an input/textarea/select/contentEditable, `PromotionPicker` is open, or `FloatingCoachDrawer` is open — never blindly via `[role="dialog"]`), free-move exploration, debounced `AbortController`-protected `POST /api/analysis/evaluate-position` plain-pawn readout + clickable best reply + toggleable brass arrow, cross-scenario `playVariationOnStudyBoard(anchorFen, variation)` (extending active scenario when anchor matches or snapping cleanly to `anchorFen` with `"Back to guide"` reset), honest pattern-labeled `"Review N games: ..."` button, and 1-click `"Ask coach about this position"` trigger
- [X] T042 [US5] Build `frontend/src/components/study/StudyGuideModal.tsx` (`z-40`, accessible dialog with focus management, layered `Escape` handler that yields to open `FloatingCoachDrawer` at `z-50`, `"Open in Study tab"` link, supporting both Opening and Phase Study Guides via `<InteractiveStudyBoard />`) and wire contextual opening/guide triggers across `App.tsx`
- [X] T043 [US5] Extend `frontend/src/components/coach/FloatingCoachDrawer.tsx` (`z-50`) to accept `studyContext: LiveStudyCoachContext | null` (plus programmatic `openWithStudyContext` trigger and `onOpenChange` callback so `StudyGuideModal` and `InteractiveStudyBoard` know drawer open state for layered `Escape` & keyboard focus), display Study-specific quick prompts & header context, call `getStudyCoachThreads` / `askStudyCoach`, and pass `(msg.anchor_fen ?? variation.anchor_fen, variation)` into `playVariationOnStudyBoard`

**Checkpoint**: All 5 user stories complete — interactive board-first Study Guides with live Stockfish what-if exploration and grounded Study Coach Q&A across every phase and rating band.

---

## Phase 8: Polish, Governance Addendum, Migration Verification & Multi-Viewport QA

**Purpose**: Record ADR-001 addendum, verify live Postgres 16 multi-step migration paths & reversibility, run full test suites, audit Warm Study Room brand hygiene, refine code clarity, and pass desktop/tablet/mobile Playwright QA.

- [X] T044 [P] Add a brief addendum to `ADR-001` in `docs/DECISIONS.md` recording Spec 007's rating-adaptive coaching extension (`400 -> 2000+` preserving `club` as the ~1500 baseline)
- [X] T045 Verify live PostgreSQL 16 migration paths: (a) `0004 -> 0007` with pre-seeded analyzed games (confirming `backfill_patterns.py` `target_version < 3` guard prevents `ck_game_error_patterns_pattern_kind` violations), (b) `0006 -> 0007 -> 0006 -> 0007` reversibility, (c) `anchor_label <= 64` persistence on Postgres `VARCHAR(64)`, and (d) `ON DELETE CASCADE` on account unlink including `scope = 'study'` threads and `pattern_kind = 'tactical_motif'` rows
- [X] T046 Run full backend test suite (`pytest -q`), linter (`ruff check .`), frontend unit tests (`vitest run`), `tsc --noEmit`, and production build (`npm run build`) with zero warnings/errors
- [X] T047 [P] Audit all new/modified frontend & catalog files for Warm Study Room brand hygiene (`docs/BRAND.md`, `ADR-010`: zero `plies`/`cp`/`ACPL`/`pp`, zero `Game Review`/`Brilliant`, zero `border-l-2`, zero monospace, zero gradients/sparkles, zero ALL-CAPS eyebrows)
- [ ] T048 Run Playwright E2E & visual QA across desktop (`1280×800`), tablet (`768×1024`), and mobile (`375×812`) verifying 3-tab Top Studio Bar fit at `375px`, Account & Study level selector synchronization, contextual `StudyGuideModal` (`z-40`) + `FloatingCoachDrawer` (`z-50`) layered `Escape`, free-move Stockfish evaluation, `"Ask coach about this position"` handoff, omitted-`phase` `?tab=study&guide=...` URL routing, zero console errors, and zero horizontal overflow *(deferred to Judge post-merge/isolated preview stack since live Docker containers must remain untouched)*
- [X] T049 Review newly added/modified modules for clarity, consistency & zero dead code and re-run final verification before Gate 2 report

---

## Dependencies & Execution Strategy

- **Dependency Order**: `Phase 1 (Setup)` → `Phase 2 (Foundational: T003–T005 strictly before T007 migration!)` → `Phase 3 (US1 Rating Band & Study Nav)` & `Phase 4 (US2 Multi-Response Openings)` can proceed in parallel after Phase 2 → `Phase 5 (US3 Tactical Motifs)` & `Phase 6 (US4 18 Phase Guides)` can proceed in parallel → `Phase 7 (US5 Interactive Free-Move Board & Study Coach)` integrates cleanly with US2 + US4 → `Phase 8 (Polish & Verification)`.
- **MVP Increment**: Phases 1–4 deliver classifier v3 + migration `0007`, full rating-band calibration, dynamic AI Coach prompts, 3-tab navigation, and all 34 multi-response Opening Study Guides (+ bounded non-catalog fallback) everywhere.
- **Parallel Opportunities**: Backend domain/catalog/test modules (`rating_profile.py`, `cc0_openings.json`, `study_guides.json`, `endgame_playbook.py`) and frontend utility/API modules (`types.ts`, `navigation.ts`, `deepLinkTarget.ts`, `client.ts`) have disjoint file ownership and can be dispatched in parallel subagent batches during implementation.
