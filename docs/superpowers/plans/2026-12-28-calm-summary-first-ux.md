# Calm, Summary-First UX & Clear Next-Step Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Simplify `Overview`, `Openings`, `Performance`, `Habits`, `Study`, and `Train` around one clear focal action ("Today's Focus"), short self-evident labels, and progressive disclosure while keeping 100% of existing data, drill-downs, and deep links intact.

**Architecture:** Frontend-only refinement built on one shared accessible `<CollapsibleSection>` disclosure primitive (`frontend/src/components/CollapsibleSection.tsx`), elevating #1 next step into a hero card on `Overview → Summary`, collapsing filters and secondary stat tables by default with 1-line summaries on each toggle bar, deduplicating `Study` cards, and folding `Train`'s live-game progress table into a compact expandable bar.

**Tech Stack:** React 19, TypeScript, Tailwind CSS, Vitest, Lucide icons, Vite, Docker Compose (local preview on `http://localhost:4173`).

**Spec:** [2026-12-28-calm-summary-first-ux-design.md](file:///home/mohamed-raslan/chesscoach/docs/superpowers/specs/2026-12-28-calm-summary-first-ux-design.md)

## Global Constraints

- Zero backend API, schema, or analytics math changes.
- Keep all 5 top tabs (`Overview`, `Games`, `Study`, `Train`, `Analyze`) and Overview's 5 sub-tabs (`Summary`, `Openings`, `Performance`, `Habits`, `Coach`).
- Follow `docs/BRAND.md` strictly: Warm Study Room palette (`#121110`, `#161513`, `#EFECE6`, `#8E887E`, `#C89B54`, `#68A27E`, `#CA6C6C`), `Figtree` font, tabular numerals on numbers, zero Chess.com trademarks.
- Keep all existing `data-*` hooks (`data-coach-next-steps="true"`, `data-daily-goal-strip="true"`), `aria-expanded`, and keyboard/ARIA accessibility intact.
- Do not commit or push — verify locally first so the user can inspect `http://localhost:4173`.

## Review Focus

1. **Active non-default filters on Overview:** When the user changes a filter while the `Filters` panel is open and later closes it, the `Filters` button must clearly show an active indicator and non-default count so they aren't confused why stats look filtered. (Tested in Task 2.)
2. **Single-step `CoachNextStepsStrip` (`steps.length === 1`):** Must render the hero `"Today's Focus"` card cleanly without rendering an empty `"Also ready:"` row underneath. (Tested in Task 2.)
3. **Switching Study tabs directly (`Openings` / `Tactics & mates` / `Middlegame` / `Endgames`):** Switching to a specific phase tab must show all guides in that phase immediately (expanded, NOT collapsed inside an accordion and NOT hiding recommended guides). Only `All phases` collapses the 4 phase groups beneath `Recommended for you`. (Tested in Task 4.)
4. **Train `VerifiedImpactSection` with `defaultOpen` prop for tests & suggested themes:** When `impact.themes.length === 0` (no drills done yet, showing `suggested_themes`), keep it lightly visible instead of hiding the empty/suggestion prompt; when `impact.themes.length > 0`, default collapsed to the 1-line summary bar and expand cleanly on click (or via optional `defaultExpanded` prop for direct inspection). (Tested in Task 4.)
5. **Mobile `"Ask coach"` clearance (`390x844`):** Collapsed sections and new buttons must preserve zero overlap with `"Ask coach"` across all tabs. (Verified in Task 5.)

---

### Task 1: Shared `<CollapsibleSection>` Primitive

**Files:**
- Create: `frontend/src/components/CollapsibleSection.tsx`
- Test: `frontend/src/__tests__/calmSummaryUx.test.tsx`

**Interfaces:**
- Produces:
  ```ts
  export interface CollapsibleSectionProps {
    title: string;
    summary?: ReactNode;
    defaultOpen?: boolean;
    id?: string;
    className?: string;
    children: ReactNode;
  }
  export function CollapsibleSection(props: CollapsibleSectionProps): JSX.Element;
  ```

- [ ] **Step 1: Write failing test in `frontend/src/__tests__/calmSummaryUx.test.tsx`** asserting `CollapsibleSection` hides children when `defaultOpen={false}` with `aria-expanded="false"` and renders title + summary, and renders children when `defaultOpen={true}` with `aria-expanded="true"`.
- [ ] **Step 2: Run Vitest** (`npx vitest run src/__tests__/calmSummaryUx.test.tsx`) to confirm FAIL (missing module).
- [ ] **Step 3: Implement `CollapsibleSection`** with Warm Study Room hairline styling, `ChevronRight`/`ChevronDown` icons, `aria-expanded`, and tabular summary slot.
- [ ] **Step 4: Run Vitest** to confirm PASS.

---

### Task 2: Landing Page (`Overview → Summary`) — Today's Focus, Collapsible Filters, Top-3 Takeaways, Relocate "How games end"

**Files:**
- Modify: `frontend/src/components/overview/CoachNextStepsStrip.tsx`
- Modify: `frontend/src/components/overview/KeySignalsSection.tsx`
- Modify: `frontend/src/components/overview/OverviewView.tsx`
- Test: `frontend/src/__tests__/calmSummaryUx.test.tsx`

**Interfaces:**
- Consumes: `CollapsibleSection` from Task 1.
- Produces:
  - `CoachNextStepsStrip`: hero card for `steps[0]` (`Today's focus`, primary brass button) + quiet single-line `"Also ready:"` row only when `steps.length > 1`.
  - `KeySignalsSection`: heading `"Key takeaways"`, renders first 3 signals by default + `"Show all {n} takeaways"` toggle when `signals.length > 3`; omits repetitive `· moderate confidence` clutter from collapsed rows.
  - `OverviewView`: compact slice subtitle (`Last 30 games · 5,516 rated`), unified `Filters` toggle button (desktop + mobile) with active non-default filter count badge & `Reset` link; moves `ArchiveTrendsSection` out of `Summary` into `Performance` (inside `<CollapsibleSection title="How games end" ...>`).

- [ ] **Step 1: Add failing tests** in `calmSummaryUx.test.tsx` covering:
  - `KeySignalsSection` showing only 3 of 5 takeaways initially + `"Show all 5 takeaways"` button and omitting `"moderate confidence"` text.
  - `CoachNextStepsStrip` / pure hero layout helper rendering `"Today's focus"` and suppressing `"Also ready"` when only 1 step exists.
- [ ] **Step 2: Run Vitest** to confirm FAIL.
- [ ] **Step 3: Update `CoachNextStepsStrip.tsx`, `KeySignalsSection.tsx`, and `OverviewView.tsx`**.
- [ ] **Step 4: Run Vitest + `tsc --noEmit`** to confirm PASS.

---

### Task 3: Overview Sub-Tabs (`Openings`, `Performance`, `Habits`)

**Files:**
- Modify: `frontend/src/components/overview/OpeningsSection.tsx`
- Modify: `frontend/src/components/overview/EngineTrendsSection.tsx`
- Modify: `frontend/src/components/overview/HabitsView.tsx`
- Test: `frontend/src/__tests__/calmSummaryUx.test.tsx`

**Interfaces:**
- Consumes: `CollapsibleSection` from Task 1.
- Produces:
  - `OpeningsSection`: caps `Families` table to top 8 rows by default with `"Show all {n} openings"` toggle.
  - `EngineTrendsSection`: keeps Phase Accuracy + Error Rate visible immediately; wraps Conversion, Defensive resilience, and Time management in `<CollapsibleSection>` headers with 1-line headline summaries; accepts optional `terminations` (or `OverviewView` renders relocated collapsed `"How games end"` directly below `EngineTrendsSection` inside the `performance` tab).
  - `HabitsView`: caps Tactical Breakdown and Strategic Leaks lists to top 3 by default with `"Show all {n}"` toggles; wraps Endgame Playbook and Tilt & Session Fatigue in collapsed `<CollapsibleSection>` headers with 1-line summary stats.

- [ ] **Step 1: Read exact section boundaries of `EngineTrendsSection.tsx` (lines 430–805) and `HabitsView.tsx` (lines 460–1344)** before editing.
- [ ] **Step 2: Implement progressive disclosure in `OpeningsSection.tsx`, `EngineTrendsSection.tsx`, and `HabitsView.tsx`**.
- [ ] **Step 3: Run `tsc --noEmit` + `vitest run`** to confirm all tests pass.

---

### Task 4: Study & Train Simplification

**Files:**
- Modify: `frontend/src/components/study/StudyView.tsx`
- Modify: `frontend/src/components/train/TrainView.tsx`
- Modify: `frontend/src/components/train/DailyGoalStrip.tsx`
- Modify: `frontend/src/components/train/VerifiedImpactSection.tsx`
- Update tests: `frontend/src/components/train/__tests__/trainUi.test.tsx`, `frontend/src/components/train/__tests__/preBetaFixes.test.tsx`, `frontend/src/__tests__/calmSummaryUx.test.tsx`

**Interfaces:**
- Consumes: `CollapsibleSection` from Task 1.
- Produces:
  - `StudyView`: concise level-only subtitle; `PhaseGuideCard` renders matching count once (no duplicate footer count); `All phases` shows top 3 `Recommended for you` + 4 collapsed `<CollapsibleSection>` phase groups underneath (deduplicated from recommended); individual phase tabs render their full list immediately expanded.
  - `TrainView` + `DailyGoalStrip`: removes redundant category filler description above board; places `Shuffle mix` cleanly on the `DailyGoalStrip` / focus header; tightens `PageHeader` subtitle.
  - `VerifiedImpactSection`: adds `defaultExpanded?: boolean` (defaults `false` when `impact.themes.length > 0`), showing a calm 1-line summary bar (`Progress in live games · {n} themes tracked · … · Show details`) that expands to the full table/cards on click.

- [ ] **Step 1: Add failing tests** in `calmSummaryUx.test.tsx` verifying `VerifiedImpactSection` collapses to summary bar by default when themes exist and expands when `defaultExpanded={true}`.
- [ ] **Step 2: Run Vitest** to confirm FAIL.
- [ ] **Step 3: Implement edits in `StudyView.tsx`, `TrainView.tsx`, `DailyGoalStrip.tsx`, and `VerifiedImpactSection.tsx`**, and update `trainUi.test.tsx` & `preBetaFixes.test.tsx` (`defaultExpanded: true` where asserting expanded table cells).
- [ ] **Step 4: Run `tsc --noEmit` + full `vitest run` + `npm run build`**.

---

### Task 5: Local Rebuild & Real-Browser Visual Verification (`1440x900` + `390x844`)

**Files:** None (verification only).

- [ ] **Step 1: Rebuild local frontend container** (`docker compose up -d --build frontend`).
- [ ] **Step 2: Verify in Playwright MCP** across `Overview` (`Summary`, `Openings`, `Performance`, `Habits`), `Study`, `Train`, and `Games` at `1440x900` and `390x844`:
  - Confirm `Overview → Summary` height drops dramatically and leads with single `"Today's Focus"` hero card + collapsed `Filters` + top-3 `Key takeaways`.
  - Confirm `Study` height drops from ~3,872px to ~1 screen on `All phases` with zero duplicated counts.
  - Confirm `Train` leads cleanly with daily goal + board and collapsed `"Progress in live games"` bar, expanding cleanly on click.
  - Confirm zero console errors and zero mobile `"Ask coach"` overlap.
- [ ] **Step 3: Inspect screenshots with `read_file`** and summarize changes for user review (do NOT commit or push).
