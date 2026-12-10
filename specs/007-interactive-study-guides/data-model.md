# Data Model & Persistence Design: Spec 007

**Feature**: `007-interactive-study-guides` | **Date**: 2026-12-10

---

## 1. Relational Schema Changes (Alembic Migration `0007_study_guides_tactics`)

- **Revision ID**: `0007_study_guides_tactics` (`25` characters — strictly `<= 32` characters for PostgreSQL 16 `alembic_version.version_num VARCHAR(32)`).
- **Down Revision**: `0006_strategic_leak_severity`
- **Migration File**: `backend/alembic/versions/0007_study_guides_tactics.py`

### 1.1 `analysis_settings` (Extended Existing Table)

Adds persisted rating-band coaching level preference directly onto the existing 1:1 user settings row.

| Column | Type | Nullable | Default / Server Default | Constraint |
|---|---|---|---|---|
| `coaching_level` | `String(16)` | `False` | `'auto'` / `'auto'` | `ck_analysis_settings_coaching_level`: `coaching_level IN ('auto', 'beginner', 'improver', 'club', 'advanced')` |

- **Entity.field**: `AnalysisSettings.coaching_level`
- **Validation**: Enum `'auto' | 'beginner' | 'improver' | 'club' | 'advanced'`. Default `'auto'` preserves automatic rating-band calibration until the user chooses an explicit manual override.

### 1.2 `game_error_patterns` (Updated Check Constraints, Existing Table)

Extends existing per-ply deterministic pattern table to store `pattern_kind = 'tactical_motif'` alongside `'error_nature'` and `'strategic_motif'`. No new columns or indexes required — existing `ix_game_error_patterns_user_kind_key_game(user_id, pattern_kind, pattern_key, game_id)` and `uq_game_error_patterns_game_ply_kind_key(game_id, ply_number, pattern_kind, pattern_key)` already cover all queries!

Updated constraints:
- `ck_game_error_patterns_pattern_kind`:
  ```sql
  pattern_kind IN ('error_nature', 'strategic_motif', 'tactical_motif')
  ```
- `ck_game_error_patterns_kind_key`:
  ```sql
  (pattern_kind = 'error_nature' AND pattern_key IN
    ('one_move_tactical_oversight', 'quiet_positional_leak', 'deeper_calculation_error'))
  OR (pattern_kind = 'strategic_motif' AND pattern_key IN
    ('gave_up_bishop_pair_open', 'weakened_castled_king', 'traded_down_when_behind',
     'avoided_simplification_when_ahead', 'bad_endgame_transition',
     'delayed_development_or_castling'))
  OR (pattern_kind = 'tactical_motif' AND pattern_key IN
    ('missed_or_allowed_mate', 'back_rank_weakness', 'hung_piece', 'fork_or_double_attack'))
  ```

- **Entity.field**: `GameErrorPattern.pattern_kind`, `GameErrorPattern.pattern_key`
- **Classifier Version Bump**: `PATTERNS_VERSION = 3` in `backend/app/analysis/patterns.py`.
- **Zero-Stockfish Backfill in `upgrade()`**:
  - `backfill_patterns.py` MUST skip emitting `pat.pattern_kind == "tactical_motif"` whenever `target_version < 3` (matching its existing `has_classification_col` guard) so multi-step Alembic upgrades (`0004 -> 0007` and `0005 -> 0007`) on databases with pre-seeded analyzed games never violate `ck_game_error_patterns_pattern_kind` while earlier migrations execute `target_version = 1 | 2`.
  - After updating constraints on `game_error_patterns`, invoke Core-table-isolated `backfill_game_patterns_and_endgames(conn, target_version=3)`.
  - Processes every analyzed game with `patterns_version IS NULL OR patterns_version < 3` using the existing 2-step selective `top_pvs` fetch (0 Stockfish searches, idempotent replace-on-batch).

### 1.3 `coaching_threads` (Updated Check Constraints, Existing Table)

Extends `scope` to isolate Study Guide conversations from Overview filter-slice threads while reusing existing `slice_key` (`VARCHAR(128)`), `ON DELETE CASCADE` foreign keys, and `CoachingMessage` columns (`anchor_label`, `anchor_fen`, `variation_moves_uci`, `attachments_json`).

Updated constraints:
- `ck_coaching_threads_scope`:
  ```sql
  scope IN ('game', 'overview', 'study')
  ```
- `ck_coaching_threads_scope_target`:
  ```sql
  (scope = 'game' AND game_id IS NOT NULL AND slice_key IS NULL)
  OR (scope IN ('overview', 'study') AND slice_key IS NOT NULL AND game_id IS NULL)
  ```

