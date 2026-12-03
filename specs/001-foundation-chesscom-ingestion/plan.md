# Implementation Plan: Project Foundation & Chess.com Ingestion

**Branch**: `001-foundation-chesscom-ingestion` | **Date**: 2026-12-02 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/001-foundation-chesscom-ingestion/spec.md`

## Summary

Establish the local-first, cloud-portable Modular Monolith foundation for Chess Coach (Docker Compose running PostgreSQL 16, Python/FastAPI backend with native Stockfish binary health-verified via UCI, and Vite/React/TypeScript frontend), implement the canonical `user_id`-scoped relational schema (`users`, `linked_accounts`, `archive_sync_states`, `sync_runs`, `games`, `game_plies`) via Alembic, build a respectful, idempotent Chess.com Published-Data API ingestion pipeline with deterministic `python-chess` move/FEN/clock/termination parsing, and ship a restrained editorial Game Library web interface with account sync, multi-criteria filtering, pagination, honest upcoming-milestone navigation, and strict Chess.com IP hygiene.

## Technical Context

**Language/Version**: Python 3.12 (backend), TypeScript 5.6 / Node 20 (frontend)

**Primary Dependencies**:
- Backend: FastAPI, Uvicorn, SQLAlchemy 2.0, Alembic, `psycopg[binary]` (v3), Pydantic v2 + `pydantic-settings`, `httpx`, `python-chess`, native Debian `stockfish` binary (`/usr/games/stockfish`)
- Frontend: React 18, Vite 6, Tailwind CSS 3.4, `chessground` (isolated inside `src/components/board/ChessBoard.tsx` per ADR-006), `@fontsource/figtree` (self-hosted offline), `@radix-ui/react-dialog`, `@radix-ui/react-popover`, `lucide-react`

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
| **V. Design & Craft First-Class** | PASS | PASS | Approved Dark Study Room Workbench (ADR-010): Oiled Walnut & Matte Charcoal (`#141311`/`#181714`/`#2C2924`), muted tournament brass `#C49A5C`, self-hosted `Figtree` with `tabular-nums` (zero monospace), full-viewport 3-pane master-detail + isolated `chessground` board stage (ADR-006), responsive drawer/sheet at 768px & 375px, complete honest states. |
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
    ├── index.css                      # Self-hosted Figtree + Dark Study Room base tokens
    ├── App.tsx                        # Full-viewport 3-pane workbench state, sync polling, ↑/↓ keyboard nav, mobile sheet
    ├── api/
    │   ├── types.ts                   # Strict TypeScript interfaces mirroring backend OpenAPI (incl. GameDetail + GamePly)
    │   └── client.ts                  # Typed fetch client (incl. getGameDetail)
    ├── components/
    │   ├── board/
    │   │   ├── ChessBoard.tsx         # Strictly isolated chessground wrapper (ADR-006)
    │   │   └── chessboard.css         # Bespoke warm birch/walnut squares, last-move highlight, self-hosted SVG pieces
    │   ├── SidebarRail.tsx            # Slim left rail: wordmark, Games/Overview nav, bottom-docked account/sync & Radix menu, Stockfish status, disclaimer
    │   ├── OnboardingView.tsx         # Focused Dark Study Room Chess.com connect view when unlinked
    │   ├── GameFilters.tsx            # Flat 48px inline filter strip (search, speed, side, result, Radix UTC date popover with from > to validation, reset)
    │   ├── GameLibrary.tsx            # Edge-to-edge game rows (2px outcome bar + W/L/D, ↑/↓ selection), flush bottom pagination, honest states
    │   ├── BoardStage.tsx             # Right Stage Pane (and mobile slide-over dialog): opening header, player bars + final clocks, <ChessBoard />, 2-col scoresheet
    │   ├── UnlinkAccountDialog.tsx    # Radix UI confirmed Unlink modal (guarded during active sync)
    │   └── UpcomingOverview.tsx       # Honest upcoming Overview & Trends notice (zero fake charts)
    └── utils/
        └── format.ts                  # UTC date, relative sync time, clock (MM:SS), move-pair builder, termination formatting
```

**Structure Decision**: Two-directory web application (`backend/` + `frontend/`) orchestrated at repository root by `docker-compose.yml` and `.env.example`, matching `docs/ARCHITECTURE.md` cleanly. Backend modules (`app/engine/`, `app/ingestion/`, `app/api/`) isolate domain seams for Spec 002 (`engine`) and Spec 007 (`ingestion/base.py`), and `frontend/src/components/board/ChessBoard.tsx` strictly isolates `chessground` (ADR-006).

## Visual Design Plan (ADR-010 — Dark Study Room Workbench)

Following Constitution Principle V and ADR-010 (approved prototype `chess-coach-dark-study-preview.html`):

- **Palette (Oiled Walnut & Matte Charcoal — zero pure `#000`, zero neon, zero gradients, zero stacked shadow cards)**:
  - Canvas: `#141311`; Rail & right board stage: `#181714`; Active row / subtle controls: `#22201C` / `#25231F`
  - Architectural `1px` hairlines: `#2C2924` (splits), `#22201C` (row dividers)
  - Primary / secondary / muted ink: `#EAE6DF` / `#918B81` / `#6B655D`
  - Single disciplined accent: `#C49A5C` (muted tournament brass)
  - Outcomes: thin `2px` left edge bar + bold letter (`W` `#6BA583`, `L` `#C86A6A`, `D` `#918B81`) — zero pastel pill badges
  - Board squares (`chessground`): warm birch `#D8CEBE` & muted walnut `#8B6F56`, last-move highlight `#D2C38E` / `#9C854F` (zero Chess.com visual overlap)
- **Typography**: Self-hosted `@fontsource/figtree` (weights 400, 600, 700) with OpenType `tabular-nums` for ratings, clocks, ECO codes, move numbers, dates, and pagination counts. Zero monospace fonts anywhere; zero developer micro-jargon in copy.
- **Layout**: Full-viewport `h-screen` 3-pane desktop workbench (`>= 1024px`: slim left rail `196px–216px`, center inline filter bar + edge-to-edge game stream + flush bottom pagination, right board & scoresheet stage `360px–436px`). Below `1024px`: compact top bar + slide-over navigation/account drawer + full-width game stream + responsive slide-over board sheet on game selection (zero horizontal overflow at `768px` and `375px`).

## Complexity Tracking

No Constitution Check violations. Every component and dependency directly serves approved Spec 001 requirements and ADR-004 through ADR-008.
