# Data Model: Spec 001 — Project Foundation & Chess.com Ingestion

**Date**: 2026-12-02 | **Spec**: [spec.md](./spec.md)

All top-level domain records carry a direct non-null `user_id` foreign key (`users.id`), while strict child records (`archive_sync_states`, `game_plies`) inherit ownership via non-null `ON DELETE CASCADE` foreign keys to their `user_id`-owned parent (`linked_accounts.id` / `games.id`).

---

## Entities & Field Constraints

### 1. `User` (`users`)
Single auto-provisioned local user in v1 (`DEFAULT_LOCAL_USER_SLUG = "local"`), establishing the multi-user boundary from day one.

| Field | Type | Constraints | Notes |
|---|---|---|---|
| `id` | Integer (PK) | Auto-increment, non-null | Primary key (`user_id` target) |
| `slug` | String(64) | Unique, non-null | `"local"` for default v1 profile |
| `display_name` | String(120) | Non-null | Default `"Local Player"` |
| `created_at` | DateTime(tz) | Non-null, UTC default now | |

---

### 2. `LinkedAccount` (`linked_accounts`)
Platform-neutral external chess account owned by a `User`. Spec 001 UI manages one active account at a time while schema supports multiple accounts for Spec 007.

| Field | Type | Constraints | Notes |
|---|---|---|---|
| `id` | Integer (PK) | Auto-increment, non-null | |
| `user_id` | Integer (FK → `users.id`) | Non-null, `ON DELETE CASCADE`, indexed | Direct owner scope (`FR-006`) |
| `platform` | String(32) | Non-null, enum: `chesscom` (extensible to `lichess`) | Platform adapter key |
| `normalized_username` | String(100) | Non-null, trimmed lowercase | Canonical matching key |
| `display_username` | String(100) | Non-null | Original/display casing from platform |
| `platform_profile_url` | String(500) | Nullable | Public profile URL |
| `last_synced_at` | DateTime(tz) | Nullable | Updated on successful/partial sync completion |
| `created_at` | DateTime(tz) | Non-null, UTC | |
| `updated_at` | DateTime(tz) | Non-null, UTC | |

**Constraints**:
- `UNIQUE (user_id, platform, normalized_username)`

---

### 3. `ArchiveSyncState` (`archive_sync_states`)
Strict child of `LinkedAccount` storing HTTP conditional caching validators and checkpoint timestamps per monthly archive.

| Field | Type | Constraints | Notes |
|---|---|---|---|
| `id` | Integer (PK) | Auto-increment, non-null | |
| `linked_account_id` | Integer (FK → `linked_accounts.id`) | Non-null, `ON DELETE CASCADE`, indexed | Inherits `user_id` ownership (`FR-006`) |
| `archive_url` | String(500) | Non-null | Canonical monthly archive URL |
| `year` | Integer | Non-null, range `1990..2100` | UTC calendar year |
| `month` | Integer | Non-null, range `1..12` | UTC calendar month |
| `etag` | String(255) | Nullable | Stored HTTP `ETag` validator |
| `last_modified` | String(255) | Nullable | Stored HTTP `Last-Modified` validator |
| `last_checked_at` | DateTime(tz) | Nullable | Last HTTP validation attempt |
| `last_synced_at` | DateTime(tz) | Nullable | Non-null once archive completed cleanly |
| `games_count` | Integer | Non-null, default `0`, `>= 0` | Standard games seen in last fetched archive |

**Constraints**:
- `UNIQUE (linked_account_id, archive_url)`
- `INDEX (linked_account_id, year, month)`

---

### 4. `SyncRun` (`sync_runs`)
Top-level `user_id`-owned audit record and live progress tracker for each sync execution.

| Field | Type | Constraints | Notes |
|---|---|---|---|
| `id` | Integer (PK) | Auto-increment, non-null | |
| `user_id` | Integer (FK → `users.id`) | Non-null, `ON DELETE CASCADE`, indexed | Direct owner scope (`FR-006`) |
| `linked_account_id` | Integer (FK → `linked_accounts.id`) | Non-null, `ON DELETE CASCADE`, indexed | |
| `mode` | String(16) | Non-null, enum: `incremental` \| `full`, default `incremental` | Closed-month skip vs. full re-validation |
| `status` | String(16) | Non-null, enum: `queued` \| `running` \| `completed` \| `partial` \| `failed` | Single-flight enforced on `queued`/`running` |
| `started_at` | DateTime(tz) | Non-null, UTC | |
| `finished_at` | DateTime(tz) | Nullable, UTC | |
| `archives_total` | Integer | Non-null, default `0`, `>= 0` | Total archives scheduled for this run |
| `archives_processed` | Integer | Non-null, default `0`, `>= 0` | Archives fetched & processed |
| `archives_unchanged` | Integer | Non-null, default `0`, `>= 0` | Closed skipped + HTTP 304 unchanged |
| `games_imported` | Integer | Non-null, default `0`, `>= 0` | Newly inserted standard games |
| `games_skipped_duplicate` | Integer | Non-null, default `0`, `>= 0` | Already stored or in-batch duplicate |
| `games_skipped_variant` | Integer | Non-null, default `0`, `>= 0` | Non-standard `rules != "chess"` |
| `games_failed` | Integer | Non-null, default `0`, `>= 0` | Missing/malformed PGN or unmatched player |
| `error_message` | Text | Nullable | Clear actionable summary on `partial`/`failed` |

