# Implementation Plan: Deterministic Stockfish Analysis Pipeline & Move-by-Move Replay

**Branch**: `002-stockfish-analysis-pipeline` | **Date**: 2026-12-03 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/002-stockfish-analysis-pipeline/spec.md`

## Summary

Build Spec 002's deterministic Stockfish analysis pipeline, PostgreSQL `SKIP LOCKED` background worker, local depth presets (`Standard` D14 / `Deep` D20) behind a pluggable local UCI engine interface (`ADR-011`), and board-first main-line move-by-move replay with a slim Warm Study Room evaluation bar, restrained annotations, best-move hints, and Account Popover analysis controls (`docs/BRAND.md`, `ADR-010`). Zero Redis/Celery, zero cloud engines, and zero LLM API keys required.

## Technical Context

**Language/Version**: Python 3.12 (Backend & Worker), TypeScript 5.8 + React 19 (Frontend)  
**Primary Dependencies**: FastAPI, SQLAlchemy 2.0, Alembic, `python-chess`, native Stockfish 17.1 UCI binary, Pydantic v2; Vite, Tailwind CSS 4, Radix UI Popover, Lichess `chessground` (isolated in `components/board/ChessBoard.tsx`), `@fontsource/figtree`  
**Storage**: PostgreSQL 16 (production/Docker) with SQLite compatibility for fast unit tests; relational `analysis_jobs` queue (`SKIP LOCKED`), `analysis_settings`, `game_analysis_summaries`, and enriched `game_plies`  
**Testing**: `pytest` (unit + API + real Stockfish 17.1 UCI integration), `ruff`, TypeScript `tsc --noEmit`, Vite build, live PostgreSQL Alembic downgrade/upgrade verification, Playwright E2E + visual verification across `1280×800`, `768×1024`, `375×812`  
**Target Platform**: Local-first Docker Compose (`db` + `backend` + `worker` + `frontend`), 12-factor cloud-portable  
**Project Type**: Modular monolith web application (`backend/` + `frontend/`)  
**Performance Goals**: Interactive API responses `< 1s` during active background analysis; typical 40-move (80-ply) game analyzed in `< 35s` at default `Standard` preset (`2` threads, depth `14`, MultiPV `3`)  
**Constraints**: Laptop-respectful default CPU/RAM (`2` threads, `128` MB hash), zero DB connections held during UCI searches, strict Chess.com IP hygiene, zero monospace fonts  
**Scale/Scope**: Personal archive up to 2,000+ games with bounded auto-enqueue (default `20` newest-first) and opt-in batch triggers (`latest_50`, `all_remaining`)

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Compliance | Notes |
|---|---|---|
| **I. Deterministic Engine Truth** | PASS | All evals, MultiPV lines, win-prob, CPL, classification, monotonic phases, critical moments, time trouble, and summaries computed deterministically by `python-chess` + Stockfish + SQL. |
| **II. Statistical Honesty** | PASS | Daily/clockless plies store `is_time_trouble = null` (never falsely `false`); 0-ply/1-ply sides store `null` accuracy/ACPL; 0-move games never fabricate `0.0` evals. |
| **III. Provider-Independent AI & Zero-Key Baseline** | PASS | 100% functional with zero AI keys configured. |
| **IV. Simplicity First & Modular Monolith** | PASS | Reuses PostgreSQL (`SKIP LOCKED`) and the existing `backend` image for the `worker` container — zero Redis/Celery, zero cloud Stockfish APIs. |
| **V. Design & Craft** | PASS | Strict Warm Study Room palette (`docs/BRAND.md`, `ADR-010`), slim alabaster/obsidian eval bar, restrained algebraic markers, quiet controls tucked in Account Popover, `<ChessBoard />` remains isolated. |
| **VI. Test-First Verification** | PASS | Pure domain scoring functions built with comprehensive TDD golden fixtures + real Stockfish 17.1 integration tests + live Docker & Playwright verification. |
| **VII. Platform Compliance & IP Hygiene** | PASS | Zero copied Chess.com glyphs, circular badge icons, or trademarked labels (`"Game Review"`, `"Brilliant"`). |

*Post-Design Re-Check*: All Phase 1 contracts (`contracts/api.md`), schema (`data-model.md`), and worker boundaries satisfy all 7 Constitutional Principles and `ADR-001` through `ADR-011` with zero violations.

## Project Structure

### Documentation (this feature)

```text
specs/002-stockfish-analysis-pipeline/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   └── api.md
├── checklists/
│   └── requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
docker-compose.yml                                      # Adds dedicated `worker` service reusing ./backend
.env.example                                            # Adds 12-factor STOCKFISH_* / ANALYSIS_* defaults

