---
description: "Dependency-ordered task list for Spec 006 — Recurring Strategic Leaks, Endgame Playbook & Tilt Analytics"
---

# Tasks: Recurring Strategic Leaks, Endgame Playbook & Tilt Analytics

**Input**: Design documents from `/specs/006-strategic-leaks-endgame-tilt/`  
**Prerequisites**: `spec.md`, `research.md`, `plan.md`, `data-model.md`, `contracts/patterns-api.md`, `quickstart.md`

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Maps to User Story (`[US1]`, `[US2]`, `[US3]`, `[US4]`)

---

## Phase 1: Foundational Schema, Ingestion `started_at`, ORM Models & Migration `0005`

**⚠️ CRITICAL**: Complete before API, backfill, and UI integration tasks.

- [x] T001 [US1][US2] Implement pure deterministic non-circular 3-step classifier (`classify_game_patterns_and_endgame`) in `backend/app/analysis/patterns.py`: Step 1 `is_tactical_oversight` with `v_player_captured` subtraction (`net_opp_gain = opp_see_gain - v_player_captured`), player-POV mate signs (excluding `0`), `k == N` final-ply board fallback, and defensive `parse_san()`/`len(san_line) >= 3` bounds checks; Step 2 all 6 false-positive-guarded strategic motifs (`not is_tactical_oversight` guards, equal-value trade guards on `traded_down_when_behind`/`avoided_simplification_when_ahead`/`bad_endgame_transition`, `capped_side_cp` for `cp_before`, player-relative ranks `2/3` White & `7/6` Black + trapped corner rook guard on `weakened_castled_king`); Step 3 mutually exclusive `error_nature` + endgame entry/final/ply/peak_wp/worst_wp reusing `backend/app/coaching/endgame.py`
- [x] T002 [P] [US1][US2][US3] Add nullable `started_at: UTCDateTime | None` on `Game`, extend `GameAnalysisSummary` with the 9 nullable endgame & error-nature rollup columns/constraints/indexes, and add `GameErrorPattern` (`user_id` + `linked_account_id` + `game_id` `ON DELETE CASCADE`, unique constraint, compound check constraint, composite indexes) in `backend/app/models.py`; wire `extract_pgn_started_at()` (fast header-prefix regex with UTC midnight rollover + `<= 24h` validation) in `backend/app/ingestion/base.py`, `backend/app/ingestion/pgn_parser.py`, and `backend/app/ingestion/sync_service.py`
- [x] T003 [P] [US2] Create bundled offline ~1500 Endgame Playbook (3–4 golden rules + 1–2 typical pitfalls per category across `Rook`, `Pawn`, `Minor-piece`, `Rook+Minor`, `Queen`) and plain-language strategic motif metadata catalog in `backend/app/analytics/endgame_playbook.py`
- [x] T004 [P] [US3] Implement shared chronological live-session & tilt engine (`compute_live_session_metadata`) in `backend/app/analytics/sessions.py`: true inter-game break `max(0, g[i].started_at - g[i-1].played_at) <= 1800s` with fallback to `g[i].played_at - g[i-1].played_at`, `daily` excluded, per-`(user_id, linked_account_id)` chronological stream before slice filtering, reset on win/draw/new session, and pool-consistent `pool_rating_delta`
- [x] T005 [US1][US2][US3] Implement SQLAlchemy Core `sa.table(...)`-isolated idempotent backfill helper & CLI (`backfill_started_at` via 1024-byte PGN prefix + `backfill_game_patterns_and_endgames` via 2-step selective `top_pvs` fetch on error plies `k` and successor plies `k + 1`, batch size 200, `patterns_version = 1`, zero live ORM imports) in `backend/app/analysis/backfill_patterns.py`
- [x] T006 [US1][US2][US3] Create reversible Alembic migration `backend/alembic/versions/0005_strategic_leaks_endgame_tilt.py` (revising `0004_ai_coach_persistence`) adding `games.started_at`, `game_analysis_summaries` columns/constraints/indexes, creating `game_error_patterns`, running both Core-table zero-Stockfish backfills in `upgrade()`, and cleanly reversing everything in `downgrade()`

**Checkpoint**: Pure classifier, ingestion `started_at`, schema, ORM models, offline playbook, session engine, and reversible migration `0005` ready.

---

## Phase 2: User Story 1, 2 & 3 — Live Analysis Pipeline & Domain Unit Verification (Priority: P1)

**Goal**: Wire deterministic pattern & endgame classification into live Stockfish analysis commits (with exact live-vs-backfill parity) and lock down 100% precision on all motifs, P0/P1 traps, error natures, endgame metrics, and true inter-game sessions.

