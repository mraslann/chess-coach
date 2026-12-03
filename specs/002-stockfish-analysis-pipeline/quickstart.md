# Quickstart & End-to-End Verification Guide: Spec 002

## Prerequisites

- Docker & Docker Compose
- Local Python 3.12+ (`backend/.venv` or container) and Node.js 20+ (`frontend/`)
- Zero LLM/AI API keys required

## 1. Automated Unit & Integration Tests

```bash
# Backend deterministic math, queue, API & real Stockfish 17.1 UCI integration tests
cd backend && pytest -v
ruff check app tests

# Frontend typecheck & production build
cd frontend && npm run typecheck && npm run build
```

## 2. Isolated 4-Service Docker Stack Verification

Launch PostgreSQL 16, Backend API, Dedicated Stockfish Worker, and Frontend using an isolated project name and non-conflicting ports:

```bash
COMPOSE_PROJECT_NAME=chesscoach-spec002 \
POSTGRES_PORT=5435 \
BACKEND_PORT=8011 \
FRONTEND_PORT=4175 \
CORS_ORIGINS=http://localhost:4175,http://127.0.0.1:4175 \
docker compose up -d --build
```

Verify migration reversibility on live PostgreSQL 16:

```bash
COMPOSE_PROJECT_NAME=chesscoach-spec002 docker compose exec -T backend \
  alembic downgrade 0001_initial_foundation && \
COMPOSE_PROJECT_NAME=chesscoach-spec002 docker compose exec -T backend \
  alembic upgrade head
```

## 3. End-to-End Functional Scenarios

1. **Auto-Analysis & Worker Throughput**: Sync or seed 25+ games; verify `GET /api/analysis/status` auto-enqueues exactly 20 newest games at `standard` depth `14` and the `worker` container analyzes games cleanly while API latency remains `< 1s`.
2. **Pause / Resume & Priority Preemption**: Toggle `background_paused: true` via `PATCH /api/analysis/settings` (or Account Popover), verify background batch jobs pause, click **Analyze** on a single `pending` game, and confirm it preempts and runs immediately to `analyzed`.
3. **Standard → Deep Upgrade**: On an analyzed Depth-14 game, click **Deep analyze** (`POST /api/analysis/games/{id}` with `depth_preset: "deep"`); verify existing data remains readable while running, then updates atomically to `Depth 20`.
4. **Move-by-Move Replay & Brand Verification**: Open `http://localhost:4175`, step through `ply 0..N` via scoresheet clicks, `←`/`→`/`Home`/`End`, and `|< < > >|`; verify board FEN, last-move highlight, clocks, slim eval bar (`+M`/`-M`/`#` and neutral state on unanalyzed/0-ply games), restrained markers, best-move hint on error plies, `selectedPly` preservation across live completion, and zero horizontal overflow at `1280×800`, `768×1024`, and `375×812`.

## 4. Clean Teardown (Isolated Stack Only)

```bash
COMPOSE_PROJECT_NAME=chesscoach-spec002 docker compose down -v
```
