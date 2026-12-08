# Data Model & Migration Spec: Spec 006 — Strategic Leaks, Endgame Playbook & Tilt Analytics

**Feature**: `006-strategic-leaks-endgame-tilt` | **Migration**: `0005_strategic_leaks_endgame_tilt.py` (revises `0004_ai_coach_persistence`)

---

## 1. Schema Extension on `games` (`P0-3`)

Add nullable `started_at` on `games` so `analytics/sessions.py` measures true inter-game breaks (`max(0, g[i].started_at - g[i-1].played_at)`) rather than splitting back-to-back long Rapid games (`> 30 min` game duration):

| Column | Type | Nullable | Constraints | Semantics |
|---|---|---|---|---|
| `started_at` | `UTCDateTime()` (`DateTime(timezone=True)`) | `True` | `NULL` allowed | UTC start timestamp parsed from PGN headers (`UTCDate`+`StartTime` or `UTCDate`+`UTCTime`, normalized across UTC midnight rollover and validated against `played_at`: `0 <= played_at - started_at <= 24h` for live games; `NULL` if unavailable/invalid). |

- Populated during ingestion in `backend/app/ingestion/pgn_parser.py` (`ParsedGame.started_at` -> `Game.started_at`) and backfilled for existing live games (`time_class != 'daily'`, `started_at IS NULL`) in migration `0005` using a fast regex scan of the first `1024` characters of `games.pgn`.
- Cleanly dropped in `0005` `downgrade()`.

---

## 2. Schema Extensions on `game_analysis_summaries`

All new columns are nullable so existing rows upgrade cleanly before the migration's idempotent backfill runs (and `0`-ply games stay cleanly `NULL`). Uses `op.batch_alter_table("game_analysis_summaries")` for 100% SQLite + PostgreSQL 16 compatibility (matching `0003_player_overview_trends.py`).

| Column | Type | Nullable | Check Constraint | Semantics |
|---|---|---|---|---|
| `endgame_entry_type` | `String(24)` | `True` | `IN ('Non-endgame', 'Pawn', 'Rook', 'Minor-piece', 'Rook+Minor', 'Queen')` | Canonical `backend/app/coaching/endgame.py` entry category on pre-move board `B_{k-1}` of first endgame ply (`'Non-endgame'` when no endgame ply exists). |
| `endgame_final_type` | `String(24)` | `True` | `IN ('Non-endgame', 'Pawn', 'Rook', 'Minor-piece', 'Rook+Minor', 'Queen')` | Monotonic final endgame category on `B_N` (never reverts to `'Non-endgame'` after pawn promotion). |
| `endgame_entry_ply` | `Integer` | `True` | `IS NULL OR >= 1` | 1-based ply number of the first ply with `phase == 'endgame'` (`NULL` if endgame not reached). |
| `endgame_peak_wp` | `Float` | `True` | `IS NULL OR (0.0 <= x <= 100.0)` | Maximum player-perspective win probability at endgame entry `B_{k-1}` and across all endgame plies `k..N` (`NULL` if not reached). Used for winning-endgame conversion (`>= 85.0`). |
| `endgame_worst_wp` | `Float` | `True` | `IS NULL OR (0.0 <= x <= 100.0)` | Minimum player-perspective win probability at endgame entry `B_{k-1}` and across all endgame plies `k..N` (`NULL` if not reached). Used for defensive endgame save rate (`<= 20.0`). |
| `tactical_oversight_count` | `Integer` | `True` | `IS NULL OR >= 0` | Count of player error plies classified as `one_move_tactical_oversight`. |
| `positional_leak_count` | `Integer` | `True` | `IS NULL OR >= 0` | Count of player error plies classified as `quiet_positional_leak`. |
| `calculation_error_count` | `Integer` | `True` | `IS NULL OR >= 0` | Count of player error plies classified as `deeper_calculation_error`. |
| `patterns_version` | `Integer` | `True` | `IS NULL OR >= 1` | Deterministic classifier version stamp (`1` once classified/backfilled; `NULL` indicates pending backfill). |

### New Indexes on `game_analysis_summaries`
- `ix_game_analysis_summaries_endgame_entry_type` on `("endgame_entry_type", "game_id")` — accelerates `GET /api/games?endgame_type=...` and Endgame Playbook rollups.
- `ix_game_analysis_summaries_endgame_final_type` on `("endgame_final_type", "game_id")` — supports final-endgame queries and analytics parity.

