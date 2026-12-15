# Technical Research & Design Decisions: Spec 008 — Mistake-Replay Drills, "Quiz Me" Study & Verified Improvement Loop

**Feature Branch**: `008-mistake-drills-quiz-loop`  
**Date**: 2026-12-15  
**Status**: Gate 1 Design Reference

---

## 1. Codebase Ground-Truth Audit

Before specifying any schema, endpoint, or component, the live `main` (`a1cbbad`) codebase was inspected to confirm exact types, constraints, and reusable modules:

1. **Alembic & PostgreSQL 16 Constraints (`backend/alembic/versions/`)**:
   - Latest revision is `0007_study_guides_tactics` (`down_revision = "0006_strategic_leak_severity"`).
   - PostgreSQL `alembic_version.version_num` is `VARCHAR(32)`. Our new revision ID `0008_mistake_drills_loop` is **`24` characters** (`<= 32`).
   - `LinkedAccount` deletion (`DELETE /api/accounts/{id}`) relies on `ON DELETE CASCADE` foreign keys + SQLAlchemy `cascade="all, delete-orphan"` relationships on `User`, `LinkedAccount`, and `Game`. Adding `user_id`, `linked_account_id`, and `game_id` FKs with `ondelete="CASCADE"` plus matching ORM relationships ensures clean cascade wipes on both SQLite and PostgreSQL 16.
