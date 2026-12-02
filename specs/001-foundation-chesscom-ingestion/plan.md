# Implementation Plan: Project Foundation & Chess.com Ingestion

**Branch**: `001-foundation-chesscom-ingestion` | **Date**: 2026-12-02 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/001-foundation-chesscom-ingestion/spec.md`

## Summary

Establish the local-first, cloud-portable Modular Monolith foundation for Chess Coach (Docker Compose running PostgreSQL 16, Python/FastAPI backend with native Stockfish binary health-verified via UCI, and Vite/React/TypeScript frontend), implement the canonical `user_id`-scoped relational schema (`users`, `linked_accounts`, `archive_sync_states`, `sync_runs`, `games`, `game_plies`) via Alembic, build a respectful, idempotent Chess.com Published-Data API ingestion pipeline with deterministic `python-chess` move/FEN/clock/termination parsing, and ship a restrained editorial Game Library web interface with account sync, multi-criteria filtering, pagination, honest upcoming-milestone navigation, and strict Chess.com IP hygiene.

## Technical Context

**Language/Version**: Python 3.12 (backend), TypeScript 5.6 / Node 20 (frontend)

**Primary Dependencies**:
- Backend: FastAPI, Uvicorn, SQLAlchemy 2.0, Alembic, `psycopg[binary]` (v3), Pydantic v2 + `pydantic-settings`, `httpx`, `python-chess`, native Debian `stockfish` binary (`/usr/games/stockfish`)
- Frontend: React 18, Vite 6, Tailwind CSS 3.4, `@radix-ui/react-dialog`, `lucide-react`

**Storage**: PostgreSQL 16 (`postgres:16-alpine` with named volume `pgdata`) managed via Alembic migrations

**Testing**: `pytest` + `httpx.MockTransport` (backend unit & integration tests against golden fixtures), `ruff` (backend lint/format check), `tsc --noEmit` + `vite build` (frontend), Docker Compose end-to-end boot check, Playwright MCP visual & E2E verification across 1280px / 768px / 375px viewports

**Target Platform**: Local-first Linux/macOS/Windows via Docker Compose (12-factor cloud-portable to PaaS/VPS)

**Project Type**: Full-stack web application (Modular Monolith: REST backend + SPA frontend + PostgreSQL)

**Performance Goals**:
- Clean Docker Compose boot + health readiness `< 2 min` (after image build/cache, `SC-001`)
- Unchanged routine incremental re-sync `< 5s` via closed-month skipping + conditional `304` on rollover window (`SC-003`)
- Game Library filtering, searching, and pagination `< 1s` at 1,000+ games (`SC-006`)

**Constraints**:
- Zero AI/LLM API keys required (`FR-005`, Constitution Principle III)
- Serial Chess.com PubAPI requests with configurable pacing `< 60 req/min` (default `1.05s` interval), mandatory non-placeholder `User-Agent`, `ETag`/`Last-Modified` conditional requests, `429` exponential backoff (`FR-012`–`FR-014`, Principle VII)
- Explicit Chess.com non-affiliation disclaimer; zero copied Chess.com visual assets, sounds, glyphs, or trademarked terminology (`FR-025`, Principle VII)
- Zero Redis/Celery or premature microservices (ADR-004, Principle IV)

**Scale/Scope**: Personal-first single local user profile (`user_id`-scoped for future multi-user growth), verified at 1,000+ imported games across 24+ monthly archives with no arbitrary import cap.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Pre-Design Status | Post-Design Status | Verification Notes |
|---|---|---|---|
| **I. Deterministic Engine Truth** | PASS | PASS | All move legality, FENs (including custom `initial_fen`), `[%clk]` clocks, exact `time_spent_sec` rules (`FR-009`), and winner/loser terminations are computed deterministically via `python-chess`; Stockfish binary verified via UCI handshake. Zero LLM involvement. |
| **II. Statistical Honesty** | PASS | PASS | Sync summaries report exact counts (`imported`, `skipped_duplicate`, `skipped_variant`, `failed`, `unchanged`). Overview & Trends tab honestly states upcoming Spec 003 scope with zero fabricated metrics. |
| **III. Provider-Independent AI & Zero-Key Baseline** | PASS | PASS | Zero LLM dependencies or keys required; `/api/health` explicitly reports `ai_configured: false` while infrastructure status is `ok`. |
| **IV. Simplicity First & Modular Monolith** | PASS | PASS | Clean 3-container Compose (`db`, `backend`, `frontend`), in-process asyncio `SyncManager` backed by Postgres `sync_runs` (no Redis/Celery), single-account Spec 001 UI, throwaway US6 Game Summary UI removed, minimal dependency footprint. |
| **V. Design & Craft First-Class** | PASS | PASS | Deliberate Slate & Ivory Chess-Ledger editorial design (`Newsreader` serif + `IBM Plex Sans` tabular sans, `#F7F6F2` linen canvas, `#24476B` Prussian blue accent, muted semantic inks), responsive 1280px/768px/375px layouts, complete honest states. |
| **VI. Test-First & Verification Evidence** | PASS | PASS | TDD unit/integration suite covering every `SC-005` deterministic fixture + API contracts + Docker Compose boot + Playwright E2E/visual verification. |
| **VII. Platform Compliance & IP Hygiene** | PASS | PASS | Non-placeholder `User-Agent` enforcement, serial pacing `< 60 req/min`, closed-month skipping + conditional `304`, `429` backoff, zero HTML scraping, visible *"not affiliated with Chess.com"* disclaimer, zero copied Chess.com branding/terms. |

