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
| **V. Design & Craft First-Class** | PASS | PASS | Approved ChessCoach Brand Direction & Board-First Studio Workspace (`docs/BRAND.md`, `ADR-010`): Sightline Knight emblem + two-weight `ChessCoach` wordmark, `52px` Top Studio Bar (zero permanent sidebar), Hero `~480–520px` isolated `chessground` board + side-by-side full-height two-column scoresheet, collapsible 2-line Game Rail (`L` Focus Mode), Warm Study Room palette (`#121110`/`#161513`/`#EFECE6`/`#C89B54`), self-hosted `Figtree` (`tabular-nums`, zero monospace), zero unfinished placeholder UI. |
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
    ├── index.css                      # Self-hosted Figtree + Warm Study Room base tokens
    ├── App.tsx                        # Board-first studio shell, Focus Mode (L), ↑/↓ keyboard nav, < 900px list ↔ board switcher, sync polling
    ├── api/
    │   ├── types.ts                   # Strict TypeScript interfaces mirroring backend OpenAPI (incl. GameDetail + GamePly)
    │   └── client.ts                  # Typed fetch client (incl. getGameDetail)
    ├── components/
    │   ├── board/
    │   │   ├── ChessBoard.tsx         # Strictly isolated chessground wrapper (ADR-006)
    │   │   └── chessboard.css         # Bespoke warm birch (#DFD5C5) / walnut (#8C6F55) squares, last-move highlight (#D6C68E/#A1894F), self-hosted SVG pieces
    │   ├── BrandMark.tsx              # Sightline Knight SVG emblem + two-weight ChessCoach wordmark
    │   ├── TopStudioBar.tsx           # Single 52px top bar: BrandMark, Games (N) rail toggle, quick Sync + 2px brass hairline, Account/Workspace Radix Popover
    │   ├── FilterPopover.tsx          # On-demand Radix Filter Popover (Speed, Side, Result, inclusive UTC From/To dates with from > to validation, Reset/Done)
    │   ├── GameRail.tsx               # Collapsible 268–316px left rail: search + Filter trigger, crisp 2-line scannable rows (W/L/D bar, ↑/↓ nav), minimal pagination
    │   ├── BoardStage.tsx             # Hero Chess Study Stage: opening header, ~480–520px <ChessBoard />, player/clock bars, side-by-side 2-col scoresheet, factual summary, < 900px ← Games back control
    │   ├── OnboardingView.tsx         # Focused full-canvas onboarding (36px Sightline Knight, username + brass Connect CTA, UA warning, non-affiliation notice)
    │   └── UnlinkAccountDialog.tsx    # Radix UI confirmed Unlink modal (guarded during active sync)
    └── utils/
        └── format.ts                  # UTC date, relative sync time, clock (MM:SS), move-pair builder, factual outcome summary, termination formatting
```

**Structure Decision**: Two-directory web application (`backend/` + `frontend/`) orchestrated at repository root by `docker-compose.yml` and `.env.example`, matching `docs/ARCHITECTURE.md` cleanly. Backend modules (`app/engine/`, `app/ingestion/`, `app/api/`) isolate domain seams for Spec 002 (`engine`) and Spec 007 (`ingestion/base.py`), and `frontend/src/components/board/ChessBoard.tsx` strictly isolates `chessground` (ADR-006).

## Visual Design Plan (`docs/BRAND.md`, `ADR-010` — Board-First Studio Workspace)

Following Constitution Principle V, `docs/BRAND.md`, and `ADR-010` (approved prototype `chess-coach-brand-prototype.html`):

- **Palette (Warm Study Room — zero pure `#000`, zero neon, zero gradients, zero stacked shadow cards)**:
  - Canvas: `#121110`; Top Studio Bar: `#161513`; Collapsible Rail: `#151412`; Popovers/Modals: `#1A1916` / `#1B1A17`; Active Row/Controls: `#22201C` / `#211F1B`
  - Hairline splits (`1px`): `#272420` (chrome/pane borders), `#201E1A` (row dividers)
  - Primary / secondary / muted ink: `#EFECE6` / `#8E887E` / `#68635B`
  - Single disciplined accent: `#C89B54` (tournament brass)
  - Outcomes: thin `2px` left edge bar + bold letter (`W` `#68A27E`, `L` `#CA6C6C`, `D` `#8E887E`) — zero pastel pill badges
  - Board squares (`chessground`): warm birch `#DFD5C5` & oiled walnut `#8C6F55`, last-move highlight `#D6C68E` / `#A1894F` (zero Chess.com visual overlap)
- **Typography**: Self-hosted `@fontsource/figtree` (weights 400, 600, 700) with OpenType `tabular-nums` for ratings, clocks, ECO codes, move numbers, dates, and pagination counts. Zero monospace fonts anywhere; zero developer micro-jargon or unfinished placeholder text (`Overview — Soon`, `Coming next`).
- **3-Tier Hierarchy**:
  1. **Primary Hero Stage (~75% of desktop viewport):** Large `~480–520px` chessboard + player/clock bars + side-by-side full-height two-column scoresheet.
  2. **Quiet Collapsible Game Rail (`268px–316px`):** 2-line scannable rows toggled via `Games (N)` or `L` for Focus Mode.
  3. **On-Demand Popovers:** Filters, sync diagnostics, Stockfish health, account actions, and non-affiliation notice live inside Radix Popovers (with UA/partial-sync alerts surfaced inline). Below `900px`, switches cleanly between full-width list and full-width board view with a `← Games` back control.

## Complexity Tracking

No Constitution Check violations. Every component and dependency directly serves approved Spec 001 requirements and ADR-004 through ADR-008.
