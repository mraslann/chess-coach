# Tasks: Spec 008 — Mistake-Replay Drills, "Quiz Me" Study & Verified Improvement Loop

**Feature Branch**: `008-mistake-drills-quiz-loop`  
**Input**: `spec.md`, `research.md`, `data-model.md`, `contracts/api.md`, `plan.md`  
**Prerequisites**: Gate 1 Approval from Judge & User BEFORE executing any task below.

---

## Phase 1: Schema, ORM Models & Reversible Migration (`0008_mistake_drills_loop`)

- [ ] **T001** Update `backend/app/models.py` with:
  - `GameAnalysisSummary.drills_harvested_version` (`Integer`, nullable, `ck_game_analysis_summaries_drills_harvested_version` `IS NULL OR >= 1`, index `ix_game_analysis_summaries_drills_harvested_ver`).
  - `TrainingDrill` (`training_drills`) with every constrained field from `data-model.md`: `user_id`, `linked_account_id`, `game_id` (all `ON DELETE CASCADE`), `ply_number >= 1`, `uq_training_drills_game_ply`, `fen_before`, `side_to_move`, `last_move_uci`, `last_move_san`, `played_uci`, `played_san`, `best_move_uci`, `best_move_san`, `best_line_san`, `best_line_uci`, `top_pvs_json`, `refutation_uci`, `eval_cp_before`, `eval_mate_before`, `win_prob_white_before` (`0..100`), `win_prob_loss` (`0..100`), `classification`, `phase`, `is_multi_move`, `category`, `primary_theme`, `secondary_themes`, `theme_tags` (`String(512)`), `game_played_at`, `opponent_username`, `opening_family_key`, `status`, `due_at`, `interval_days >= 0`, `ease_factor` (`1.3..3.0`), `repetitions >= 0`, `attempts_count >= 0`, `clean_solves_count >= 0`, `last_result`, `last_practiced_at`, `created_at`, `updated_at`, and all 5 indexes.
  - `TrainingAttempt` (`training_attempts`) with `user_id`, `linked_account_id`, `drill_id` (all `ON DELETE CASCADE`), `mode`, `primary_theme`, `theme_tags` (`String(512)` snapshotted from parent drill), `candidate_uci`, `verdict`, `hints_used >= 0`, `win_prob_loss_vs_best` (`0..100`), `sparring_moves_count >= 0`, `attempted_at`, and all 3 indexes.
  - Matching `cascade="all, delete-orphan"` ORM relationships on `User`, `LinkedAccount`, `Game`, and `TrainingDrill`.
- [ ] **T002** Create reversible Alembic migration `backend/alembic/versions/0008_mistake_drills_loop.py` (`revision = "0008_mistake_drills_loop"`, `24` chars `<= 32`, `down_revision = "0007_study_guides_tactics"`):
  - `upgrade()`: add `drills_harvested_version` column + check + index on `game_analysis_summaries`; create `training_drills` and `training_attempts` with all constraints and indexes (zero slow full-archive ply scan).
  - `downgrade()`: drop `training_attempts`, drop `training_drills`, drop `drills_harvested_version` index/check/column on `game_analysis_summaries`.
- [ ] **T003** Add all Spec 008 Pydantic request/response schemas to `backend/app/schemas.py` matching `contracts/api.md` (`GameQuizItemRead`, `GameQuizResponse`, `GameQuizGradeRequest`, `MoveGradeResponse`, `TrainingSummaryRead`, `TrainingThemeCountRead`, `TrainingDrillCardRead`, `TrainingQueueResponse`, `DrillAttemptRequest`, `DrillScheduleRead`, `DrillGameContextRead`, `DrillAttemptResponse`, `DismissDrillResponse`, `SparringStepRequest`, `SparringStepResponse`, `ThemeImpactItemRead`, `SuggestedTrainingThemeRead`, `TrainingImpactResponse`).

---

## Phase 2: Core Deterministic Backend Domain (`backend/app/training/`) — TDD First

