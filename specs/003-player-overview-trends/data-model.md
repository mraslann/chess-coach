# Data Model: Player Overview & Overall vs. Recent Trends (Spec 003)

**Branch**: `003-player-overview-trends` | **Date**: 2026-12-06 | **Spec**: [spec.md](./spec.md)

## 1. Persistent Relational Schema Additions (Migration `0003_player_overview_trends`)

No new database tables are required. Spec 003 adds targeted canonical columns and composite indexes to two existing tables (`games` and `game_analysis_summaries`) so both Overview aggregation and `GET /api/games` drill-downs execute in milliseconds at 5,000+ games with 100% count parity.

### 1.1 `games` Table Additions

| Field (`Entity.field`) | SQL Type | Constraints & Defaults | Purpose |
|---|---|---|---|
| `Game.opening_family_key` | `String(96)` | `NOT NULL`, `server_default="unclassified"`, lowercase kebab-case canonical slug produced by `resolve_opening_family(opening_name, eco_code)` (`FR-007`) | Exact canonical opening family equality for Overview aggregation and `GET /api/games?opening_family=<key>` drill-downs |

**New Indexes on `games`**:
- `ix_games_user_opening_family` on `("user_id", "opening_family_key")` — accelerates opening drill-downs.
- `ix_games_user_rated_played_at_id_desc` on `("user_id", "rated", desc("played_at"), desc("id"))` — accelerates default `rated_only` slice scans and lexicographic snapshot/window range bounds.

**Write-Path & Consistency Rules**:
- Populated deterministically during PGN parsing (`ParsedGame.opening_family_key`) and persisted in `SyncManager._ingest_archive_games`.
- Maintained automatically by SQLAlchemy `before_insert` / `before_update` listener on `Game` whenever `opening_name` or `eco_code` is set so direct ORM inserts remain 100% consistent.
- Migration `0003` backfills `opening_family_key` for every existing `games` row in batches of 1,000 using the exact `resolve_opening_family` function.

### 1.2 `game_analysis_summaries` Table Additions

Supports archive-scale live time-trouble vs. normal-clock move accuracy and blunder/mistake rollups (`FR-011`, `NFR-001`) without scanning `game_plies` on Overview requests.

| Field (`Entity.field`) | SQL Type | Constraints & Nullability | Purpose |
|---|---|---|---|
| `GameAnalysisSummary.tt_blunder_count` | `Integer` | `NULLABLE`, `CHECK (tt_blunder_count IS NULL OR tt_blunder_count >= 0)` | Linked-player `blunder` count on live clocked moves with `is_time_trouble = true` |
| `GameAnalysisSummary.tt_mistake_count` | `Integer` | `NULLABLE`, `CHECK (tt_mistake_count IS NULL OR tt_mistake_count >= 0)` | Linked-player `mistake` count on live clocked moves with `is_time_trouble = true` |
| `GameAnalysisSummary.tt_accuracy_sum` | `Float` | `NULLABLE`, `CHECK (tt_accuracy_sum IS NULL OR tt_accuracy_sum >= 0.0)` | Exact sum of `MoveAccuracy(win_prob_loss)` across linked-player `is_time_trouble = true` moves |
| `GameAnalysisSummary.normal_clock_moves_count` | `Integer` | `NULLABLE`, `CHECK (normal_clock_moves_count IS NULL OR normal_clock_moves_count >= 0)` | Linked-player count of live clocked moves with `is_time_trouble = false` |
| `GameAnalysisSummary.normal_clock_blunder_count` | `Integer` | `NULLABLE`, `CHECK (normal_clock_blunder_count IS NULL OR normal_clock_blunder_count >= 0)` | Linked-player `blunder` count on live clocked moves with `is_time_trouble = false` |
| `GameAnalysisSummary.normal_clock_mistake_count` | `Integer` | `NULLABLE`, `CHECK (normal_clock_mistake_count IS NULL OR normal_clock_mistake_count >= 0)` | Linked-player `mistake` count on live clocked moves with `is_time_trouble = false` |
| `GameAnalysisSummary.normal_clock_accuracy_sum` | `Float` | `NULLABLE`, `CHECK (normal_clock_accuracy_sum IS NULL OR normal_clock_accuracy_sum >= 0.0)` | Exact sum of `MoveAccuracy(win_prob_loss)` across linked-player `is_time_trouble = false` moves |

**Nullability Invariant**:
- When `Game.time_class == "daily"` OR the game has `0` linked-player plies with `is_time_trouble IS NOT NULL` (0-ply, 1-ply opponent-only, or clockless games): `time_trouble_moves_count` and all 7 new columns are `NULL`.
- When `Game.time_class != "daily"` AND the game has `>= 1` linked-player ply with `is_time_trouble IS NOT NULL`: all 8 fields are non-null (`0` / `0.0` for an empty bucket).

