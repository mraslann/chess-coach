---

description: "Actionable, dependency-ordered implementation tasks for Spec 003: Player Overview & Overall vs. Recent Trends"
---

# Tasks: Player Overview & Overall vs. Recent Trends

**Input**: Design documents from `specs/003-player-overview-trends/`
**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, `contracts/overview-api.md`, `quickstart.md`

**Tests**: Included per Constitution Principle VI (Test-First Verification & Evidence Before Completion) covering pure analytics unit tests, API & 100% drill-down parity integration tests, Alembic reversibility, and 5,000-analyzed-game PostgreSQL `< 1.0s` benchmark.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (`[US1]`, `[US2]`, `[US3]`, `[US4]`)
- Exact file paths included in every task description.

---

## Phase 1: Setup (Shared Package & Structure)

- [X] T001 Create modular analytics package skeleton in `backend/app/analytics/__init__.py` and frontend overview component directory `frontend/src/components/overview/`

---

## Phase 2: Foundational (Schema, Rollups, Shared Mappers & Migration `0003`)

**Purpose**: Blocking persistence, pure canonical mappers, and scoring rollups required across all user stories and `100%` drill-down parity (`SC-003`) at `5,000+` game scale (`NFR-001`).

- [X] T002 [P] Write pure unit tests for deterministic 4-step opening family consolidation (apostrophe stripping, punctuation folding, ordered specificity, ECO table fallback, `unclassified` fallback) in `backend/tests/unit/test_analytics_openings.py`
- [X] T003 [P] Implement canonical opening family consolidation (`resolve_opening_family`, `format_eco_range`) in `backend/app/analytics/openings.py` and canonical decisive/draw termination category mapping in `backend/app/analytics/terminations.py`
- [X] T004 Add `Game.opening_family_key`, indexes (`ix_games_user_opening_family`, `ix_games_user_rated_played_at_id_desc`), ORM consistency listener, and `GameAnalysisSummary` live-clock rollup columns (`GameAnalysisSummary.tt_blunder_count`, `GameAnalysisSummary.tt_mistake_count`, `GameAnalysisSummary.tt_accuracy_sum`, `GameAnalysisSummary.normal_clock_moves_count`, `GameAnalysisSummary.normal_clock_blunder_count`, `GameAnalysisSummary.normal_clock_mistake_count`, `GameAnalysisSummary.normal_clock_accuracy_sum`) with CHECK constraints per `data-model.md` in `backend/app/models.py`
- [X] T005 Update `ParsedGame.opening_family_key` in `backend/app/ingestion/base.py`, compute it in `backend/app/ingestion/pgn_parser.py`, and persist it on import in `backend/app/ingestion/sync_service.py`
- [X] T006 Update `GameSummaryMetrics` and `aggregate_game_summary` in `backend/app/analysis/scoring.py` and atomic persistence in `backend/app/analysis/pipeline.py` to compute and store the 7 `GameAnalysisSummary` TT/normal rollup fields per `data-model.md`, and extend unit tests in `backend/tests/test_analysis_scoring.py`
- [X] T007 Create reversible Alembic migration `0003_player_overview_trends` with batched deterministic backfill for `Game.opening_family_key` and `GameAnalysisSummary` TT/normal rollup columns (handling `NULL`, 0-ply, 1-ply opponent-only, and Daily rows cleanly) and full `downgrade()` back to `0002_stockfish_analysis_pipeline` in `backend/alembic/versions/0003_player_overview_trends.py`
- [X] T008 Add Spec 003 Pydantic v2 response schemas (`OverviewFilterSlice`, `WindowPartitionSummary`, `MetricComparison`, `GameDrilldownDescriptor`, `OpeningFamilyPerformance`, `KeySignal`, `OverviewResponse` and nested Archive/Engine models) with exact constrained types and nullability rules per `data-model.md` and `contracts/overview-api.md` in `backend/app/schemas.py`

**Checkpoint**: Schema, migration `0003`, ingestion/analysis write paths, and Pydantic schemas ready for user story modules.

---

## Phase 3: User Story 1 - Immediate Archive-Wide Overview & Disjoint Recent vs. Prior Baseline (Priority: P1) 🎯 MVP

