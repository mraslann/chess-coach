# Implementation Plan: Recurring Strategic Leaks, Endgame Playbook & Tilt Analytics

**Branch**: `006-strategic-leaks-endgame-tilt` | **Date**: 2026-12-08 (Revised post-Adversarial Gate 1 Audit) | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/006-strategic-leaks-endgame-tilt/spec.md`

---

## Summary

Build Spec 006 inside the existing ChessCoach modular monolith (`FastAPI` + `SQLAlchemy`/PostgreSQL 16 + `python-chess` + `Vite`/`React`/`TypeScript`/`Tailwind`) delivering all five approved coaching dimensions with **zero Stockfish re-runs**, **zero LLM guesswork**, and **zero unbounded SQL bind lists**:

1. **Deterministic Non-Circular 3-Step Pattern & Endgame Classifier (`backend/app/analysis/patterns.py`)**: Pure `python-chess` classifier operating on persisted ply inputs (identical for live analysis and backfill, including `k == N` fallback and defensive `san_line` bounds/parse handling) to compute:
   - Step 1: `is_tactical_oversight` with net material subtraction (`net_opp_gain = opp_see_gain - v_player_captured`), player-POV mate signs (excluding `0`), and `k == N` board fallback.
   - Step 2: 6 sharp false-positive-guarded `strategic_motif` tags (equal-value trade guards on `traded_down_when_behind` / `avoided_simplification_when_ahead` / `bad_endgame_transition`, player-relative ranks + trapped corner rook guard on `weakened_castled_king`, `capped_side_cp` for `cp_before`).
   - Step 3: Mutually exclusive 3-way `error_nature`, plus persisted endgame summary fields (`endgame_entry_type`, `endgame_final_type`, `endgame_entry_ply`, `endgame_peak_wp`, `endgame_worst_wp`) reusing `backend/app/coaching/endgame.py` verbatim.
2. **Reversible Migration `0005_strategic_leaks_endgame_tilt.py`**: Adds nullable `games.started_at` (with fast PGN header-prefix regex backfill + ingestion parser support in `pgn_parser.py`), extends `game_analysis_summaries` with 9 endgame/error-nature columns + 2 indexes, creates `game_error_patterns` (`user_id` + `linked_account_id` + `game_id` `ON DELETE CASCADE`), and runs an idempotent SQLAlchemy Core `sa.table(...)` batched backfill (2-step selective `top_pvs` fetch) with zero Stockfish calls.
3. **Offline ~1500 Endgame Playbook (`backend/app/analytics/endgame_playbook.py`) & True Inter-Game Session Engine (`backend/app/analytics/sessions.py`)**: Bundled deterministic 3–4 golden rules + 1–2 pitfalls per endgame family (`Rook`, `Pawn`, `Minor-piece`, `Rook+Minor`, `Queen`), plus a fast chronological live-session classifier measuring true inter-game breaks (`max(0, g[i].started_at - g[i-1].played_at) <= 30 min`, falling back to `played_at` delta when `started_at` is null, `daily` excluded, computed per `(user_id, linked_account_id)` before slice filtering).
4. **Dedicated Habits Analytics Service & Scale-Safe API (`backend/app/analytics/habits_service.py`, `GET /api/overview/habits`, `GET /api/games`)**: Uses `JOIN games` (never `IN (analyzed_slice_ids)`), largest-remainder `0.1%` rounding for `100.0%` error shares, exact `player_accuracy`/`endgame_accuracy` denominators, and ordered `Game.id` Python intersection + bounded `<= 100` `page_ids` hydration in `GET /api/games`, achieving `< 250ms` (budget `< 1.0s` at `5,441+` games) with 100% count parity and move-level deep links (`deepLinkTarget.ts` Rules `0a`, `0b`, `0c` including `B_{k-1}` entry WP, and Rule 7 including `tilt_bucket`/`session_bucket`).
5. **Calm 5th Overview Tab (`Habits`) & Deep AI Coach Integration**: Adds quiet `Habits` tab (`Summary | Openings | Performance | Habits | Coach`), responsive Warm Study Room `HabitsView.tsx` with automatic background sync/analysis refresh (`overall_games`, `overall_analyzed`, `snapshot_max_game_id`), and enriches `query_player_patterns` (locked & non-locked slices), `get_game_context`, `verifier.py` (strict non-colliding `(endgame_type, endgame_conversion_bucket)` + case-insensitive & string-form matching), `service.py` (shared `snap_now`), and `prompts.py`.

---

## Technical Context

**Language/Version**: Python 3.12 (backend), TypeScript 5 / React 18 (frontend)

**Primary Dependencies**:
- Backend: FastAPI, SQLAlchemy 2, Alembic, psycopg 3, Pydantic v2, `python-chess` (zero new Python dependencies required).
- Frontend: Vite, React, TypeScript, Tailwind CSS, Lucide icons, `@fontsource/figtree` (zero new npm dependencies required).

**Storage**: PostgreSQL 16 (production/Docker) and SQLite (unit tests), migrated via reversible Alembic migration `0005_strategic_leaks_endgame_tilt.py`.

**Testing**:
- Backend: `pytest` + `ruff check .` (full classifier & false-positive trap suite including every P0/P1 regression case, session/tilt true inter-game break & midnight-rollover tests, 5,441-game `< 1.0s` latency & zero-bind-overflow tests, 100% drill-down parity, Coach tools + verifier collision tests, and live Postgres 16 `upgrade -> downgrade -> upgrade` + cascade delete).
- Frontend: `vitest` (`deepLinkTarget` tests covering Rules `0a`/`0b`/`0c` including `B_{k-1}` entry WP and Rule 7 tilt/session), `npm run typecheck`, `npm run build`, Warm Study Room hygiene grep, and Playwright E2E + visual verification across desktop (`1280×800`), tablet (`768×1024`), and mobile (`375×812`).

**Performance Goals**:
- `GET /api/overview/habits`: `< 1.0s` hard budget (target `< 250ms`) at `5,441+` live games and `>= 500` analyzed games.
- Migration backfill: `0` Stockfish calls; `< 10s` for `5,000+` analyzed games (with 2-step selective `top_pvs` fetch & 1024-byte `pgn` header-prefix `started_at` backfill).
- `GET /api/games` with any Habits drill-down filter: `< 150ms` with strictly bounded `<= 100` `page_ids` hydration.

---

## Constitution Check

- **I. Deterministic Engine Truth Before AI Interpretation**: PASS — 100% deterministic `python-chess`, stored Stockfish evals/PVs, and SQL/Python analytics with strict live-vs-backfill parity.
- **II. Statistical Honesty & Evidence-Backed Coaching**: PASS — Recurrence `>= 3` distinct games, Tilt/Fatigue `n >= 10` in both groups, Spec 003 thresholds (`>= 10` general / `>= 8` endgame conversion & defense), largest-remainder `100.0%` shares, exact `n` exposed everywhere, and 100% count-parity drill-downs.
- **III. Provider-Independent AI & Zero-Key Graceful Baseline**: PASS — 100% of `Habits` (including offline Endgame Playbook) works with zero AI keys.
- **IV. Simplicity First & Modular Monolith Discipline**: PASS — Zero new dependencies or containers; clean modular layout inside existing `analysis/`, `analytics/`, `coaching/`, and `overview/` modules.
- **V. Design & Craft as a First-Class Engineering Requirement**: PASS — Quiet 5th Overview sub-tab (`Habits`), Warm Study Room tokens (`docs/BRAND.md`, `ADR-010`), zero `cp`/`pp`/`plies`, zero `border-l-2`, zero ALL-CAPS eyebrows, zero monospace, zero gradients/sparkles.
- **VI. Test-First Verification & Evidence Before Completion**: PASS — Explicit unit, integration, scale, Postgres migration, and Playwright visual verification gates.
- **VII. Platform Compliance & IP Hygiene**: PASS — Post-game only, zero Chess.com trademarks or assets.

---

## Project Structure & File Map

### Documentation (this feature)
```text
specs/006-strategic-leaks-endgame-tilt/
├── spec.md
├── checklists/requirements.md
├── research.md
├── plan.md
├── data-model.md
├── contracts/
│   └── patterns-api.md
├── quickstart.md
└── tasks.md
```

### Source Code (worktree root)
```text
backend/
├── alembic/versions/
│   └── 0005_strategic_leaks_endgame_tilt.py  # games.started_at + game_analysis_summaries cols/indexes + game_error_patterns + Core-table batched backfill
├── app/
│   ├── models.py                             # Add Game.started_at, extend GameAnalysisSummary, add GameErrorPattern
│   ├── schemas.py                            # Add Habits schemas, extend GameDrilldownDescriptor, GameAnalysisSummaryRead, GameDetail
│   ├── ingestion/
│   │   ├── base.py                           # Add started_at: datetime | None = None on ParsedGame
│   │   ├── pgn_parser.py                     # Pure extract_pgn_started_at() (UTCDate/StartTime + midnight rollover) wired into parse_chesscom_game()
│   │   └── sync_service.py                   # Persist parsed.started_at onto Game.started_at
│   ├── analysis/
│   │   ├── patterns.py                       # Pure non-circular 3-step error_nature + 6 strategic motifs + endgame summary fields + k==N fallback
│   │   ├── backfill_patterns.py              # SQLAlchemy Core sa.table(...) 2-step top_pvs & started_at backfill + CLI
│   │   ├── scoring.py                        # Extend GameSummaryMetrics with endgame & error-nature rollup fields
│   │   └── pipeline.py                       # Invoke patterns classifier using persisted-ply inputs & atomic replace-on-commit
│   ├── analytics/
│   │   ├── endgame_playbook.py               # Bundled offline ~1500 golden rules + pitfalls (5 endgame types) + motif copy catalog
│   │   ├── sessions.py                       # True inter-game break live-session & tilt engine (started_at - prev.played_at <= 30 min, daily excluded)
│   │   ├── partitioning.py                   # Extend build_drilldown_descriptor with 6 optional Habits drill-down fields
│   │   └── habits_service.py                 # Slice-consistent GET /api/overview/habits via JOIN games (zero unbounded IN) + largest-remainder rounding
│   ├── api/
│   │   ├── overview.py                       # Add GET /api/overview/habits endpoint
│   │   └── games.py                          # Support 6 new Habits query params (ordered Game.id intersection + <=100 page_ids hydration) + GameDetail.error_patterns
│   └── coaching/
│       ├── tools.py                          # Enrich query_player_patterns (locked & non-locked slices) & get_game_context + extract Habits drill-downs
│       ├── verifier.py                       # Whitelist 6 new Habits drill-down fields with strict (endgame_type, conversion) matching & case-insensitivity
│       ├── service.py                        # Compute snapshot_overview & snapshot_habits with one shared snap_now = utc_now() and lock drill-downs
│       └── prompts.py                        # Enrich Game & Overview Coach prompts for grounded position eval, trade discipline, endgame & tilt habits
└── tests/
    ├── test_patterns_classifier.py           # All 6 motifs, all P0/P1/P2 traps (B×N net=0, trapped corner rook, k==N parity, bad san_line), 3 error natures, endgame WP
    ├── test_sessions_tilt.py                 # True inter-game started_at break, 35-min Rapid back-to-back, midnight rollover, fallback, color-slice safety, low-N guards
    ├── test_habits_api.py                    # GET /api/overview/habits, 100% GET /api/games parity, 5,441-game perf (<1s) + zero bind overflow, backfill & re-analysis
    └── test_habits_coach_integration.py      # Locked & non-locked query_player_patterns, get_game_context, verifier endgame/unconverted non-collision, zero-key safety

