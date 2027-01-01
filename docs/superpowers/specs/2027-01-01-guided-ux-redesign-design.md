# Chess Study Room — Guided UX & Drill Feedback Redesign

**Date:** 2027-01-01  
**Status:** Ready for User Approval (Builder Check Passed & Incorporated)

---

## 1. Intent & Why

Two real beta tests (founder + external tester) surfaced the same core problem: opening Chess Study Room feels like landing in a dense analytics suite with too many overlapping tabs (`Overview`, `Games`, `Study`, `Train`, `Analyze` plus 5 subtabs inside `Overview`, 5 inside `Study`, and 5 inside `Train`). Average players who just finished a few games don't know where to go or what to do next.

In addition, active drills have two critical usability gaps:
1. Feedback for incorrect and correct moves is too quiet and easy to miss — especially on mobile (`375px`), where the chessboard fills the viewport and feedback banners + retry/next buttons sit scrolled off-screen below the board.
2. Explanations rarely explain *why* a specific candidate move fails (e.g., the opponent's refutation) or *why* the winning move works (material gain, fork, saving an attacked piece, stopping a mate/threat).

**Core Product Shift:** Move from *"self-explore 20 views"* to a **guided 3-step daily plan (`Today`)** with automatic step completion, next-step hand-offs, a collapsed 4-tab navigation, and unmistakable visual + plain-English drill feedback on both desktop and mobile.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- **Zero-ambiguity landing (`Today`):** On open, users immediately see a numbered 3-step daily plan (`~10 min`) built from their own games, with automatic checkmarks (`✓`) and clear Start/Continue actions — no rating charts, filter bars, or subtabs on the home screen.
- **Guided hand-offs across the session:** Entering a step from `Today` shows a calm top **Guided Session Strip** (`Today's plan · Step 2 of 3`) that celebrates step completion and offers a single `Continue to Step 3 →` button so the user never has to self-navigate.
- **4 clean, non-overlapping top-level tabs:** `Today` · `Games` · `Practice` · `Insights`. Every existing capability stays accessible within 1–2 clicks without duplication.
- **Unmistakable drill feedback (desktop + mobile):** Immediate color-coded verdict banner (`Incorrect` / `Solid, sharper available` / `Correct`) positioned so mobile users see the verdict, *why*, and primary button (`Try again` / `Next drill`) **without scrolling**, backed by concrete `python-chess` + Stockfish explanations (refutation move + visual arrow on incorrect moves; concrete tactical/defensive reason on correct moves).
- **Clear guidance on every screen:** Plain-English 1-line prompts on `Games`, `Practice`, `Repertoire Trainer`, and updated 4-step floating newcomer tour.

### Non-Goals
- Do **not** remove any existing backend capability (Stockfish analysis, AI Coach, Repertoire Tree, Analysis Lab, Board Editor, Syzygy Tablebase, PGN export/upload, Habits/Tilt/Endgames, Study Guides).
- Do **not** introduce LLM calls into real-time drill grading (explanations must remain instant, deterministic, and 100% engine-truthful using `python-chess` + Stockfish).
- Do **not** add streaks with punitive reset anxiety, XP leaderboards, or loud confetti animations (keep the calm Warm Study Room palette and tone from `docs/BRAND.md`).

### Anti-Goals (Failure Conditions)
- A user opens `chessstudyroom.com` and still sees charts/filters before knowing what to do first.
- A mobile user (`375px`) makes a wrong move in a drill and cannot immediately see that it was wrong, why it was wrong, and how to retry without scrolling.
- Completing a step in `Today` doesn't persist across page reloads or doesn't tell the user what comes next.
- Existing URL deep links (`?tab=overview`, `?tab=study`, `?tab=train`, `?tab=analyze`, `?tab=games&game=...`) break for bookmarked links or emails.

---

## 3. Approaches Considered

| Approach | Summary | Trade-offs |
|---|---|---|
| **A. Guided `Today` Plan + 4 Clean Tabs *(Chosen)*** | Make `Today` a calm 3-step daily checklist (`Review last game` → `5 mistake drills` → `1 opening leak or guide`) with automatic progress checkmarks and top hand-off strip; consolidate nav to `Today`, `Games`, `Practice`, `Insights`. | Moves charts off the home screen (1 click away in `Insights`) and adds lightweight daily-plan state, while reusing all existing boards/views cleanly and allowing flexible order if desired. |
| **B. Single-Button Full-Screen Workout Runner** | Home is a single `"Start 10-min workout"` button running a locked sequential player across game review + drills + openings; 3 tabs (`Today`, `Games`, `Explore`). | Simplest possible tunnel, but requires a heavy separate session runner and feels rigid if a player wants to skip straight to drills or inspect a game. |
| **C. Trimmed Dashboard Home + 3 Action Cards** | Keep charts on Home with 3 action cards above; merge `Study`/`Train`/`Analyze` into `Practice`. | Fastest to build, but still mixes metrics with actions and lacks a clear `1 → 2 → 3 → Done` routine, leaving indecisive users still unsure where to start. |

**Decision:** User explicitly selected **Approach A** with strong emphasis on keeping the experience **guided** (never expecting users to self-explore) and upgrading **drill move feedback** (especially on mobile).

---

## 4. Information Architecture & Navigation

### 4.1 Four Top-Level Tabs (Replaces 5 Tabs)

| New Tab | Purpose (User Intent) | What Lives Inside |
|---|---|---|
| **`Today`** *(default home)* | *"Tell me exactly what to do right now."* | Guided 3-step daily checklist, 1-line current top pattern summary + link to `Insights`, quiet sync/analysis progress only if actively running or low coverage. Zero charts, zero filter bars, zero subtabs. |
| **`Games`** | *"Review my played games."* | Existing Game Rail + Hero Board + Scoresheet + `Moves \| Coach` + `Quiz Me` + `Export PGN`, plus a quiet action bar on analyzed games (*"2 key mistakes — Step through mistakes"* or *"Quiz me on this game"*) so users immediately know how to review a game. |
| **`Practice`** | *"Keep practicing beyond today's plan."* | 4 clean subtabs with 1-line subtitles: **`Mistake Drills`** (TrainView) · **`Opening Trainer`** (RepertoireTreeView) · **`Study Guides`** (StudyView) · **`Free Board`** (AnalysisLabView: board editor, custom analysis, sparring, tablebase). |
| **`Insights`** | *"See my rating, openings, and patterns."* | Existing Overview analytics cleanly grouped: **`Summary`** (Rating chart + Recent score + Key takeaways — `<CoachNextStepsStrip>` is **removed** here so `Today` is the single home for guided next steps, while `/api/overview/next-steps` stays intact on the backend) · **`Openings`** (Opening families table + direct **`Open Opening Trainer →`** button; duplicate `Repertoire Tree` subtab removed) · **`Habits`** (Leaks, Endgames, Tilt) · **`Performance`** (Phase accuracy, conversion, clock) · **`AI Coach`** (Overview Coach Brief). |

**`Practice → Opening Trainer` controls *(design call)*:** Includes its own `White | Black` switcher and existing `Recency` selector (`All time` / `Last 90 days` / `Last 30 days`), inheriting default slice (`all` platforms, `all` speeds, `rated_only`) from `App.tsx`'s shared filter state so users don't need to configure analytics filters before drilling openings.

### 4.2 Legacy URL & Deep-Link Compatibility
Preserve all existing query parameters cleanly in `frontend/src/utils/navigation.ts`:
- Default `/` (no `?tab`) → `Today`.
- `?tab=overview` → maps to `Insights` (preserving `&section=summary|openings|performance|habits|coach`; note `?tab=overview&section=openings` with a repertoire jump action routes directly to `Practice → Opening Trainer`).
- `?tab=train` → maps to `Practice` (`subtab=drills`, preserving `&category=` and `&theme=`).
- `?tab=study` → maps to `Practice` (`subtab=guides`, preserving `&phase=` and `&guide=`).
- `?tab=analyze` → maps to `Practice` (`subtab=board`).
- `?tab=games` → maps to `Games` (preserving `&game=`, `&ply=`, `&quiz=`).
- New canonical URLs: `?tab=today`, `?tab=games`, `?tab=practice&mode=drills|openings|guides|board`, `?tab=insights&section=summary|openings|habits|performance|coach`.

### 4.3 Mobile Navigation & Tour
- **Top Studio Bar (`TopStudioBar.tsx`):** With 4 short labels (`Today`, `Games`, `Practice`, `Insights`), the nav fits cleanly on `375px` mobile without horizontal clipping or cramped tabs.
- **Floating Newcomer Tour (`AppIntroModal.tsx`):** Shrink from 6 dense steps to **4 plain-English 1-sentence steps** (`Today`, `Games`, `Practice`, `Insights`) matching the new tabs (and bump storage key to `chesscoach_intro_seen_v2:` only if desired — builder call: keep `v1` for existing users or show a quiet 1-time note? Settle cleanly: keep `v1` so returning users aren't interrupted by a modal, while new users see the updated 4-step tour, and anyone can reopen via `Account menu → App guide`).

---

## 5. Guided `Today` Plan & Session Loop

### 5.1 Backend API: `GET /api/today/plan` & `POST /api/today/complete-step`

A dedicated lightweight endpoint returns today's personalized 3-step plan for the user's local calendar day (`tz` / `tz_offset_minutes`, reusing `resolve_local_day_bounds` from `app/training/daily_goal.py`).

#### Step Status Contract & Edge States *(design call)*
Each step in `GET /api/today/plan` carries `status: "pending" | "completed" | "locked"`.
- **Empty archive (`total_games == 0`, e.g., mid-initial-sync):** `Today` renders a single calm syncing/empty card instead of an empty 3-step checklist.
- **Synced but unanalyzed (`total_games > 0` and `analyzed_games == 0`):**
  - Step 1 (`pending`): **"Analyze your recent games"** with inline `Analyze latest 50` button / live progress.
  - Step 2 (`locked`): **"Practice 5 mistake drills"** — *"Unlocks once your first games finish analyzing."* (Never vacuously marked `completed` when `step_target == 0`.)
  - Step 3 (`pending`): Falls back immediately to a rating-calibrated **Study Guide** so the user can still learn while Stockfish runs.
- **All drills caught up (`analyzed_games > 0`, `total_due == 0`, `practiced_today == 0`):** Step 2 renders as `completed` with `"All caught up — no drills due today"` and a quiet `"Practice ahead"` link.

#### Step Selection Logic (Deterministic, Fast, Zero-LLM)
1. **Step 1 — Review a Recent Game** *(or Analyze Games when `analyzed_games == 0`)*
   - **Normal case (`analyzed_games >= 1`):** Pick the user's **most recent analyzed game** (within last 30 days, or newest analyzed overall) that has `>= 1` serious mistake (`blunders + mistakes + missed_opportunities >= 1`). If the newest analyzed game was clean, pick the most recent analyzed game with a mistake within the last 10 analyzed games; if all recent games are clean, pick the newest analyzed game.
   - **Subtitle:** `vs. {opponent} ({date}) · {N} key mistakes found` (or `Clean game · inspect your best ideas`).
   - **Action:** Opens `Games` directly at that game's **first critical mistake ply** (or move 1 if clean), with Guided Session Strip active.
   - **Completion condition *(design call)*:** Never auto-completes on initial page load. Auto-completes immediately if the user resolves at least 1 `Quiz Me` item on that game; otherwise, the Guided Session Strip always shows **`Done reviewing ✓`** (quiet initially, softly highlighted in brass once the user steps/inspects at least 1 move after opening), persisting via `POST /api/today/complete-step` so 1-mistake and clean games never dead-end.

2. **Step 2 — Practice 5 Mistake Drills**
   - **Target:** Focused daily plan step target = **`5` drills** (when `total_due + practiced_today > 0`, `step_target = min(5, practiced_today + total_due)`). `DailyGoalStrip` in `Practice → Mistake Drills` continues to allow practicing 10+ drills for extra volume, while Step 2 in Today's Plan completes at **5 distinct drills practiced today** (`step_target > 0 and practiced_today_count >= step_target`) so the core daily session stays ~10 minutes.
   - **Subtitle:** Focuses on the user's top recent theme (using the recent-50-games `_top_due_drill_theme`), showing live progress: `Focused on {theme} & recent games · {practiced}/{target} done today`.
   - **Action:** Opens `Practice → Mistake Drills` (defaulting to `All due` for variety, or the highlighted theme if clicked) with Guided Session Strip active.
   - **Completion condition:** Derived server-side from `count_distinct_drills_practiced_today >= step_target` (or caught-up state above).

3. **Step 3 — Fix 1 Opening Leak *(or Walk Through 1 Study Guide)***
   - **Same-day reload pinning *(design call)*:** First check if the user already has a `RepertoireDrillProgress` row with `last_practiced_at` inside today's local day bounds (`mode` either `"leaks"` or `"line"`, clean or not — completing a repertoire drill line counts as today's effort, while `clean=True` advances SM-2 mastery faster). If so, **pin Step 3 as `completed` for the rest of today** showing that practiced opening/leak (so reloading after finishing your sole leak never flips Step 3 back to an incomplete Study Guide!).
   - **Cross-day leak eligibility *(design call)*:** Otherwise, scan recurring opening leaks from `get_repertoire_tree` (White & Black) excluding leaks that already have a `RepertoireDrillProgress` row with `due_at > now` (recently practiced or mastered and not yet due). Pick the highest-impact remaining leak:
     - Title: `Fix 1 opening leak`
     - Subtitle: `{Opening Name} ({Color}) · avoid {played_san} (played in {N} games)`
     - Action: Opens `Practice → Opening Trainer` directly into `Drill leaks` mode for that color.
   - **Fallback choice (when no unpracticed/due recurring opening leaks exist, or `analyzed_games == 0`):**
     - Title: `Walk through 1 short study guide`
     - Subtitle: Top recommended Study Guide from the user's recent habits/rating band (`{Guide Title} · ~3 min`).
     - Action: Opens `Practice → Study Guides` directly into that guide.
     - Completion condition: Persisted via `POST /api/today/complete-step` when the user steps to the end of a scenario or clicks `Mark done ✓` in the Guided Session Strip.

#### Persistence Table (`daily_plan_completions` — Migration `0012_daily_plan_completions`)
Only Steps 1 (game review) and 3-fallback (study guide) need explicit completion records, because Step 2 (drills) and Step 3-primary (repertoire leak) are already derived directly from `training_attempts` and `repertoire_drill_progress`!
- Table `daily_plan_completions`:
  - `id: int` PK
  - `user_id: int` FK `users.id` (`ON DELETE CASCADE`)
  - `local_date: str` (`String(10)`, `YYYY-MM-DD`)
  - `step_key: str` (`String(32)`, `'review_game' | 'study_guide'`)
  - `target_ref: str | None` (`String(128)`, e.g. `game_id` or `guide_slug`)
  - `completed_at: datetime` (`UTCDateTime`)
  - Unique constraint `(user_id, local_date, step_key)`
- **Result:** Reopening the site on any device on the same local day shows the exact saved `✓` checkmarks for all 3 steps!

### 5.2 Guided Session Strip (Anti-Lost Mechanism)
When a user clicks any step on `Today`, `App.tsx` tracks `activeGuidedStep: 1 | 2 | 3 | null` and renders a sleek, single-line **Guided Session Strip** directly under the Top Studio Bar:
- **While working on a step:**
  - Left: `Today's plan · Step 2 of 3 — Practice 5 mistake drills (3/5)`
  - Right: `← Today` (plus for Step 1 in `Games` or Step 3 Study Guide, a quiet `Mark done ✓` button once they've stepped through at least one move/mistake).
- **The instant a step completes:**
  - Strip shifts gently to Warm Study Room sage (`#141D18` bg, `#2A4234` border):
  - `✓ Step 2 complete — Next up: Step 3 · Fix Sicilian leak` + primary brass button **`Continue to Step 3 →`** (or **`Finish today's session →`** after Step 3, returning to `Today` with the calm completion summary).
- **If the user clicks a top nav tab manually** (e.g., jumps to `Insights`), `activeGuidedStep` clears cleanly so it never feels naggy or stuck.

### 5.3 Calm `Today` Screen Layout
- **Greeting & status header:** `Good {morning/afternoon/evening}, {name}` + right-aligned `0 of 3 complete` (or `All 3 done today ✓`) + single compact rating pill (`Rapid 1,503`).
- **The 3-step numbered plan card** (single cohesive container with hairline dividers — not 3 competing floating boxes):
  - Completed steps show a muted sage `✓`, struck/quiet subtitle, and a quiet `Review again` link.
  - The **next incomplete step** is highlighted with a subtle brass left indicator (`2px #C89B54`) and the **only** solid brass CTA button on the page (`Start →` / `Continue →`), so the user's eye lands on **one exact button**.
  - Later incomplete steps show a quiet secondary outline button so users *can* jump out of order if they want, without competing visually with the next step.
- **Below the plan (quiet 1-line summary):**
  - If `all 3 steps done`: Calm completion summary card (`"Nice work — today's session is complete."` with 2 quiet links: `Keep practicing drills` · `Explore your insights`).
  - Otherwise: Single-line quiet insight footer (`Top recent pattern: Hanging pieces in the middlegame · View full insights →`), plus a small non-intrusive notice only if `analyzed_games < total_games` and analysis is paused/low.

---

## 6. Drill Feedback & Mobile Visibility Overhaul

This addresses the user's explicit feedback: *"the drills should tell me if I made an incorrect move. It should be more apparent why it's an incorrect move, and if it's a right move, it should also explain why that's a right move. It's just a little small text that's currently a bit hidden, especially in mobile view."*

### 6.1 Concrete Chess Explanations in Backend (`backend/app/training/grader.py` & `app/training/explainer.py`)
Create a pure deterministic `python-chess` move explainer (`backend/app/training/explainer.py`) used by `grade_candidate_move()` — **zero extra Stockfish calls, zero LLM latency, 100% verified against the actual board**.

#### A. Explaining WHY an Incorrect Move Fails
When `verdict == "missed"`:
1. Extract the opponent's best refutation move (`ref_uci`, `ref_san`, and continuation `ref_line_san`) directly from:
   - `eval_res.best_move_uci` / `eval_res.top_pvs[0]` (already computed by `evaluator.evaluate()` when grading the candidate move!), OR
   - Stored `refutation_uci` when the user repeated their original game blunder, OR
   - For stored-MultiPV misses (when `pv_hit` came from `top_pvs` without calling live Stockfish), extract the opponent's 2nd ply from `top_pvs[i]["san_line"][1]` if present!
2. Inspect `board_after` (the position after the user's wrong move) + `ref_move` using `python-chess` to generate a **concrete plain-English `why_wrong` explanation**:
   - **Allows forced mate:** `"Allows checkmate in {N} starting with {ref_san}."`
   - **Loses a piece immediately (capture on refutation):** Check if `board_after.is_capture(ref_move)` — identify the captured piece (`queen`, `rook`, `bishop`, `knight`, `pawn`) and whether it's undefended or higher-value than the attacker: e.g., `"Allows {ref_san}, winning your {piece} on {sq}."` (or `"Drops your {piece} on {sq} to {ref_san}."`)
   - **Allows a fork / double attack:** After pushing `ref_move`, check if the moved opponent piece attacks `>= 2` player pieces that are either King, Queen/Rook, or undefended: `"Allows {ref_san}, forking your {target1} and {target2}."`
   - **Allows a check winning material or forcing king flight:** If `ref_move` gives check (`+`), inspect the follow-up capture or check: `"Allows {ref_san}, putting your king in check and seizing the initiative."`
   - **Misses forced checkmate (when `had_mate_in_1` or `had_mate_in_2`):** `"Misses a forced checkmate — look closely at your checks."`
   - **Repeated game blunder:** Prefix cleanly: `"Same blunder as in the game ({cand_san}). "` + concrete refutation reason above.
   - **Positional / deeper tactical loss fallback:** `"Allows {ref_san}, costing {loss:.0f}% win chance. {theme_cue}"`
3. **Visual board refutation arrow on incorrect move (Zero-Spoiler Safe):**
   - Add `refutation_move_uci: str | None = None` and `refutation_move_san: str | None = None` to `GradeOutcome` and `MoveGradeResponse` (additive optional fields).
   - On a **1st miss** (unresolved, zero-spoiler): NEVER reveal `best_move_uci` — **DO** return `refutation_move_uci` / `refutation_move_san` so the frontend can draw a crisp **red threat arrow showing the opponent's punishing reply right on the board** while the user's wrong piece is held in place! That visually shows *why* their move fails without giving away the answer!

#### B. Explaining WHY the Right Move Works
When `verdict == "solved"` (or on `"reveal"` / `"accept_playable"` / 2nd miss):
Inspect `board_before` + `winning_move` (plus `played_game_uci` & `refutation_uci` if available) using `python-chess` to generate a **concrete plain-English `why_right` explanation** (replacing generic `"Nf3 develops a piece"` fallbacks):
1. **Immediate checkmate:** `"{san} delivers checkmate."`
2. **Forced mate sequence:** `"{san} starts a forced checkmate in {N} ({pv_preview})."`
3. **Wins material / captures undefended or higher-value piece:** `"{san} wins Black's {piece} on {sq}."` (and if it also gives check: `"{san} wins the {piece} on {sq} with check."`)
4. **Creates a fork / double attack:** `"{san} forks {opp}'s {target1} and {target2}."`
5. **Escapes an attack / saves a hanging piece:** Check if `from_sq` was attacked by the opponent and undefended/under-defended before the move, and is safe after: `"{san} moves your threatened {piece} to safety on {to_sq}."`
6. **Defends a threatened piece or stops the opponent's game threat (`refutation_uci`):** Check if `refutation_uci` was legal/winning after the game blunder and is now blocked/covered/captured by `winning_move`: `"{san} defends your {piece} on {sq} and stops {ref_san}."`
7. **Castling / king safety / pawn promotion / central control:** Specific concrete description (e.g., `"{san} castles to get your king to safety and activate the rook."` or `"{san} promotes your pawn to a queen."`).
8. **Compare with the game blunder (when available):** Append a concise comparison sentence if helpful: `"Unlike {played_san} in your game, this avoids {ref_san}."`
9. **Show short continuation line** (`best_line_san`, e.g., `Best line: 1. Qxe5+ Kf8 2. Qxh8`) cleanly right inside the explanation card!

### 6.2 Prominent, Impossible-to-Miss Verdict Banner (Desktop + Mobile)
Redesign `DrillBoardStage.tsx` (and apply the same banner pattern to `RepertoireTreeView.tsx` and `Quiz Me` in `BoardStage.tsx`):

1. **Above-the-Board Verdict Banner (Always Visible Without Scrolling on Mobile & Desktop):**
   - Place a dedicated, high-clarity **Feedback Slot directly above the board on mobile (`< lg`)** — and prominently at the top of the right-hand coaching panel on desktop (`>= lg`), with **bold color-coded surface + icon + clear verdict title + concrete explanation + primary action button right inside the banner**:
     - **Incorrect (1st miss):** Tinted crimson surface (`bg-[#261616] border-[#6E3434]`), `XCircle` icon (`#E38585`), bold title **`Incorrect · {cand_san}`**, concrete 1–2 line reason (*"Allows `Qxd4+`, winning your knight on d4."*), and an inline **`Try again`** button right inside the banner! Plus the **red refutation arrow** drawn live on the board from the opponent's punishing piece to its target!
     - **Incorrect (2nd miss / Answer revealed):** Tinted crimson/neutral surface (`bg-[#221818] border-[#5B3333]`), bold title **`Not quite · Best move was {best_san}`**, concrete reason explaining *why* `{cand_san}` failed AND *why* `{best_san}` works, plus inline **`Next drill →`** and **`Play fix`** buttons!
     - **Solid, sharper available (`playable`):** Tinted warm brass surface (`bg-[#231D13] border-[#6B532B]`), `AlertCircle` icon (`#E2BD7C`), bold title **`Playable · {cand_san}`**, explanation, and inline **`Try sharper`** + **`Accept`** buttons!
     - **Correct (`solved`):** Tinted sage surface (`bg-[#14231A] border-[#2E5740]`), `CheckCircle2` icon (`#68A27E`), bold title **`Correct! · {cand_san}`** (or **`Best move! · {cand_san}`**), concrete 1–2 line explanation of *why* it works + next review interval (`Next review in 4 days`), and an inline **`Next drill →`** button right inside the banner!
   - **Mobile ergonomics (`375px`):** Because the verdict banner + `Try again` / `Next drill` button sit **directly above the board** (taking only ~88–110px), the user sees the verdict, *why*, the board with visual arrows, AND the next/retry button **all on one screen with zero scrolling**!
   - **Board-level instant pulse/ring:** Keep the subtle board highlight (`#CA6C6C` threat arrow on miss, `#68A27E` good highlight/arrow on solve) synchronized with the banner.

2. **Repertoire Trainer (`RepertoireTreeView.tsx`) Parity:**
   - Apply the exact same mobile-visible Verdict Banner directly above the board during an active repertoire drill so *"Known leak: Bc4 — you played this in 4 games averaging −15% wp. Try d4 instead."* and *"Correct! d4 — strong upgrade over Bc4."* + `Next line →` are immediately visible on mobile too.

---

## 7. Other Rough Edges Addressed in This Redesign

1. **`Games` Screen Guidance:** When an analyzed game is selected in `Games` (especially when entered from `Today` Step 1), show a quiet 1-line guidance bar above the scoresheet: e.g. `2 key mistakes in this game · [Jump to first mistake] · [Quiz me on mistakes]`, instead of dropping the user cold onto move 0 with no prompt.
2. **Cleaner `Practice` & `Insights` Sub-Navigation:**
   - `Practice` has 4 crisp tabs (`Mistake Drills` · `Opening Trainer` · `Study Guides` · `Free Board`), each with a 1-line plain-English subtitle.
   - `Insights` consolidates all analytics (`Summary` · `Openings` · `Habits` · `Performance` · `AI Coach`), removing the duplicate `Repertoire Tree` sub-view conflict by linking directly from `Insights → Openings` to `Practice → Opening Trainer` (or keeping `Repertoire Tree` right inside `Practice → Opening Trainer` where users drill openings!).
3. **Cleaner Onboarding & Post-Connect Flow:** Right after a new user links Chess.com/Lichess, they land directly on `Today` with Step 1 showing live analysis progress (`Analyzing your latest 20 games…`) and immediately transitioning into their 3-step plan the moment games are ready — zero blank dashboard confusion.
4. **No Accidental Backlog Overwhelm:** On `Today`, never show raw `3,200 due` backlog numbers — only show today's calm `0 of 3 steps` and `0 of 5 drills`.

---

## 8. Technical Architecture & Files Affected

### Backend
- **New:** `backend/app/training/explainer.py` — Pure deterministic `python-chess` move explainer (`explain_incorrect_move`, `explain_correct_move`) with unit tests covering checkmate, mate-in-N, piece capture/hanging piece, fork/double attack, saving attacked piece, stopping game refutation, castling/promotion, and fallbacks.
- **Update:** `backend/app/training/grader.py`, `backend/app/schemas.py`, `backend/app/api/training.py` — Wire `explainer.py` into `grade_candidate_move()`, extract opponent refutation UCI/SAN from `eval_res` or `top_pvs`, expose additive `refutation_move_uci` / `refutation_move_san` on `MoveGradeResponse` (zero-spoiler preserved on 1st miss).
- **New:** `backend/alembic/versions/0012_daily_plan_completions.py` + `DailyPlanCompletion` in `backend/app/models.py`.
- **New:** `backend/app/analytics/today_plan.py` + `backend/app/api/today.py` (registered in `backend/app/main.py`) — `GET /api/today/plan` and `POST /api/today/complete-step` returning structured 3-step plan, completion states, target metadata, and 1-line top pattern summary.

### Frontend
- **Update:** `frontend/src/utils/navigation.ts` — Support canonical 4-tab routes (`today`, `games`, `practice`, `insights`) + full backward-compatible parsing of legacy URLs (`overview`, `study`, `train`, `analyze`).
- **Update:** `frontend/src/components/TopStudioBar.tsx` & `frontend/src/components/AppIntroModal.tsx` — 4-tab top bar + streamlined 4-step tour.
- **New:** `frontend/src/components/today/TodayView.tsx` & `frontend/src/components/today/GuidedSessionStrip.tsx` — The calm 3-step `Today` home screen + persistent guided hand-off bar.
- **New:** `frontend/src/components/practice/PracticeView.tsx` — Unified `Practice` hub wrapping `TrainView` (`Mistake Drills`), `RepertoireTreeView` (`Opening Trainer`), `StudyView` (`Study Guides`), and `AnalysisLabView` (`Free Board`).
- **Update:** `frontend/src/components/overview/OverviewView.tsx` — Retitle cleanly as `Insights`, keeping `Summary`, `Openings` (table + button to `Practice → Opening Trainer`), `Habits`, `Performance`, `AI Coach`.
- **Update:** `frontend/src/components/train/DrillBoardStage.tsx` & `frontend/src/components/overview/RepertoireTreeView.tsx` — Prominent color-coded Verdict Banner (above board on mobile, top of coaching column on desktop), red opponent refutation arrow on 1st miss, concrete *why wrong* / *why right* explanation, inline `Try again` / `Next drill` buttons.
- **Update:** `frontend/src/components/BoardStage.tsx` — Quiet game-review prompt bar (*"N key mistakes · Jump to first mistake · Quiz me"*).
- **Update:** `frontend/src/App.tsx`, `frontend/src/api/client.ts`, `frontend/src/api/types.ts` — Default tab `today`, guided session state & hand-offs, API client functions (`getTodayPlan`, `completeTodayStep`), prefetching.

---

## 9. Decisions Left to the Builder
- Exact CSS spacing/icon sizing within the Warm Study Room token system (`#121110`, `#161513`, `#272420`, `#C89B54`, `#68A27E`, `#CA6C6C`, `Figtree`, zero monospace).
- Exact heuristics threshold tuning inside `explainer.py` (e.g., piece values `P=1, N=3, B=3, R=5, Q=9` for detecting winning captures and forks).
- Whether `OverviewView` keeps its filename or wraps cleanly under an `Insights` title (no unnecessary churn).

---

## 10. Verification Plan
- **Backend:** Unit tests for `explainer.py` (all tactical/defensive/mate patterns + zero-spoiler guarantee on 1st miss), `today_plan.py` (normal user, fresh user with 0 analyzed games, user with no opening leaks falling back to study guide, step completion persistence across local days), Alembic `0012` upgrade/downgrade/upgrade on live Postgres 16, `ruff check .`, full `pytest`.
- **Frontend:** TypeScript `tsc --noEmit`, updated unit tests for navigation legacy redirects, `TodayView`, `GuidedSessionStrip`, `PracticeView`, and `DrillBoardStage` mobile/desktop verdict banner rendering, full `vitest run`, `vite build`.
- **Visual E2E (Desktop `1280×800` + Mobile `375×812`):** Verify `Today` landing, clicking Step 1 → Step 2 → Step 3 guided hand-offs, incorrect drill move showing red Verdict Banner + refutation arrow + `Try again` visible without scrolling on mobile `375px`, and correct drill move showing green Verdict Banner + concrete reason + `Next drill` without scrolling.