**State Transitions**:
- `queued` → `running` → `completed` | `partial` | `failed`
- Startup recovery: any stale `queued` or `running` row left by a prior process crash is transitioned to `partial` (if `archives_processed > 0`) or `failed` with an explanatory `error_message` and `finished_at = now`.

---

### 5. `Game` (`games`)
Top-level `user_id`-owned canonical chess game record.

| Field | Type | Constraints | Notes |
|---|---|---|---|
| `id` | Integer (PK) | Auto-increment, non-null | |
| `user_id` | Integer (FK → `users.id`) | Non-null, `ON DELETE CASCADE`, indexed | Direct owner scope (`FR-006`) |
| `linked_account_id` | Integer (FK → `linked_accounts.id`) | Non-null, `ON DELETE CASCADE`, indexed | |
| `platform` | String(32) | Non-null, enum: `chesscom` (extensible) | |
| `external_game_id` | String(255) | Non-null | Chess.com `uuid`, fallback canonical `url` |
| `external_url` | String(500) | Non-null | Direct public URL to original game |
| `played_at` | DateTime(tz) | Non-null, UTC, indexed | Completion timestamp (`end_time` → PGN `EndDate`/`EndTime` → `UTCDate`/`UTCTime`) |
| `time_class` | String(16) | Non-null, enum: `bullet` \| `blitz` \| `rapid` \| `daily`, indexed | |
| `time_control` | String(64) | Non-null | Raw PubAPI value (e.g., `"600"`, `"180+2"`, `"1/86400"`) |
| `rated` | Boolean | Non-null, default `true` | |
| `rules` | String(32) | Non-null, default `"chess"` | Standard chess in Spec 001 |
| `initial_fen` | String(128) | Nullable | `null` for standard starting position; populated for custom `initial_setup` / `[FEN]` |
| `player_color` | String(8) | Non-null, enum: `white` \| `black`, indexed | Linked player's side |
| `white_username` | String(100) | Non-null | |
| `white_rating` | Integer | Nullable, `>= 0` | |
| `black_username` | String(100) | Non-null | |
| `black_rating` | Integer | Nullable, `>= 0` | |
| `player_result` | String(8) | Non-null, enum: `win` \| `loss` \| `draw`, indexed | From linked player's perspective |
| `termination` | String(32) | Non-null | Normalized code (`checkmated`, `resigned`, `timeout`, `abandoned`, `lose`, `agreed`, `stalemate`, `repetition`, `insufficient`, `50move`, `timevsinsufficient`, `unknown`) |
| `eco_code` | String(16) | Nullable, indexed | e.g., `"B90"` |
| `opening_name` | String(255) | Nullable | Human-readable opening name |
| `ply_count` | Integer | Non-null, default `0`, `>= 0` | Total half-moves |
| `pgn` | Text | Non-null | Raw PGN string |
| `analysis_status` | String(16) | Non-null, enum: `pending` \| `queued` \| `analyzing` \| `completed` \| `failed`, default `pending` | Extension hook for Spec 002 |
| `created_at` | DateTime(tz) | Non-null, UTC | |

**Constraints & Indexes**:
- `UNIQUE (user_id, platform, external_game_id)` (idempotency guarantee)
- Composite index `(user_id, played_at DESC, id DESC)` for fast paginated reverse-chronological sorting (`SC-006`)
- Indexes on `(user_id, time_class)`, `(user_id, player_color)`, `(user_id, player_result)`

---

### 6. `GamePly` (`game_plies`)
Strict child of `Game` representing a deterministic parsed half-move, ready for Spec 002 engine evaluation columns/join.

| Field | Type | Constraints | Notes |
|---|---|---|---|
| `id` | Integer (PK) | Auto-increment, non-null | |
| `game_id` | Integer (FK → `games.id`) | Non-null, `ON DELETE CASCADE`, indexed | Inherits `user_id` ownership (`FR-006`) |
| `ply_number` | Integer | Non-null, `>= 1` | 1-indexed half-move |
| `side_to_move` | String(8) | Non-null, enum: `white` \| `black` | Side that played this move |
| `san` | String(24) | Non-null | Standard Algebraic Notation |
| `uci` | String(16) | Non-null | Universal Chess Interface notation |
| `fen` | String(128) | Non-null | Resulting position FEN after move |
| `clock_remaining_sec` | Float | Nullable, `>= 0.0` | Parsed `[%clk]` remaining time in seconds |
| `time_spent_sec` | Float | Nullable, `>= 0.0` | Deterministic per `FR-009` (`null` for daily, Ply 1–2, missing clocks, or `raw_delta < -1.0`; `0.0` for `[-1.0, 0)`) |

**Constraints**:
- `UNIQUE (game_id, ply_number)`
