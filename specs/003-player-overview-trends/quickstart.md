# Quickstart & Verification Guide: Spec 003

**Branch**: `003-player-overview-trends` | **Worktree**: `/home/mohamed-raslan/chesscoach/.worktrees/003-player-overview-trends`

## Isolated Docker Compose Stack (Never Touch Live `chesscoach-*` Stack)

Always use the dedicated project name and free ports:

```bash
COMPOSE_PROJECT_NAME=chesscoach-spec003 \
POSTGRES_PORT=5436 \
BACKEND_PORT=8012 \
FRONTEND_PORT=4176 \
docker compose up -d --build
```

Verify health:
```bash
curl -s http://localhost:8012/api/health
```

## Validation Scenarios

1. **Backend Test Suite & Linter**:
   - Run `pytest -v` covering Specs 001, 002, and 003 (pure analytics unit tests, `GET /api/overview` contract & 100% drill-down parity integration tests, and PostgreSQL 5,000-analyzed-game `< 1.0s` benchmark).
   - Run `ruff check .` with `0` errors.
2. **Alembic Reversibility on Live PostgreSQL 16**:
   - Seed Spec 001/002 rows (including `NULL` fields, 0-ply, 1-ply opponent-only, Daily, and live clocked analyzed games), verify `alembic upgrade head`, verify backfilled `opening_family_key` and TT/normal rollup fields, run `alembic downgrade 0002_stockfish_analysis_pipeline`, then re-run `alembic upgrade head`.
3. **Frontend Typecheck, Production Build & Brand Hygiene**:
   - Run `npm run typecheck` (`0` errors) and `npm run build`.
   - Verify `0` monospace font classes/declarations, `0` `"Game Review"` / `"Brilliant"`, `0` user-facing `"plies"`, and `0` `"(UTC)"` across `frontend/src/`.
4. **Playwright E2E & Visual Craft Verification (`http://localhost:4176`)**:
   - Verify `Overview` is default landing view when an account is linked, `Games (N)` rail toggle is hidden on `Overview`, and `Games` global shortcuts (`L`, `ArrowUp`, `ArrowDown`, `ArrowLeft`, `ArrowRight`, `Home`, `End`) are strictly inactive on `Overview`.
   - Verify low-coverage state (`Analyze latest 50` button), full-coverage state (Archive-Wide + Engine-Backed + Key Signals + single-pool Rating Trajectory chart), one-click drill-down into `Games` (active banner + exact count parity + loaded Hero Chess Study Stage), banner `Clear` and manual filter edit clearing drill-down, and preserving Overview slice filters on return.
   - Verify `0` console errors and `0` horizontal overflow at `1280×800`, `768×1024`, and `375×812`.

## Cleanup (Isolated Stack Only)

```bash
docker compose -p chesscoach-spec003 down -v
```
