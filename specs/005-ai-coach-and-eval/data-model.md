# Data Model: Spec 005 — Provider-Agnostic AI Coach & Model Evaluation Harness

**Migration**: `backend/alembic/versions/0004_ai_coach_persistence.py`  
**Revises**: `0003_player_overview_trends`

All persistent coaching tables are strictly scoped to both `users.id` (`ON DELETE CASCADE`) and `linked_accounts.id` (`ON DELETE CASCADE`) so unlinking an account cleanly removes 100% of coaching data with zero leakage onto newly linked accounts (`NFR-003`).

---

## 1. `game_coaching_reviews` (`GameCoachingReview`)

Persisted balanced structured coaching review for a specific analyzed game (`1` latest persisted review per game, updated in-place on explicit refresh).

| Field | Type & Constraints | Description |
|---|---|---|
| `id` | `Integer`, PK, autoincrement | Primary key |
| `user_id` | `Integer`, FK `users.id ON DELETE CASCADE`, NOT NULL, indexed | Owner user |
| `linked_account_id` | `Integer`, FK `linked_accounts.id ON DELETE CASCADE`, NOT NULL, indexed | Owner linked account |
| `game_id` | `Integer`, FK `games.id ON DELETE CASCADE`, NOT NULL, UNIQUE (`uq_game_coaching_reviews_game_id`) | Reviewed game |
| `analysis_depth_snapshot` | `Integer`, NOT NULL, CHECK `>= 0` | Stockfish depth at review generation (staleness check after `Re-analyze`) |
| `analysis_analyzed_at_snapshot` | `UTCDateTime`, NULLABLE | `GameAnalysisSummary.analyzed_at` at generation (staleness check) |
| `provider_label` | `String(64)`, NOT NULL | Non-secret provider family (`gemini`, `openai_compatible`) |
| `model_name` | `String(128)`, NOT NULL | Configured model identifier used |
| `review_json` | `JSON`, NOT NULL | Verified structured review payload: `takeaway`, `opening`, `middlegame`, `endgame` (`reached`, `entry_type`, `final_type`, `summary`, `variations`), `clock_management` (`applicable`, `avg_think_sec`, `summary`, `highlights`), `critical_moments` (`ply`, `move_label`, `summary`, `variations`) |
| `audit_json` | `JSON`, NOT NULL | Persistent `ToolCallAuditRecord` (ordered tool calls, verification counts, latency_ms, input/output tokens) |
| `created_at` | `UTCDateTime`, NOT NULL | Initial creation UTC timestamp |
| `updated_at` | `UTCDateTime`, NOT NULL | Last refresh UTC timestamp |

Indexes: `uq_game_coaching_reviews_game_id (game_id)`, `ix_game_coaching_reviews_user_account (user_id, linked_account_id)`.

---

## 2. `overview_coach_briefs` (`OverviewCoachBrief`)

Persisted trend-level & 4-mode repertoire coaching brief scoped to `(linked_account_id, slice_key)`.

| Field | Type & Constraints | Description |
|---|---|---|
| `id` | `Integer`, PK, autoincrement | Primary key |
| `user_id` | `Integer`, FK `users.id ON DELETE CASCADE`, NOT NULL, indexed | Owner user |
| `linked_account_id` | `Integer`, FK `linked_accounts.id ON DELETE CASCADE`, NOT NULL, indexed | Owner linked account |
| `slice_key` | `String(128)`, NOT NULL | Canonical 4-dim key `"{time_class}\|{color}\|{rated}\|{window}"` (excludes chart-only `rating_time_class`) |
| `time_class` | `String(16)`, NOT NULL, CHECK IN `('all','rapid','blitz','bullet','daily')` | Slice filter |
| `color` | `String(8)`, NOT NULL, CHECK IN `('both','white','black')` | Slice filter |
| `rated` | `String(16)`, NOT NULL, CHECK IN `('rated_only','all')` | Slice filter |
| `window` | `String(24)`, NOT NULL, CHECK IN `('last_30_games','last_50_games','last_30_days','last_90_days')` | Slice filter |
| `snapshot_overall_games` | `Integer`, NOT NULL, CHECK `>= 0` | Matching games count at generation (freshness check) |
| `snapshot_analyzed_games` | `Integer`, NOT NULL, CHECK `>= 0` | Analyzed games count at generation (freshness check) |
| `snapshot_max_played_at` | `UTCDateTime`, NULLABLE | Latest game timestamp in slice at generation |
| `snapshot_max_game_id` | `Integer`, NULLABLE | Latest game ID in slice at generation |
| `provider_label` | `String(64)`, NOT NULL | Non-secret provider label |
| `model_name` | `String(128)`, NOT NULL | Model identifier used |
| `brief_json` | `JSON`, NOT NULL | Verified structured brief payload: `headline`, `coverage_note`, `priorities` (ordered list with `title`, `category`, `metric_badge`, `summary`, `sample_size`, `confidence`, `drilldown`), `repertoire` (`double_down`, `revise_and_counter`, `hidden_gems`, `new_openings_to_try` — each with exact `n`, `confidence`, `initiator_tag`, `book_lines`, `drilldown`) |
| `audit_json` | `JSON`, NOT NULL | Persistent `ToolCallAuditRecord` |
| `created_at` | `UTCDateTime`, NOT NULL | Initial creation UTC timestamp |
| `updated_at` | `UTCDateTime`, NOT NULL | Last refresh UTC timestamp |