- **Entity.field**: `CoachingThread.scope`, `CoachingThread.slice_key`, `CoachingThread.title`, `CoachingMessage.anchor_label`
- **Canonical Study `slice_key` format**: `"study:<guide_type>:<slug>"` (where `guide_type IN ('opening', 'tactics_checkmates', 'middlegame', 'endgame')` and `slug` matches `^[a-z0-9-]{1,96}$`; max length `6 + 18 + 1 + 96 = 121 <= 128`).
- **String Length Bounds (Postgres 16 Strictness)**: `ask_study_coach()` MUST truncate `CoachingMessage.anchor_label` to `<= 64` characters (`VARCHAR(64)`) and `CoachingThread.title` to `<= 160` characters (`VARCHAR(160)`) before persisting.

### 1.4 Reversible `downgrade()` Safety Order (PostgreSQL 16 & SQLite)

To guarantee zero check-constraint violations on `alembic downgrade 0006_strategic_leak_severity`:
1. `DELETE FROM coaching_threads WHERE scope = 'study'` (cascades cleanly to `coaching_messages`).
2. Restore 2-value `ck_coaching_threads_scope` and `ck_coaching_threads_scope_target`.
3. `DELETE FROM game_error_patterns WHERE pattern_kind = 'tactical_motif'`.
4. `UPDATE game_analysis_summaries SET patterns_version = 2 WHERE patterns_version >= 3`.
5. Restore 2-kind `ck_game_error_patterns_pattern_kind` and `ck_game_error_patterns_kind_key`.
6. Drop `ck_analysis_settings_coaching_level` and column `analysis_settings.coaching_level`.

Use `op.batch_alter_table(...)` so every constraint swap works cleanly on both PostgreSQL 16 and SQLite test databases.

---

## 2. Deterministic Domain Entities

### 2.1 `CoachingLevelProfile` (Derived Read Model — `backend/app/coaching/rating_profile.py`)

| Field | Type | Constraints / Semantics |
|---|---|---|
| `CoachingLevelProfile.coaching_level` | `Literal["auto", "beginner", "improver", "club", "advanced"]` | Persisted preference from `AnalysisSettings.coaching_level` |
| `CoachingLevelProfile.active_band` | `Literal["beginner", "improver", "club", "advanced"]` | `detected_band` if `coaching_level == "auto"`, else `coaching_level` |
| `CoachingLevelProfile.detected_band` | `Literal["beginner", "improver", "club", "advanced"]` | Auto-calibrated band from player's rated games (`"improver"` when unrated) |
| `CoachingLevelProfile.detected_rating` | `int \| None` | Rounded integer median of up to 10 recent rated games in primary pool (`None` if unrated) |
| `CoachingLevelProfile.rating_source` | `Literal["live_pool", "daily_fallback", "unrated_default"]` | Transparency indicator of how `detected_rating` was derived |
| `CoachingLevelProfile.source_time_class` | `Literal["rapid", "blitz", "bullet", "daily"] \| None` | Primary pool used for median calculation (`None` if unrated) |
| `CoachingLevelProfile.sample_games` | `int` | `0..10` count of rated games used to compute the median |
| `CoachingLevelProfile.is_override` | `bool` | `True` iff `coaching_level != "auto"` |
| `CoachingLevelProfile.band_label` | `str` | Human label: `"Beginner (<900)"`, `"Improver (900–1399)"`, `"Club (1400–1799)"`, `"Advanced (1800+)"` |
| `CoachingLevelProfile.band_summary` | `str` | Concise 1-sentence coaching focus summary for the active band |

**Rating Sampling & Band Threshold Function**:
- Filter strictly in SQL for `rated = True` and non-null positive player rating (`CASE WHEN player_color = 'white' THEN white_rating ELSE black_rating END > 0`) BEFORE applying `LIMIT 30` (for live pools `rapid`/`blitz`/`bullet`) or `LIMIT 10` (for `daily_fallback`).
- Compute `detected_rating = int(round(statistics.median(ratings)))` over up to the 10 most recent rated games in the primary pool (tie-break `rapid -> blitz -> bullet`).
- `rating < 900` → `"beginner"`
- `900 <= rating <= 1399` → `"improver"`
- `1400 <= rating <= 1799` → `"club"`
- `rating >= 1800` → `"advanced"`

---

## 3. Bundled Offline Catalog Entities (100% `python-chess` Validated)