**Migration `0003` Backfill & Reversibility**:
- `upgrade()`:
  1. Adds `games.opening_family_key` with `server_default="unclassified"` and backfills all existing rows via `resolve_opening_family(opening_name, eco_code)`.
  2. Creates `ix_games_user_opening_family` and `ix_games_user_rated_played_at_id_desc`.
  3. Adds the 7 nullable rollup columns and their `CHECK` constraints on `game_analysis_summaries` using `batch_alter_table`.
  4. Backfills existing live analyzed `game_analysis_summaries` rows by reading their linked-player `game_plies` (`side_to_move == player_color` and `is_time_trouble IS NOT NULL` and `win_prob_loss IS NOT NULL`) and computing exact counts and `MoveAccuracy(win_prob_loss)` sums in chunks. Leaves Daily, 0-ply, 1-ply opponent-only, and clockless rows cleanly `NULL`.
- `downgrade()`:
  - Drops the 7 `CHECK` constraints and 7 columns from `game_analysis_summaries`, drops the 2 new indexes on `games`, and drops `games.opening_family_key`, cleanly restoring revision `0002_stockfish_analysis_pipeline`.

---

## 2. Canonical Analytical Domain & Response Entities (Pydantic v2)

### 2.1 `OverviewFilterSlice`
- `OverviewFilterSlice.time_class`: `Literal["all", "rapid", "blitz", "bullet", "daily"]`, default `"all"`
- `OverviewFilterSlice.color`: `Literal["both", "white", "black"]`, default `"both"`
- `OverviewFilterSlice.rated`: `Literal["rated_only", "all"]`, default `"rated_only"`
- `OverviewFilterSlice.window`: `Literal["last_30_games", "last_50_games", "last_30_days", "last_90_days"]`, default `"last_30_games"`
- `OverviewFilterSlice.rating_time_class`: `Literal["rapid", "blitz", "bullet", "daily"] | None`, optional override when `time_class == "all"`

### 2.2 `WindowPartitionSummary`
- `WindowPartitionSummary.computed_at`: `datetime` (UTC)
- `WindowPartitionSummary.window`: `Literal["last_30_games", "last_50_games", "last_30_days", "last_90_days"]`
- `WindowPartitionSummary.snapshot_max_played_at`: `datetime | None` (UTC)
- `WindowPartitionSummary.snapshot_max_game_id`: `int | None`
- `WindowPartitionSummary.recent_min_played_at`: `datetime | None` (non-null for non-empty count windows)
- `WindowPartitionSummary.recent_min_game_id`: `int | None` (non-null for non-empty count windows)
- `WindowPartitionSummary.cutoff_played_at`: `datetime | None` (non-null for calendar windows)
- `WindowPartitionSummary.overall_games`: `int` (`>= 0`, `== recent_games + baseline_games`)
- `WindowPartitionSummary.recent_games`: `int` (`>= 0`)
- `WindowPartitionSummary.baseline_games`: `int` (`>= 0`)
- `WindowPartitionSummary.overall_analyzed`: `int` (`>= 0`, `== recent_analyzed + baseline_analyzed`, `ply_count >= 1`)
- `WindowPartitionSummary.recent_analyzed`: `int` (`>= 0`)
- `WindowPartitionSummary.baseline_analyzed`: `int` (`>= 0`)
- `WindowPartitionSummary.total_archive_games`: `int` (`>= 0`, total imported standard games for user across all slices)
- `WindowPartitionSummary.unrated_games_in_slice`: `int` (`>= 0`, count of unrated games matching `time_class` & `color` when `rated == "rated_only"`)

### 2.3 `MetricComparison`
- `MetricComparison.overall`: `float | None`
- `MetricComparison.recent`: `float | None`
- `MetricComparison.baseline`: `float | None`
- `MetricComparison.delta`: `float | None` (`recent - baseline` when both non-null)
- `MetricComparison.sample_overall`: `int` (`>= 0`)
- `MetricComparison.sample_recent`: `int` (`>= 0`)
- `MetricComparison.sample_baseline`: `int` (`>= 0`)
- `MetricComparison.min_sample_required`: `int` (`>= 1`)
- `MetricComparison.confidence`: `Literal["insufficient", "low", "moderate", "high"]`
- `MetricComparison.status`: `Literal["ok", "insufficient_data", "not_applicable"]`