Constraints & Indexes: `uq_overview_coach_briefs_account_slice (linked_account_id, slice_key)`, `ix_overview_coach_briefs_user_account (user_id, linked_account_id)`.

---

## 3. `coaching_threads` (`CoachingThread`)

Persistent Q&A thread anchored either to a specific game (`scope = 'game'`) or to a canonical Overview slice (`scope = 'overview'`).

| Field | Type & Constraints | Description |
|---|---|---|
| `id` | `Integer`, PK, autoincrement | Primary key |
| `user_id` | `Integer`, FK `users.id ON DELETE CASCADE`, NOT NULL, indexed | Owner user |
| `linked_account_id` | `Integer`, FK `linked_accounts.id ON DELETE CASCADE`, NOT NULL, indexed | Owner linked account |
| `scope` | `String(16)`, NOT NULL, CHECK IN `('game', 'overview')` | Thread context type |
| `game_id` | `Integer`, FK `games.id ON DELETE CASCADE`, NULLABLE, indexed | Required when `scope == 'game'`, NULL when `scope == 'overview'` |
| `slice_key` | `String(128)`, NULLABLE, indexed | Required when `scope == 'overview'`, NULL when `scope == 'game'` |
| `title` | `String(160)`, NOT NULL | Short display title (e.g., first question snippet or `"Position study"`) |
| `created_at` | `UTCDateTime`, NOT NULL | Creation timestamp |
| `updated_at` | `UTCDateTime`, NOT NULL | Last message timestamp |

Constraints & Indexes:
- `ck_coaching_threads_scope_target`: `(scope = 'game' AND game_id IS NOT NULL AND slice_key IS NULL) OR (scope = 'overview' AND slice_key IS NOT NULL AND game_id IS NULL)`
- `ix_coaching_threads_account_game (linked_account_id, game_id, updated_at DESC)`
- `ix_coaching_threads_account_slice (linked_account_id, slice_key, updated_at DESC)`

---

## 4. `coaching_messages` (`CoachingMessage`)

Ordered user & assistant turns inside a `CoachingThread`.

| Field | Type & Constraints | Description |
|---|---|---|
| `id` | `Integer`, PK, autoincrement | Primary key |
| `thread_id` | `Integer`, FK `coaching_threads.id ON DELETE CASCADE`, NOT NULL, indexed | Parent thread |
| `user_id` | `Integer`, FK `users.id ON DELETE CASCADE`, NOT NULL, indexed | Owner user |
| `linked_account_id` | `Integer`, FK `linked_accounts.id ON DELETE CASCADE`, NOT NULL, indexed | Owner linked account |
| `role` | `String(16)`, NOT NULL, CHECK IN `('user', 'assistant')` | Speaker role |
| `content` | `Text`, NOT NULL | Plain-language message body |
| `anchor_ply` | `Integer`, NULLABLE, CHECK `anchor_ply IS NULL OR anchor_ply >= 0` | Exact main-line half-move index `0..N` (for game Q&A) |
| `anchor_label` | `String(64)`, NULLABLE | Human-readable label (`Start`, `24. Nf3`, `24… Qxd5`, `Variation from 24… Qxd5`) |
| `anchor_fen` | `String(128)`, NULLABLE | Displayed board FEN when question was asked |
| `variation_moves_uci` | `JSON`, NULLABLE | Ordered list of UCI moves branched from `anchor_ply` so reload can reconstruct the exact anchor variation path (`FR-011`) |
| `attachments_json` | `JSON`, NULLABLE | Verified structured attachments: `variations` (verified legal `SAN` lines with `anchor_ply`, `anchor_variation_uci`, `san_moves`, `label`), `move_citations` (`ply`, `label`), `book_lines` (`opening_name`, `eco`, `orientation`, `san_moves`), `drilldowns` (`GameDrilldownDescriptor`) |
| `provider_label` | `String(64)`, NULLABLE | Populated on `assistant` messages |
| `model_name` | `String(128)`, NULLABLE | Populated on `assistant` messages |
| `audit_json` | `JSON`, NULLABLE | Persistent `ToolCallAuditRecord` on `assistant` messages |
| `created_at` | `UTCDateTime`, NOT NULL | Creation timestamp |

Indexes: `ix_coaching_messages_thread_id_id (thread_id, id)`.

---

## 5. Non-Persisted Domain Value Objects

- **EndgameClassification**: `Literal["Non-endgame", "Pawn", "Rook", "Minor-piece", "Rook+Minor", "Queen"]`
- **ThinkQualityTag**: `Literal["justified_think", "costly_long_think", "wasted_think", "rushed_critical_mistake", "normal"]` (with `None` for missing/Move-1 think times)
- **OpeningInitiatorTag**: `Literal["played", "faced", "mutual"]`
- **ToolCallAuditRecord**: `{provider_label, model_name, rounds_used, tool_calls: [{name, args_summary, ok, duration_ms, error}], verification: {lines_verified, lines_stripped, citations_verified, citations_stripped, drilldowns_verified, drilldowns_stripped}, latency_ms, input_tokens, output_tokens}`
- **EvaluationScenario / BenchmarkReport**: Loaded from `backend/app/coaching/evals/scenarios.py` (`28` scenarios across all `7` categories) and exported to JSON + Markdown reports.