- [x] T007 [US1][US2] Extend `GameSummaryMetrics` in `backend/app/analysis/scoring.py` and wire `classify_game_patterns_and_endgame()` into `analyze_game_snapshot()` (strictly passing persisted-ply inputs — never unpersisted `B_N.top_pvs`) and atomic replace-on-commit in `commit_game_analysis()` in `backend/app/analysis/pipeline.py`
- [x] T008 [P] [US1][US2] Write comprehensive TDD test suite in `backend/tests/test_patterns_classifier.py` covering:
  - All 3 `error_nature` categories + explicit **P0-1 regression** (`B×N` recaptured by `P×B` -> `net_opp_gain == 0` -> NOT `one_move_tactical_oversight`, classified as `quiet_positional_leak` + `gave_up_bishop_pair_open`; en passant `v_player_captured == 1`)
  - Explicit **P0-2 regressions** (non-circular evaluation order; `traded_down_when_behind` suppressed when `best_move` is any equal non-pawn trade; `avoided_simplification_when_ahead` and `bad_endgame_transition` requiring equal-value trades & excluding when `best_move` is also an equal endgame-entering trade; `weakened_castled_king` excluding unrelated opposite-flank hung pieces while catching king-wing tactical collapse)
  - Explicit **P1-1 regressions** (`k == N` final-ply mate-in-1 / hanging capture fallback, 100% bit-for-bit live-vs-backfill parity, malformed/short `san_line` safety)
  - Explicit **P2-1 regressions** (`capped_side_cp` consistency, exact White `-2..-1` / Black `+1..+2` mate signs excluding `0`, Black player-relative rank 7/6 pawn pushes, uncastled `Kf1`/`Kf8` with trapped corner rook on `h1`/`g1` or `h8`/`g8` excluded)
  - All remaining traps (good/best moves, single legal moves, forced checks, capturing free hanging pieces, necessary back-rank luft, locked centers, garbage time, custom starting FEN, late pawn promotion monotonic endgame preservation, endgame-only peak/worst WP)
- [x] T009 [P] [US3] Write comprehensive TDD test suite in `backend/tests/test_sessions_tilt.py` covering:
  - Explicit **P0-3 regressions** (35-min Rapid games played back-to-back with 2-min `started_at - prev.played_at` break stay in same session; `> 30 min` break splits; UTC midnight rollover in `extract_pgn_started_at()`; `started_at is None` fallback to `played_at` delta; invalid `started_at > played_at` rejected cleanly)
  - Streak resets on win/draw/new session, color-slice & window independence (interleaved opponent-color losses preserved), pool-consistent rating deltas (Rapid vs Blitz never mixed), Daily exclusion & `not_applicable`, same-timestamp deterministic tie-break, and strict `n >= 10` low-sample guards

**Checkpoint**: 100% deterministic classification and session/tilt domain logic verified by unit tests.

---

## Phase 3: User Story 1, 2 & 3 — Habits Service, Schemas & 100% Parity Scale-Safe APIs (Priority: P1)

**Goal**: Expose `GET /api/overview/habits` (`< 1.0s` at 5,441+ games, zero unbounded `IN (...)`) and extend `GET /api/games` + `GET /api/games/{game_id}` with 100% count-parity Habits drill-downs and move-level pattern details.

