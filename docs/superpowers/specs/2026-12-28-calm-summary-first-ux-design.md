# Calm, Summary-First UX & Clear Next-Step Redesign (Approach A)

**Date:** 2026-12-28
**Status:** Proposed — awaiting approval

## 1. Intent & Why

ChessCoach already produces genuinely useful coaching insights (rating trends, tactical/strategic habits, opening leaks, spaced-repetition mistake drills, study guides, and live-game progress). Right now, however, almost every screen dumps all of its controls, metrics, and explanatory copy at full density simultaneously:

- **Overview (`Summary`)** opens with 5 top tabs, 5 sub-tabs, 4 always-visible filter dropdowns, 3 equal-weight `"Where to go next"` cards, a rating chart with 4 speed tabs, 6 dense multi-line `"Notable shifts"` with parenthetical stats, and a 13-row `"How games end"` grid. A returning player does not immediately know what single thing to do first.
- **Study** scrolls nearly 4,000px on `All phases`, duplicates recommended guides immediately underneath in the full catalog, repeats the same recent-game count twice per card, and carries a long explanatory header subtitle.
- **Train** shows redundant category explanation text above the board and renders the full `"Progress in live games"` table open underneath the drill board.
- **Overview sub-tabs (`Openings`, `Performance`, `Habits`)** open every secondary table and breakdown at once instead of leading with a summary and disclosing details on demand.

**Core principle:** Keep 100% of the useful data and coaching power, but organize every screen around **one clear focal point + short self-evident labels + progressive disclosure** so nothing feels scattered or overwhelming.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- **Unmistakable entry point:** Within 2 seconds of landing on `Overview`, the player sees **one clear primary action** ("Today's Focus") with a single primary CTA button, plus at most 2 quiet secondary suggestions.
- **Summary-first density:** Every page opens calm and scannable above the fold, showing top summaries first and tucking secondary lists/tables behind clean expanders (`Show all`, `Show details`, `Filters`).
- **Self-evident copy:** Cut explanatory filler sentences, duplicated counts, and verbose inline statistical footnotes; let clean titles, tabular numbers, and progressive disclosure speak for themselves.
- **Zero lost information or broken routes:** Every existing insight, drill-down, Coach navigation action, and 5-tab URL stays intact and reachable in one click.