- [ ] **T004** Implement `backend/app/training/themes.py` (canonical theme catalog mapping all 4 `tactical_motif` keys, 6 `strategic_motif` keys, 5 `endgame:<Type>` keys, `opening:<family_key>` dynamic formatter, and 3 `error_nature` fallbacks to plain-English labels, coaching cues, `study_guide_slug`, `category`, and pipe-delimited `theme_tags`).
- [ ] **T005** Implement `backend/app/training/harvester.py` (zero-Stockfish extractor):
  - `extract_game_quiz_items(game, plies, patterns, summary)` obeying `FR-002` (chronological top-8 non-garbage-time severe mistakes with top-3 fallback, spoiler-safe DTOs without `is_multi_move` or redundant `history_uci_to_pre_move`).
  - `harvest_drills_for_game(db, game, *, plies=None, patterns=None, summary=None)` obeying `FR-005`: up to 3 highest-impact drills per game, multi-theme `theme_tags` (`String(512)`), deterministic forced 2-move tactical sequence detector from `top_pvs[0]["san_line"]`, `(user_id, fen_before, best_move_uci)` deduplication keeping all 5 provenance fields (`game_id`, `ply_number`, `opponent_username`, `game_played_at`, `opening_family_key`) intact on the original card, re-analysis snapshot refresh preserving SM-2 history, consuming already-loaded ORM collections in `commit_game_analysis()` with zero mid-transaction re-queries, setting `summary.drills_harvested_version = 1`.
  - `ensure_recent_drills_harvested(db, user_id, category="all", theme=None)` bounded incremental harvester (`<= 60` newest unharvested games, OR `<= 40` matching games for a filtered `theme` OR `category` pill when `< 10` drills exist, zero Stockfish) wrapped in per-game `SAVEPOINT` (`with db.begin_nested():`) + `IntegrityError` recovery so simultaneous `GET /api/training/queue` calls are 100% idempotent.
- [ ] **T006** Implement `backend/app/training/scheduler.py`:
  - Pure deterministic SM-2 transition function `apply_drill_outcome(...)` (`solved` → `1d/3d/7d/14d/30d..90d`, `mastered` at `rep >= 4`; `hinted`/`playable` → `1d learning`; `failed`/`revealed` → `rep = 0, 1d learning, requeue_in_session = True`).
  - Unambiguous `due_count` (`status == 'new'` OR `(status IN ('learning', 'review', 'mastered') AND due_at <= now)`) + separate `review_due_count` (`status != 'new' AND due_at <= now`).
  - Inclusive multi-theme category filtering using escaped `LIKE` (`_escape_like()` + `ESCAPE '\\'`, e.g., `category == 'endgames' OR theme_tags LIKE '%|endgame:%' ESCAPE '\\'`), joined `Game.opening_name` (zero N+1), and deterministic queue prioritization (`due reviews` → `last-50-games new boosted by active recent leaks` → `older new` → `due mastered`).
- [ ] **T007** Implement `backend/app/training/grader.py` (shared by both Game Quiz Me and Train Drills, `FR-004`, `FR-007`):
  - Legality validation via `python-chess`, same-blunder detection, instant zero-Stockfish fast-path on `step_index == 0` (`candidate_uci == best_move_uci`, immediate checkmate, or stored `top_pvs` match), and local `InteractivePositionEvaluator` fallback with explicit `None` client-disconnect handling (never mutating SM-2 on disconnect).
  - Explicit `step_index == 1` contract for 2-move forced tactical drills: active board strictly `next_step_fen`, NEVER use `drill.top_pvs_json` for fast-path (only `best_line_uci[2]` or immediate checkmate, else live `InteractivePositionEvaluator`), decrement pre-move mate guards by 1 full move (`eval_mate_before == ±2` → mate-in-1 guard), return `next_step_hint_origin_square = best_line_uci[2][:2]` on step 0, target `best_line_uci[2]` on `next_step_fen` for `visual_shapes`/`action="reveal"`/`sparring_start_fen`, and force `repeated_game_blunder = False`.
  - Calibrated mate-in-1 / mate-in-2 guards and `<= 4.0%` (`solved`), `4.0%–8.0%` (`playable`), `> 8.0%` (`missed`) thresholds.
  - Strict zero-spoiler guarantee whenever `resolved == False` (BOTH 1st `missed` AND unaccepted `playable`, supporting `action="accept_playable"` on both quiz and drill endpoints); deterministic Warm Study Room visual arrows (`good`/`plan` + `threat`) + plain-English explanation via `step_visualizer.py` upon resolution.
- [ ] **T008** Implement `backend/app/training/sparring.py` (`FR-008`):
  - Stateless `run_sparring_step(...)` validating `starting_fen` + `moves_uci` + `player_move_uci` via `build_validated_board`.
  - Bounded per-step Stockfish call budget: at most 1 pre-move baseline search (`depth=min(10, interactive_depth), multipv=1`, skipped when `player_move_uci is None`) + 1 post-move eval/reply search (`BAND_DEPTH, multipv=5` for `match_level` or `min(14, interactive_depth), multipv=1` for `full`; zero calls on terminal positions), zero UCI option mutation, and explicit `None` client-disconnect handling.
  - Per-move slip feedback (`move_loss_wp >= 12.0` + `better_move_san`), deterministic outcome evaluator (`ongoing`, `converted`, `held`, `slipped`), and optional `TrainingAttempt(mode='sparring')` persistence (snapshotting `theme_tags`) upon completion.
