# Quickstart & Developer Verification: Spec 006

**Feature**: `006-strategic-leaks-endgame-tilt`

---

## 1. Run Reversible Migration & Zero-Stockfish Backfill

```bash
cd backend

# Upgrade schema + automatically backfill live games.started_at & all already-analyzed games (0 Stockfish calls)
alembic upgrade head

# Optional standalone idempotent backfill CLI (e.g., after DB restore or classifier upgrade)
python -m app.analysis.backfill_patterns

# Verify reversibility on PostgreSQL 16 (drops game_error_patterns, summary cols, and games.started_at cleanly)
alembic downgrade 0004_ai_coach_persistence
alembic upgrade head
```

---

## 2. Run Backend Tests & Linter

```bash
cd backend
pytest -v tests/test_patterns_classifier.py tests/test_sessions_tilt.py tests/test_habits_api.py tests/test_habits_coach_integration.py
pytest -v
ruff check .
```

---

## 3. Run Frontend Typecheck, Unit Tests & Build

```bash
cd frontend
npm test
npm run typecheck
npm run build
```

---

## 4. Verify Live Habits Endpoint & Drill-Down Parity (Local Dev)

```bash
# Fetch Habits diagnostics for default slice (all speeds, both colors, rated only, last 30 games)
curl -s "http://localhost:8000/api/overview/habits?time_class=all&color=both&rated=rated_only&window=last_30_games" | jq '.tactical_vs_positional, .strategic_leaks, .endgame_playbook.total_endgame_games, .tilt_and_fatigue.status'

# Verify 100% count parity on a Rook endgame drill-down
curl -s "http://localhost:8000/api/games?rated=true&endgame_type=Rook&analyzed_only=true&page_size=1" | jq '.total'

# Verify 100% count parity on an unconverted winning Rook endgame drill-down
curl -s "http://localhost:8000/api/games?rated=true&endgame_type=Rook&endgame_conversion_bucket=winning_unconverted&analyzed_only=true&page_size=1" | jq '.total'

# Verify 100% count parity on a tilt drill-down (bounded <=100 page_ids hydration)
curl -s "http://localhost:8000/api/games?rated=true&tilt_bucket=after_2_plus_losses&page_size=1" | jq '.total'
```

---

## 5. Warm Study Room Hygiene & Visual Verification

- Confirm zero prohibited jargon (`cp`, `pp`, `plies`) in `frontend/src/components/overview/HabitsView.tsx` and `backend/app/analytics/endgame_playbook.py` / `habits_service.py` user-facing copy.
- Confirm zero `border-l-2`, zero `uppercase` eyebrow labels, zero monospace fonts, and zero gradients/sparkles in new frontend components.
- Open `http://localhost:5173/?tab=overview&section=habits` on desktop (`1280×800`), tablet (`768×1024`), and mobile (`375×812`) to verify calm layout, zero horizontal overflow, expandable Endgame Playbook drawer, automatic refresh on background sync/analysis completion, and 1-click move-level deep-linking into **Games**.
