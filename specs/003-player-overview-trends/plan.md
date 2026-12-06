# Implementation Plan: Player Overview & Overall vs. Recent Trends

**Branch**: `003-player-overview-trends` | **Date**: 2026-12-06 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/003-player-overview-trends/spec.md`

## Summary

Deliver **Spec 003 — Player Overview & Overall vs. Recent Trends**: ChessCoach's default landing monograph comparing a player's **Recent** play against their strictly disjoint **Prior Baseline** across two coherent layers:
1. **Archive-Wide Layer** (immediate on 100% of matching imported games, even with `0` analyzed games): overall W–D–L & score %, color and time-control breakdowns, single-pool chronological Rating Trajectory SVG chart with `Recent` boundary marker, canonical Termination Profile (wins, losses, draws), and deterministic canonical Opening Family performance split by White and Black.
2. **Engine-Backed Layer** (across matching analyzed games with `ply_count >= 1`, sharing the exact same partition boundary): explicit analyzed coverage + honest partial-coverage UX with one-click `Analyze latest 50`, overall & per-phase accuracies (`Opening`, `Middlegame`, `Endgame`), ACPL and error rates per game and per 100 moves (`"moves"`, never `"plies"`), **Winning-Position Conversion** (`peak_win_prob >= 85.0`), **Defensive Resilience** (`worst_win_prob <= 20.0`), and live-clock **Time Management / Time-Trouble Impact** (strictly excluding Daily and clockless moves).

All comparisons enforce deterministic sample-size & confidence guards (`FR-012`), feed a bounded (`<= 6`) deterministically ranked, deduplicated **Key Signals** digest (`FR-013`) structured for both the Overview UI and future Spec 005 AI Coach tools, and provide **100% exact-parity one-click evidence drill-down** (`FR-014`) into the `Games` Board-First Studio with an active Game Rail drill-down banner. To guarantee `< 1.0s` archive-scale performance (`NFR-001` / `SC-001`) at 5,000+ analyzed games, Alembic migration `0003_player_overview_trends` adds indexed `games.opening_family_key` and 7 compact per-game time-trouble/normal-clock rollup columns on `game_analysis_summaries` with full deterministic backfill and clean `downgrade()` back to `0002`.

## Technical Context

**Language/Version**: Python 3.12 (backend), TypeScript 5.6 / React 18 (frontend)

**Primary Dependencies**: FastAPI, SQLAlchemy 2.0, Alembic, psycopg3, Pydantic v2, `python-chess` (backend); Vite 6, Tailwind CSS 3, Radix UI Popover/Dialog, `lucide-react`, `@fontsource/figtree`, `chessground` (frontend — zero new runtime dependencies required)

**Storage**: PostgreSQL 16 (production / isolated benchmark & E2E verification) + SQLite (fast unit/integration test harness)

**Testing**: `pytest` + `pytest-asyncio`, `ruff`, Alembic upgrade/downgrade verification on live PostgreSQL 16, real 5,000-analyzed-game PostgreSQL latency benchmark, `tsc --noEmit`, `vite build`, static hygiene grep checks, and Playwright browser + responsive visual verification

**Target Platform**: Local-first Docker Compose (`postgres:16-alpine` + FastAPI + Stockfish worker + Vite/React), cloud-portable 12-factor (`user_id`-scoped)

**Project Type**: Modular monolith web application (`backend/` + `frontend/`)

**Performance Goals**: `< 1.0s` p95 for `GET /api/overview` and every `GET /api/games` drill-down query on a 5,000-analyzed-game PostgreSQL archive (`NFR-001` / `SC-001`)

**Constraints**: Zero LLM keys required (`FR-017`), zero monospace fonts, zero `"plies"` in user-facing copy, zero Chess.com trademarks (`"Game Review"`, `"Brilliant"`), zero `"(UTC)"` labels in UI, zero permanent left sidebar, strict keyboard shortcut isolation on `Overview` (`FR-015`), 100% drill-down count parity (`SC-003`)

**Scale/Scope**: Single local player archive scaling smoothly from 0 to 10,000+ games (verified on 5,000+ analyzed games)

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Compliance Check | Status |
|---|---|---|
| **I. Deterministic Engine Truth Before AI Interpretation** | 100% of Overview metrics, phase/conversion/defense/TT rollups, opening family consolidation, confidence guards, and Key Signals are pure deterministic Python + PostgreSQL calculations. Zero LLM involvement. | PASS |
| **II. Statistical Honesty & Evidence-Backed Coaching** | Strict disjoint partitioning (`FR-002`), per-metric sample-size & confidence tiers (`FR-012`), materiality thresholds (`FR-013`), explicit coverage readouts (`FR-016`), and 100% exact-parity one-click drill-downs (`FR-014`). | PASS |
| **III. Provider-Independent AI & Zero-Key Graceful Baseline** | Complete functionality with zero AI keys (`FR-017`). `KeySignal` schema emits a clean structured coach-ready contract for future Spec 005 tools without coupling to any provider. | PASS |
| **IV. Simplicity First & Modular Monolith Discipline** | Zero new infrastructure services, zero new frontend/backend runtime packages, clean modular `backend/app/analytics/` package + bespoke warm editorial SVG rating chart + targeted schema columns (no cache-invalidation machinery). | PASS |
| **V. Design & Craft as a First-Class Engineering Requirement** | Restrained Warm Study Room editorial monograph (`docs/BRAND.md`, `ADR-010`), two-tab `52px` Top Studio Bar, zero KPI card grids, zero decorative gradients, zero monospace fonts, full loading/empty/low-coverage/error states, WCAG AA contrast, responsive `375px`–`1440px+`. | PASS |
| **VI. Test-First Verification & Evidence Before Completion** | Pure analytics unit tests first (openings, partitions, confidence, signals, TT rollups), backend API + 100% parity + Postgres 5,000-game `< 1.0s` benchmark + Alembic reversibility + frontend typecheck/build + Playwright visual & E2E checks. | PASS |
| **VII. Platform Compliance & IP Hygiene** | Non-affiliation notice retained, zero Chess.com trademarks/assets, zero `"Game Review"` / `"Brilliant"`, zero live assistance. | PASS |

**Post-Design Re-Check**: All 7 principles remain 100% satisfied with zero violations and zero complexity exceptions.

## Project Structure

### Documentation (this feature)

```text
specs/003-player-overview-trends/
├── spec.md                     # Approved Gate 1 specification
├── plan.md                     # This file
├── research.md                 # Phase 0 architectural decisions
├── data-model.md               # Schema additions, migration 0003, canonical domain entities
├── quickstart.md               # End-to-end verification & benchmark guide
├── contracts/
│   └── overview-api.md         # REST contracts for GET /api/overview & GET /api/games drill-downs
├── checklists/
│   └── requirements.md         # Gate 1 spec quality checklist
└── tasks.md                    # Dependency-ordered implementation tasks (/speckit-tasks)
```

### Source Code (repository root)

```text
backend/
├── alembic/versions/
│   └── 0003_player_overview_trends.py   # Reversible migration + deterministic backfills + indexes
├── app/
│   ├── models.py                        # Game.opening_family_key + GameAnalysisSummary TT/normal rollup cols
│   ├── schemas.py                       # OverviewResponse, KeySignal, Drilldown, MetricComparison schemas
│   ├── main.py                          # Mount overview_router
│   ├── analysis/
│   │   ├── scoring.py                   # Populate 7 TT/normal rollup fields in GameSummaryMetrics
│   │   └── pipeline.py                  # Persist 7 TT/normal rollup fields atomically
│   ├── ingestion/
│   │   ├── base.py                      # ParsedGame.opening_family_key
│   │   ├── pgn_parser.py                # Compute opening_family_key on parse
│   │   └── sync_service.py              # Persist opening_family_key on game ingest
│   ├── analytics/                       # NEW pure modular analytics package
│   │   ├── __init__.py
│   │   ├── openings.py                  # 4-step deterministic opening family consolidation + ECO table
│   │   ├── terminations.py              # Canonical decisive & draw termination mapping (shared with games API)
│   │   ├── confidence.py                # FR-012 game-count & move-count confidence guards + comparisons
│   │   ├── partitioning.py              # FR-002 disjoint partition, snapshot ceiling, rating trajectory bucketing
│   │   ├── signals.py                   # FR-013 polarity, materiality, dedup, contradiction suppression, ranking
│   │   └── overview_service.py          # Single-query archive + engine aggregation & drill-down builder
│   └── api/
│       ├── overview.py                  # NEW GET /api/overview endpoint
│       └── games.py                     # Extended GET /api/games with exact Spec 003 drill-down predicates
└── tests/
    ├── unit/
    │   ├── test_analytics_openings.py
    │   ├── test_analytics_confidence.py
    │   ├── test_analytics_partitioning.py
    │   └── test_analytics_signals.py
    └── integration/
        ├── test_overview_api_and_parity.py
        └── test_overview_benchmark_pg.py