### 3.1 Enriched `OpeningCatalogEntry` (`backend/app/coaching/data/cc0_openings.json` + `opening_book.py`)

Preserves all existing Spec 005 fields (`eco`, `name`, `family_key`, `initiator`, `recommended_side`, `style_tags`, `san_moves`, `uci_moves`, `epd_positions`, `description`, `ideas`, `pitfall`, `counter_lines`) and adds:

| Field | Type | Constraints |
|---|---|---|
| `OpeningCatalogEntry.goal` | `str` | Non-empty, 1–2 sentences ("What you're aiming for") |
| `OpeningCatalogEntry.pawn_structure` | `str` | Non-empty target pawn skeleton & typical pawn breaks |
| `OpeningCatalogEntry.piece_squares` | `str` | Non-empty ideal piece placement guidance |
| `OpeningCatalogEntry.level_focus` | `dict[CoachingBand, str]` | Exact 4 keys (`beginner`, `improver`, `club`, `advanced`), each non-empty |
| `OpeningCatalogEntry.responses` | `tuple[OpeningResponseLine, ...]` | Length `3..4` per curated opening |

#### `OpeningResponseLine`

| Field | Type | Constraints |
|---|---|---|
| `OpeningResponseLine.id` | `str` | Unique slug within opening (`^[a-z0-9-]{2,48}$`) |
| `OpeningResponseLine.label` | `str` | Short tab label (e.g., `"Black plays ...c5"`) |
| `OpeningResponseLine.opponent_move_hint` | `str` | Concise cue describing opponent's choice |
| `OpeningResponseLine.san_moves` | `tuple[str, ...]` | `4..16` legal SAN moves from standard start (verified via `python-chess` at load) |
| `OpeningResponseLine.uci_moves` | `tuple[str, ...]` | Compiled UCI sequence matching `san_moves` 1:1 |
| `OpeningResponseLine.plan` | `str` | 1–2 sentences explaining the player's plan against this reply |
| `OpeningResponseLine.key_break` | `str` | Signature pawn break or tactical motif for this response |

### 3.2 `PhaseStudyGuide` (`backend/app/coaching/data/study_guides.json` + `study_catalog.py`)

18 curated guides across 3 categories (`tactics_checkmates`: 6, `middlegame`: 6, `endgame`: 6).

| Field | Type | Constraints |
|---|---|---|
| `PhaseStudyGuide.slug` | `str` | Globally unique slug (`^[a-z0-9-]{3,64}$`) |
| `PhaseStudyGuide.category` | `Literal["tactics_checkmates", "middlegame", "endgame"]` | Exact 3 non-opening study phases |
| `PhaseStudyGuide.title` | `str` | Plain-language guide title |
| `PhaseStudyGuide.subtitle` | `str` | Concise 1-line description |
| `PhaseStudyGuide.recommended_bands` | `tuple[CoachingBand, ...]` | 1–4 bands where this guide is a core priority |
| `PhaseStudyGuide.band_priority` | `dict[CoachingBand, int]` | Exact 4 keys (`1` = highest priority within band) |
| `PhaseStudyGuide.goal` | `str` | Non-empty core objective ("What you're aiming for") |
| `PhaseStudyGuide.checklist` | `tuple[str, ...]` | `3..5` actionable practical checkpoints |
| `PhaseStudyGuide.pawn_structure` | `str \| None` | Optional pawn structure / key-square guidance (used on middlegame & endgame guides) |
| `PhaseStudyGuide.pitfall` | `str` | Common practical trap to avoid |
| `PhaseStudyGuide.level_focus` | `dict[CoachingBand, str]` | Exact 4 keys (`beginner`, `improver`, `club`, `advanced`) |
| `PhaseStudyGuide.linked_tactical_motifs` | `tuple[TacticalMotifKey, ...]` | Optional archive tactical motifs linking to `"Review my N games"` |
| `PhaseStudyGuide.linked_strategic_motifs` | `tuple[StrategicMotifKey, ...]` | Optional archive strategic leaks linking to `"Review my N games"` |
| `PhaseStudyGuide.linked_error_natures` | `tuple[ErrorNatureKey, ...]` | Optional error-nature links |
| `PhaseStudyGuide.linked_endgame_type` | `ReachableEndgameType \| None` | Exact 1:1 link for the 5 practical endgame guides (`Rook`, `Pawn`, `Minor-piece`, `Rook+Minor`, `Queen`); `None` for Basic Checkmates |
| `PhaseStudyGuide.scenarios` | `tuple[StudyScenario, ...]` | `2..4` playable interactive board scenarios |

