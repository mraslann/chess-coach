# Spec 017 — Newcomer App Intro & Trend-Driven Coach Navigation Plan

**Goal:** Welcome newcomers with a clean 4-step editorial intro (re-openable from the account menu) + onboarding preview, and make both `Overview → Summary` and the AI Coach analyze recent trends to guide players directly to the right workspace destination in 1 click.

## Tasks
1. **Backend — Deterministic Trend Navigator (`backend/app/analytics/coach_navigator.py` + `GET /api/overview/next-steps`):**
   - Inspects recent trends (`get_player_overview`, `get_player_habits`, `get_repertoire_tree` leaks, and `training_drills` due counts per theme).
   - Emits up to 3 prioritized `CoachNextStepItem` items, each with `id`, `title`, `reason`, `badge`, `action_label`, and structured `target: CoachNavigationTarget`:
     - `kind`: `"train_theme" | "repertoire_leak" | "study_guide" | "opening_guide" | "games_drilldown" | "overview_section" | "analyze" | "analyze_batch"`
     - Optional typed params (`theme_key`, `study_slug`, `opening_family_key`, `opening_color`, `repertoire_color`, `repertoire_moves_uci`, `overview_section`, `drilldown`).
2. **Backend — Verified AI Coach Navigation Actions (`prompts.py`, `verifier.py`, `service.py`, `schemas.py`):**
   - Add `navigation_actions: list[CoachNavigationActionRead]` to `CoachingMessageRead` / `OverviewCoachBriefRead` (optional, backward-compatible with cached DB JSON!).
   - Teach `build_overview_brief_prompt` and `build_overview_qa_prompt` about the 5 ChessCoach workspaces (`Overview`, `Games`, `Study`, `Train`, `Analyze`) and structured `recommended_routes`.
   - Deterministically validate every LLM-emitted route in `verifier.py` against real study slugs, real opening families, real due/known drill themes, and valid overview sections — dropping any hallucinated or malformed route! Also auto-derive verified navigation targets for `OverviewCoachBrief` priorities when applicable.
3. **Backend Tests (`backend/tests/test_spec017_coach_navigator.py`):**
   - Test `GET /api/overview/next-steps` across due drills, recurring opening leaks, recent declining habits, and unanalyzed games.
   - Test `verifier.py` allowlist enforcement (accepts valid routes, strips unknown slugs/themes/tabs).
4. **Frontend — Newcomer Intro (`AppIntroModal.tsx`, `OnboardingView.tsx`, `TopStudioBar.tsx`, `App.tsx`):**
   - Quiet 3-line preview of ChessCoach capabilities on `OnboardingView`.
   - 4-step editorial Warm Study Room walkthrough modal (`AppIntroModal.tsx`) triggered once per user on first entry after connecting an account (`localStorage` key `chesscoach_intro_seen_v1:<userKey>`), dismissible via Skip / Esc / Get started, and re-openable anytime from `"App guide"` in `TopStudioBar`.
5. **Frontend — Trend-Driven Navigation UI (`CoachNextStepsStrip.tsx`, `OverviewView.tsx`, `OverviewCoachBrief.tsx`, `FloatingCoachDrawer.tsx`, `App.tsx`):**
   - Hairline editorial **"Coach's Next Steps"** strip at the top of `Overview → Summary` with 1-click navigation to `Train` (pre-filtered by theme), `Overview → Openings → Repertoire Tree` (pre-loaded at the exact leak), `Study` (exact guide), `Games` (filtered drilldown), or `Analyze`.
   - Render verified clickable navigation buttons inside `OverviewCoachBrief` priorities & Q&A replies AND inside `FloatingCoachDrawer` overview coach messages.
6. **Full Verification & Local Smoke Test:**
   - Backend `ruff` + `pytest`, frontend `tsc --noEmit` + `vitest` + `vite build`, rebuild local Docker stack & smoke-test live endpoints.