frontend/
└── src/
    ├── api/
    │   ├── types.ts                          # Habits response types, GameErrorPatternRead, extended GameDrilldownDescriptor & GameDetail
    │   └── client.ts                         # getOverviewHabits() + serialize 6 new drilldown query params in getGames()
    ├── utils/
    │   └── navigation.ts                     # Add "habits" to OverviewSectionTab
    ├── workbench/
    │   ├── deepLinkTarget.ts                 # Rules 0a/0b/0c (incl. B_{k-1} entry WP for winning_unconverted) + Rule 7 tilt_bucket/session_bucket
    │   └── __tests__/
    │       └── deepLinkTarget.test.ts        # Unit tests for all Spec 006 Habits deep-link rules & edge cases
    └── components/
        └── overview/
            ├── OverviewView.tsx              # Add 5th tab "Habits", fetch/cache per slice with stale-request guard + overall_games/overall_analyzed/snapshot_max_game_id auto-refresh
            └── HabitsView.tsx                # Calm Warm Study Room Habits lens: Error Split & Leaks, Endgame Playbook, Tilt & Fatigue
```

---

## Latency & Verification Plan

### Latency Budget (`5,441` live games, `>= 500` analyzed games)
| Query / Step in `GET /api/overview/habits` | Expected Cost | Guardrail |
|---|---|---|
| 1. Slice `games` LEFT JOIN `game_analysis_summaries` (scalar columns only, indexed) | ~20–40 ms | Zero `game_plies` / `pgn` scan |
| 2. Live session stream `SELECT id, linked_account_id, started_at, played_at, time_class, rated, player_color, white_rating, black_rating, player_result FROM games WHERE user_id = :uid AND time_class != 'daily' ORDER BY played_at ASC, id ASC` | ~10–25 ms | Covered by index; single `O(N)` pass in Python (~2 ms) |
| 3. Pattern rollup `SELECT gep.game_id, gep.pattern_kind, gep.pattern_key, gep.win_prob_loss FROM game_error_patterns gep JOIN games g ON gep.game_id = g.id WHERE <indexed slice & snapshot filters>` (`P0-4`) | ~15–40 ms | Zero `IN (...)` bind list; covered by composite index |
| 4. Pure Python aggregation (endgame 5-type stats, recurrence `>= 3`, largest-remainder error split, tilt/fatigue, drill-downs) | ~5–15 ms | `O(N)` linear scan |
| **Total** | **~50–120 ms** | **Hard budget `< 1,000 ms` (`NFR-001`)** |