- [x] T010 [US1][US2][US3] Add Spec 006 Pydantic schemas (`OverviewHabitsResponse`, `ErrorNatureBreakdownRead`, `StrategicLeaksSummaryRead`, `EndgamePlaybookRead`, `TiltAndFatigueRead`, `GameErrorPatternRead`) and extend `GameDrilldownDescriptor`, `GameAnalysisSummaryRead`, and `GameDetail` in `backend/app/schemas.py` per `contracts/patterns-api.md`
- [x] T011 [US1][US2][US3] Extend `build_drilldown_descriptor()` in `backend/app/analytics/partitioning.py` with the 6 optional Habits drill-down fields (`error_nature`, `strategic_motif`, `endgame_type`, `endgame_conversion_bucket`, `tilt_bucket`, `session_bucket`)
- [x] T012 [US1][US2][US3] Implement slice-consistent Habits aggregation service (`get_player_habits` and pure `compute_habits_from_rows`) in `backend/app/analytics/habits_service.py`: strictly uses `JOIN games` for `game_error_patterns` (`P0-4`, zero `IN (analyzed_slice_ids)`), largest-remainder `0.1%` rounding (`100.0%` sum, `P2-2`), `player_accuracy is not None` denominators for `per_game` & tilt/fatigue `analyzed_games` and `endgame_accuracy is not None` for endgame accuracy (`P2-2`), recurrence `>= 3` distinct games, 5-category Endgame Playbook (`>= 8` conversion/defense guards, `>= 10` accuracy delta), and `n >= 10` Tilt & Session Fatigue diagnostics
- [x] T013 [US1][US2][US3] Add `GET /api/overview/habits` in `backend/app/api/overview.py` and extend `GET /api/games` (all 6 new query params; for `tilt_bucket`/`session_bucket` execute ordered `Game.id` SQL slice query + `O(N)` Python set intersection + bounded `<= 100` `page_ids` hydration per `P0-4`) + `GET /api/games/{game_id}` (`error_patterns` + extended summary fields) in `backend/app/api/games.py`
- [x] T014 [US1][US2][US3] Write API, backfill, parity, and scale benchmark tests in `backend/tests/test_habits_api.py` covering: all 4 filter dimensions, largest-remainder `100.0%` share sum, `player_accuracy`/`endgame_accuracy` null denominators, recurrence suppression (`1–2` games hidden, `>= 3` surfaced), 100% `expected_count == GET /api/games.total` parity across all 6 new drill-down types, zero-analyzed archive-wide Tilt/Fatigue behavior, Daily `not_applicable`, Core-table 2-step backfill & deeper re-analysis replacement, linked-account cascade delete (`0` orphans), and a **5,441-game benchmark** verifying both `GET /api/overview/habits` (`< 1.0s`) and `GET /api/games?tilt_bucket=...` (zero SQL bind overflow!)

**Checkpoint**: All backend Habits & drill-down APIs verified at 100% parity and `< 1.0s` scale budget.

---

## Phase 4: User Story 4 — Deep AI Coach Enrichment & Verifier Whitelist (Priority: P2)

**Goal**: Ground both Overview Coach and Game Coach in verified recurring habits, endgame playbook rules, and non-colliding whitelisted Habits drill-downs without breaking zero-key baseline.

- [x] T015 [US4] Enrich `ToolExecutionContext` (extract & lock Habits drill-downs alongside Overview snapshot), `tool_query_player_patterns` (return verified `habits` block on **both** locked AND non-locked slices per `P2-3`), and `tool_get_game_context` (add `error_patterns` + `endgame_playbook`) in `backend/app/coaching/tools.py`
- [x] T016 [P] [US4] Extend `match_verified_drilldown` in `backend/app/coaching/verifier.py` (`P1-2`): strict `(endgame_type.lower(), endgame_conversion_bucket or "")` pair matching so general vs. `winning_unconverted` never collide, case-insensitive matching for `"Minor-piece"` / `"Rook+Minor"` and all Habits keys, plus string-form matching for all new Habits keys while stripping any unverified reference
- [x] T017 [US4] Update `CoachService.generate_overview_brief()` and `ask_overview_coach()` in `backend/app/coaching/service.py` to compute `snapshot_overview` and `snapshot_habits` with one shared `snap_now = utc_now()` (`P2-3`) and lock Habits drill-downs; refine `backend/app/coaching/prompts.py` to teach grounded position evaluation, trade discipline, endgame golden rules, and tilt/session habits with strict sample honesty and zero prohibited jargon
- [x] T018 [US4] Write Coach integration tests in `backend/tests/test_habits_coach_integration.py` covering: locked & non-locked `query_player_patterns` `habits` output, shared `snap_now` parity, `get_game_context` enrichment, recurrence `>= 3` enforcement inside Coach tools, **P1-2 regression** (verifier distinguishes `Rook` general vs `Rook` `winning_unconverted`, handles `"minor-piece"`/`"rook+minor"` case-insensitively, matches string-form keys, strips fabricated drill-downs), and zero-key graceful operation

**Checkpoint**: AI Coach tools, verifier, service, and prompts cleanly enriched and tested.

---

## Phase 5: User Story 4 — Calm `Habits` Sub-Tab, Deep-Link Rules & Warm Study Room UI (Priority: P2)

**Goal**: Deliver the quiet 5th Overview tab (`Habits`), move-level deep-link landing in the workbench, and responsive Warm Study Room craft (`1280px` / `768px` / `375px`).

