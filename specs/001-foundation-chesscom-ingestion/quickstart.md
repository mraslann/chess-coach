# Quickstart & Validation Guide: Spec 001 — Project Foundation & Chess.com Ingestion

**Date**: 2026-12-02 | **Spec**: [spec.md](./spec.md) | **API Contracts**: [contracts/api.md](./contracts/api.md)

## Prerequisites

- Docker & Docker Compose v2
- (Optional for host-level testing) Python 3.12+ and Node 20+

## 1. Local Containerized Startup (`SC-001`)

1. Copy the environment configuration template:
   ```bash
   cp .env.example .env
   ```
2. Start the entire local stack in one command:
   ```bash
   docker compose up -d --build
   ```
3. Verify infrastructure health (works out-of-the-box with zero AI API keys):
   ```bash
   curl -s http://localhost:8000/api/health | python3 -m json.tool
   ```
   **Expected**:
   - `status: "ok"`
   - `database.ok: true`
   - `engine.ok: true` with Stockfish version string (e.g., `"Stockfish ..."`)
   - `ai_configured: false`
   - `chesscom_user_agent.configured: false` with non-fatal configuration warning until `CHESSCOM_USER_AGENT` in `.env` is updated with real contact info.
4. Open the web application at `http://localhost:5173`.

## 2. Configure Chess.com `User-Agent` & Sync (`SC-002`, `SC-003`, `SC-004`)

1. Update `CHESSCOM_USER_AGENT` in `.env` with your real contact info (for example: `CHESSCOM_USER_AGENT="ChessCoach/0.1 (contact: yourname@yourdomain.com)"`) and restart the backend:
   ```bash
   docker compose up -d backend
   ```
2. Refresh `http://localhost:5173` — the `User-Agent` warning banner clears.
3. Enter a public Chess.com username and click **Connect & Sync**.
4. Observe live newest-to-oldest archive sync progress and completion counts (imported standard games, skipped variants, unchanged archives).
5. Click **Sync Now** immediately afterward — closed historical months are skipped without requests, active rollover months return `304 Not Modified`, zero duplicates are created, and completion takes `< 5s`.

## 3. Automated Test & Verification Suite (`SC-005`, `SC-006`, `SC-007`, `SC-008`)

### Backend Unit & Integration Tests (Deterministic Fixtures)
The production `backend/Dockerfile` stays lean and does not bundle `tests/`. Run the test and lint suite locally from `backend/` using a Python 3.12 virtual environment:
```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -v
.venv/bin/ruff check app tests
```
Validates all `SC-005` deterministic fixtures (live/increment clocks, jitter clamping `[-1.0, 0) -> 0.0` and `< -1.0 -> null`, daily `time_spent_sec = null`, custom `initial_fen`, non-standard variants skipped, winner/loser termination mapping, unknown termination fallback, in-archive duplicates, unmatched usernames, malformed PGNs, closed-month skip, `304`, `429` backoff + partial preservation, stale run startup recovery, `User-Agent` guard, unlink blocked while syncing).

### Frontend Typecheck & Production Build
```bash
cd frontend && npm run typecheck && npm run build
```

### Shutdown Cleanly
```bash
docker compose down
```
(Add `-v` only if you want to wipe the local PostgreSQL volume.)