---

## 3. New Table: `game_error_patterns`

Persists every deterministic per-ply error-nature classification and triggered strategic motif for analyzed games. Strictly scoped to both `user_id` and `linked_account_id` with `ON DELETE CASCADE` on `users.id`, `linked_accounts.id`, and `games.id` (`NFR-003`).

| Column | Type | Nullable | Constraints / FK | Semantics |
|---|---|---|---|---|
| `id` | `Integer` | `False` | `PK`, autoincrement | Surrogate primary key |
| `user_id` | `Integer` | `False` | `FK(users.id, ondelete="CASCADE")`, indexed | Multi-user scoping (`ADR-001`) |
| `linked_account_id` | `Integer` | `False` | `FK(linked_accounts.id, ondelete="CASCADE")`, indexed | Account unlink cascade cleanup (`NFR-003`) |
| `game_id` | `Integer` | `False` | `FK(games.id, ondelete="CASCADE")`, indexed | Parent analyzed game |
| `ply_number` | `Integer` | `False` | `CheckConstraint("ply_number >= 1")` | 1-based half-move index matching `game_plies.ply_number` |
| `pattern_kind` | `String(24)` | `False` | `CheckConstraint("pattern_kind IN ('error_nature', 'strategic_motif')")` | Distinguishes mutually exclusive error nature from strategic leak motifs |
| `pattern_key` | `String(48)` | `False` | `CheckConstraint` enforcing valid keys per `pattern_kind` (see below) | Canonical machine key |
| `phase` | `String(16)` | `False` | `CheckConstraint("phase IN ('opening', 'middlegame', 'endgame')")` | Game phase of the ply |
| `win_prob_loss` | `Float` | `False` | `CheckConstraint("win_prob_loss >= 0.0 AND win_prob_loss <= 100.0")` | Win-probability drop caused by this move |

### Compound Check Constraint (`ck_game_error_patterns_kind_key`)
```sql
(
  pattern_kind = 'error_nature' AND pattern_key IN (
    'one_move_tactical_oversight',
    'quiet_positional_leak',
    'deeper_calculation_error'
  )
) OR (
  pattern_kind = 'strategic_motif' AND pattern_key IN (
    'gave_up_bishop_pair_open',
    'weakened_castled_king',
    'traded_down_when_behind',
    'avoided_simplification_when_ahead',
    'bad_endgame_transition',
    'delayed_development_or_castling'
  )
)
```

### Unique Constraint & Indexes on `game_error_patterns`
- `uq_game_error_patterns_game_ply_kind_key`: `UNIQUE (game_id, ply_number, pattern_kind, pattern_key)`
- `ix_game_error_patterns_user_id`: `INDEX (user_id)`
- `ix_game_error_patterns_linked_account_id`: `INDEX (linked_account_id)`
- `ix_game_error_patterns_game_id`: `INDEX (game_id)`
- `ix_game_error_patterns_user_kind_key_game`: `INDEX (user_id, pattern_kind, pattern_key, game_id)` — fast `JOIN games` aggregation in `habits_service.py` and `EXISTS` drill-down filtering in `GET /api/games`.
- `ix_game_error_patterns_user_account_game`: `INDEX (user_id, linked_account_id, game_id)`

### ORM Relationship Wiring (`backend/app/models.py`)
- Add `started_at: Mapped[datetime | None]` on `Game`.
- Add `GameErrorPattern` model with `user`, `linked_account`, `game` relationships.
- Add `error_patterns: Mapped[list[GameErrorPattern]]` with `cascade="all, delete-orphan"` on `User`, `LinkedAccount`, and `Game` (ordered by `GameErrorPattern.ply_number, GameErrorPattern.id`).

---

## 4. Idempotent Zero-Stockfish Backfill Design (`P1-1`, `P1-4`)

### Strict Core-Table Isolation (`P1-4`)
Migration `0005` AND `backend/app/analysis/backfill_patterns.py` MUST execute strictly via SQLAlchemy Core `sa.table(...)` definitions against `conn: sa.Connection` (NEVER importing live ORM models inside Alembic migrations, ensuring future schema changes never break historical migration `0005` upgrades).