backend/
├── alembic/versions/
│   └── 0002_stockfish_analysis_pipeline.py             # New migration: analysis_settings, analysis_jobs, game_analysis_summaries, game_plies cols
├── app/
│   ├── config.py                                       # 12-factor engine/worker/preset settings
│   ├── models.py                                       # AnalysisSettings, AnalysisJob, GameAnalysisSummary, enriched GamePly
│   ├── schemas.py                                      # Analysis status/settings/enqueue/batch + enriched GameSummary/GameDetail/GamePlyRead
│   ├── main.py                                         # Mounts /api/analysis router + passes auto-analyze hook to SyncManager
│   ├── engine/
│   │   ├── health.py                                   # Existing UCI health check
│   │   └── uci_analyzer.py                             # Pluggable EngineAnalyzer protocol + UCIEngineAnalyzer (ADR-011)
│   ├── analysis/
│   │   ├── __init__.py
│   │   ├── scoring.py                                  # Pure deterministic formulas (FR-009..FR-014)
│   │   ├── queue.py                                    # Enqueue, preemption, batch, settings, status, claim, stale-lease recovery
│   │   └── pipeline.py                                 # Game-level Stockfish orchestration + atomic DB commit w/ deletion check
│   ├── worker.py                                       # Standalone low-impact worker loop (`python -m app.worker`)
│   ├── ingestion/
│   │   └── sync_service.py                             # Smart auto-enqueue hook on sync completion (FR-003)
│   └── api/
│       ├── analysis.py                                 # GET status, PATCH settings, POST game enqueue, POST batch enqueue
│       └── games.py                                    # Enriched list + detail responses (summary, plies, analysis error/target depth)
└── tests/
    ├── test_analysis_scoring.py                        # Pure TDD golden tests for FR-008..FR-014 (all edge cases)
    ├── test_analysis_queue_and_worker.py               # Queue preemption, pause/resume, stale-lease recovery, unlink safety, depth presets
    ├── test_analysis_api.py                            # API contract tests for /api/analysis/* and enriched /api/games/*
    └── test_stockfish_integration.py                   # Real native Stockfish 17.1 UCI integration tests (including repetition & custom FEN)

frontend/
└── src/
    ├── api/
    │   ├── types.ts                                    # AnalysisStatus, DepthPreset, GameAnalysisSummary, TopPvLine, enriched GamePly/GameDetail
    │   └── client.ts                                   # getAnalysisStatus, updateAnalysisSettings, enqueueGameAnalysis, enqueueBatchAnalysis
    ├── utils/
    │   └── format.ts                                   # Replay helpers (position/clocks at ply), eval/PV formatting, classification metadata
    ├── components/
    │   ├── EvalBar.tsx                                 # Slim Warm Study Room vertical eval bar oriented to player_color
    │   ├── BoardStage.tsx                              # Main-line replay (ply 0..N), keyboard/button nav, annotations, best-move hint, Analyze/Deep analyze
    │   └── TopStudioBar.tsx                            # Account Popover Analysis block (progress, Standard/Deep toggle, Pause/Resume, batch triggers)
    └── App.tsx                                         # Analysis status polling, active-game refresh preserving selectedPly, popover & stage handlers
```

**Structure Decision**: Extends the existing modular monolith (`backend/app/` + `frontend/src/`) with two clean backend domain modules (`app/engine/uci_analyzer.py` and `app/analysis/`) and a dedicated `worker` container reusing `./backend/Dockerfile`, keeping all board rendering strictly encapsulated inside `frontend/src/components/board/ChessBoard.tsx`.

## Complexity Tracking

No Constitution violations — zero complexity exceptions needed.
