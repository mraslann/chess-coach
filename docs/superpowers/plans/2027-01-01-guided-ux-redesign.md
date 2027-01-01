# Guided UX & Drill Feedback Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Redesign Chess Study Room around a guided 3-step `Today` daily plan, a clean 4-tab navigation (`Today`, `Games`, `Practice`, `Insights`), persistent step hand-offs, and prominent desktop/mobile drill feedback with concrete engine-backed explanations.

**Architecture:** Add two focused backend subsystems — a deterministic `python-chess` move explainer (`explainer.py`) wired into `grade_candidate_move()` and a daily-plan service (`today_plan.py` + `daily_plan_completions` migration `0012`) — then reorganize the frontend shell around 4 non-overlapping tabs with full legacy URL compatibility, a guided session hand-off strip, and above-the-board Verdict Banners for mobile and desktop drills.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, `python-chess`, PostgreSQL 16, React 18, TypeScript, Vite, Tailwind CSS, Vitest, Pytest.

**Spec:** [2027-01-01-guided-ux-redesign-design.md](file:///home/mohamed-raslan/chesscoach/docs/superpowers/specs/2027-01-01-guided-ux-redesign-design.md)

## Global Constraints

- Follow Warm Study Room palette (`#121110`, `#161513`, `#272420`, `#EFECE6`, `#C89B54`, `#68A27E`, `#CA6C6C`), `Figtree` font, tabular numerals, zero monospace fonts, zero Chess.com trademarks (`"Game Review"`, `"Brilliant"`).
- Drill explanations must be 100% deterministic (`python-chess` + Stockfish evaluation already computed), zero LLM latency, zero extra Stockfish calls, and strictly zero-spoiler on 1st miss (`best_move_uci`/`best_move_san` remain `None`; only `refutation_move_uci`/`refutation_move_san` may be returned on 1st miss).
- Preserve all legacy query URLs (`?tab=overview`, `?tab=train`, `?tab=study`, `?tab=analyze`, `?tab=games`) cleanly without broken routes.
- Never show raw large drill backlog counts on `Today`.
- Never run `docker compose down -v` (protects local Postgres DB).

## Review Focus

- **First-miss zero-spoiler invariant:** Returning `refutation_move_uci` on a 1st miss must never leak `best_move_uci`, `best_move_san`, or `best_line_san`, and must remain valid even when grading used `stored_multipv` without a live engine call (pinned in Task 1).
- **Empty & unanalyzed onboarding states (`total_games == 0`, `analyzed_games == 0`, `total_due == 0`):** `GET /api/today/plan` must return `status="locked"` for Step 2 when `analyzed_games == 0` (never vacuously `completed` when `step_target == 0`), and `status="completed"` caught-up messaging when `analyzed_games > 0` and `total_due == 0` (pinned in Task 2).
- **Same-day reload pinning for Step 3:** Completing your only recurring opening leak today must keep Step 3 pinned as `completed` on reload rather than falling back to an incomplete Study Guide (pinned in Task 2).
- **Legacy URL & deep-link compatibility:** Opening `?tab=overview&section=habits`, `?tab=train&theme=hung_piece`, `?tab=study&guide=back-rank-mate`, or `?tab=analyze` must route cleanly to the corresponding `Insights` or `Practice` subtab without dropping filters (pinned in Task 3).
- **Mobile `375px` drill verdict visibility:** An incorrect or correct drill move must render its color-coded Verdict Banner, concrete explanation, and `Try again` / `Next drill` button directly above the board on mobile (`< lg`) with the red refutation arrow on 1st miss (pinned in Task 5).

---

### Task 1: Deterministic Chess Move Explainer & Refutation Arrows in Grader

**Files:**
- Create: `backend/app/training/explainer.py`
- Modify: `backend/app/training/grader.py`
- Modify: `backend/app/schemas.py`
- Modify: `backend/app/api/training.py`
- Test: `backend/tests/test_training_explainer.py`

**Interfaces:**
- Consumes: `chess.Board`, `chess.Move`, `InteractivePositionEvaluator.evaluate()` (`EvaluatePositionResponse.best_move_uci`, `best_move_san`, `top_pvs`).
- Produces:
  - `explain_incorrect_move(*, board_before: chess.Board, cand_move: chess.Move, refutation_uci: str | None, opp_eval_mate: int | None, loss_vs_best_wp: float, repeated_blunder: bool, had_mate_in_1: bool, had_mate_in_2: bool, theme_cue: str) -> tuple[str, str | None, str | None]` (returns `(explanation, validated_ref_uci, validated_ref_san)`).
  - `explain_correct_move(*, board_before: chess.Board, winning_move: chess.Move, best_line_san: list[str], eval_mate_before: int | None, played_game_uci: str | None, played_game_san: str | None, game_refutation_uci: str | None, fallback_caption: str) -> str`.
  - Additive optional fields on `MoveGradeResponse` / `GradeOutcome`: `refutation_move_uci: str | None = None`, `refutation_move_san: str | None = None`.

- [ ] **Step 1: Write failing tests in `backend/tests/test_training_explainer.py`**
  - Test `explain_incorrect_move` for: hanging a piece to immediate capture (`Allows Qxf7+` / `winning your ...`), allowing a fork, allowing forced mate in N, missing forced mate in 1, repeated game blunder, and positional fallback.
  - Test `explain_correct_move` for: immediate checkmate, forced mate in N, winning an undefended piece, knight/queen fork, escaping an attacked piece, stopping the game's refutation, and castling.
  - Test `grade_candidate_move` 1st-miss returns `refutation_move_uci` + `refutation_move_san` + concrete `feedback_body` while keeping `best_move_uci is None`, `best_move_san is None`, `best_line_san == []` (including `stored_multipv` path!).
- [ ] **Step 2: Run test to verify failure**
  - Run: `pytest -q tests/test_training_explainer.py`
  - Expected: FAIL (`ModuleNotFoundError: app.training.explainer`).
- [ ] **Step 3: Implement `backend/app/training/explainer.py` and wire into `grader.py`, `schemas.py`, `training.py`**
  - Implement pure `python-chess` tactical/defensive analyzers (`P=1, N=3, B=3, R=5, Q=9`) with clean plain-English sentences (zero jargon, zero em-dash overload).
  - In `grader.py`, extract `cand_ref_uci` from `eval_res.best_move_uci` (live engine), `top_pvs[i]["san_line"][1]` (stored MultiPV), or `refutation_uci` (when repeated game blunder), pass through `explain_incorrect_move` and `explain_correct_move`, and populate `refutation_move_uci` / `refutation_move_san` on `GradeOutcome` and `MoveGradeResponse`.
- [ ] **Step 4: Run tests and Ruff**
  - Run: `ruff check . && pytest -q tests/test_training_explainer.py tests/test_training_grader_sparring.py`
  - Expected: PASS.

---

### Task 2: `Today` Guided Daily Plan Backend & `daily_plan_completions` Migration

**Files:**
- Create: `backend/alembic/versions/0012_daily_plan_completions.py`
- Modify: `backend/app/models.py`
- Modify: `backend/app/schemas.py`
- Create: `backend/app/analytics/today_plan.py`
- Create: `backend/app/api/today.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_today_plan_api.py`

**Interfaces:**
- Consumes: `resolve_local_day_bounds`, `count_distinct_drills_practiced_today`, `_top_due_drill_theme`, `get_repertoire_tree`, `get_study_guide_catalog`, `RepertoireDrillProgress`, `TrainingDrill`, `Game`, `GameAnalysisSummary`.
- Produces:
  - ORM model `DailyPlanCompletion` (`user_id`, `local_date`, `step_key`, `target_ref`, `completed_at`, unique `(user_id, local_date, step_key)`).
  - `GET /api/today/plan?tz=...&tz_offset_minutes=...` → `TodayPlanResponse` (`local_date`, `total_games`, `analyzed_games`, `rating_summary`, `completed_steps_count`, `total_steps_count`, `all_completed`, `top_pattern_line`, `steps: list[TodayPlanStepRead]`).
  - `POST /api/today/complete-step` → `TodayCompleteStepRequest(step_key, target_ref?, tz?, tz_offset_minutes?)` → returns updated `TodayPlanResponse`.
  - Step contract `TodayPlanStepRead`: `step_number` (`1 | 2 | 3`), `step_key` (`review_game | analyze_games | mistake_drills | opening_leak | study_guide`), `status` (`pending | completed | locked`), `title`, `subtitle`, `cta_label`, `progress_current`, `progress_target`, `action` (`TodayStepActionRead` carrying exact destination metadata: `game_id`, `ply_number`, `theme_key`, `color`, `moves_uci`, `guide_slug`).

- [ ] **Step 1: Write failing tests in `backend/tests/test_today_plan_api.py`**
  - Test empty archive (`total_games == 0`) returns empty `steps` + `total_games == 0`.
  - Test synced-but-unanalyzed (`total_games > 0`, `analyzed_games == 0`): Step 1 is `analyze_games` (`pending`), Step 2 is `mistake_drills` (`locked`, NOT `completed`), Step 3 is `study_guide` (`pending`).
  - Test normal user with analyzed games + due drills + opening leak: returns 3 steps (`review_game` pointing to newest game's first critical mistake ply, `mistake_drills` with `target=5`, `opening_leak`), `POST /api/today/complete-step` marks `review_game` complete and persists on reload, 5 distinct drill attempts auto-complete Step 2, and completing the sole opening leak via `RepertoireDrillProgress` pins Step 3 as `completed` on reload (never flipping to an incomplete Study Guide).
  - Test caught-up user (`analyzed_games > 0`, `total_due == 0`, `practiced_today == 0`) marks Step 2 `completed` with caught-up subtitle.
  - Test cross-day exclusion: mastered/not-yet-due leak from yesterday is skipped when choosing today's leak.
- [ ] **Step 2: Run test to verify failure**
  - Run: `pytest -q tests/test_today_plan_api.py`
  - Expected: FAIL.
- [ ] **Step 3: Implement migration `0012`, `DailyPlanCompletion`, schemas, `today_plan.py`, `api/today.py`, and register router in `main.py`**
  - Keep `today_plan.py` fast (< 100ms warm) by reusing cached repertoire tree + indexed SQL queries.
- [ ] **Step 4: Run migration round-trip on live Postgres + Pytest + Ruff**
  - Run: `alembic upgrade head && alembic downgrade 0011_repertoire_drill_progress && alembic upgrade head` and `ruff check . && pytest -q tests/test_today_plan_api.py`
  - Expected: PASS.

---

### Task 3: 4-Tab Navigation, Legacy URL Compatibility & API Client Wiring

**Files:**
- Modify: `frontend/src/api/types.ts`
- Modify: `frontend/src/api/client.ts`
- Modify: `frontend/src/utils/navigation.ts`
- Modify: `frontend/src/components/TopStudioBar.tsx`
- Modify: `frontend/src/components/AppIntroModal.tsx`
- Test: `frontend/src/utils/__tests__/navigation.test.ts`

**Interfaces:**
- Consumes: `GET /api/today/plan`, `POST /api/today/complete-step` (Task 2).
- Produces:
  - `WorkspaceTab = "today" | "games" | "practice" | "insights"`
  - `PracticeModeTab = "drills" | "openings" | "guides" | "board"`
  - `getTodayPlan(signal?)`, `completeTodayStep(payload)` in `client.ts`
  - `parseNavStateFromLocation` / `buildUrlForNavState` supporting both canonical (`today`, `games`, `practice`, `insights`) and all legacy URLs (`overview`, `train`, `study`, `analyze`).

- [ ] **Step 1: Update & expand `frontend/src/utils/__tests__/navigation.test.ts`**
  - Test default `/` resolves to `tab: "today"`.
  - Test legacy URLs: `?tab=overview&section=habits` → `tab: "insights", section: "habits"`; `?tab=train&theme=hung_piece` → `tab: "practice", practiceMode: "drills", trainTheme: "hung_piece"`; `?tab=study&guide=back-rank-mate` → `tab: "practice", practiceMode: "guides", studyGuide: "back-rank-mate"`; `?tab=analyze` → `tab: "practice", practiceMode: "board"`.
  - Test canonical URLs round-trip cleanly via `buildUrlForNavState`.
- [ ] **Step 2: Run test to verify failure**
  - Run: `npx vitest run src/utils/__tests__/navigation.test.ts`
  - Expected: FAIL.
- [ ] **Step 3: Implement types, client methods, `navigation.ts`, 4-tab `TopStudioBar.tsx`, and 4-step `AppIntroModal.tsx`**
  - Update `TopStudioBar` tabs to `Today`, `Games`, `Practice`, `Insights` with `data-tour-target="tab-today|games|practice|insights"`.
  - Update `AppIntroModal` to 4 concise plain-English steps (`Today`, `Games`, `Practice`, `Insights`).
- [ ] **Step 4: Run navigation tests**
  - Run: `npx vitest run src/utils/__tests__/navigation.test.ts`
  - Expected: PASS.

---

### Task 4: `TodayView`, `GuidedSessionStrip`, `PracticeView`, and `Insights` Cleanup

**Files:**
- Create: `frontend/src/components/today/TodayView.tsx`
- Create: `frontend/src/components/today/GuidedSessionStrip.tsx`
- Create: `frontend/src/components/practice/PracticeView.tsx`
- Modify: `frontend/src/components/overview/OverviewView.tsx`
- Modify: `frontend/src/components/overview/OpeningsSection.tsx`
- Modify: `frontend/src/components/BoardStage.tsx`
- Modify: `frontend/src/App.tsx`
- Test: `frontend/src/__tests__/guidedTodayUx.test.tsx`

**Interfaces:**
- Consumes: `getTodayPlan`, `completeTodayStep`, `WorkspaceTab`, `PracticeModeTab` (Task 3), existing `TrainView`, `RepertoireTreeView`, `StudyView`, `AnalysisLabView`, `OverviewView`, `BoardStage`.
- Produces:
  - `TodayView`: renders greeting, completion counter, single 3-step numbered plan card (single brass CTA on next pending step, `✓` on completed, muted state on locked), empty/syncing onboarding state, and calm all-done summary + 1-line top pattern link to `Insights`.
  - `GuidedSessionStrip`: sleek top banner showing active step (`Today's plan · Step X of 3`), `← Today`, `Done reviewing ✓` (for Step 1 / Study Guide), and green completion hand-off (`✓ Step X complete · Continue to Step Y →`).
  - `PracticeView`: unified 4-subtab hub (`Mistake Drills` · `Opening Trainer` · `Study Guides` · `Free Board`) with 1-line subtitles and `White | Black` switcher on `Opening Trainer`.
  - `OverviewView` (retitled `Insights`): removes `<CoachNextStepsStrip>` from `Summary` and replaces the duplicate `Repertoire Tree` subtab in `OpeningsSection` with a direct **`Open Opening Trainer →`** button.
  - `BoardStage`: adds quiet analyzed-game prompt strip (*"N key mistakes · Jump to first mistake · Quiz me"*) + notifies `App` on move step / Quiz Me completion for Step 1 guided tracking.

- [ ] **Step 1: Write failing tests in `frontend/src/__tests__/guidedTodayUx.test.tsx`**
  - Test `TodayView` renders 3 numbered steps with single primary brass CTA on next pending step, handles locked Step 2 (`analyzed_games == 0`), handles empty syncing state (`total_games == 0`), and renders completion summary when all 3 steps are done.
  - Test `GuidedSessionStrip` renders in-progress state, `Done reviewing` button, and green `Continue to Step N →` hand-off state when completed.
  - Test `PracticeView` renders all 4 subtabs (`Mistake Drills`, `Opening Trainer`, `Study Guides`, `Free Board`) cleanly.
- [ ] **Step 2: Run test to verify failure**
  - Run: `npx vitest run src/__tests__/guidedTodayUx.test.tsx`
  - Expected: FAIL.
- [ ] **Step 3: Implement `TodayView`, `GuidedSessionStrip`, `PracticeView`, `OverviewView`/`OpeningsSection` cleanup, `BoardStage` prompt strip, and `App.tsx` guided orchestration**
  - Wire automatic completion hand-offs in `App.tsx`:
    - Step 1: auto-completes on Quiz Me resolution or `Done reviewing ✓` click (calling `completeTodayStep("review_game")`).
    - Step 2: updates live when `TrainView` resolves a drill; hits completion once `practiced_today_count >= step.progress_target`.
    - Step 3: updates live when `RepertoireTreeView` completes a line or when Study Guide scenario finishes / `Mark done ✓` is clicked (`completeTodayStep("study_guide")`).
- [ ] **Step 4: Run tests**
  - Run: `npx vitest run src/__tests__/guidedTodayUx.test.tsx`
  - Expected: PASS.

---

### Task 5: Prominent Mobile & Desktop Drill Verdict Banners (Drills, Repertoire Trainer & Quiz Me)

**Files:**
- Modify: `frontend/src/components/train/DrillBoardStage.tsx`
- Modify: `frontend/src/components/overview/RepertoireTreeView.tsx`
- Modify: `frontend/src/components/BoardStage.tsx` (Quiz Me verdict banner parity)
- Test: `frontend/src/components/train/__tests__/drillFeedbackBanner.test.tsx`

**Interfaces:**
- Consumes: `MoveGradeResponse.refutation_move_uci`, `refutation_move_san`, `feedback_title`, `feedback_body` (Task 1).
- Produces:
  - Color-coded Verdict Banner (`Incorrect` crimson + `XCircle`, `Playable` brass + `AlertCircle`, `Correct` sage + `CheckCircle2`) rendered **directly above the board on mobile (`lg:hidden`)** and **prominently at the top of the coaching panel on desktop (`hidden lg:block`)**, with inline primary CTA (`Try again`, `Accept`, `Next drill →`) and red board refutation arrow (`refutation_move_uci`) drawn on 1st miss!
  - Same above-board mobile verdict banner in `RepertoireTreeView` during active repertoire drills.

- [ ] **Step 1: Write failing tests in `frontend/src/components/train/__tests__/drillFeedbackBanner.test.tsx`**
  - Verify `DrillBoardStage` renders `[data-drill-verdict-banner="true"]` with clear `Incorrect` / `Correct` status, concrete explanation text, and inline `Try again` / `Next drill` CTA above the board slot for mobile, and passes red refutation arrow (`refutation_move_uci`) to `ChessBoard` on 1st miss.
- [ ] **Step 2: Run test to verify failure**
  - Run: `npx vitest run src/components/train/__tests__/drillFeedbackBanner.test.tsx`
  - Expected: FAIL.
- [ ] **Step 3: Implement Verdict Banners and refutation arrow rendering in `DrillBoardStage.tsx`, `RepertoireTreeView.tsx`, and Quiz Me in `BoardStage.tsx`**
- [ ] **Step 4: Run tests**
  - Run: `npx vitest run src/components/train/__tests__/drillFeedbackBanner.test.tsx`
  - Expected: PASS.

---

### Task 6: Full Suite Verification, Live Local E2E & Desktop/Mobile Visual Audit

**Files:**
- Update any existing tests impacted by the 4-tab IA (`calmSummaryUx.test.tsx`, `spec017-intro-and-navigator.test.tsx`, `authAndPwa.test.tsx`, `spec014-lab-and-sparring.test.tsx`)

- [ ] **Step 1: Run full backend verification**
  - Run: `ruff check .` + full `pytest -q` (with `pytest-asyncio`) + Alembic `0012` round-trip on live Postgres 16.
  - Expected: 0 lint errors, all tests pass.
- [ ] **Step 2: Run full frontend verification**
  - Run: `npx tsc --noEmit && npx vitest run && npm run build` inside Docker `frontend` container.
  - Expected: 0 TS errors, all Vitest suites pass, clean Vite production build.
- [ ] **Step 3: Rebuild local Docker stack (`backend` + `frontend`) and verify live on desktop (`1280×800`) + mobile (`375×812`)**
  - Verify `Today` 3-step plan renders cleanly with 0 console/API errors.
  - Verify Step 1 → Step 2 → Step 3 guided strip hand-offs.
  - Verify an incorrect drill move shows the crimson Verdict Banner + red refutation arrow + `Try again` button visible on `375px` mobile without scrolling, and a correct move shows the sage Verdict Banner + concrete reason + `Next drill` without scrolling.