- [ ] **T009** Implement `backend/app/training/impact.py` (`FR-009`, `FR-010`):
  - `compute_training_impact(db, user_id)` using a 2-query scalar `JOIN` pattern (zero unbounded `IN (...)`), crediting EVERY canonical theme in `training_drills.theme_tags` and `training_attempts.theme_tags` (including all 3 `error_nature` themes via `pattern_kind = 'error_nature'`), applying the `100`-game `Before` baseline cap strictly AFTER filtering to each theme's eligible denominator games, enforcing `n_before >= 10` & `n_after >= 10`, full `verdict` literal (`collecting | insufficient_baseline | improving | steady | needs_work`) with `±2.0` deadband, `Early improvement` (`10–14`) vs. `Verified improvement` (`15+`), and exact `drilldown: GameDrilldownDescriptor | null`.
  - `build_coach_training_summary(db, user_id)` compact helper for `query_player_patterns`.
- [ ] **T010** Wire hooks in existing backend modules:
  - Call `harvest_drills_for_game(db, game, plies=..., patterns=..., summary=...)` inside `commit_game_analysis()` in `backend/app/analysis/pipeline.py` using already-loaded ORM collections + `selectinload(Game.training_drills)` (zero mid-transaction re-queries).
  - Add compact `"training"` block to `tool_query_player_patterns()` in `backend/app/coaching/tools.py`.
- [ ] **T011** Write comprehensive backend unit tests (TDD):
  - `backend/tests/test_training_harvester_scheduler.py` (garbage-time filter, fallback, 2-move forced detector, dedup provenance preservation, concurrent `SAVEPOINT` harvest idempotency, escaped `LIKE` `_` filtering, inclusive category filtering, re-analysis SM-2 preservation, `due_count` vs. `review_due_count`, SM-2 ladder, queue prioritization).
  - `backend/tests/test_training_grader_sparring.py` (stored MultiPV fast-path, `step_index == 1` non-stale-PV grading & mate-in-2→1 decrement & `next_step_hint_origin_square`, mate-in-1/mate-in-2 guards, fair-tolerance `<= 4%` / `4–8%` / `> 8%`, zero-spoiler invariant on BOTH 1st miss AND unaccepted playable, `None` disconnect handling, stateless MultiPV sparring across all 4 bands + `full` + real Stockfish 17.1 integration).

---

## Phase 3: REST API Router & PostgreSQL 16 Verification

- [ ] **T012** Implement `backend/app/api/training.py` and mount `training_router` in `backend/app/main.py`:
  - `GET /api/games/{game_id}/quiz`
  - `POST /api/games/{game_id}/quiz/grade`
  - `GET /api/training/queue`
  - `POST /api/training/drills/{drill_id}/attempt`
  - `POST /api/training/drills/{drill_id}/dismiss`
  - `POST /api/training/sparring/step`
  - `GET /api/training/impact`
- [ ] **T013** Write API & integration test suites:
  - `backend/tests/test_training_impact_api.py`: end-to-end API contract tests, zero-spoiler assertions, `n_after < 10` vs. `>= 10` Verified Improvement Loop tests, `query_player_patterns` Coach enrichment test, and `< 500ms` performance check on large dataset.
  - `backend/tests/test_migration_0008_postgres.py`: live Postgres 16 `0007 -> 0008 -> 0007 -> 0008` upgrade/downgrade cycle + `DELETE /api/accounts/{id}` `ON DELETE CASCADE` orphan-free verification.

---

## Phase 4: Frontend Navigation, "Quiz Me" & `Train` Workspace

- [ ] **T014** Extend `frontend/src/api/types.ts` and `frontend/src/api/client.ts` with `WorkspaceTab = "overview" | "games" | "study" | "train"`, all Spec 008 TypeScript DTOs, and typed fetch helpers (`getGameQuiz`, `gradeGameQuiz`, `getTrainingQueue`, `submitDrillAttempt`, `dismissDrill`, `stepSparring`, `getTrainingImpact`).
- [ ] **T015** Extend `frontend/src/utils/navigation.ts` and `frontend/src/components/TopStudioBar.tsx`:
  - Support `?tab=train`, `?category=...`, `?theme=...`, and `?tab=games&game=<id>&ply=<N>` with full `popstate` Back/Forward parity.
  - Add 4th tab **Train** in `TopStudioBar` with mobile `< sm` spacing tuned for zero overflow on `375px`.