2. **Existing Analysis & Pattern Data (`backend/app/models.py`, `backend/app/analysis/patterns.py`)**:
   - `GamePly` already persists `fen` (post-move FEN `B_k`), `uci`, `san`, `eval_cp`, `eval_mate`, `eval_win_prob_white`, `win_prob_loss`, `best_move_uci`, `best_move_san`, `top_pvs` (list of `{rank, move_uci, move_san, san_line, eval_cp, eval_mate, eval_win_prob_white}` evaluated on pre-move board `B_{k-1}`!), `phase`, `classification`, `is_critical`.
   - Crucially: `GamePly.fen` is the board **after** `ply_number`. Therefore, the **pre-mistake board `B_{k-1}`** for `ply_number == 1` is `game.initial_fen or STANDARD_START_FEN` (with pre-move eval in `game_analysis_summaries.initial_eval_*`), and for `ply_number > 1` is `plies[ply_number - 2].fen` (with pre-move eval in `plies[ply_number - 2].eval_*` and opponent's preceding move in `plies[ply_number - 2].uci` / `.san`)!
   - `GameErrorPattern` already persists 4 `tactical_motif` keys (`missed_or_allowed_mate`, `back_rank_weakness`, `hung_piece`, `fork_or_double_attack`), 6 `strategic_motif` keys (`gave_up_bishop_pair_open`, `weakened_castled_king`, `traded_down_when_behind`, `avoided_simplification_when_ahead`, `bad_endgame_transition`, `delayed_development_or_castling`), and 3 `error_nature` keys (`one_move_tactical_oversight`, `quiet_positional_leak`, `deeper_calculation_error`).
   - `GameAnalysisSummary` already persists `endgame_entry_type`, `endgame_entry_ply`, `endgame_accuracy`, `opening_accuracy`, `endgame_peak_wp`, and `patterns_version`.
3. **Interactive Local Stockfish Evaluator (`backend/app/engine/interactive_evaluator.py`, `uci_analyzer.py`)**:
   - `InteractivePositionEvaluator` runs a single serialized `UCIEngineAnalyzer` behind `_async_gate` (`asyncio.Lock`) + `_thread_lock` (`threading.Lock`) + `ThreadPoolExecutor(max_workers=1)` with a hard `<= 8.0s` watchdog and zero-subprocess fast-path for all 5 automatic terminal states.
   - `UCIEngineAnalyzer.evaluate_position(board, depth, multipv, timeout_sec, game=object())` cleanly accepts `multipv=1..5` without mutating any persistent UCI options!
4. **Deterministic Visual Arrows & Plain-English Captions (`backend/app/coaching/step_visualizer.py`)**:
   - `build_step_visuals(root_fen, san_moves, ...)` already generates `BoardVisualShapeRead(from_square, to_square, tone)` (`plan`, `good`, `threat`) and plain-English per-move captions requiring zero algebraic notation fluency.
   - `<ChessBoard />` (`frontend/src/components/board/ChessBoard.tsx`) already renders `visualShapes` (rings when `to` is omitted, arrows when `to` is present) in exact Warm Study Room colors (`plan: #C89B54`, `good: #68A27E`, `threat: #CA6C6C`).
5. **Rating Calibration & Coach Context (`rating_profile.py`, `tools.py`, `FloatingCoachDrawer.tsx`)**:
   - `resolve_coaching_level_profile(db, user.id)` deterministically returns `active_band` (`beginner | improver | club | advanced`), honoring manual `analysis_settings.coaching_level` override.
   - `FloatingCoachDrawer` already supports game-anchored Q&A (`POST /api/coach/games/{game_id}/ask`) with `anchor_ply >= 0` and optional `variation_moves_uci`. Because every personal mistake drill originates from a real `(game_id, ply_number)`, drill Q&A can anchor directly to `(drill.game_id, drill.ply_number - 1)` without widening `coaching_threads` check constraints!

---

## 2. Key Architectural Decisions & Trade-Offs

### Decision 1: Fair-Tolerance Move Grading (Stored MultiPV Fast-Path + Local Stockfish) & 2-Move `step_index = 1` Contract

- **Decision**: Grade every candidate move against the pre-move best win probability (`wp_mover_before`) using a shared deterministic function `grade_candidate_move(...)`:
  1. **Zero-Stockfish Fast-Path (`step_index == 0`)**:
     - `candidate_uci == best_move_uci` → `solved` (`loss = 0.0`).
     - Pushing `candidate_uci` results in `board.is_checkmate()` → `solved` (`loss = 0.0`).
     - `candidate_uci` appears in persisted `top_pvs` (ranks 1–3) → extract stored `(eval_cp, eval_mate, eval_win_prob_white)` directly, zero Stockfish subprocess call (`< 5ms`!).
  2. **2-Move Forced Sequence `step_index == 1` Rules (P0-2)**:
     - Active board is strictly `next_step_fen` (after pushing `best_line_uci[0]` and `best_line_uci[1]` onto `fen_before`), NEVER `fen_before`.
     - NEVER consult `drill.top_pvs_json` on `step_index == 1` (those lines belong to `fen_before`). Fast-path matches ONLY `candidate_uci == best_line_uci[2]` or immediate checkmate on `next_step_fen`; any other legal move evaluates both `next_step_fen` (or `best_line_uci[2]`) and `candidate_uci` via live `InteractivePositionEvaluator`.
     - Decrement pre-move forced mate guards by 1 full move (`eval_mate_before == ±2` becomes a forced mate-in-1 guard on `next_step_fen`).
     - `best_move_uci`, `best_move_san`, `best_line_san`, `visual_shapes`, `action="reveal"`, and `sparring_start_fen` target `best_line_uci[2]` on `next_step_fen` (NEVER move-1 `played_uci`/`refutation_uci` arrows!), and `repeated_game_blunder` is always `False`.
  3. **Live Stockfish Evaluation & Disconnect Safety (P1-2)**:
     - If `candidate_uci` is outside fast-path, evaluate the resulting board via `InteractivePositionEvaluator.evaluate(..., is_disconnected=request.is_disconnected)` (`depth=settings.stockfish_interactive_depth, multipv=1`, reconstructing full `history_uci` from persisted `game_plies` in Quiz Me so threefold repetitions are respected).
     - Explicitly handle `None` return (aborted client disconnect) by aborting cleanly without mutating SM-2 state or raising server errors.
  4. **Calibrated Thresholds & Zero-Spoiler Rule (P1-1)**:
     - Compute `best_wp = win_prob_for_side(best_wp_white, side_to_move)` and `cand_wp = win_prob_for_side(cand_wp_white, side_to_move)`, `loss = max(0.0, best_wp - cand_wp)`.
     - **Forced Mate-in-1 Guard**: If pre-move forced mate-in-1 exists and `candidate_uci` is NOT checkmate → ALWAYS `missed`.
     - **Forced Mate-in-2 Guard**: If pre-move forced mate-in-2 exists and post-move evaluation loses forced mate → cap at `playable` if `cand_wp >= 92.0`, else `missed`.
     - **Standard Tolerance**: `loss <= 4.0` → **`solved`**; `4.0 < loss <= 8.0` → **`playable`**; `loss > 8.0` → **`missed`**.
     - Whenever `resolved == false` (BOTH 1st `missed` AND unaccepted `playable`), omit `best_move_uci`, `best_move_san`, `best_line_san`, `visual_shapes`, `sparring_start_fen`, and `sparring_start_wp_player` (`null` / `[]`).
- **Rationale**: Single-line string matching punishes legitimate alternative strong moves; separating `step_index == 1` eliminates stale-PV bugs; strict `resolved == false` omission eliminates playable-state answer leaks.

### Decision 2: Bounded Idempotent Harvesting & Provenance Integrity (Zero Migration Timeout, `< 500ms` at 5,000+ Games)

- **Decision**:
  - Add `GameAnalysisSummary.drills_harvested_version: Integer | None` (current version `DRILLS_HARVESTER_VERSION = 1`).
  - Inside `commit_game_analysis()`, `harvest_drills_for_game()` consumes already-loaded ORM collections (`game.plies`, `game.error_patterns`, `summary_row`, and `selectinload(Game.training_drills)`) — zero mid-transaction re-queries (P1-3) — and sets `drills_harvested_version = 1`.
  - When `GET /api/training/queue` runs:
    - If filtered by a specific `theme` and `< 10` active drills exist, harvest up to `40` newest unharvested games matching that theme.
    - If filtered by a `category` (`tactics | strategic | endgames | openings`) and `< 10` active drills exist, harvest up to `40` newest unharvested games matching that category (P1-4).
    - Otherwise, if unharvested analyzed games exist, harvest up to `60` newest unharvested analyzed games (`ORDER BY played_at DESC LIMIT 60`).
    - Steady state: `0` games harvested per request, pure indexed query joining `Game.opening_name` in one shot (zero N+1, `< 30ms`!).
  - **Concurrency & Idempotency (P0-5)**: Wrap each game's drill inserts in a `SAVEPOINT` (`with db.begin_nested():`) catching `IntegrityError` cleanly so simultaneous React StrictMode / dual-tab `GET /api/training/queue` calls never HTTP 500.
  - **Deduplication Provenance Integrity (P0-5)**: Before inserting a new drill for `(game_id, ply_number)`, check if an active (`status != 'suspended'`) drill already exists for `(user_id, fen_before, best_move_uci)`. If so, skip inserting the duplicate and keep ALL 5 provenance fields (`game_id`, `ply_number`, `opponent_username`, `game_played_at`, `opening_family_key`) strictly consistent with the original card!

### Decision 3: Multi-Theme Indexing (`VARCHAR(512)`) & Multi-Theme Impact Attribution (P0-1, P1-4)

- **Decision**:
  - Store `theme_tags: String(512)` formatted as `|<primary>|<sec1>|<sec2>|` on BOTH `training_drills` AND `training_attempts` (snapshotted on attempt insert!).
  - Escape `_`, `%`, `\` in every SQL `LIKE` query via `_escape_like()` + `ESCAPE '\\'` (critical because motif keys like `hung_piece` contain `_`!).
  - Category filters are inclusive of multi-theme tags (`category=endgames` matches `category == 'endgames' OR theme_tags LIKE '%|endgame:%' ESCAPE '\\'`; `category=openings` matches `category == 'openings' OR theme_tags LIKE '%|opening:%' ESCAPE '\\'`).
  - `impact.py` iterates EVERY canonical theme key parsed from `theme_tags` on `training_drills` and `training_attempts` so practicing a Rook endgame drill whose `primary_theme` is `hung_piece` credits BOTH `hung_piece` and `endgame:Rook` for `first_practiced_at`, practice counts, and clean solve rate!

### Decision 4: Thread-Safe Calibrated Sparring via Stateless MultiPV Selection & Bounded Call Budget (P1-2)

- **Decision**: Never call `engine.configure({"Skill Level": ...})` or `engine.configure({"UCI_LimitStrength": ...})` on the shared `InteractivePositionEvaluator`.
  - **Per-step Stockfish call budget**:
    1. When `player_move_uci` is provided: 1 pre-move baseline evaluation (`depth=min(10, interactive_depth), multipv=1`) on the board before `player_move_uci` to compute `player_move_loss_wp` and `better_move_san` (skipped on engine kickoff call when `player_move_uci is None`).
    2. Post-move evaluation & opponent reply (skipped if checkmate/draw terminal!):
       - `full` mode: `evaluate(depth=min(14, interactive_depth), multipv=1)` → play `top_pvs[0]`.
       - `match_level` mode: `evaluate(depth=BAND_DEPTH[band], multipv=5)` (`beginner: 6 / <= 14.0%`, `improver: 8 / <= 8.0%`, `club: 10 / <= 4.0%`, `advanced: 12 / <= 1.5%`, avoiding immediate self-mate when a safe alternative exists, deterministic `sha256(f"{fen}:{ply_count}")` tie-break).
    - Both calls pass `is_disconnected=request.is_disconnected` and handle `None` cleanly without persisting partial sparring attempts.

### Decision 5: Verified Improvement Loop — Honest Disjoint Before/After Windowing (P0-4, P1-4)

- **Decision**:
  - Use a 2-query scalar `JOIN` pattern (matching `habits_service.py`, zero unbounded `IN (...)` clauses): query 1 loads scalar `(Game.id, played_at, opening_family_key, player_accuracy, opening_accuracy, endgame_entry_type, endgame_accuracy)` for analyzed games; query 2 loads `(game_id, pattern_kind, pattern_key)` via `GameErrorPattern JOIN Game`.
  - For each practiced theme `T` (parsed across all keys in `training_attempts.theme_tags` where `mode = 'drill'`):
    - `first_practiced_at = MIN(attempted_at)` across attempts whose `theme_tags` contains `|T|`.
    - **Filter to eligible denominator games FIRST, THEN apply the 100-game `Before` baseline cap**:
      - Tactical motifs, Strategic motifs, AND Error natures (`one_move_tactical_oversight`, `deeper_calculation_error`, `quiet_positional_leak`): analyzed games with `player_accuracy IS NOT NULL`, measured as `% of games containing pattern`.
      - Endgame families (`endgame:<Type>`): analyzed games with `endgame_entry_type == Type AND endgame_accuracy IS NOT NULL`, measured as mean `endgame_accuracy`.
      - Opening families (`opening:<family_key>`): analyzed games with `opening_family_key == family_key AND opening_accuracy IS NOT NULL`, measured as mean `opening_accuracy`.
    - Strict sample gate: `MIN_POST_DRILL_GAMES = 10` AND `MIN_PRE_DRILL_GAMES = 10`.
    - Full `verdict` literal: `"collecting" | "insufficient_baseline" | "improving" | "steady" | "needs_work"` using a uniform `±2.0` percentage-point deadband (`favorable >= 2.0` → `"improving"`, `unfavorable >= 2.0` → `"needs_work"`, within `(-2.0, +2.0)` → `"steady"`). Within `"improving"`: `n_eff = min(n_before, n_after)` `10–14` (`low`) → `"Early improvement"`; `>= 15` (`moderate`/`high`) → `"Verified improvement"`.

### Decision 6: 4-Tab Mobile `375px` Ergonomics, `due_count` Semantics & Quiz Stage Layout (P0-6, P2-2)

- **Decision**:
  - `due_count` strictly equals ALL actionable drills (`status == 'new'` OR `(status IN ('learning', 'review', 'mastered') AND due_at <= now)`); `review_due_count` counts strictly due spaced-repetition reviews (`status != 'new' AND due_at <= now`); caught-up empty state gates strictly on `due_count == 0`.
  - In **Games → Quiz me**, omit `<EvalBar />` completely while an item is unsolved (zero 14px placeholder column), giving `<ChessBoard />` maximum width on `375px` mobile.
  - All 4 Top Studio Bar tabs (`Overview | Games | Study | Train`) fit cleanly at `375px` (`~326px` total width).

### Decision 7: Reusing Existing Coach Infrastructure for Drill Q&A & Quiz Spoiler Guard (P0-3)

- **Decision**:
  - Extend `FloatingCoachDrawer.tsx` to accept a lightweight drill-anchored game context (`game_id`, `anchor_ply`, `anchor_label`, optional `variation_moves_uci`) + programmatic `gameOpenRequest` when `activeTab === "train"`, calling existing `POST /api/coach/games/{game_id}/ask` (zero new coach endpoints or `coaching_threads` check changes!).
  - In `BoardStage.tsx`, explicitly call `onLiveCoachContextChange(null)` whenever Quiz Me is active on an UNSOLVED item (`!resolved`) so the floating drawer cannot open or display existing game coaching threads/spoilers mid-attempt!