### Non-Goals
- No backend API contract changes, database schema changes, or analytics math changes.
- No top-level navigation restructuring (keep `Overview`, `Games`, `Study`, `Train`, `Analyze` and Overview's `Summary`, `Openings`, `Performance`, `Habits`, `Coach` sub-tabs).
- No redesign of `BoardStage` chess board interactions, `AnalysisLabView` engine controls, or `DrillBoardStage` grading mechanics.

### Anti-Goals
- Do **not** hide or delete useful insights permanently — everything hidden by default must be one obvious click away.
- Do **not** introduce new visual themes or break `docs/BRAND.md` (Warm Study Room palette, `Figtree` font, tabular numerals, calm non-hype tone).

---

## 3. Approaches Considered

1. **Approach A — "Today's Focus" Home + Summary-First Progressive Disclosure *(Selected)***
   - Keep the 5-tab architecture and all underlying data, elevate #1 recommended action into a single hero focal card on `Overview → Summary`, tuck filters and secondary tables behind clean toggles across `Overview`, `Study`, and `Train`, and trim repetitive copy.
   - *Why picked:* Directly solves both "I don't know where to go next" and "too much on each page" while preserving every feature, deep link, and test contract.
2. **Approach B — Restructure Into 3 Top-Level Workspaces (`Today`, `Games`, `Insights`)**
   - *Why not:* Larger routing/deep-link rewrite across the app and adds extra clicks to reach `Study` and `Analyze` for returning users.
3. **Approach C — Copy Diet & Collapsible Sections Only**
   - *Why not:* Leaves `Overview` leading with 3 competing equal-weight cards and stats rather than giving one clear next step.

---

## 4. Detailed Design by Screen

### 4.1 Landing Page (`Overview → Summary`)
1. **Compact Header & Collapsible Filters (`OverviewView.tsx`)**
   - Subtitle condenses to a clean scannable slice summary (e.g. `Last 30 games · 5,516 rated` — drop `"Comparing your last 30 games against 5,486 earlier games"`).
   - Collapse the 4 desktop/mobile filter dropdowns (`Source`, `Time control`, `Color`, `Rated`, `Window`) behind a single **`Filters`** toggle button next to `Weekly brief` (showing a subtle brass dot + active filter count when non-default filters are applied). Clicking `Filters` reveals the clean inline filter strip + a quiet `Reset` link when modified.
2. **Single Hero "Today's Focus" (`CoachNextStepsStrip.tsx`)**
   - Promote `steps[0]` into one clear focal banner at the top of `Summary`:
     - Quiet eyebrow: `TODAY'S FOCUS` + right-aligned metric badge (e.g. `Today: 0 of 10`).
     - Crisp title (e.g. `Drill Undefended piece from your games`) + concise 1-line reason.
     - One unmistakable brass CTA button (`Start training →` / `Open Train · Undefended piece →` / `Analyze latest 50 →`).
   - Render `steps[1..2]` underneath on a single quiet secondary row (`Also ready:` followed by compact inline links with subtle arrows — no full multi-line boxes competing with #1).
3. **Focused Snapshot Row (`RatingTrajectoryChart` + `KeySignalsSection`)**
   - Left (`lg:col-span-8`): `RatingTrajectoryChart` unchanged (already clean & visual).
   - Right (`lg:col-span-4`): Rename `"Notable shifts"` → **`Key takeaways`**.
     - Show **top 3 takeaways** by default.
     - Clean up each row: bold magnitude + headline + compact detail (drop repetitive `· moderate confidence` suffix from the collapsed list; keep confidence as a subtle `title` tooltip or visible when expanded).
     - When `signals.length > 3`, show a quiet **`Show all {n} takeaways`** toggle button below the 3rd item.
4. **Relocate `"How games end"` (`ArchiveTrendsSection.tsx`)**
   - Remove `ArchiveTrendsSection` from `Summary` so the landing page ends cleanly right after the Rating + Key takeaways row (fits ~1 screen height on desktop instead of 1,590px+).
   - Place `ArchiveTrendsSection` inside `Overview → Performance` as a collapsed-by-default **`How games end`** disclosure section (showing a 1-line summary like `2,721W · 206D · 2,589L` in the header bar).

### 4.2 Overview Sub-Tabs (`Openings`, `Performance`, `Habits`)
- **`Openings` (`OpeningsSection.tsx`):**
  - On `Families` sub-tab, show the **top 8 openings** by default with a **`Show all {n} openings`** toggle button underneath so long histories don't create a giant wall.
  - Keep `Repertoire Tree` sub-tab unchanged (already focused on one board + tree).
- **`Performance` (`EngineTrendsSection.tsx`):**
  - Keep top-level Accuracy by Phase + Error Rate summary visible immediately.
  - Group secondary sections (Conversion, Defensive resilience, Time management) under a clean **`More breakdowns`** disclosure toggle (or individual lightweight collapsible headers showing the headline metric right on the collapsed bar, e.g. `Winning conversion · 73%`, `Time management · …`), plus the relocated collapsed **`How games end`** section at the bottom.
- **`Habits` (`HabitsView.tsx`):**
  - Keep Error Nature summary + top 3 Tactical & Strategic motifs visible immediately (with `"Show all"` toggle when a list has > 3 items).
  - Render `Endgame Playbook` and `Tilt & Session Fatigue` as collapsible sections (collapsed by default with their 1-line summary count/headline visible in the section header so nothing feels hidden, yet the page stays short and scannable).

### 4.3 Study (`StudyView.tsx`)
- **Clean header:** Simplify subtitle to just the level summary (`Improver (900–1399)` or `Auto · Club (1510 Rapid)`), removing the long descriptive sentence.
- **No duplicate counts on cards (`PhaseGuideCard`):** Show the recent/matching game count **once** (top-right pill only) and remove the repeated count in the card footer (`3 scenarios` stays quiet if helpful, or single clean meta line).
- **Calm `All phases` view (eliminates the ~4,000px scroll wall):**
  - Top: **`Recommended for you`** showing up to **3** prioritized guides cleanly (concise header — drop `"Prioritized for … · Last 50 analyzed games"` clutter).
  - Below: **`Browse by phase`** — render the 4 phase sections (`Checkmates & tactics`, `Middlegame plans`, `Endgames`, `Openings`) as **collapsible accordion sections collapsed by default** (each showing its title + guide count, e.g. `Checkmates & tactics · 6 guides ▸`), excluding guides already shown in `Recommended for you` from duplicate prominence when viewing `All phases` (while keeping all guides visible when you switch directly to a specific phase tab like `Tactics & mates` or `Openings`).

### 4.4 Train (`TrainView.tsx` + `VerifiedImpactSection.tsx`)
- **Board & daily goal immediately up front:**
  - Remove the redundant 1-line category filler description above the board (`"Mixed workout — randomized across tactics, strategic habits, endgames, and openings from your games"`).
  - Keep `Shuffle mix` cleanly tucked right inside/beside the `DailyGoalStrip` header (or top-right of the tab strip) when in `All due` mode.
  - Tighten `PageHeader` subtitle to compact stats only when present (`18 mastered · 72.5% clean · Improver`).
- **Collapsible `"Progress in live games"` (`VerifiedImpactSection.tsx`):**
  - When themes exist, render a **collapsed summary bar by default** beneath the drill board:
    `Progress in live games · 9 themes tracked · 0 verified yet   [Show details ▾]`
    (or if `verifiedCount > 0`: `Progress in live games · 2 verified · 7 early/collecting   [Show details ▾]`).
  - Clicking expands the full table/cards cleanly (and keeps the verification criteria note inside the expanded panel instead of cluttering the collapsed header).
  - Keep the empty/suggested-themes state lightweight when the player hasn't drilled yet.

---

## 5. Architecture & Implementation Boundaries (What's Left to the Builder)

- **Shared Disclosure Pattern:** Build one tiny, reusable Warm Study Room `<CollapsibleSection>` component (`frontend/src/components/CollapsibleSection.tsx`) with `title`, optional `summary`, `defaultOpen`, `ariaLabel`, and crisp hairline border + chevron (`ChevronDown` / `ChevronRight`) so `Overview`, `Performance`, `Habits`, `Study`, and `Train` share identical calm interaction grammar and keyboard accessibility (`aria-expanded`).
- **Preserve All Test Contracts & Accessibility:** Keep existing `data-*` attributes (`data-coach-next-steps="true"`, `data-daily-goal-strip="true"`), `role="tablist"`/`role="tab"`, and ARIA landmarks intact; update unit tests where default-collapsed sections or renamed headings (`Key takeaways`) change initial SSR markup, and add tests proving every collapsed section expands cleanly to expose all data.
- **Responsive & Mobile Check:** Verify desktop (`1440x900`) and phone (`390x844`) layouts in Playwright after implementation to confirm dramatically reduced above-the-fold density and zero regressions in `"Ask coach"` clearance.
