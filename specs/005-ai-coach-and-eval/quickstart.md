# Quickstart & Validation Guide: Spec 005 — Provider-Agnostic AI Coach

**Worktree**: `/home/mohamed-raslan/chesscoach/.worktrees/005-ai-coach-and-eval`  
**Isolated Stack**: `COMPOSE_PROJECT_NAME=chesscoach-spec005 POSTGRES_PORT=5438 BACKEND_PORT=8014 FRONTEND_PORT=4178`

> Never touch the live user stack (`chesscoach-*` on ports `5434`/`8010`/`4173`) or commit secrets.

---

## 1. Zero-Key Baseline Verification
```bash
COMPOSE_PROJECT_NAME=chesscoach-spec005 POSTGRES_PORT=5438 BACKEND_PORT=8014 FRONTEND_PORT=4178 \
  docker compose up -d --build
```
- Confirm `GET http://localhost:8014/api/coach/status` returns `configured: false`.
- Open `http://localhost:4178`: confirm Overview, Games, Stockfish analysis, and interactive variation workbench work 100%, while Games `Coach` tab and Overview `Coach brief` show calm setup prompts with zero console errors.

## 2. Backend Unit, Integration & Offline Evaluation Harness Tests
```bash
cd backend
pytest -v
ruff check .
```
Runs all Specs 001–005 tests including:
- Deterministic endgame classification (`endgame.py`), clock diagnostics (`clock_diagnostics.py`), 4-mode repertoire (`repertoire_modes.py`), CC0 opening catalog (`opening_book.py`), tablebase + Stockfish fallback (`tablebase.py`), and pre-delivery verification gate (`verifier.py`).
- Provider adapters (`GeminiProvider` + `OpenAICompatibleProvider`), bounded tool loop, error modes (`429`, auth, timeout, network, malformed tool call), prompt-injection boundary checks, and concurrent-unlink safety.
- Full 28-scenario offline coaching evaluation harness verifying all 4 automated hard pass/fail gates (evaluated on raw pre-strip output) + JSON/Markdown report export.

## 3. Repeatable Evaluation Harness CLI
Offline deterministic verification (zero API keys):
```bash
cd backend
python -m app.coaching.evals.runner --mode offline --output-dir /tmp/spec005-eval-report
```
Live candidate model benchmark (passing API keys strictly via environment variables):
```bash
python -m app.coaching.evals.runner \
  --mode live \
  --candidates "gemini:gemini-2.5-flash" \
  --output-dir /tmp/spec005-eval-live
```

## 4. Postgres 16 Alembic Reversibility & Cascade Check
Inside the isolated `chesscoach-spec005` backend container:
```bash
alembic upgrade head
alembic downgrade 0003_player_overview_trends
alembic upgrade head
```

## 5. Frontend Checks & Playwright E2E + Visual Inspection
```bash
cd frontend
npm test
npm run typecheck
npm run build
```
Run Playwright verification against isolated `http://localhost:4178` in both zero-key mode and deterministic mock OpenAI-compatible provider mode across `1280×800`, `768×1024`, and `375×812`, saving all 7 screenshots for visual inspection, then tear down ONLY `chesscoach-spec005`:
```bash
docker compose -p chesscoach-spec005 down -v
```