### 2.4 `GameDrilldownDescriptor`
- `GameDrilldownDescriptor.label`: `str` (non-empty plain-English banner label, e.g. `"6 unconverted winning games"`)
- `GameDrilldownDescriptor.expected_count`: `int` (`>= 0`, exact parity with `GET /api/games` `total`)
- `GameDrilldownDescriptor.time_class`: `Literal["bullet", "blitz", "rapid", "daily"] | None`
- `GameDrilldownDescriptor.color`: `Literal["white", "black"] | None`
- `GameDrilldownDescriptor.rated`: `bool | None` (`True` for `rated_only`, `None` for `all`)
- `GameDrilldownDescriptor.window_slice`: `Literal["overall", "recent", "baseline"]`
- `GameDrilldownDescriptor.snapshot_max_played_at`: `datetime | None`
- `GameDrilldownDescriptor.snapshot_max_game_id`: `int | None`
- `GameDrilldownDescriptor.window_min_played_at`: `datetime | None`
- `GameDrilldownDescriptor.window_min_game_id`: `int | None`
- `GameDrilldownDescriptor.window_before_played_at`: `datetime | None`
- `GameDrilldownDescriptor.window_before_game_id`: `int | None`
- `GameDrilldownDescriptor.played_from`: `datetime | None`
- `GameDrilldownDescriptor.played_before`: `datetime | None`
- `GameDrilldownDescriptor.opening_family`: `str | None`
- `GameDrilldownDescriptor.result`: `Literal["win", "loss", "draw"] | None`
- `GameDrilldownDescriptor.termination_category`: `Literal["checkmate", "resignation", "timeout", "abandonment", "agreement", "stalemate", "repetition", "insufficient_material", "fifty_move", "other"] | None`
- `GameDrilldownDescriptor.analyzed_only`: `bool` (default `False`)
- `GameDrilldownDescriptor.has_player_moves`: `bool` (default `False`)
- `GameDrilldownDescriptor.phase_present`: `Literal["opening", "middlegame", "endgame"] | None`
- `GameDrilldownDescriptor.conversion_bucket`: `Literal["winning_all", "winning_converted", "winning_unconverted"] | None`
- `GameDrilldownDescriptor.defense_bucket`: `Literal["worse_all", "worse_saved", "worse_lost"] | None`
- `GameDrilldownDescriptor.time_trouble_only`: `bool` (default `False`)

### 2.5 `OpeningFamilyPerformance`
- `OpeningFamilyPerformance.color`: `Literal["white", "black"]`
- `OpeningFamilyPerformance.family_key`: `str`
- `OpeningFamilyPerformance.display_name`: `str`
- `OpeningFamilyPerformance.eco_range`: `str | None` (e.g. `"B10–B19"` or `"B12"`)
- `OpeningFamilyPerformance.total_games`: `int`
- `OpeningFamilyPerformance.wins`: `int`
- `OpeningFamilyPerformance.draws`: `int`
- `OpeningFamilyPerformance.losses`: `int`
- `OpeningFamilyPerformance.overall_score_pct`: `float`
- `OpeningFamilyPerformance.recent_games`: `int`
- `OpeningFamilyPerformance.recent_score_pct`: `float | None`
- `OpeningFamilyPerformance.baseline_games`: `int`
- `OpeningFamilyPerformance.baseline_score_pct`: `float | None`
- `OpeningFamilyPerformance.delta_score_pct`: `float | None`
- `OpeningFamilyPerformance.confidence`: `Literal["insufficient", "low", "moderate", "high"]`
- `OpeningFamilyPerformance.drilldown`: `GameDrilldownDescriptor`

### 2.6 `KeySignal`
- `KeySignal.signal_id`: `str` (stable deterministic identifier, e.g. `"delta:endgame_accuracy"`, `"chronic:opening:black:caro-kann-defense"`)
- `KeySignal.category`: `Literal["results", "accuracy", "phase", "errors", "conversion", "defense", "time_management", "termination", "opening"]`
- `KeySignal.metric_key`: `str`
- `KeySignal.direction`: `Literal["improvement", "regression", "persistent_pattern"]`
- `KeySignal.confidence`: `Literal["low", "moderate", "high"]`
- `KeySignal.effect_ratio`: `float` (`> 0.0`)
- `KeySignal.unit`: `Literal["pp", "%", "cp", "per_100_moves", "per_game"]`
- `KeySignal.headline`: `str`
- `KeySignal.detail`: `str`
- `KeySignal.recent_value`: `float | None` (non-null for `improvement`/`regression`, `None` for `persistent_pattern`)
- `KeySignal.baseline_value`: `float | None` (non-null for `improvement`/`regression`, `None` for `persistent_pattern`)
- `KeySignal.delta`: `float | None` (non-null for `improvement`/`regression` and `chronic_time_trouble_penalty`, `None` for game-count `persistent_pattern`)
- `KeySignal.overall_value`: `float | None` (non-null for `persistent_pattern`, optional for deltas)
- `KeySignal.comparison_value`: `float | None` (non-null strictly for `chronic_time_trouble_penalty`)
- `KeySignal.sample_recent`: `int | None` (non-null for `improvement`/`regression`, `None` for `persistent_pattern`)
- `KeySignal.sample_baseline`: `int | None` (non-null for `improvement`/`regression`, `None` for `persistent_pattern`)
- `KeySignal.sample_overall`: `int | None` (non-null for `persistent_pattern`, optional for deltas)
- `KeySignal.sample_comparison`: `int | None` (non-null strictly for `chronic_time_trouble_penalty`)
- `KeySignal.sample_games`: `int | None` (non-null strictly for `chronic_time_trouble_penalty`)
- `KeySignal.drilldown`: `GameDrilldownDescriptor`
