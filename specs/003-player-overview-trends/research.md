# Phase 0 Research: Player Overview & Overall vs. Recent Trends (Spec 003)

**Branch**: `003-player-overview-trends` | **Date**: 2026-12-06 | **Spec**: [spec.md](./spec.md)

## Research Decisions

### 1. Archive-Scale Aggregation & Time-Trouble Rollups (`NFR-001` / `SC-001`)
- **Decision**: Persist 7 compact per-game live-clock rollup columns on `game_analysis_summaries` (`tt_blunder_count`, `tt_mistake_count`, `tt_accuracy_sum`, `normal_clock_moves_count`, `normal_clock_blunder_count`, `normal_clock_mistake_count`, `normal_clock_accuracy_sum` alongside existing `time_trouble_moves_count`), computed deterministically in `backend/app/analysis/scoring.py` and backfilled cleanly in reversible Alembic migration `0003_player_overview_trends`. Query Overview from a single slim projection over `games LEFT OUTER JOIN game_analysis_summaries` (excluding `pgn` and `game_plies`), running pure-Python single-pass aggregation in `backend/app/analytics/`.
- **Rationale**: At 5,000+ analyzed games (~200,000+ `game_plies` rows), scanning `game_plies` on every slice switch would blow past the `1.0s` budget and bloat memory. Persisting exact move-count, blunder/mistake counts, and accuracy sums per game yields 100% mathematically identical move-level rates and weighted mean accuracy (`SUM(accuracy_sum) / SUM(moves_count)`) while scanning only `<= 5,000` summary rows (~30–80ms end-to-end in PostgreSQL 16). It also keeps all statistical formulas in pure, dialect-neutral Python testable identically on SQLite and PostgreSQL.
- **Alternatives considered**:
  - *Querying `game_plies` live on every Overview request*: Rejected due to O(200k+) row scans violating `NFR-001` at 5,000+ games.
  - *Materialized snapshot cache table (`trend_snapshots`)*: Rejected as premature complexity (Constitution Principle IV) because filter combinations (`5 × 3 × 2 × 4 = 120` slices) + live background analysis invalidations would complicate cache coherence when direct slim-projection queries already complete in `< 100ms`.

### 2. Canonical Opening Family Consolidation & Drill-Down Parity (`FR-007` / `SC-003`)
- **Decision**: Add a non-null indexed `opening_family_key` column (`String(96)`, server default `'unclassified'`) to `games`, computed via one canonical pure function `resolve_opening_family(opening_name, eco_code) -> (family_key, display_name)` in `backend/app/analytics/openings.py`. Populate it on game ingestion (`pgn_parser.py` / `sync_service.py`), via ORM `before_insert`/`before_update` hook when `opening_name`/`eco_code` is present, and backfill all existing rows in Alembic migration `0003`. Both Overview and `GET /api/games?opening_family=<key>` match strictly on `Game.opening_family_key == family_key`.
- **Rationale**: Guarantees 100% count parity (`SC-003`) between Overview opening rows and `GET /api/games` drill-downs with indexed O(log N) lookup instead of fragile `ILIKE` substring matching. Handles apostrophe stripping (`"Queen's"` and `"Queens"` both normalize to `"queens"`), punctuation folding (`"Caro-Kann"` and `"Caro Kann"`), ordered specificity (`"Sicilian Defense: English Attack"` matches Sicilian before English), ECO-code table fallback, and `("unclassified", "Unclassified Opening")` cleanly.
- **Alternatives considered**:
  - *Computing opening family dynamically in SQL `CASE` expressions*: Rejected due to unmaintainable SQL duplication and PostgreSQL/SQLite drift.
  - *Substring `ILIKE` drill-down*: Explicitly forbidden by `FR-007` and `FR-014` because punctuation-stripped URL slugs and transposed variations would fail parity.

