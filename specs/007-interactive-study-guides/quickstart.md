# Quickstart & Developer Verification: Spec 007

**Feature**: `007-interactive-study-guides`

Refer to [data-model.md](data-model.md) for schema/catalog constraints and [contracts/study-guides-api.md](contracts/study-guides-api.md) for request/response shapes.

---

## 1. Run Reversible Migration & Zero-Stockfish v3 Backfill

```bash
cd backend

# Upgrade schema (adds analysis_settings.coaching_level, widens game_error_patterns & coaching_threads constraints,
# and backfills all already-analyzed games to PATTERNS_VERSION = 3 with 0 Stockfish calls)
alembic upgrade head

# Verify PostgreSQL 16 reversibility (cleanly removes study threads & tactical_motif rows before restoring constraints)
alembic downgrade 0006_strategic_leak_severity
alembic upgrade head

# Verify multi-step upgrade from 0004 -> 0007 on a DB with pre-seeded analyzed games
# (confirms backfill_patterns.py skips tactical_motif when target_version < 3)
alembic downgrade 0004_ai_coach_persistence
# seed analyzed game at 0004 (or run automated Postgres migration test)
alembic upgrade head
```

---

## 2. Run Backend Test Suites & Linter

```bash
cd backend
pytest -v \
  tests/test_rating_profile.py \
  tests/test_tactical_motifs.py \
  tests/test_study_catalog.py \
  tests/test_study_api.py \
  tests/test_study_coach_api.py
pytest -v
ruff check .
```

Expected outcomes:
- 100% of all 34 curated openings (`3–4` responses each) and all 18 Checkmates/Tactics, Middlegame, and Endgame guides (`2–4` scenarios each) pass `python-chess` legality verification.
- All 4 tactical motifs pass positive cases, false-positive guard traps, and live-vs-backfill bit-for-bit parity.
- All rating-band boundary, pool tie-break, daily/unrated fallback, and override tests pass.
- Zero regressions across Specs 001–006 tests and `ruff check .`.

---

## 3. Run Frontend Unit Tests, Typecheck & Build

```bash
cd frontend
npm test
npm run typecheck
npm run build
```

---

## 4. Verify Live Endpoints & Drill-Down Parity (Local Dev)

```bash
# 1. Inspect auto-calibrated rating profile
curl -s "http://localhost:8000/api/study/profile" | jq '.'

# 2. Switch coaching level override and verify persistence, then reset to auto
curl -s -X PATCH "http://localhost:8000/api/analysis/settings" \
  -H "Content-Type: application/json" \
  -d '{"coaching_level": "beginner"}' | jq '{coaching_level, active_coaching_band}'
curl -s -X PATCH "http://localhost:8000/api/analysis/settings" \
  -H "Content-Type: application/json" \
  -d '{"coaching_level": "auto"}' | jq '{coaching_level, active_coaching_band}'

# 3. Fetch personalized Study Hub catalog (works with 0 LLM keys)
curl -s "http://localhost:8000/api/study/guides" | jq '{band: .profile.active_band, recommended: (.recommended | length), tactics: (.tactics_checkmates | length), middlegame: (.middlegame | length), endgame: (.endgame | length), curated_openings: (.curated_openings | length)}'

# 4. Fetch a curated multi-response opening guide AND a non-catalog fallback opening guide (both 200 OK)
curl -s "http://localhost:8000/api/study/openings/london-system?color=white" | jq '{name, is_curated, responses: (.responses | length)}'
curl -s "http://localhost:8000/api/study/openings/birds-opening?color=white" | jq '{name, is_curated, fallback_note}'

# 5. Verify 100% count parity between Habits tactical_breakdown / multi-motif Study guides and GET /api/games
curl -s "http://localhost:8000/api/overview/habits" | jq '.tactical_breakdown.items[] | {motif_key, distinct_games, study_guide_slug}'
curl -s "http://localhost:8000/api/games?rated=true&tactical_motif=hung_piece&analyzed_only=true&page_size=1" | jq '.total'
curl -s "http://localhost:8000/api/study/guides/trade-discipline" | jq '{matching_games_count, drilldown}'
```

---

## 5. Warm Study Room Brand Hygiene & Playwright Visual QA

1. Verify zero prohibited jargon (`plies`, `cp`, `ACPL`, `Game Review`, `Brilliant`), zero `border-l-2`, zero monospace fonts, zero gradients/sparkles, and zero ALL-CAPS eyebrow spam across all new `frontend/src/components/study/` files and backend catalog copy.
2. Verify in Playwright across **desktop (`1280×800`)**, **tablet (`768×1024`)**, and **mobile (`375×812`)**:
   - 3-tab Top Studio Bar (`Overview | Games | Study`) renders cleanly with zero horizontal overflow at `375px`.
   - Account popover Coaching level selector and Study header level selector stay synchronized.
   - Contextual `Guide` modal (`z-40`) opens smoothly from `Overview → Openings`, `Overview → Habits` (Tactical Breakdown, Strategic Leaks, and Endgame Playbook), `Overview → Coach`, and `Games → Opening guide`; opening `FloatingCoachDrawer` (`z-50`) on top and pressing `Escape` closes only the drawer first.
   - Free-move drag/click exploration on `<InteractiveStudyBoard />` triggers live Stockfish plain-pawn evaluation, shows clickable best reply + optional brass arrow, resets cleanly via `"Back to guide"`, and opens `FloatingCoachDrawer` pre-loaded via `"Ask coach about this position"` (including cross-scenario `"Play on board"` snapping cleanly to `anchor_fen`).
   - Direct URLs `?tab=study&phase=endgame&guide=endgame-rook` AND `?tab=study&guide=endgame-rook` (omitted `phase`) plus browser Back/Forward navigation restore exact state cleanly.
