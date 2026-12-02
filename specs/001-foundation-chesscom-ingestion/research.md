# Research & Technical Decisions: Spec 001 — Project Foundation & Chess.com Ingestion

**Date**: 2026-12-02 | **Spec**: [spec.md](./spec.md)

## 1. Local Containerized Runtime & Stockfish Bundling

- **Decision**: Run a 3-service Docker Compose stack (`db` = `postgres:16-alpine`, `backend` = `python:3.12-slim` with Debian `stockfish` apt package installed at `/usr/games/stockfish`, `frontend` = `node:20-alpine` running Vite).
- **Rationale**: Satisfies ADR-004, ADR-005, and ADR-008 with zero extra infrastructure (no Redis/Celery). Installing native `stockfish` via Debian's official apt repository keeps the image fast, reproducible across x86_64/arm64, and cleanly isolated as a subprocess invoked via `python-chess` UCI. `STOCKFISH_PATH` defaults to `/usr/games/stockfish` with `shutil.which("stockfish")` fallback so local host execution works too.
- **Alternatives Considered**:
  - Compiling Stockfish from source in Dockerfile: slower builds and unnecessary for v1.
  - Separate Stockfish container in Spec 001: premature until Spec 002 adds dedicated worker scaling; containerizing the backend image with Stockfish already lets Spec 002 run the same image as an API or worker process.

## 2. Database Driver, ORM & Migrations

- **Decision**: SQLAlchemy 2.0 (declarative typed models) + `psycopg[binary]` (v3) + Alembic migrations executed automatically on backend startup (and runnable manually via `alembic upgrade head`).
- **Rationale**: Synchronous SQLAlchemy 2.0 with `psycopg` v3 avoids async-session greenlet pitfalls, integrates natively with Alembic without event-loop workarounds, runs cleanly in FastAPI's worker threadpool, and supports fast deterministic pytest integration suites.
- **Alternatives Considered**:
  - `asyncpg` + `AsyncSession`: adds greenlet/Alembic complexity without measurable benefit at single-user / moderate scale.
  - Raw SQL without ORM: more boilerplate for dynamic multi-filter Game Library queries.

## 3. Background Sync Execution & Single-Flight Protection

- **Decision**: In-process `asyncio.Task` sync runner (`SyncManager`) backed by PostgreSQL `sync_runs` rows and a per-account in-process lock plus DB-level active-run check (`status IN ('queued', 'running')`) and startup reconciliation marking interrupted runs as `partial`/`failed`.
- **Rationale**: Constitution Principle IV (Simplicity First) favors avoiding premature message brokers or separate worker containers for polite I/O-bound HTTP polling. Spec 002 will introduce the Postgres `SKIP LOCKED` worker for CPU-bound Stockfish batching.
- **Alternatives Considered**:
  - Redis + Celery: explicitly rejected by ADR-004.
  - Blocking HTTP POST `/sync`: times out for multi-year Chess.com accounts and prevents live UI progress.

## 4. Chess.com PubAPI Sync Strategy & Compliance

- **Decision**:
  - **User-Agent Guard**: Configurable `CHESSCOM_USER_AGENT` env var (e.g., `ChessCoach/0.1 (contact: you@example.com)` in `.env.example`). Placeholder detection checks for empty values, `example.com`, `your-email`, or `changeme` — allowing the stack to boot healthy with a non-fatal warning in `/api/health`, while rejecting outbound Chess.com API calls with HTTP `400` / actionable instructions until configured.
  - **Routine Incremental Sync (`mode = "incremental"`)**:
    1. Fetch `GET /pub/player/{username}/games/archives`.
    2. Parse `(year, month)` from each archive URL (`.../games/{YYYY}/{MM}`) and sort **newest-to-oldest**.
    3. Compute the UTC rollover threshold: current UTC `(year, month)` and previous UTC `(year, month)`.
    4. Skip any archive strictly older than the previous UTC month that already has a completed `ArchiveSyncState` (`last_synced_at IS NOT NULL`).
    5. For every remaining archive (never-synced archives + rollover window), send `If-None-Match` / `If-Modified-Since` when stored; skip re-parsing on `304 Not Modified`.
  - **Full Refresh (`mode = "full"`)**: Re-validates all historical archives newest-to-oldest using stored conditional cache headers (`304 Not Modified` skips re-parsing).
  - **Pacing & Backoff**: Serial requests with configurable `CHESSCOM_MIN_REQUEST_INTERVAL_SEC` (default `1.05` seconds, staying under 60 req/min). On `429` or `5xx`/network errors, bounded exponential backoff (`max_retries = 4`, honoring `Retry-After` header up to a sane cap) before recording `partial` (if >=1 archive succeeded) or `failed` while preserving all already-committed archives.