### 3. Lexicographic Snapshot & Disjoint Window Bounds (`FR-002` / `FR-014`)
- **Decision**: Express lexicographic `(played_at, id)` comparisons in SQLAlchemy using explicit index-friendly disjunctions:
  - `(played_at, id) <= (T, I)` as `and_(Game.played_at <= T, or_(Game.played_at < T, Game.id <= I))`
  - `(played_at, id) >= (T, I)` as `and_(Game.played_at >= T, or_(Game.played_at > T, Game.id >= I))`
  - `(played_at, id) < (T, I)` as `and_(Game.played_at <= T, or_(Game.played_at < T, Game.id < I))`
  and calendar `Prior Baseline` using strict exclusive `Game.played_at < cutoff_utc`. Add composite index `ix_games_user_rated_played_at_id_desc` on `(user_id, rated, played_at DESC, id DESC)`.
- **Rationale**: Preserves `UTCDateTime` `TypeDecorator` bind-parameter normalization, leverages PostgreSQL B-tree range scans cleanly, works identically on SQLite and PostgreSQL, and prevents off-by-N drift from tied `played_at` timestamps or newly synced games arriving between Overview load and drill-down click.
- **Alternatives considered**:
  - *Date-only (`date_from`/`date_to`) bounds*: Rejected because same-day games and identical timestamps cannot split `Last 30 games` disjointly.
  - *`tuple_(Game.played_at, Game.id) <= ...`*: Rejected because SQLAlchemy `tuple_` bypasses `UTCDateTime` coercion on some SQLite versions.

### 4. Single-Pool Rating Trajectory Chart (`FR-005` / `FR-015` / `NFR-003`)
- **Decision**: Render a bespoke, zero-dependency responsive SVG chart component (`frontend/src/components/overview/RatingTrajectoryChart.tsx`) styled strictly in the Warm Study Room palette (`#121110` canvas, `#272420` hairlines, `#C89B54` brass trajectory stroke, crisp vertical dashed `Recent` boundary line, interactive hover/focus point scrub tooltip with exact rating + local date + opponent/outcome metadata). Backend deterministically buckets pools exceeding `120` points **separately** for `Prior Baseline` and `Recent` preserving exact start, end, boundary, and per-bucket min/max extrema.
- **Rationale**: Avoids adding a heavy third-party charting library (Constitution Principle IV & V), guarantees zero monospace fonts, exact `Figtree` `tabular-nums`, crisp Warm Study Room editorial styling, WCAG AA contrast, and deterministic SVG output verified cleanly with Playwright.
- **Alternatives considered**:
  - *Recharts / Chart.js*: Rejected — adds unnecessary bundle weight, defaults to noisy SaaS aesthetics, and complicates exact `Recent` boundary alignment and keyboard accessibility.

### 5. Keyboard Shortcut Isolation & Navigation Architecture (`FR-015` / `FR-014`)
- **Decision**: Add an `activeTab: "overview" | "games"` state in `App.tsx` (defaulting to `"overview"` when `account` is linked). Render the two-tab switcher (`Overview` | `Games`) inside the `52px` `TopStudioBar` beside the Sightline Knight `BrandMark`, showing the `Games (N)` rail toggle ONLY when `activeTab === "games"`. Gate both `App.tsx`'s global `keydown` handler (`L`, `ArrowUp`, `ArrowDown`) and `BoardStage`'s `isVisible` prop (`ArrowLeft`, `ArrowRight`, `Home`, `End`) on `activeTab === "games"`. Maintain separate `overviewFilters` state (preserved across tab switches) and `activeDrilldown: GameDrilldownDescriptor | null` state (applied cleanly when drilling down, cleared immediately on banner `Clear` or any manual Game Rail filter edit).
- **Rationale**: Guarantees standard browser scrolling on Overview with zero hidden state mutation, clean one-click drill-down replacing prior manual filters, zero stale banner counts, and preserved Overview slice filters when returning from `Games`.
- **Alternatives considered**:
  - *Adding `react-router-dom`*: Rejected as unnecessary new dependency for a two-tab single-workspace desktop studio (Constitution Principle IV).
