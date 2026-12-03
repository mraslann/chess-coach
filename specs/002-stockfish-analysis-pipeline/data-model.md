# Data Model: Spec 002 — Deterministic Stockfish Analysis Pipeline

**Feature**: `002-stockfish-analysis-pipeline`  
**Migration**: `backend/alembic/versions/0002_stockfish_analysis_pipeline.py` (revises `0001_initial_foundation`)

All new entities preserve Spec 001's `user_id` ownership discipline and clean cascading foreign keys (`ON DELETE CASCADE`).

---

## 1. `analysis_settings` (`AnalysisSettings`)

User-scoped persistent preferences for local background analysis (1:1 per `User`, lazily auto-provisioned with defaults).

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | `Integer` | PK, autoincrement | Surrogate primary key |
| `user_id` | `Integer` | FK → `users.id` (`ON DELETE CASCADE`), `NOT NULL`, `UNIQUE` (`uq_analysis_settings_user_id`) | Owning user |
| `background_paused` | `Boolean` | `NOT NULL`, default `False` | When `True`, worker skips `priority <= 0` jobs while still serving `priority > 0` on-demand jobs |
| `default_depth_preset` | `String(16)` | `NOT NULL`, default `'standard'`, CHECK `IN ('standard', 'deep')` | Default preset for auto-analysis, batch triggers, and single-game Analyze |
| `updated_at` | `UTCDateTime` | `NOT NULL`, default `utc_now` | Last settings change timestamp (UTC) |

---

## 2. `analysis_jobs` (`AnalysisJob`)

Relational PostgreSQL `SKIP LOCKED` job queue table for single-game Stockfish analysis requests.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | `Integer` | PK, autoincrement | Job identifier |
| `user_id` | `Integer` | FK → `users.id` (`ON DELETE CASCADE`), `NOT NULL`, indexed | Owning user |
| `game_id` | `Integer` | FK → `games.id` (`ON DELETE CASCADE`), `NOT NULL`, indexed | Target game |
| `priority` | `Integer` | `NOT NULL`, default `0` | `0` = normal background/batch, `10` = high-priority on-demand |
| `depth_preset` | `String(16)` | `NOT NULL`, default `'standard'`, CHECK `IN ('standard', 'deep')` | Requested preset label |
| `target_depth` | `Integer` | `NOT NULL`, CHECK `target_depth >= 1` | Exact Stockfish search depth for this job (e.g., `14` or `20`) |
| `status` | `String(16)` | `NOT NULL`, default `'queued'`, CHECK `IN ('queued', 'running', 'completed', 'failed')` | Job lifecycle state |
| `attempts` | `Integer` | `NOT NULL`, default `0`, CHECK `attempts >= 0` | Number of execution attempts started |
| `max_attempts` | `Integer` | `NOT NULL`, default `3`, CHECK `max_attempts >= 1` | Maximum bounded retry count |
| `locked_at` | `UTCDateTime` | nullable | Lease/heartbeat timestamp updated while `status = 'running'` |
| `started_at` | `UTCDateTime` | nullable | First execution start timestamp (UTC) |
| `finished_at` | `UTCDateTime` | nullable | Terminal completion/failure timestamp (UTC) |
| `error_message` | `Text` | nullable | Concise diagnostic message on error/failure |
| `created_at` | `UTCDateTime` | `NOT NULL`, default `utc_now` | Enqueue timestamp (UTC) |

**Indexes & Constraints**:
- `uq_analysis_jobs_one_active_per_game`: Partial unique index on `(game_id)` WHERE `status IN ('queued', 'running')` (both PostgreSQL and SQLite). Enforces strict single-flight per game.
- `ix_analysis_jobs_claim_order`: Composite index on `(status, priority DESC, created_at ASC, id ASC)` for fast worker claiming.
- `ix_analysis_jobs_user_status`: Index on `(user_id, status)`.

