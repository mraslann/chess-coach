# Implementation Plan: Interactive Game Workbench

**Branch**: `004-interactive-game-workbench` | **Date**: 2026-12-06 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/004-interactive-game-workbench/spec.md` (Gate 1 approved commit `04261ce` + user smooth-animation addition).

## Summary

Upgrade the Board-First Studio `Games` stage into a full **Interactive Game Workbench** preserving the Warm Study Room visual hierarchy (`docs/BRAND.md`, `ADR-010`, approved layout preview):
1. **Interactive "What-If" Board & Session Variation Trees**: Enable full-legality drag-and-drop and click-to-move play on the encapsulated `<ChessBoard />` (`ADR-006`) backed by `chess.js`, an inline accessible `Q`/`R`/`B`/`N` pawn promotion picker, smooth reduced-motion-safe `180ms` piece glide (snapping cleanly when switching games), pure immutable variation tree & nested sub-variations inline in the scoresheet, one-click `"Better:"` / candidate-line preview landing deterministically on move 1 or token `j`, `Back to game`, delete branch, and `Clear variations`.
2. **Local On-Demand Stockfish Evaluation & Board Controls**: Add `POST /api/analysis/evaluate-position` inside the `backend` API service backed by a dedicated serialized `InteractivePositionEvaluator` reusing `UCIEngineAnalyzer` (`ADR-005`, `ADR-011`, `Threads=1`, full `root_fen + moves_uci` history replay, instant 5-terminal-state detection, `depth 8..20` default `14`, `multipv 1..5` default `3`, `<= 5s` interactive timeout), debounced/cancellable frontend live evaluation for variations (never auto-firing on `m == N` or overwriting deeper stored evals), eased `300ms` `EvalBar` transitions, toggleable `#C89B54` brass Best-Move Arrow, and synchronized **Flip Board** (`F`).
3. **Interactive Per-Game Charts, Critical-Moment Stepper, Phase Breakdown & Overview-to-Move Deep Links**: Add compact underline-tabbed `Evaluation | Clock usage` SVG charts (zero gradients, click-to-jump, live clocked chart even on unanalyzed games, honest Daily/clockless/1–2 ply handling, safe `0.0s` premove scaling), `Accuracy by phase` with click-to-jump and `—` unreached phases, White+Black `is_critical` stepper (`[`/`]`), and deterministic 8-rule `FR-013` Overview-to-Move deep-link target selection with understated inline context hints.

## Technical Context

**Language/Version**: Python 3.12 (backend), TypeScript 5.6 / React 18 (frontend)  
**Primary Dependencies**: FastAPI, `python-chess`, native Stockfish 17.1 UCI (`UCIEngineAnalyzer`), Pydantic v2 (backend); Vite 6, React 18, Tailwind CSS 3.4, Radix UI, Lichess `chessground` 9.1, `chess.js` (new, pure legality), `vitest` (new devDependency, pure unit tests)  
**Storage**: Existing PostgreSQL 16 schema unchanged (zero Alembic migrations required); variation trees are session-scoped frontend state  
**Testing**: `pytest` + `ruff` (backend, including real Stockfish 17.1 integration tests); `vitest` + `tsc --noEmit` + `vite build` (frontend); Playwright E2E + 7 visual viewport screenshots against isolated `chesscoach-spec004` Docker stack  
**Target Platform**: Desktop-first responsive web application (`1280px+`, `768px`, `375px`), local-first Docker Compose  
**Project Type**: Modular monolith web application (`backend/` + `frontend/`)  
**Performance Goals**: Interactive live Stockfish evaluation `< 1.5s` on local hardware (timeout cap `<= 5.0s` default / `<= 8.0s` ceiling); chart click-to-jump `< 100ms`; zero redundant engine requests when browsing analyzed main-line games  
**Constraints**: Strictly local native Stockfish (`ADR-005`/`ADR-011`, no browser WASM, no cloud engines); `chessground` strictly behind `<ChessBoard />` (`ADR-006`); zero AI keys required; zero vibe-code tells (`docs/BRAND.md`, `ADR-010`); strict `Games`-only keyboard isolation with `Ctrl`/`Cmd`/`Alt` guards  
**Scale/Scope**: Single-user personal workbench across games up to 600 half-moves, arbitrary nested session variations, 100% parity across all Spec 003 Overview drill-downs

## Constitution Check

*GATE: Evaluated before Phase 0 and re-checked after Phase 1 design.*

| Principle | Compliance Check | Status |
|---|---|---|
| **I. Deterministic Engine Truth Before AI Interpretation** | All legality (`chess.js` / `python-chess`), terminal states, evaluations, MultiPV lines, phase counts, critical moments, and Overview deep-link rules are 100% deterministic. | PASS |
| **II. Statistical Honesty & Evidence-Backed Coaching** | Overview drill-downs now land directly on the exact deterministic turning-point move with transparent context hints; unreached phases show `—`; Daily/clockless games show honest not-applicable messaging. | PASS |
| **III. Provider-Independent AI & Zero-Key Graceful Baseline** | 100% of Spec 004 operates with zero LLM/AI keys configured. | PASS |
| **IV. Simplicity First & Modular Monolith Discipline** | Zero new infrastructure services, zero DB migrations, single serialized `InteractivePositionEvaluator` reusing `UCIEngineAnalyzer`, compact zero-dependency SVG charts; only `chess.js` (legality) and `vitest` (unit testing) added to frontend. | PASS |
| **V. Design & Craft as a First-Class Engineering Requirement** | Strictly follows approved `spec-004-workbench-preview.html` and `docs/BRAND.md` (`ADR-010`): Hero board owns the room above the fold at `1280×800`, smooth reduced-motion-safe animations, `chessground` strictly encapsulated (`ADR-006`), zero vibe-code tells. | PASS |
| **VI. Test-First Verification & Evidence Before Completion** | TDD unit tests for backend interactive evaluator/API (including real Stockfish 17.1) and frontend pure modules (`chessRules`, `variationTree`, `deepLinkTarget`, `gameMetrics`), plus `ruff`, `tsc`, `vite build`, and Playwright E2E + 7 screenshots. | PASS |
| **VII. Platform Compliance & IP Hygiene** | Post-game study only; zero live-game assistance; bespoke birch/walnut board + muted brass `#C89B54` arrow; zero Chess.com trademarks (`"Game Review"`, `"Brilliant"`). | PASS |

