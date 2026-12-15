# Data Model: Spec 008 — Mistake-Replay Drills, "Quiz Me" Study & Verified Improvement Loop

**Feature Branch**: `008-mistake-drills-quiz-loop`  
**Migration Revision**: `0008_mistake_drills_loop` (`24` chars `<= 32` chars for Postgres `alembic_version.version_num VARCHAR(32)`)  
**Down Revision**: `0007_study_guides_tactics`

---

## 1. Entity Relationship Overview

```text
users (id)
  │ 1:N (ON DELETE CASCADE)
  ├──▶ linked_accounts (id)
  │      │ 1:N (ON DELETE CASCADE)
  │      ├──▶ games (id)
  │      │      ├──▶ game_analysis_summaries (+ drills_harvested_version)
  │      │      ├──▶ game_plies
  │      │      ├──▶ game_error_patterns
  │      │      └──▶ training_drills (UNIQUE game_id, ply_number) [NEW]
  │      │             └──▶ training_attempts (drill_id) [NEW]
  │      └──▶ training_drills / training_attempts (linked_account_id CASCADE)
  └──▶ training_drills / training_attempts (user_id CASCADE)
```

All new tables strictly enforce `user_id`, `linked_account_id`, and parent `ON DELETE CASCADE` foreign keys in PostgreSQL AND matching SQLAlchemy `cascade="all, delete-orphan"` relationships on `User`, `LinkedAccount`, `Game`, and `TrainingDrill` so unlinking an account wipes 100% of drills and attempts cleanly on both PostgreSQL 16 and SQLite.

---

## 2. Modified Existing Table: `game_analysis_summaries`

Add one nullable integer column to enable bounded zero-Stockfish incremental harvesting without full-archive scans:

| Column | Type | Nullable | Default | Check Constraint | Purpose |
|---|---|---|---|---|---|
| `drills_harvested_version` | `Integer` | `True` | `None` | `drills_harvested_version IS NULL OR drills_harvested_version >= 1` (`ck_game_analysis_summaries_drills_harvested_version`) | Tracks whether `harvest_drills_for_game()` has processed this analyzed game at `DRILLS_HARVESTER_VERSION = 1`. |

- **Index**: `ix_game_analysis_summaries_drills_harvested_ver` on `(drills_harvested_version, game_id)` to accelerate unharvested-game lookups.

---

## 3. New Table: `training_drills`

Persists harvested personal mistake positions from the player's own analyzed games together with their self-contained grading snapshot, theme taxonomy, game provenance, and SM-2 spaced-repetition schedule.

### Columns