**Deterministic Single-Filter Drill-Down Rule (Multi-Motif 100% Count Parity)**:
- When a `PhaseStudyGuide` maps to multiple linked patterns (e.g., `trade-discipline` → `traded_down_when_behind` & `avoided_simplification_when_ahead`; `back-rank-mate` → `back_rank_weakness` & `missed_or_allowed_mate`; `checks-captures-threats` → `one_move_tactical_oversight` & `hung_piece`; `pins-skewers-removing-defender` → `deeper_calculation_error` & `one_move_tactical_oversight`), `study_service.py` evaluates each linked scalar filter (`tactical_motif`, `strategic_motif`, `error_nature`, `endgame_type`) independently over all analyzed games (`rated = None`, `analyzed_only = True`), selects the **single filter with the highest distinct analyzed game count** (breaking ties deterministically in catalog priority order: `tactical_motif` -> `strategic_motif` -> `endgame_type` -> `error_nature`, then tuple declaration order), sets `matching_games_count == drilldown.expected_count`, and labels the drill-down honestly with that exact pattern (e.g., `"4 games: Traded down while behind"`). If all linked filters have 0 games, `matching_games_count = 0` and `drilldown = None`.

#### `StudyScenario`

| Field | Type | Constraints |
|---|---|---|
| `StudyScenario.id` | `str` | Unique slug within guide (`^[a-z0-9-]{2,48}$`) |
| `StudyScenario.label` | `str` | Concise tab label (e.g., `"Good plan: Lucena bridge"`, `"Common mistake: Passive rook"`) |
| `StudyScenario.kind` | `Literal["good_plan", "common_mistake", "defense", "technique"]` | Visual badge tone (`good_plan`/`technique` calm brass/sage, `common_mistake` muted coral) |
| `StudyScenario.fen` | `str` | Valid legal FEN verified by `chess.Board(fen)` at catalog load |
| `StudyScenario.orientation` | `Literal["white", "black"]` | Default board orientation |
| `StudyScenario.san_moves` | `tuple[str, ...]` | `2..16` legal SAN moves from `fen` (verified via `python-chess` at load) |
| `StudyScenario.uci_moves` | `tuple[str, ...]` | Compiled UCI sequence matching `san_moves` 1:1 |
| `StudyScenario.explanation` | `str` | 1–2 sentences explaining why this line succeeds or fails |
| `StudyScenario.key_idea` | `str` | Crisp 1-line takeaway displayed beneath the board |

---

## 4. Exact Guide Catalog Inventory (18 Non-Opening Guides)