## Project Structure

### Documentation (this feature)

```text
specs/001-foundation-chesscom-ingestion/
├── spec.md              # Approved feature specification
├── plan.md              # This file (/speckit-plan output)
├── research.md          # Phase 0 technical decisions
├── data-model.md        # Phase 1 relational schema & constraints
├── quickstart.md        # Phase 1 validation & runbook
├── contracts/
│   └── api.md           # Phase 1 REST API contracts
├── checklists/
│   └── requirements.md  # Spec quality validation checklist
└── tasks.md             # Phase 2 actionable tasks (/speckit-tasks output)
```

### Source Code (repository root)

```text
.env.example
docker-compose.yml
.dockerignore

backend/
├── Dockerfile
├── pyproject.toml
├── alembic.ini
├── alembic/
│   ├── env.py
│   ├── script.py.mako
│   └── versions/
│       └── 0001_initial_foundation.py
├── app/
│   ├── __init__.py
│   ├── config.py                  # 12-factor pydantic-settings & User-Agent validation
│   ├── db.py                      # SQLAlchemy engine, SessionLocal, Base, get_db
│   ├── models.py                  # User, LinkedAccount, ArchiveSyncState, SyncRun, Game, GamePly
│   ├── schemas.py                 # Pydantic request/response schemas
│   ├── main.py                    # FastAPI app, CORS, lifespan (seed default user + stale sync recovery)
│   ├── engine/
│   │   ├── __init__.py
│   │   └── health.py              # Stockfish binary UCI handshake health check
│   ├── ingestion/
│   │   ├── __init__.py
│   │   ├── base.py                # PlatformAdapter protocol & canonical parsed dataclasses (Spec 007 seam)
│   │   ├── pgn_parser.py          # Deterministic python-chess PGN/FEN/[%clk]/time_spent/termination/ECO parser
│   │   ├── chesscom.py            # Respectful Chess.com PubAPI HTTP adapter (User-Agent, pacing, ETag/304, 429)
│   │   └── sync_service.py        # Newest-to-oldest orchestrator, closed-month skip, single-flight, checkpointing
│   └── api/
│       ├── __init__.py
│       ├── health.py              # GET /api/health
│       ├── accounts.py            # GET /api/accounts, POST /api/accounts/chesscom, POST sync, GET latest sync, DELETE account
│       └── games.py               # GET /api/games (filter/search/paginate), GET /api/games/{id} (with plies)
└── tests/
    ├── __init__.py
    ├── conftest.py
    ├── fixtures/
    │   └── chesscom_payloads.py   # Golden fixtures covering all SC-005 deterministic cases
    ├── unit/
    │   ├── test_pgn_parser.py
    │   ├── test_config_user_agent.py
    │   └── test_stockfish_health.py
    └── integration/
        ├── test_chesscom_sync.py
        └── test_api_endpoints.py

frontend/
├── Dockerfile
├── package.json
├── tsconfig.json
├── vite.config.ts
├── tailwind.config.ts
├── postcss.config.js
├── index.html
└── src/
    ├── main.tsx
    ├── index.css                  # Editorial design tokens & typography
    ├── App.tsx                    # Top-level state, data fetching, active view switcher
    ├── api/
    │   ├── types.ts               # Strict TypeScript interfaces mirroring backend OpenAPI
    │   └── client.ts              # Fetch client with typed error handling
    ├── components/
    │   ├── LayoutShell.tsx        # Masthead, Games / Overview & Trends nav, User-Agent banner, disclaimer footer
    │   ├── AccountPanel.tsx       # Connect Chess.com form, Sync Now / Full Refresh, live progress, Radix unlink dialog
    │   ├── GameFilters.tsx        # Time class, color, result, inclusive UTC dates (from > to validation), search, reset
    │   ├── GameLibrary.tsx        # Editorial game ledger (desktop table + mobile cards), pagination, all honest states
    │   └── UpcomingOverview.tsx   # Honest upcoming Spec 003 notice (zero fake charts)
    └── utils/
        └── format.ts              # UTC date, rating, time control, termination formatting
```