- [x] T019 [P] [US4] Add Spec 006 TypeScript types (`OverviewHabitsResponse`, `GameErrorPatternRead`, extended `GameDrilldownDescriptor`, `GameAnalysisSummary`, `GameDetail`) in `frontend/src/api/types.ts` and add `getOverviewHabits()` + serialize all 6 new drill-down params in `getGames()` in `frontend/src/api/client.ts`
- [x] T020 [P] [US4] Add `"habits"` to `OverviewSectionTab` and `VALID_SECTIONS` in `frontend/src/utils/navigation.ts`
- [x] T021 [P] [US1][US2][US3] Extend `resolveDeepLinkTarget()` in `frontend/src/workbench/deepLinkTarget.ts` (`P1-3`): add Rules `0a` (`strategic_motif`), `0b` (`error_nature`), `0c` (`endgame_type` + `winning_unconverted` explicitly checking pre-move entry board `B_{k-1}` WP as an initial `>= 85%` candidate before `firstEndgameIdx..N`), and add `|| Boolean(drilldown.tilt_bucket) || Boolean(drilldown.session_bucket)` to Rule 7; add comprehensive unit tests (including `B_{k-1}` entry-winning slip & analyzed/unanalyzed tilt/session games) in `frontend/src/workbench/__tests__/deepLinkTarget.test.ts`
- [x] T022 [US4] Build calm Warm Study Room `frontend/src/components/overview/HabitsView.tsx` with three restrained hairline-separated sections: (1) Error Profile (3-segment bar + quiet table summing to `100.0%`) & Recurrence-Guarded Strategic Leaks list, (2) Endgame Playbook by Type (5-row scannable table + expandable offline golden-rules/pitfalls drawer + drill-downs), and (3) Tilt & Session Fatigue (2-column live comparison with honest low-N / Daily `Not applicable` states + drill-downs); strictly zero `cp`/`pp`/`plies`, zero `border-l-2`, zero ALL-CAPS eyebrows, zero monospace, zero gradients/sparkles
- [x] T023 [US4] Integrate quiet 5th **`Habits`** tab (`Summary | Openings | Performance | Habits | Coach`) into `frontend/src/components/overview/OverviewView.tsx` with slice-scoped fetching, stale-request isolation on filter changes, automatic refresh dependencies on `data.partition.overall_games`, `data.partition.overall_analyzed`, and `data.partition.snapshot_max_game_id` (`P2-3`), loading/error/retry states, and `Analyze latest 50` shortcut when engine coverage is zero

**Checkpoint**: Frontend Habits view, navigation, and move-level deep links complete and compiling cleanly.

---

## Phase 6: Final Verification, Live Postgres Migration & Playwright Visual Gate

- [x] T024 Run full backend suite (`pytest -v`, `ruff check .`) and verify live PostgreSQL 16 Alembic `upgrade head → downgrade 0004_ai_coach_persistence → upgrade head`, zero-Stockfish backfill (both `games.started_at` and `game_error_patterns`/`game_analysis_summaries`) on real analyzed games, and linked-account cascade delete (`0` orphans in `game_error_patterns`)
- [x] T025 Run full frontend verification (`npm test`, `npm run typecheck`, `npm run build`) and automated anti-vibe-code hygiene grep (`cp`, `pp`, `plies`, `border-l-2`, `uppercase`, monospace)
- [x] T026 Run Playwright E2E + visual screenshot inspection across desktop (`1280×800`), tablet (`768×1024`), and mobile (`375×812`) on an isolated stack covering the `Habits` tab, expandable Endgame Playbook, filter switching, 100% count-parity drill-down + move-level deep-link landing, zero-key mode, and clean console/network logs; then report Gate 2 evidence to Judge

---

## Dependencies & Execution Order

- **Phase 1 (`T001`–`T006`)**: `T001`, `T002`, `T003`, `T004` execute in parallel; `T005` depends on `T001`+`T002`; `T006` depends on `T002`+`T005`.
- **Phase 2 (`T007`–`T009`)**: `T007` depends on `T001`+`T002`; `T008` and `T009` execute in parallel immediately after `T001` and `T004`.
- **Phase 3 (`T010`–`T014`)**: `T010`+`T011` precede `T012`+`T013`; `T014` validates end-to-end API, backfill, parity, zero bind overflow, and `< 1.0s` latency.
- **Phase 4 (`T015`–`T018`)**: Depends on `T012`+`T013`; `T015` and `T016` run in parallel before `T017` and `T018`.
- **Phase 5 (`T019`–`T023`)**: `T019`, `T020`, `T021` run in parallel once contracts (`T010`) are locked; `T022` and `T023` assemble the UI.
- **Phase 6 (`T024`–`T026`)**: Final fresh verification & Playwright evidence before Gate 2 report.