*Post-Phase-1 Re-Check*: All 7 principles pass cleanly with zero violations.

## Project Structure

### Documentation (this feature)

```text
specs/004-interactive-game-workbench/
├── spec.md                           # Approved specification (+ user animation addition)
├── checklists/requirements.md        # 16/16 validated requirements checklist
├── plan.md                           # This file
├── research.md                       # Phase 0 architectural & trade-off decisions
├── data-model.md                     # Backend API & frontend session entities
├── contracts/position-eval-api.md    # POST /api/analysis/evaluate-position contract
├── quickstart.md                     # Isolated validation & Playwright verification guide
└── tasks.md                          # Phase 2 dependency-ordered task list
```

### Source Code (repository root)

```text
backend/
├── app/
│   ├── config.py                         # Add interactive Stockfish depth/timeout/threads/hash settings
│   ├── schemas.py                        # Add EvaluatePositionRequest & EvaluatePositionResponse
│   ├── main.py                           # Wire InteractivePositionEvaluator into app.state + lifespan close
│   ├── engine/
│   │   ├── uci_analyzer.py               # Existing pluggable UCIEngineAnalyzer & terminal evaluator (reused)
│   │   └── interactive_evaluator.py      # NEW: Bounded serialized local Stockfish interactive evaluator
│   └── api/
│       └── analysis.py                   # Add POST /api/analysis/evaluate-position endpoint
└── tests/
    └── test_interactive_eval.py          # NEW: Unit + real Stockfish 17.1 integration & concurrency tests

frontend/
├── package.json                          # Add chess.js + vitest ("test": "vitest run")
├── src/
│   ├── api/
│   │   ├── types.ts                      # Add EvaluatePositionRequest / EvaluatePositionResponse types
│   │   └── client.ts                     # Add evaluatePosition() with AbortSignal
│   ├── workbench/
│   │   ├── chessRules.ts                 # NEW: chess.js legality, promotions, SAN/UCI, 5 terminal states
│   │   ├── variationTree.ts              # NEW: Pure session variation tree, cursor, nav & PV preview
│   │   ├── deepLinkTarget.ts             # NEW: Pure 8-rule FR-013 Overview-to-Move target selector
│   │   ├── gameMetrics.ts                # NEW: Critical plies, phase breakdown, eval & clock series
│   │   └── __tests__/
│   │       ├── chessRules.test.ts        # NEW: Unit tests for chess rules & 5 terminal states
│   │       ├── variationTree.test.ts     # NEW: Unit tests for branching, nav, 0-move, PV preview
│   │       ├── deepLinkTarget.test.ts    # NEW: Unit tests for all 8 FR-013 rules & edge cases
│   │       └── gameMetrics.test.ts       # NEW: Unit tests for critical parity, phases, charts
│   ├── components/
│   │   ├── board/
│   │   │   ├── ChessBoard.tsx            # Upgrade ADR-006 wrapper: interactive dests, brass arrow, smooth glide
│   │   │   ├── chessboard.css            # Add Warm Study Room legal-move dot & check highlight styles
│   │   │   └── PromotionPicker.tsx       # NEW: Inline accessible Q/R/B/N promotion picker
│   │   ├── EvalBar.tsx                   # Upgrade eased 300ms transition + live/evaluating indicator
│   │   ├── workbench/
│   │   │   ├── EngineLinesStrip.tsx      # NEW: Compact stored/live MultiPV strip + Evaluate trigger
│   │   │   ├── VariationScoresheet.tsx   # NEW: 2-col scoresheet + recessed #171614 nested variations
│   │   │   ├── WorkbenchCharts.tsx       # NEW: Underline-tabbed Evaluation | Clock usage SVG charts
│   │   │   └── PhaseBreakdown.tsx        # NEW: Per-game Accuracy by phase with click-to-jump
│   │   └── BoardStage.tsx                # Integrate full workbench, controls, stepper, deep-link hint & shortcuts
│   └── App.tsx                           # Pass activeDrilldown into BoardStage & enforce modifier-key guards
```

**Structure Decision**: Extends the existing `backend/` + `frontend/` modular monolith cleanly (`ADR-004`). Pure chess domain logic lives in `frontend/src/workbench/` so it can be exhaustively unit-tested without DOM coupling; all `chessground` calls remain strictly inside `frontend/src/components/board/ChessBoard.tsx` (`ADR-006`); all Stockfish UCI calls remain strictly behind `UCIEngineAnalyzer` (`ADR-011`).

## Complexity Tracking

No Constitution violations exist; no justification entries required.