frontend/
└── src/
    ├── api/
    │   ├── types.ts                     # Overview & GameDrilldownDescriptor TypeScript contracts
    │   └── client.ts                    # getOverview() + drill-down params in getGames()
    ├── utils/
    │   └── format.ts                    # Overview formatting helpers (deltas, signed pts, confidence labels)
    ├── components/
    │   ├── TopStudioBar.tsx             # Two-tab (Overview | Games) nav + hide Games(N) on Overview
    │   ├── GameRail.tsx                 # Active drill-down inline banner ("Showing X … · Clear")
    │   └── overview/                    # NEW restrained Warm Study Room editorial monograph components
    │       ├── OverviewView.tsx         # Page container, slice bar, empty/loading/error & silent refresh
    │       ├── KeySignalsSection.tsx    # Ranked deterministic signals digest with drill-down links
    │       ├── RatingTrajectoryChart.tsx # Single-pool editorial SVG rating chart + inline pool switcher
    │       ├── ArchiveTrendsSection.tsx # Record/score strip, color/speed breakdown, terminations
    │       ├── OpeningsSection.tsx      # White & Black opening family tables + sort & 1-2 game toggle
    │       └── EngineTrendsSection.tsx  # Coverage bar + Analyze latest 50 + phases, errors, conversion, defense, TT
    └── App.tsx                          # Default Overview tab, keyboard isolation, drill-down handoff & state
```

**Structure Decision**: Cleanly extends the existing `backend/app/` + `frontend/src/` modular monolith layout established in Specs 001–002, isolating pure longitudinal analytics inside `backend/app/analytics/` and Overview UI inside `frontend/src/components/overview/`.

## Complexity Tracking

No Constitution violations — no complexity exceptions required.