| Category | Slug | Linked Archive Patterns / Endgame Type | Scenarios |
|---|---|---|---|
| `tactics_checkmates` | `checks-captures-threats` | `error_nature: one_move_tactical_oversight`, `tactical_motif: hung_piece` | 3 (Pre-move scan catches undefended piece, Hanging piece blunder, Missing opponent's forcing check) |
| `tactics_checkmates` | `back-rank-mate` | `tactical_motif: back_rank_weakness`, `missed_or_allowed_mate` | 3 (Back-rank strike & deflection, Creating safe luft, Common mistake: Greedy pawn grab) |
| `tactics_checkmates` | `queen-helper-ladder-mates` | `tactical_motif: missed_or_allowed_mate` | 3 (Queen + bishop kiss of death, Queen + knight mating net, Two-rook ladder finish) |
| `tactics_checkmates` | `smothered-discovered-mates` | `tactical_motif: missed_or_allowed_mate` | 3 (Philidor smothered mate, Discovered double check mate, Common mistake: Missing queen sacrifice defense) |
| `tactics_checkmates` | `forks-double-attacks` | `tactical_motif: fork_or_double_attack` | 3 (Knight royal fork, Queen check + loose piece double attack, Common mistake: Walking onto forkable squares) |
| `tactics_checkmates` | `pins-skewers-removing-defender` | `error_nature: deeper_calculation_error`, `one_move_tactical_oversight` | 3 (Piling up on a pinned piece, Back-rank/diagonal skewer, Removing the sole defender) |
| `middlegame` | `position-evaluation-5-factors` | `error_nature: quiet_positional_leak` | 3 (5-factor assessment favoring active pieces, Structural weakness vs. material, Finding the right plan from imbalances) |
| `middlegame` | `bishop-pair-open-positions` | `strategic_motif: gave_up_bishop_pair_open` | 3 (Good plan: Preserving both bishops & opening diagonals, Common mistake: Unnecessary B×N in open center, Counterplay: Closing center with knights) |
| `middlegame` | `castled-king-shield-flank-attacks` | `strategic_motif: weakened_castled_king` | 3 (Good plan: Keeping intact f-g-h shield, Common mistake: Unprovoked ...g6/...h6 hook, Counterattacking in the center vs. flank storm) |
| `middlegame` | `trade-discipline` | `strategic_motif: traded_down_when_behind`, `avoided_simplification_when_ahead` | 3 (Good plan: Simplifying cleanly when ahead, Good plan: Keeping tension when behind, Common mistake: Helping opponent liquidate) |
| `middlegame` | `pawn-breaks-minority-attacks` | `error_nature: quiet_positional_leak` | 3 (Queenside minority attack b4-b5, Timely central ...c5 / e4 pawn break, Common mistake: Premature break while uncastled) |
| `middlegame` | `weak-squares-outposts` | `strategic_motif: delayed_development_or_castling` | 3 (Anchoring an unassailable d5 knight outpost, Exploiting backward pawns on half-open files, Common mistake: Creating permanent holes with pawn pushes) |
| `endgame` | `endgame-basic-checkmates` | `tactical_motif: missed_or_allowed_mate` | 3 (King + Queen vs. King box method, King + Rook vs. King cut-off & waiting move, Two-Rook ladder mate) |
| `endgame` | `endgame-rook` | `endgame_type: Rook` | 4 (Lucena bridge, Philidor 3rd-rank defense, Rook behind passed pawn, Cutting off the enemy king) |
| `endgame` | `endgame-pawn` | `endgame_type: Pawn` | 3 (Opposition & key squares, Outside passed pawn decoy, Rule of the square) |
| `endgame` | `endgame-minor-piece` | `endgame_type: Minor-piece` | 3 (Good vs. bad bishop, Knight outpost domination, Opposite-colored bishop fortress) |
| `endgame` | `endgame-rook-minor` | `endgame_type: Rook+Minor` | 2 (Coordinating rook & minor piece on a weakness, Transitioning cleanly to a winning pure rook ending) |
| `endgame` | `endgame-queen` | `endgame_type: Queen` | 2 (Centralizing & king shelter against perpetual check, Advancing a passed pawn with checks) |

---

## 5. Extended Existing DTO Fields

- `GameSummary` (`backend/app/schemas.py` + `backend/app/api/games.py` + `frontend/src/api/types.ts`):
  - Add `opening_family_key: str = "unclassified"` (directly mapped from `Game.opening_family_key`) so `BoardStage.tsx` can open the exact Opening Study Guide directly from the game header.
- `GameErrorPatternRead` (`backend/app/schemas.py` + `frontend/src/api/types.ts`):
  - Widen `pattern_kind: Literal["error_nature", "strategic_motif", "tactical_motif"]`.
- `CoachingThreadRead` (`backend/app/schemas.py` + `frontend/src/api/types.ts`):
  - Widen `CoachingThreadRead.scope: Literal["game", "overview", "study"]` (matching `CoachingThread.scope` so Study threads serialize cleanly without Pydantic `500` or `tsc` errors).
- `VerifiedVariationAttachment` (`backend/app/schemas.py` + `frontend/src/api/types.ts`):
  - Add optional `VerifiedVariationAttachment.anchor_fen: str | None = None` so cross-scenario Study Coach `"Play on board"` clicks can snap cleanly to the variation's exact anchor board if the user switched scenarios since asking.
- `GameDrilldownDescriptor` (`backend/app/schemas.py` + `partitioning.py` + `games.py` + `verifier.py` + `frontend/src/api/types.ts`):
  - Add optional `tactical_motif: TacticalMotifLiteral | None = None` (`"missed_or_allowed_mate" | "back_rank_weakness" | "hung_piece" | "fork_or_double_attack"`).
- `AnalysisSettingsUpdateRequest` & `AnalysisStatusResponse` (`backend/app/schemas.py` + `analysis/queue.py` + `api/analysis.py` + `frontend/src/api/types.ts`):
  - Add `coaching_level: CoachingLevelSetting | None = None` on `AnalysisSettingsUpdateRequest`.
  - Add `coaching_level: CoachingLevelSetting = "auto"` and `active_coaching_band: CoachingBand = "improver"` on `AnalysisStatusResponse`.
- `OverviewHabitsResponse` (`backend/app/schemas.py` + `habits_service.py` + `frontend/src/api/types.ts`):
  - Add `tactical_breakdown: TacticalBreakdownRead` and add `study_guide_slug: str` on each `StrategicLeakItemRead` and `EndgamePlaybookItemRead`.