**Goal**: Deliver immediate Archive-Wide longitudinal insights (record/score, color & speed breakdown, single-pool rating trajectory, terminations, White/Black canonical opening families) over strictly disjoint `Recent` vs. `Prior Baseline` partitions with immutable snapshot bounds (`FR-001`, `FR-002`, `FR-004`, `FR-005`, `FR-006`, `FR-007`).

**Independent Test**: Verified via unit tests on partitioning & rating bucketing plus integration tests on a multi-time-control archive fixture with `0` analyzed games and unrated games.

### Tests for User Story 1

- [X] T009 [P] [US1] Write pure unit tests for lexicographic `(played_at, id)` count partitioning, strict `< cutoff_utc` calendar partitioning, immutable snapshot ceiling, single-pool rating selection/net-change, and deterministic large-archive bucketing in `backend/tests/unit/test_analytics_partitioning.py`

### Implementation for User Story 1

- [X] T010 [P] [US1] Implement disjoint partitioning, snapshot ceiling extraction, `GameDrilldownDescriptor` builder (per `data-model.md` `WindowPartitionSummary.*` and `GameDrilldownDescriptor.*`), and single-pool rating trajectory builder with deterministic bucketing in `backend/app/analytics/partitioning.py`
- [X] T011 [US1] Implement Archive-Wide aggregation (overall/recent/baseline W–D–L & score %, color & time-control breakdowns, canonical termination shares, and White/Black `OpeningFamilyPerformance` per `data-model.md`) inside `backend/app/analytics/overview_service.py`

**Checkpoint**: Pure Archive-Wide analytics and disjoint partitioning complete and unit-tested.

---

## Phase 4: User Story 2 - Engine-Backed Quality, Phase, Conversion, Defense & Time-Trouble Trends With Honest Partial-Coverage UX (Priority: P1)

**Goal**: Deliver Engine-Backed analytics sharing the exact same disjoint partition boundary (`FR-003`, `FR-008`, `FR-009`, `FR-010`, `FR-011`, `FR-016`) with exact coverage counts, 1-ply opponent-only exclusion, phase accuracies, per-game and per-100-move error rates, winning conversion, defensive resilience, and live-clock time-trouble vs. normal-clock rollups excluding Daily/clockless moves.

**Independent Test**: Verified via integration fixtures with high coverage (including wild swinging games, 0-ply/1-ply games, Daily games, clockless games, and time-trouble moves) and low coverage (`4` of `500` analyzed).

### Implementation for User Story 2

- [X] T012 [US2] Implement Engine-Backed aggregation (coverage counts, player-move-eligible accuracy/ACPL/error rates, per-phase non-null accuracies, `peak_win_prob >= 85.0` conversion, `worst_win_prob <= 20.0` defense, and live-clock TT vs. normal move/game rollups with `Daily` `not_applicable` guard) inside `backend/app/analytics/overview_service.py`

**Checkpoint**: Complete dual-layer (Archive-Wide + Engine-Backed) Overview computation ready.

---

## Phase 5: User Story 3 - Statistical Honesty, Confidence Guards & Deterministic Key Signals (Priority: P1)

**Goal**: Enforce strict game-count and move-count sample-size & confidence tiers (`FR-012`), materiality thresholds, polarity, deduplication, contradiction suppression, opening-slot caps, deterministic ranking, and coach-ready typed `KeySignal` payloads (`FR-013`, `FR-017`).

**Independent Test**: Verified via pure unit tests on low-N suppression, stable/noise suppression, overlapping metric dedup/contradiction rules, opening cap (`<= 2`), total cap (`<= 6`), exact `KeySignal` nullability invariants, and zero-AI-key operation.

### Tests for User Story 3

- [X] T013 [P] [US3] Write pure unit tests for all `FR-012` game-count and move-count confidence tiers (`general`, `conversion/defense`, `opening`, `chronic_conversion`, `chronic_opening`, `within_slice_tt`, `delta_tt`) in `backend/tests/unit/test_analytics_confidence.py`
- [X] T014 [P] [US3] Write pure unit tests for `FR-013` polarity, materiality thresholds, precision/error-rate precedence, accuracy-vs-ACPL contradiction suppression, delta-vs-persistent suppression, opening-family cap (`<= 2`), total cap (`<= 6`), ranking tie-breakers, and exact `KeySignal` nullability in `backend/tests/unit/test_analytics_signals.py`