**State Transitions**:
- Enqueue: `queued` (sets `Game.analysis_status = 'queued'`)
- Claim: `queued → running` (`attempts += 1`, `locked_at = now`, `started_at = coalesce(started_at, now)`, sets `Game.analysis_status = 'running'`)
- Stale lease recovery / transient retry (`attempts < max_attempts`): `running → queued` (`locked_at = null`, sets `Game.analysis_status = 'queued'`)
- Exhausted retries (`attempts >= max_attempts`): `running → failed` (`finished_at = now`, sets `Game.analysis_status = 'failed'`)
- Atomic success: `running → completed` (`finished_at = now`, `error_message = null`, sets `Game.analysis_status = 'analyzed'`)

---

## 3. `game_analysis_summaries` (`GameAnalysisSummary`)

1:1 cascading child of `Game` persisting engine provenance, `ply 0` evaluation, and Spec 003-ready game-level metrics.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | `Integer` | PK, autoincrement | Surrogate primary key |
| `game_id` | `Integer` | FK → `games.id` (`ON DELETE CASCADE`), `NOT NULL`, `UNIQUE` (`uq_game_analysis_summaries_game_id`) | Target game |
| `engine_name` | `String(120)` | `NOT NULL` | UCI engine identifier (e.g., `Stockfish 17.1`) |
| `analysis_depth` | `Integer` | `NOT NULL`, CHECK `analysis_depth >= 0` | Search depth used (`0` for 0-ply games) |
| `multipv_count` | `Integer` | `NOT NULL`, CHECK `multipv_count >= 1` | Configured MultiPV count |
| `analyzed_at` | `UTCDateTime` | `NOT NULL`, default `utc_now` | Completion timestamp (UTC) |
| `initial_eval_cp` | `Integer` | nullable | White-perspective centipawns at `ply 0` (`null` for mate or 0-ply) |
| `initial_eval_mate` | `Integer` | nullable | White-perspective mate distance at `ply 0` (`null` for non-mate or 0-ply) |
| `initial_eval_win_prob_white` | `Float` | nullable, CHECK `IS NULL OR (0.0 <= x <= 100.0)` | White win probability `[0, 100]` at `ply 0` (`null` for 0-ply) |
| `player_accuracy` | `Float` | nullable, CHECK `IS NULL OR (0.0 <= x <= 100.0)` | Linked player's mean move accuracy (`null` if 0 player plies) |
| `opponent_accuracy` | `Float` | nullable, CHECK `IS NULL OR (0.0 <= x <= 100.0)` | Opponent's mean move accuracy (`null` if 0 opponent plies) |
| `opening_accuracy` | `Float` | nullable, CHECK `IS NULL OR (0.0 <= x <= 100.0)` | Linked player's opening accuracy (`null` if 0 player opening plies) |
| `middlegame_accuracy` | `Float` | nullable, CHECK `IS NULL OR (0.0 <= x <= 100.0)` | Linked player's middlegame accuracy (`null` if 0 player middlegame plies) |
| `endgame_accuracy` | `Float` | nullable, CHECK `IS NULL OR (0.0 <= x <= 100.0)` | Linked player's endgame accuracy (`null` if 0 player endgame plies) |
| `player_acpl` | `Float` | nullable, CHECK `IS NULL OR player_acpl >= 0.0` | Linked player's mean capped CPL (`null` if 0 player plies) |
| `best_count` | `Integer` | `NOT NULL`, default `0`, CHECK `>= 0` | Linked player's `best` ply count |
| `good_count` | `Integer` | `NOT NULL`, default `0`, CHECK `>= 0` | Linked player's `good` ply count |
| `inaccuracy_count` | `Integer` | `NOT NULL`, default `0`, CHECK `>= 0` | Linked player's `inaccuracy` ply count |
| `mistake_count` | `Integer` | `NOT NULL`, default `0`, CHECK `>= 0` | Linked player's `mistake` ply count |
| `blunder_count` | `Integer` | `NOT NULL`, default `0`, CHECK `>= 0` | Linked player's `blunder` ply count |
| `missed_opportunity_count` | `Integer` | `NOT NULL`, default `0`, CHECK `>= 0` | Linked player's `missed_opportunity` ply count |
| `critical_moments_count` | `Integer` | `NOT NULL`, default `0`, CHECK `>= 0` | Linked player's `is_critical == True` ply count |
| `time_trouble_moves_count` | `Integer` | nullable, CHECK `IS NULL OR >= 0` | Linked player's `is_time_trouble == True` ply count (`null` for Daily or 0 clocked player plies) |
| `peak_win_prob` | `Float` | nullable, CHECK `IS NULL OR (0.0 <= x <= 100.0)` | Linked player's max win probability across $B_1 \dots B_P$ (`null` for 0-ply) |
| `worst_win_prob` | `Float` | nullable, CHECK `IS NULL OR (0.0 <= x <= 100.0)` | Linked player's min win probability across $B_1 \dots B_P$ (`null` for 0-ply) |
| `peak_advantage_cp` | `Integer` | nullable, CHECK `IS NULL OR (-1000 <= x <= 1000)` | Linked player's max capped cp advantage across $B_1 \dots B_P$ (`null` for 0-ply) |
| `worst_deficit_cp` | `Integer` | nullable, CHECK `IS NULL OR (-1000 <= x <= 1000)` | Linked player's min capped cp evaluation across $B_1 \dots B_P$ (`null` for 0-ply) |