| Column | Type | Nullable | Default | Constraints & Notes |
|---|---|---|---|---|
| `id` | `Integer` | `False` | Auto | Primary key |
| `user_id` | `Integer` | `False` | — | `FK users.id ON DELETE CASCADE`, indexed |
| `linked_account_id` | `Integer` | `False` | — | `FK linked_accounts.id ON DELETE CASCADE`, indexed |
| `game_id` | `Integer` | `False` | — | `FK games.id ON DELETE CASCADE`, indexed |
| `ply_number` | `Integer` | `False` | — | `>= 1` (`ck_training_drills_ply_number`); 1-based ply of the player's mistake |
| `fen_before` | `String(128)` | `False` | — | Canonical FEN of board `B_{k-1}` immediately before the mistake |
| `side_to_move` | `String(8)` | `False` | — | `'white' \| 'black'` (`ck_training_drills_side_to_move`) |
| `last_move_uci` | `String(16)` | `True` | `None` | Opponent's preceding move UCI (`B_{k-2} -> B_{k-1}`), `None` if `ply_number == 1` |
| `last_move_san` | `String(24)` | `True` | `None` | Opponent's preceding move SAN |
| `played_uci` | `String(16)` | `False` | — | Mistake UCI played by the user in the actual game |
| `played_san` | `String(24)` | `False` | — | Mistake SAN played by the user in the actual game |
| `best_move_uci` | `String(16)` | `False` | — | Engine top fix UCI on `fen_before` |
| `best_move_san` | `String(24)` | `False` | — | Engine top fix SAN on `fen_before` |
| `best_line_san` | `JSON` | `True` | `None` | Up to 6 SAN plies from `top_pvs[0].san_line` for reveal explanation |
| `best_line_uci` | `JSON` | `True` | `None` | Up to 4 validated UCI plies (`[m1, opp1, m2]` for 2-move forced tactical drills) |
| `top_pvs_json` | `JSON` | `True` | `None` | Stored MultiPV lines from `game_plies.top_pvs` for zero-Stockfish fast-path grading |
| `refutation_uci` | `String(16)` | `True` | `None` | Opponent's punishing reply after `played_uci` (if available from `plies[k]`) for threat arrow on reveal |
| `eval_cp_before` | `Integer` | `True` | `None` | White-perspective centipawns before mistake |
| `eval_mate_before` | `Integer` | `True` | `None` | White-perspective mate-in-N before mistake |
| `win_prob_white_before` | `Float` | `False` | — | `0.0 <= x <= 100.0` (`ck_training_drills_wp_white_before`) |
| `win_prob_loss` | `Float` | `False` | — | `0.0 <= x <= 100.0` (`ck_training_drills_win_prob_loss`) |
| `classification` | `String(24)` | `False` | — | `'blunder' \| 'mistake' \| 'missed_opportunity'` (`ck_training_drills_classification`) |
| `phase` | `String(16)` | `False` | — | `'opening' \| 'middlegame' \| 'endgame'` (`ck_training_drills_phase`) |
| `is_multi_move` | `Boolean` | `False` | `False` | `True` when a deterministic 2-move forced sequence (`len(best_line_uci) >= 3`) is active |
| `category` | `String(24)` | `False` | — | `'tactics' \| 'strategic' \| 'endgames' \| 'openings'` (`ck_training_drills_category`) |
| `primary_theme` | `String(96)` | `False` | — | Canonical theme key (see Taxonomy section below) |
| `secondary_themes` | `JSON` | `False` | `[]` | JSON list of additional matching theme keys on this ply |
| `theme_tags` | `String(512)` | `False` | — | Pipe-delimited exact match string `\|<primary>\|<sec1>\|...\|` for portable SQLite + Postgres theme filtering (all `LIKE` queries MUST escape `_`, `%`, `\` with `ESCAPE '\\'`) |
| `game_played_at` | `UTCDateTime` | `False` | — | Denormalized `games.played_at` for fast recency sorting |
| `opponent_username` | `String(100)` | `False` | — | Denormalized opponent handle for provenance display |
| `opening_family_key` | `String(96)` | `True` | `None` | Denormalized `games.opening_family_key` |
| `status` | `String(16)` | `False` | `'new'` | `'new' \| 'learning' \| 'review' \| 'mastered' \| 'suspended'` (`ck_training_drills_status`) |
| `due_at` | `UTCDateTime` | `False` | `utc_now` | Next spaced-repetition due timestamp |
| `interval_days` | `Integer` | `False` | `0` | `>= 0` (`ck_training_drills_interval_days`) |
| `ease_factor` | `Float` | `False` | `2.5` | `>= 1.3 AND <= 3.0` (`ck_training_drills_ease_factor`) |
| `repetitions` | `Integer` | `False` | `0` | `>= 0` (`ck_training_drills_repetitions`); consecutive clean solves |
| `attempts_count` | `Integer` | `False` | `0` | `>= 0` (`ck_training_drills_attempts_count`) |
| `clean_solves_count` | `Integer` | `False` | `0` | `>= 0` (`ck_training_drills_clean_solves_count`) |
| `last_result` | `String(16)` | `True` | `None` | `NULL \| 'solved' \| 'playable' \| 'hinted' \| 'failed' \| 'revealed'` (`ck_training_drills_last_result`) |
| `last_practiced_at` | `UTCDateTime` | `True` | `None` | Timestamp of most recent drill attempt |
| `created_at` | `UTCDateTime` | `False` | `utc_now` | Creation timestamp |
| `updated_at` | `UTCDateTime` | `False` | `utc_now` | Last update timestamp |

### Uniqueness & Indexes on `training_drills`

- `uq_training_drills_game_ply`: `UniqueConstraint("game_id", "ply_number")`
- `ix_training_drills_user_status_due`: `Index("user_id", "status", "due_at")`
- `ix_training_drills_user_category_due`: `Index("user_id", "category", "status", "due_at")`
- `ix_training_drills_user_theme_due`: `Index("user_id", "primary_theme", "status", "due_at")`
- `ix_training_drills_user_game_played_at`: `Index("user_id", desc("game_played_at"), desc("id"))`
- `ix_training_drills_user_fen_best`: `Index("user_id", "fen_before", "best_move_uci")` (accelerates duplicate-position check during harvesting)

---

## 4. New Table: `training_attempts`

Immutable append-only history of drill submissions, reveals, and completed sparring mini-sessions. Powers exact `first_practiced_at` cutoffs and clean solve rates for the Verified Improvement Loop.

### Columns

| Column | Type | Nullable | Default | Constraints & Notes |
|---|---|---|---|---|
| `id` | `Integer` | `False` | Auto | Primary key |
| `user_id` | `Integer` | `False` | — | `FK users.id ON DELETE CASCADE`, indexed |
| `linked_account_id` | `Integer` | `False` | — | `FK linked_accounts.id ON DELETE CASCADE`, indexed |
| `drill_id` | `Integer` | `False` | — | `FK training_drills.id ON DELETE CASCADE`, indexed |
| `mode` | `String(16)` | `False` | `'drill'` | `'drill' \| 'sparring'` (`ck_training_attempts_mode`) |
| `primary_theme` | `String(96)` | `False` | — | Snapshotted primary theme key from parent drill |
| `theme_tags` | `String(512)` | `False` | — | Snapshotted pipe-delimited `theme_tags` (`\|<primary>\|<sec1>\|...\|`) from parent drill so `impact.py` credits EVERY matching theme for `first_practiced_at` and solve rate |
| `candidate_uci` | `String(16)` | `True` | `None` | Submitted move UCI (`None` for reveal or sparring completion) |
| `verdict` | `String(16)` | `False` | — | `'solved' \| 'playable' \| 'hinted' \| 'failed' \| 'revealed' \| 'sparring_converted' \| 'sparring_held' \| 'sparring_slipped'` (`ck_training_attempts_verdict`) |
| `hints_used` | `Integer` | `False` | `0` | `>= 0` (`ck_training_attempts_hints_used`) |
| `win_prob_loss_vs_best` | `Float` | `True` | `None` | `NULL \| (0.0 <= x <= 100.0)` (`ck_training_attempts_wp_loss`) |
| `sparring_moves_count` | `Integer` | `True` | `None` | `NULL \| >= 0` (`ck_training_attempts_sparring_moves`) |
| `attempted_at` | `UTCDateTime` | `False` | `utc_now` | Indexed timestamp |

### Indexes on `training_attempts`

- `ix_training_attempts_user_theme_mode_at`: `Index("user_id", "mode", "primary_theme", "attempted_at")`
- `ix_training_attempts_user_at`: `Index("user_id", desc("attempted_at"))`
- `ix_training_attempts_drill_at`: `Index("drill_id", desc("attempted_at"))`

---

## 5. Canonical Theme Taxonomy & Study/Habits Mapping

Every drill is assigned a deterministic `category`, `primary_theme`, and `secondary_themes` (with pipe-delimited `theme_tags`) using precedence order:

1. **Tactical Motifs** (`category = "tactics"`, from `game_error_patterns` where `pattern_kind = 'tactical_motif'`):
   - `missed_or_allowed_mate` → `"Missed or allowed mate in 1–2"` (study slug: `queen-helper-ladder-mates`)
   - `back_rank_weakness` → `"Back-rank weakness"` (study slug: `back-rank-mate`)
   - `hung_piece` → `"Undefended piece"` (study slug: `checks-captures-threats`)
   - `fork_or_double_attack` → `"Fork or double attack"` (study slug: `forks-double-attacks`)
2. **Strategic Motifs** (`category = "strategic"`, from `game_error_patterns` where `pattern_kind = 'strategic_motif'`):
   - `gave_up_bishop_pair_open` → `"Bishop pair in open positions"` (study slug: `bishop-pair-open-positions`)
   - `weakened_castled_king` → `"Castled king shield"` (study slug: `castled-king-shield-flank-attacks`)
   - `traded_down_when_behind` → `"Traded down while behind"` (study slug: `trade-discipline`)
   - `avoided_simplification_when_ahead` → `"Missed winning simplification"` (study slug: `trade-discipline`)
   - `bad_endgame_transition` → `"Bad endgame transition"` (study slug: `trade-discipline`)
   - `delayed_development_or_castling` → `"Delayed development or castling"` (study slug: `weak-squares-outposts`)
3. **Endgame Families** (`category = "endgames"`, when `ply.phase == "endgame"` and `summary.endgame_entry_type` in `{'Rook', 'Pawn', 'Minor-piece', 'Rook+Minor', 'Queen'}`):
   - `endgame:Rook`, `endgame:Pawn`, `endgame:Minor-piece`, `endgame:Rook+Minor`, `endgame:Queen` (study slugs: `endgame-rook`, `endgame-pawn`, `endgame-minor-piece`, `endgame-rook-minor`, `endgame-queen`)
4. **Opening Families** (`category = "openings"`, when `ply.phase == "opening"` and `game.opening_family_key` is present and `!= 'unclassified'`):
   - `opening:<family_key>` (e.g., `opening:london-system`, `opening:sicilian-defense`)
5. **Error-Nature Fallbacks** (when none of 1–4 apply on a severe mistake):
   - `one_move_tactical_oversight` → `category = "tactics"`, `primary_theme = "one_move_tactical_oversight"`
   - `deeper_calculation_error` → `category = "tactics"`, `primary_theme = "deeper_calculation_error"`
   - `quiet_positional_leak` → `category = "strategic"`, `primary_theme = "quiet_positional_leak"`
   - Default fallback: `category = "openings"` if `phase == "opening"` else (`"endgames"` if `phase == "endgame"` else `"tactics"`).

**Multi-theme preservation**: If a ply has `tactical_motif = hung_piece` AND occurred in `phase = endgame` with `endgame_entry_type = 'Rook'`, then:
- `primary_theme = "hung_piece"`
- `secondary_themes = ["endgame:Rook"]`
- `theme_tags = "|hung_piece|endgame:Rook|"`
- Filtering `?theme=hung_piece` OR `?theme=endgame:Rook` finds this drill via `theme_tags LIKE '%|<escaped_theme>|%' ESCAPE '\\'` (escaping `_`, `%`, `\` so underscores in motif keys like `hung_piece` match literally).
- Category filters are inclusive of multi-theme tags (e.g., `category=endgames` matches `category == 'endgames' OR theme_tags LIKE '%|endgame:%' ESCAPE '\\'`).
- On `training_attempts`, `theme_tags` is snapshotted identically so `impact.py` credits EVERY canonical theme in `theme_tags` for `first_practiced_at`, `drills_total`, `drills_practiced`, `drills_mastered`, `attempts_total`, and `clean_solve_rate_pct`.

---

## 6. SM-2 State Transitions

| User Outcome | `repetitions` | `interval_days` | `ease_factor` | `status` | `due_at` |
|---|---|---|---|---|---|
| `solved` (`hints_used == 0`) | `rep + 1` | `1 → 3 → 7 → 14 → min(90, max(30, round(iv * ef)))` | `min(2.8, ef + 0.10)` | `learning` (rep=1), `review` (rep=2..3), `mastered` (rep>=4) | `now + interval_days` |
| `hinted` (solved after Hint 1) | `max(1, rep)` | `1` | `max(1.3, ef - 0.15)` | `learning` | `now + 1 day` |
| `playable` (accepted 4–8% move) | `max(1, rep)` | `1` | `max(1.3, ef - 0.15)` | `learning` | `now + 1 day` |
| `failed` (2nd miss) | `0` | `1` | `max(1.3, ef - 0.25)` | `learning` | `now + 1 day` (+ session requeue) |
| `revealed` (clicked Reveal) | `0` | `1` | `max(1.3, ef - 0.25)` | `learning` | `now + 1 day` (+ session requeue) |
| `dismiss` | unchanged | unchanged | unchanged | `suspended` | unchanged |

---

## 7. Migration `0008_mistake_drills_loop` Upgrade & Downgrade Plan

- **`upgrade()`**:
  1. `op.batch_alter_table("game_analysis_summaries")`: add `drills_harvested_version` (`sa.Integer(), nullable=True`), check constraint `ck_game_analysis_summaries_drills_harvested_version`, and index `ix_game_analysis_summaries_drills_harvested_ver`.
  2. `op.create_table("training_drills", ...)` with all check constraints, unique constraint, FKs (`ON DELETE CASCADE`), and 5 indexes.
  3. `op.create_table("training_attempts", ...)` with all check constraints, FKs (`ON DELETE CASCADE`), and 3 indexes.
  4. Zero full-table ply scan inside migration (`upgrade()` completes in `< 200ms` even at 5,000+ games!).
- **`downgrade()`**:
  1. `op.drop_table("training_attempts")` (child first).
  2. `op.drop_table("training_drills")`.
  3. `op.batch_alter_table("game_analysis_summaries")`: drop index `ix_game_analysis_summaries_drills_harvested_ver`, drop check constraint `ck_game_analysis_summaries_drills_harvested_version`, drop column `drills_harvested_version`.
