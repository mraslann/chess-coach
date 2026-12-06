# Quickstart Validation Guide: Spec 004 — Interactive Game Workbench

**Feature**: `004-interactive-game-workbench`  
**Worktree**: `/home/mohamed-raslan/chesscoach/.worktrees/004-interactive-game-workbench`

> **CRITICAL ISOLATION RULE**: Always use the dedicated isolated Compose project (`COMPOSE_PROJECT_NAME=chesscoach-spec004`) and isolated ports (`POSTGRES_PORT=5437`, `BACKEND_PORT=8013`, `FRONTEND_PORT=4177`). Never touch the live `chesscoach-*` stack on ports `5434`/`8010`/`4173`.

## 1. Isolated Stack Startup

```bash
cd /home/mohamed-raslan/chesscoach/.worktrees/004-interactive-game-workbench
COMPOSE_PROJECT_NAME=chesscoach-spec004 \
  POSTGRES_PORT=5437 BACKEND_PORT=8013 FRONTEND_PORT=4177 \
  CORS_ORIGINS=http://localhost:4177,http://127.0.0.1:4177 \
  docker compose up -d --build
```

Verify health:
```bash
curl -s http://localhost:8013/api/health
```

## 2. Backend Automated Tests & Linting (Including Real Stockfish 17.1)

```bash
COMPOSE_PROJECT_NAME=chesscoach-spec004 docker compose exec -T backend pytest -v
COMPOSE_PROJECT_NAME=chesscoach-spec004 docker compose exec -T backend ruff check .
```

Expected: `0` failures, `0` skipped, `0` ruff errors (covering Spec 001 + 002 + 003 + 004, including real Stockfish 17.1 MultiPV, mate sign polarity, threefold repetition history, all 5 terminal states, validation errors, and concurrency safety).

## 3. Frontend Unit Tests, Typecheck, Build & Craft Hygiene

```bash
cd /home/mohamed-raslan/chesscoach/.worktrees/004-interactive-game-workbench/frontend
npm test
npm run typecheck
npm run build
```

Expected: `0` test failures (covering `chessRules`, `variationTree`, `deepLinkTarget`, `gameMetrics`), `0` TypeScript errors, clean production bundle, and `0` vibe-code hygiene violations.

## 4. Live Interactive E2E & Visual Verification (Playwright)

Against `http://localhost:4177`:
1. Seed deterministic analyzed + unanalyzed + Daily + promotion + Overview drill-down games in isolated `chesscoach-spec004` Postgres (`5437`).
2. Verify desktop (`1280×800`), tablet (`768×1024`), and mobile (`375×812`) with `0` console errors and `0` horizontal overflow.
3. Verify:
   - Drag/click legal moves, nested side variations, `—` clocks off main line, live local Stockfish MultiPV & `EvalBar` transition, `Back to game`, per-variation delete, `Clear variations`.
   - Inline pawn promotion picker (`Q`/`R`/`B`/`N`) + `Escape` cancel.
   - `"Better:"` line preview landing on move 1 & individual PV move click landing on move `j`.
   - Brass Best-Move Arrow toggle + Flip Board (`F`) + Critical-Moment Stepper (`[`/`]`).
   - `Evaluation` & `Clock usage` chart click-to-jump + honest Daily/clockless state + `Accuracy by phase` click-to-jump.
   - Overview → Games drill-down automatic turning-point landing + understated context hint.
   - Strict keyboard shortcut isolation on `Overview`, with `Ctrl`/`Cmd`/`Alt` modifiers, and inside inputs/dialogs/popovers.
4. Capture and visually inspect all 7 required screenshots.

## 5. Mandatory Isolated Teardown

```bash
cd /home/mohamed-raslan/chesscoach/.worktrees/004-interactive-game-workbench
COMPOSE_PROJECT_NAME=chesscoach-spec004 docker compose down -v
docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
```

Confirm `chesscoach-spec004-*` containers and volumes are completely removed and the live `chesscoach-*` containers on `5434`/`8010`/`4173` remain untouched.