- **Rationale**: Guarantees compliance with Chess.com ToS (Principle VII), ensures `SC-003` (`< 5s` on unchanged re-sync regardless of 24+ months of history), and guarantees zero lost progress on mid-sync interruptions.

## 5. Deterministic PGN, Clock, Custom FEN & Termination Parsing

- **Decision**: Use `python-chess` (`chess.pgn.read_game`) to parse every `rules == "chess"` game deterministically:
  - **Custom Starting FEN**: Check Chess.com JSON `initial_setup` and PGN `[FEN]` header. Normalize via `chess.Board(fen).fen()`. Store `initial_fen = None` when identical to `chess.STARTING_FEN`; otherwise store the normalized starting FEN and initialize board replay from it.
  - **External Game ID**: Prefer `game.get("uuid")`; fall back deterministically to canonical `game["url"]`. Deduplicate both within the same archive payload (in-memory set) and against existing DB rows via `(user_id, platform, external_game_id)` unique constraint + `ON CONFLICT DO NOTHING` / pre-check.
  - **Timestamp (`played_at`)**: Prefer Chess.com JSON `end_time` (Unix epoch UTC); fall back to PGN `EndDate` + `EndTime` (UTC), then `UTCDate` + `UTCTime`.
  - **Outcome & Termination**:
    - Match `normalized_username` case-insensitively against `white.username` and `black.username`. If neither matches, skip & log (increment `games_failed`).
    - Derive `player_result` (`win` / `loss` / `draw`) from the linked player's `result` code (`"win"` → `win`; draw codes `{agreed, stalemate, repetition, insufficient, 50move, timevsinsufficient}` → `draw`; loss codes `{checkmated, resigned, timeout, abandoned, lose}` → `loss`; unknown → fallback to PGN `Result` header `1-0`/`0-1`/`1/2-1/2`).
    - Derive `termination`: on `win`, read the **opponent's** `result` code; on `loss`, read the linked player's `result` code; on `draw`, read the draw code. Normalize against known termination values, falling back to `"unknown"`.
  - **Clock & Elapsed Time (`time_spent_sec`)**:
    - Parse `[%clk H:MM:SS(.d)]` via `node.clock()` (or regex supporting `>24h` daily clocks like `71:59:59` if `python-chess` supports hours > 23 — verify in unit tests!).
    - `daily`: `time_spent_sec = None` ALWAYS.
    - Live (`bullet`, `blitz`, `rapid`): Ply 1 & Ply 2 → `time_spent_sec = None`. Ply `>= 3` → parse increment from `"<base>+<increment>"` (default `0.0`), compute `raw_delta = prev_same_side_clk + increment_sec - curr_clk`: if `raw_delta >= 0`, store `round(raw_delta, 3)`; if `-1.0 <= raw_delta < 0`, store `0.0`; if `raw_delta < -1.0`, store `None`.
  - **ECO & Opening Name**: Prefer PGN `[ECO]` for 3-character code (`A00`–`E99`) and derive readable opening name from PGN `[ECOUrl]` or JSON `eco` URL slug (stripping URL prefix and converting hyphens cleanly), falling back to PGN `[Opening]` or `None`.
- **Rationale**: Satisfies Constitution Principle I and Spec 001 `B2`, `B3`, `B5`, `S2`, `S3` with 100% deterministic fixture testability.

## 6. Frontend Stack & Editorial Design System

- **Decision**: Vite 6 + React 18 + TypeScript + Tailwind CSS 3.4 + `@radix-ui/react-dialog` + `lucide-react`.
- **Rationale**: Matches ADR-004, keeps bundle minimal, uses accessible Radix Dialog for confirmed account unlinking, and implements a distinct Slate & Ivory Chess-Ledger editorial design system (`Newsreader` display serif + `IBM Plex Sans` tabular data sans, Prussian blue `#24476B` accent, muted editorial semantic outcome inks, zero Chess.com green/glyphs/trademarks).
- **Alternatives Considered**:
  - Heavy UI component libraries (MUI / Ant Design): bloated and fights the calm editorial aesthetic.
  - Client-side React Router for 2 tabs: simple URL-synced tab state (`?view=games` / `?view=overview` or minimal state) keeps dependencies lean without adding router boilerplate prematurely (can upgrade cleanly in Spec 004 when deep `/games/:id` routes are introduced).