**Structure Decision**: Two-directory web application (`backend/` + `frontend/`) orchestrated at repository root by `docker-compose.yml` and `.env.example`, matching `docs/ARCHITECTURE.md` cleanly. Backend modules (`app/engine/`, `app/ingestion/`, `app/api/`) isolate domain seams for Spec 002 (`engine`) and Spec 007 (`ingestion/base.py`) without over-abstraction.

## Editorial Frontend Design Plan

Following Constitution Principle V and `frontend-design` discipline (intentionally rejecting terracotta/cream AI defaults, ALL-CAPS eyebrows, SaaS shadow-card grids, and Chess.com green):

- **Palette (Tournament Ledger — Slate & Ivory)**:
  - `--bg-canvas`: `#F7F6F2` (linen paper canvas)
  - `--bg-surface`: `#FFFFFF` (archival ledger surface)
  - `--bg-subtle`: `#EFECE5` (stone inset control bar)
  - `--ink-primary`: `#1C2127` (deep slate ink)
  - `--ink-muted`: `#57606A` (graphite secondary text)
  - `--border-hairline`: `#DDD8CE` (ruled ledger hairline)
  - `--accent-primary`: `#24476B` (Prussian tournament blue — buttons, active nav rule, focus rings)
  - Semantic outcome badges (muted ink on tinted wash, WCAG AA): Win `#1F5E3B`/`#EBF5EE`, Loss `#8E2B2B`/`#FAECEC`, Draw `#5C5447`/`#F1EFEA`, Warning `#8A5311`/`#FDF4E3`.
- **Typography**: `Newsreader` (serif display for brand wordmark and section titles, sentence case) paired with `IBM Plex Sans` (crisp UI & data ledger with `tabular-nums` for ratings, dates, move counts, pagination, and sync counters).
- **Layout**: Left-aligned single-column centered workbook (`max-w-6xl`), quiet top masthead with underline-active tabs (**Games**, **Overview & Trends (Upcoming)**), compact horizontal account/sync bar above a ruled filter strip and clean tabular Game Library (responsive stacked ledger rows below `768px`), anchored by a restrained non-affiliation footer.

## Complexity Tracking

No Constitution Check violations. Every component and dependency directly serves approved Spec 001 requirements and ADR-004 through ADR-008.