- [ ] **T016** Implement **Games → "Quiz me"** (`frontend/src/components/train/GameQuizPanel.tsx` + `frontend/src/components/BoardStage.tsx`):
  - Add `?ply=<N>` exact-ply landing support in `BoardStage.tsx` (for `"Open in Games"` from `Train`).
  - Add quiet **Quiz me** button for analyzed games with mistakes; completely omit `<EvalBar />` (zero `"Hidden"` placeholder bar so the board gets full width on `375px` mobile), hide best-move arrow, move badges, EngineLinesStrip, charts, PhaseBreakdown, and future scoresheet rows while active; explicitly call `onLiveCoachContextChange(null)` whenever Quiz Me is active on an UNSOLVED item (`!resolved`) so `FloatingCoachDrawer` cannot leak existing game coaching threads/spoilers!
  - Render `GameQuizPanel` with progress (`Mistake 1 of 4`), Hint (origin square brass ring), Reveal answer, fair-tolerance feedback (`Solved` / `Playable — Try sharper or Accept` calling `action="accept_playable"` / non-spoiler nudge on 1st miss), visual arrows + plain-English explanation, optional **Play it out vs. engine**, completion summary, and **Back to game** exit.
- [ ] **T017** Implement the **Train** tab components (`frontend/src/components/train/`) & `FloatingCoachDrawer.tsx` drill handoff:
  - Extend `frontend/src/components/coach/FloatingCoachDrawer.tsx` to accept a lightweight drill-anchored game context (`game_id`, `anchor_ply`, `anchor_label`, optional `variation_moves_uci`) + programmatic `gameOpenRequest` when `activeTab === "train"`, calling existing `POST /api/coach/games/{game_id}/ask`.
  - `DrillBoardStage.tsx`: encapsulates `<ChessBoard />` + `PromotionPicker` + 2-move auto-opponent animation (`450ms`) using `next_step_hint_origin_square` for step-2 Hint 1 ring, Warm Study Room solved/revealed arrows (`good`/`plan`/`threat`), plain-English caption, game provenance (`vs. Opponent · Move N`) + `"Open in Games"`, `"Play it out vs. engine"`, and `"Ask coach about this position"` (triggering `FloatingCoachDrawer` with drill-anchored context).
  - `SparringOverlay.tsx`: bounded 8-move sparring panel with `Match my level (<Band>)` | `Full strength` toggle, live move/slip feedback, `Converted` / `Held` / `Advantage slipped on move X` outcome, **Retry sparring**, and **Next drill**.
  - `VerifiedImpactSection.tsx`: editorial Before vs. After live-game impact table obeying strict sample honesty (`Collecting live games (X/10)`, `Early improvement`, `Verified improvement`, `Holding steady`, `Still recurring`, exact `n_before`/`n_after`, `"Drill theme"` & `"Review games"` via `drilldown`, zero streaks/XP/gamification).
  - `TrainView.tsx`: clean composition of calm workbook header (`Due today` = `due_count`, `Mastered`, `Clean solve rate`), category pills (`All due`, `Tactics & Checkmates`, `Strategic Leaks`, `Endgames`, `Openings`) + active theme filter pill, `DrillBoardStage` / `SparringOverlay`, empty/caught-up states strictly gated on `due_count == 0` (`Analyze latest 50` / `Practice ahead`), and `VerifiedImpactSection` below.
- [ ] **T018** Wire 1-click launchers & `App.tsx` orchestration:
  - Add `Train` tab render + `?tab=train` URL sync + `onPracticeTheme(themeKey)` + `onOpenGameAtPly(gameId, plyNumber)` + drill `FloatingCoachDrawer` handoff in `frontend/src/App.tsx`.
  - Add quiet **Practice** launcher button next to **Review N games** / **Study guide** on Tactical Patterns, Recurring Strategic Leaks, and Endgame Playbook rows in `frontend/src/components/overview/HabitsView.tsx`.
  - Add quiet **Practice from your games** launcher button in `frontend/src/components/study/InteractiveStudyBoard.tsx` / `StudyView.tsx` when linked theme exists.

---

## Phase 5: Frontend Tests, Simplification Pass & Visual QA

- [ ] **T019** Add frontend Vitest tests covering `navigation.ts` (`?tab=train`, `?theme=`, `?ply=`), `GameQuizPanel` (spoiler hiding, playable/missed/solved flows), `TrainView` / `DrillBoardStage` (2-move auto-reply, Hint 1 ring, SM-2 feedback), `SparringOverlay`, and `VerifiedImpactSection` (`Collecting live games (3/10)` vs. `Verified improvement`).
- [ ] **T020** Run full verification suite with fresh evidence:
  - Backend: `pytest -v`, `ruff check app tests`, `mypy app`, live Postgres 16 migration & cascade check, real Stockfish 17.1 integration check.
  - Frontend: `npm test -- --run`, `npx tsc --noEmit`, `npm run lint`, `npm run build`.
  - Code-simplifier review pass on modified files.
  - Playwright visual & functional QA on desktop (`1440×900`) and mobile (`375×812`) covering `TopStudioBar` 4-tab fit, `Train` drills + Hint + Reveal + Sparring + Verified Improvement table, `Games → Quiz me` spoiler-free mode, and `Habits`/`Study` → `Train` + `Train` → `Games` exact-ply deep links.