### Implementation for User Story 3

- [X] T015 [P] [US3] Implement `FR-012` deterministic confidence evaluators and `MetricComparison` builder (per `data-model.md` `MetricComparison.*`) in `backend/app/analytics/confidence.py`
- [X] T016 [US3] Implement `FR-013` deterministic `KeySignal` generator, deduplicator, contradiction suppressor, and ranker (per `data-model.md` `KeySignal.*`) in `backend/app/analytics/signals.py`
- [X] T017 [US3] Wire `GET /api/overview` endpoint (validating `OverviewFilterSlice.*` query params per `contracts/overview-api.md`) in `backend/app/api/overview.py` and mount router in `backend/app/main.py`

**Checkpoint**: Complete deterministic Overview API returning Archive-Wide, Engine-Backed, and ranked Key Signals with zero LLM dependency.

---

## Phase 6: User Story 4 - Two-Tab Studio Navigation, 100% Drill-Down Parity & Editorial Monograph UI (Priority: P1)

**Goal**: Deliver `100%` count-parity `GET /api/games` drill-down predicates (`FR-014`, `SC-003`), two-tab (`Overview` | `Games`) `52px` Top Studio Bar with `Overview` default landing and complete keyboard shortcut isolation (`FR-015`), Warm Study Room editorial monograph components (`docs/BRAND.md`, `ADR-010`), honest low-coverage UX with one-click `Analyze latest 50` and silent in-place refresh (`FR-016`), and one-click drill-down into `Games` with unmistakable active banner and clean exit (`FR-014`).

**Independent Test**: Verified via backend integration parity tests across every Overview metric + real Postgres 5,000-game `< 1.0s` benchmark + frontend typecheck/build/hygiene + Playwright E2E and responsive visual verification (`1280×800`, `768×1024`, `375×812`).

### Backend Drill-Down Parity & Benchmark

- [X] T018 [US4] Extend `GET /api/games` in `backend/app/api/games.py` with all Spec 003 drill-down parameters (`rated`, `snapshot_max_played_at`, `snapshot_max_game_id`, `window_min_played_at`, `window_min_game_id`, `window_before_played_at`, `window_before_game_id`, `played_before`, `opening_family`, `termination_category`, `analyzed_only`, `has_player_moves`, `phase_present`, `conversion_bucket`, `defense_bucket`, `time_trouble_only`) per `contracts/overview-api.md`
- [X] T019 [US4] Write comprehensive backend integration tests proving `GET /api/overview` contracts, disjoint sums, tied-timestamp boundaries, 1-ply opponent-only exclusion, wild swinging games, Daily TT exclusion, post-snapshot newly inserted games, and **100% exact count parity** between EVERY Overview `drilldown` descriptor and `GET /api/games` in `backend/tests/integration/test_overview_api_and_parity.py`
- [X] T020 [US4] Write real PostgreSQL 16 5,000-analyzed-game performance benchmark & parity test (verifying `GET /api/overview` and drill-down queries complete in `< 1.0s` and Alembic `upgrade head → downgrade 0002 → upgrade head` reversibility on real rows) in `backend/tests/integration/test_overview_benchmark_pg.py`

### Frontend Types, Client & Warm Study Room Editorial UI