### Backfill Pass A — Live `games.started_at` (`P0-3`)
- Cursor batches (`BATCH_SIZE = 1000`, `games.id > last_id ORDER BY games.id ASC`) over `games` where `time_class != 'daily' AND started_at IS NULL`.
- Fetches `(id, played_at, sa.func.substr(pgn, 1, 1024))` — avoiding pulling full PGN movetexts across the wire!
- Runs pure `extract_pgn_started_at(pgn_prefix, played_at)` and bulk-updates non-null `started_at` values.

### Backfill Pass B — Analyzed Games Patterns & Endgames (`P1-1`, `P1-4`)
1. Cursor batches (`BATCH_SIZE = 200`, `summaries.id > last_summary_id ORDER BY summaries.id ASC`) over analyzed games (`games.analysis_status == 'analyzed'` AND `summaries.patterns_version IS NULL OR summaries.patterns_version < target_version`).
2. For `0`-ply analyzed games (`games.ply_count == 0`): set `endgame_entry_type = 'Non-endgame'`, `endgame_final_type = 'Non-endgame'`, `endgame_entry_ply = NULL`, `endgame_peak_wp = NULL`, `endgame_worst_wp = NULL`, counts `= 0`, `patterns_version = 1`.
3. For `ply_count >= 1` games in the 200-game batch, execute a **2-step selective fetch (`P1-4`)**:
   - **Step 1 (Lightweight scalar ply scan):** Fetch `(game_id, ply_number, side_to_move, uci, fen, eval_cp, eval_mate, eval_win_prob_white, win_prob_loss, best_move_uci, phase, classification)` ordered by `(game_id ASC, ply_number ASC)` — **NO `top_pvs` JSON column**!
   - Identify every linked-player error ply `k` (`side_to_move == player_color` AND `classification in ('inaccuracy', 'mistake', 'blunder', 'missed_opportunity')`) and collect the set of needed `(game_id, ply_number)` pairs `{k, k + 1}` (bounded to `k + 1 <= max_ply`).
   - **Step 2 (Selective `top_pvs` fetch):** Fetch `(game_id, ply_number, top_pvs)` ONLY for those error & successor `(game_id, ply_number)` pairs (chunked safely if needed), cutting JSON transfer & parsing by ~80%!
   - Reconstruct `B_{k-1}` directly from stored `fen` (`game.initial_fen` for `k == 1`, `plies[k-2].fen` for `k >= 2`), invoke `classify_game_patterns_and_endgame(...)`, delete any prior `game_error_patterns` for those `game_id`s, bulk-insert the fresh `game_error_patterns` rows, and bulk-update `game_analysis_summaries`.

### Live Pipeline Parity (`backend/app/analysis/pipeline.py`, `P1-1`)
- `analyze_game_snapshot()` constructs the exact same stored-ply input list (using `analyzed_plies` with stored `fen` and `top_pvs`, NEVER passing unpersisted `B_N.top_pvs`) and calls `classify_game_patterns_and_endgame()`.
- `commit_game_analysis()` atomically deletes any prior `GameErrorPattern` rows for `game.id` (handling deeper re-analysis cleanly), inserts fresh rows with `user_id=game.user_id, linked_account_id=game.linked_account_id`, and writes all 9 `GameAnalysisSummary` columns inside the same commit transaction.

### Reversibility (`0005` `downgrade()`)
1. Drop all indexes on `game_error_patterns` and drop `game_error_patterns`.
2. Drop `ix_game_analysis_summaries_endgame_final_type` and `ix_game_analysis_summaries_endgame_entry_type`.
3. Inside `op.batch_alter_table("game_analysis_summaries")`, drop all 9 check constraints and drop all 9 columns.
4. Inside `op.batch_alter_table("games")`, drop `started_at`.

---

## 5. Scale-Safe Query Discipline (`P0-4`)

- **`habits_service.py`**: Queries `game_error_patterns` strictly via `JOIN games ON game_error_patterns.game_id = games.id` with the exact indexed slice filters (and snapshot ceiling) — **NEVER** `GameErrorPattern.game_id.in_(analyzed_slice_ids)`.
- **`GET /api/games` (`tilt_bucket` / `session_bucket`)**: Executes lightweight ordered `SELECT Game.id FROM games ... WHERE <all other SQL filters> ORDER BY played_at DESC, id DESC`, intersects in Python against the session-meta matching ID `set` (`O(N)`), sets `total = len(matched_ids)`, slices `page_ids = matched_ids[offset:offset + page_size]` (`<= 100` IDs), and hydrates ONLY those `<= 100` rows via `Game.id.in_(page_ids)`.