---

## 4. `game_plies` (`GamePly` — Enriched Columns)

Extends existing Spec 001 `game_plies` table with nullable deterministic analysis columns:

| Field | Type | Constraints | Description |
|---|---|---|---|
| `eval_cp` | `Integer` | nullable | Post-move White-perspective centipawns (`null` for mate/checkmate or unanalyzed) |
| `eval_mate` | `Integer` | nullable | Post-move White-perspective mate (`+M` White mates, `-M` Black mates, `0` delivered checkmate, `null` non-mate) |
| `eval_win_prob_white` | `Float` | nullable, CHECK `IS NULL OR (0.0 <= x <= 100.0)` | Post-move White win probability `[0.0, 100.0]` |
| `win_prob_loss` | `Float` | nullable, CHECK `IS NULL OR (0.0 <= x <= 100.0)` | Mover's win-probability drop on this ply |
| `cpl` | `Integer` | nullable, CHECK `IS NULL OR cpl >= 0` | Mover's capped centipawn loss on this ply |
| `best_move_uci` | `String(16)` | nullable | Pre-move PV #1 first move in UCI |
| `best_move_san` | `String(24)` | nullable | Pre-move PV #1 first move in SAN |
| `top_pvs` | `JSON` | nullable | Pre-move top MultiPV lines: `[{"rank": 1, "move_uci": "...", "move_san": "...", "san_line": ["..."], "eval_cp": int\|null, "eval_mate": int\|null, "eval_win_prob_white": float}]` (max 8 SAN moves per PV) |
| `phase` | `String(16)` | nullable, CHECK `IS NULL OR phase IN ('opening', 'middlegame', 'endgame')` | Monotonic game phase |
| `classification` | `String(24)` | nullable, CHECK `IS NULL OR classification IN ('best', 'good', 'inaccuracy', 'mistake', 'blunder', 'missed_opportunity')` | Deterministic move classification |
| `is_critical` | `Boolean` | nullable | Turning-point critical-moment flag |
| `is_time_trouble` | `Boolean` | nullable | Live-clock low-time flag (`null` for Daily or clockless plies) |

---

## 5. `games` (`Game` — Existing Column Semantics & Index)

- `Game.analysis_status` (existing `String(16)`, default `'pending'`) transitions across: `'pending'`, `'queued'`, `'running'`, `'analyzed'`, `'failed'`.
- Add index `ix_games_user_analysis_status` on `(user_id, analysis_status)` for fast status counts and batch unanalyzed queries.