- [X] T021 [P] [US4] Add Overview & `GameDrilldownDescriptor` TypeScript types in `frontend/src/api/types.ts`, add `getOverview()` and drill-down query serialization in `frontend/src/api/client.ts`, and add editorial formatting helpers (signed deltas, sample/confidence labels, human `"moves"` copy) in `frontend/src/utils/format.ts`
- [X] T022 [P] [US4] Build single-pool editorial SVG `RatingTrajectoryChart` (hover/focus tooltip, crisp `Recent` boundary marker, inline time-class selector when `Time Control == all`, zero monospace) in `frontend/src/components/overview/RatingTrajectoryChart.tsx`
- [X] T023 [P] [US4] Build `KeySignalsSection` (ranked factual digest, confidence indicators, muted sage/crimson verified accents, one-click evidence drill-down links, calm no-shift state) in `frontend/src/components/overview/KeySignalsSection.tsx`
- [X] T024 [P] [US4] Build `ArchiveTrendsSection` (overall/recent/baseline record & score monograph strip, color & speed breakdowns, canonical Win/Loss/Draw termination tables with one-click drill-downs) in `frontend/src/components/overview/ArchiveTrendsSection.tsx`
- [X] T025 [P] [US4] Build `OpeningsSection` (White & Black canonical opening family tables, `>= 3` games default with quiet toggle for 1–2 game openings, sort selector, sample-guarded deltas, one-click row drill-down) in `frontend/src/components/overview/OpeningsSection.tsx`
- [X] T026 [P] [US4] Build `EngineTrendsSection` (honest coverage header + one-click `Analyze latest 50` & `Resume analysis`, overall accuracy & ACPL, Opening/Middlegame/Endgame phase rows, per-game & per-100-moves error profile, Winning-Position Conversion & Defensive Resilience bars/buckets, and Time Management / Time-Trouble impact with Daily `not_applicable` state and clickable drill-downs) in `frontend/src/components/overview/EngineTrendsSection.tsx`
- [X] T027 [US4] Build `OverviewView` container (clean top slice bar for Time Control, Color, Rated Scope, Recent Window; empty archive / zero-rated-with-unrated-toggle / calendar-inactive / error / loading states; silent in-place refresh preserving filters and scroll) in `frontend/src/components/overview/OverviewView.tsx`
- [X] T028 [US4] Update `TopStudioBar` in `frontend/src/components/TopStudioBar.tsx` with crisp two-tab (`Overview` | `Games`) navigation beside `BrandMark`, hiding `Games (N)` rail toggle on `Overview`
- [X] T029 [US4] Update `GameRail` in `frontend/src/components/GameRail.tsx` to render the active inline Overview drill-down banner (`"Showing X … · Clear"`) cleanly above the list
- [X] T030 [US4] Integrate `OverviewView`, default `Overview` tab for linked accounts, strict `Games` keyboard shortcut isolation (`L`, `ArrowUp`, `ArrowDown`, `ArrowLeft`, `ArrowRight`, `Home`, `End`) when `Overview` is active, silent Overview refresh on sync/analysis progress, one-click drill-down filter replacement + auto-selection + clean exit on `Clear` or manual filter edit, and Overview slice filter preservation in `frontend/src/App.tsx`

---

## Phase 7: Polish, Cross-Cutting Hygiene & Full Verification

- [X] T031 Run fresh backend verification: `pytest -v` (all Specs 001–003 tests + live PostgreSQL 5,000-game `< 1.0s` benchmark), `ruff check .`, and live PostgreSQL 16 Alembic migration reversibility (`upgrade head → downgrade 0002 → upgrade head`)
- [X] T032 Run fresh frontend verification: `npm run typecheck`, `npm run build`, and static hygiene checks (`0` monospace fonts, `0` `"Game Review"` / `"Brilliant"`, `0` user-facing `"plies"`, `0` `"(UTC)"`)
- [X] T033 Run Playwright E2E + responsive visual verification against isolated `chesscoach-spec003` stack (`http://localhost:4176`), capturing all 6 required screenshots (`01`–`06`) with `0` console errors and `0` horizontal overflow, then tear down ONLY `chesscoach-spec003` (`docker compose -p chesscoach-spec003 down -v`) and run code review / cleanup pass

---

## Dependencies & Execution Order

- **Phase 1 → Phase 2**: Foundational schema, scoring rollups, and migration `0003` must complete before integration/API wiring.
- **Pure Analytics Modules (`T003`, `T010`, `T015`, `T016`)**: Can be authored cleanly in parallel once interfaces are set, with unit tests written before/alongside each module.
- **Backend API & Parity (`T017`, `T018`, `T019`, `T020`)**: Depend on Phase 2–5 analytics modules.
- **Frontend Components (`T021`–`T026`)**: Can be built in parallel once `contracts/overview-api.md` and `types.ts` are finalized, then integrated in `T027`–`T030`.
- **Verification (`T031`–`T033`)**: Runs freshly after the final code edit.
