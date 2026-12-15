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

### Decision 1: Fair-Tolerance Move Grading (Stored MultiPV Fast-Path + Local Stockfish)

- **Decision**: Grade every candidate move against the pre-move best win probability (`wp_mover_before`) using a shared deterministic function `grade_candidate_move(...)`:
  1. **Zero-Stockfish Fast-Path**:
     - `candidate_uci == best_move_uci` → `solved` (`loss = 0.0`).
     - Pushing `candidate_uci` results in `board.is_checkmate()` → `solved` (`loss = 0.0`).
     - `candidate_uci` appears in persisted `top_pvs` (ranks 1–3) → extract stored `(eval_cp, eval_mate, eval_win_prob_white)` directly, zero Stockfish subprocess call (`< 5ms`!).
  2. **Live Stockfish Evaluation**:
     - If `candidate_uci` is outside stored `top_pvs`, evaluate the resulting board via `InteractivePositionEvaluator.evaluate(root_fen=fen_before, moves_uci=[candidate_uci], depth=settings.stockfish_interactive_depth, multipv=1)` (or with `history_uci` when grading inside a full game quiz so threefold repetitions are respected!).
  3. **Calibrated Thresholds & Mate Guards**:
     - Compute `best_wp = win_prob_for_side(best_wp_white, side_to_move)` and `cand_wp = win_prob_for_side(cand_wp_white, side_to_move)`, `loss = max(0.0, best_wp - cand_wp)`.
     - **Forced Mate-in-1 Guard**: If `pre_eval_mate` is `+1` (for White) or `-1` (for Black) and `candidate_uci` is NOT checkmate → ALWAYS `missed` (nudge: *"There is a checkmate in 1 here — scan your checks."*).
     - **Forced Mate-in-2 Guard**: If `pre_eval_mate` is `+2` (White) or `-2` (Black) and post-move evaluation is NOT a forced mate for the mover → cap at `playable` if `cand_wp >= 92.0`, else `missed`.
     - **Standard Tolerance**:
       - `loss <= 4.0` → **`solved`**
       - `4.0 < loss <= 8.0` → **`playable`** (player may retry for a sharper move OR accept as `playable` / `hard` in drill mode)
       - `loss > 8.0` → **`missed`**
- **Rationale**: Single-line string matching punishes legitimate alternative winning/solid moves (especially in endgames and quiet middlegames). Using win-probability loss aligns 100% with Spec 002's `scoring.py` (`win_prob_loss < 5.0` is `best`/`good`), prevents mate-in-1 false passes, and makes 70%+ of correct answers instantaneous via stored MultiPV!
- **Alternative Considered**: Evaluating with `SearchMoves` UCI option on `board_before`. Rejected because evaluating the post-move board `board_before + candidate_uci` directly reuses `InteractivePositionEvaluator.evaluate` untouched, handles immediate checkmate/stalemate with zero engine calls, and keeps `UCIEngineAnalyzer` simple.

### Decision 2: Bounded On-Demand + Post-Analysis Drill Harvesting (Zero Migration Timeout, `< 500ms` at 5,000+ Games)

- **Decision**:
  - Add `GameAnalysisSummary.drills_harvested_version: Integer | None` (current version `DRILLS_HARVESTER_VERSION = 1`).
  - Whenever `commit_game_analysis` finishes analyzing or re-analyzing a game, it harvests up to `3` drills from that game in the same transaction (zero Stockfish calls) and sets `drills_harvested_version = 1`.
  - When `GET /api/training/queue` runs:
    - If filtered by a specific `theme` and fewer than `10` active drills exist for that theme, harvest up to `40` newest unharvested analyzed games matching that theme (`game_error_patterns` / `endgame_entry_type` / `opening_family_key`).
    - Otherwise, if unharvested analyzed games exist, harvest up to `60` newest unharvested analyzed games (`ORDER BY played_at DESC LIMIT 60`).
    - Steady state (all recent games harvested): `0` games harvested per request, pure indexed read on `training_drills` (`< 30ms`!).
- **Rationale**: Running a full-archive ply scan inside Alembic `0008` on a 5,000-game database could stall container startup for several seconds. Bounded on-demand + post-analysis harvesting keeps migration `0008` instant (`< 200ms`), keeps `GET /api/training/queue` `< 500ms` even on first visit to any theme on a 5,000-game archive, and stays 100% zero-Stockfish.
- **Deduplication**: Before inserting a new drill for `(game_id, ply_number)`, check if an active (`status != 'suspended'`) drill already exists for `(user_id, fen_before, best_move_uci)`. If so, update its `game_played_at` / `opponent_username` if the new game is newer instead of creating a duplicate card.

### Decision 3: Multi-Theme Indexing Without Join Bloat

- **Decision**: Each `TrainingDrill` stores:
  - `category`: `'tactics' | 'strategic' | 'endgames' | 'openings'`
  - `primary_theme`: canonical theme key (prioritized: `tactical_motif` > `strategic_motif` > `endgame:<Type>` > `opening:<family_key>` > `error_nature` fallback).
  - `secondary_themes`: JSON array of all other matching theme keys on that same ply (e.g., a Rook endgame blunder that hung a piece has `primary_theme = 'hung_piece'`, `secondary_themes = ['endgame:Rook']`).
- **Rationale**: Clicking **Practice drills** from `Overview → Habits → Endgame Playbook → Rook` finds Rook endgame blunders even when their `primary_theme` was `hung_piece`, while `training_attempts.primary_theme` gives an indexed single-column target for `Verified Improvement` grouping. When filtering by `theme`, query `primary_theme == theme` first and include `secondary_themes` match (or check `training_drills` rows for the user — even at 5,000 games × 3 drills max = 15,000 rows, filtering by `primary_theme` via index + optional secondary match on a user's active drills stays well under `100ms`, and for PostgreSQL/SQLite portability we can store a compact pipe-delimited `theme_tags` string `|hung_piece|endgame:Rook|` alongside `secondary_themes` JSON or filter cleanly via `LIKE '%|theme|%'`!).
- **Refinement**: Adding `theme_tags: String(255)` formatted as `|<primary>|<sec1>|<sec2>|` makes exact theme membership filtering (`theme_tags LIKE '%|endgame:Rook|%'`) 100% SQLite + PostgreSQL portable without dialect-specific JSONB operators! Let's include `theme_tags` in `data-model.md`.

### Decision 4: Thread-Safe Calibrated Sparring via Stateless MultiPV Selection

- **Decision**: Never call `engine.configure({"Skill Level": ...})` or `engine.configure({"UCI_LimitStrength": ...})` on the shared `InteractivePositionEvaluator`. Instead:
  - In `full` mode: `evaluate(depth=min(14, interactive_depth), multipv=1)` → play `top_pvs[0]`.
  - In `match_level` mode: `evaluate(depth=BAND_DEPTH[band], multipv=5)` where:
    - `beginner`: `depth = 6`, max opponent win-prob sacrifice vs. PV1 `<= 14.0%`, prefers ranks `2–4`
    - `improver`: `depth = 8`, max sacrifice `<= 8.0%`, prefers ranks `2–3`
    - `club`: `depth = 10`, max sacrifice `<= 4.0%`, prefers ranks `1–2`
    - `advanced`: `depth = 12`, max sacrifice `<= 1.5%`, prefers rank `1` (or rank `2` if virtually tied)
  - Guard: NEVER select a candidate move that allows immediate mate-in-1 for the player if a non-mated candidate exists (unless `beginner` and no alternative within tolerance, or still avoid trivial self-mate unless forced — actually avoiding immediate self-mate when a non-mate candidate exists makes sparring feel way more realistic even for beginners!).
  - Deterministic tie-breaking via `sha256(f"{fen}:{ply_count}")` selects reproducibly among eligible candidates so tests are 100% deterministic while real play feels natural and varied.
- **Rationale**: Zero UCI state mutation, zero extra engine subprocesses, zero race conditions with `POST /api/analysis/evaluate-position` or Coach tools, and fast `< 200ms` responses per sparring move.
- **Stateless Wire Protocol**: The client holds the active sparring move list (`starting_fen`, `moves_uci`, `start_wp_player`, `slips`) and submits each move to `POST /api/training/sparring/step`. The server validates the entire move stack via `build_validated_board`, evaluates player move + selects engine reply, and returns updated state. Zero server memory leaks!

### Decision 5: Verified Improvement Loop — Honest Disjoint Before/After Windowing

- **Decision**:
  - For each theme `T` with `>= 1` recorded `TrainingAttempt(mode='drill')`:
    - `first_practiced_at = MIN(attempted_at)` for `(user_id, primary_theme = T, mode = 'drill')`.
    - Partition the user's analyzed games (`analysis_status = 'analyzed'`, `ply_count >= 1`, joined to `GameAnalysisSummary`):
      - **Before**: up to `100` most recent analyzed games with `played_at < first_practiced_at`.
      - **After**: all analyzed games with `played_at >= first_practiced_at`.
    - Minimum sample gate: **`MIN_POST_DRILL_GAMES = 10`** in `After` AND **`MIN_PRE_DRILL_GAMES = 10`** in `Before`.
    - When `n_after < 10`: `status = "collecting"`, `delta = None`, `confidence = "insufficient"`.
    - When `n_before < 10`: `status = "insufficient_baseline"`, `delta = None`, `confidence = "insufficient"`.
    - When both `>= 10`: compute exact delta and confidence (`n_eff = min(n_before, n_after)`: `10–14` → `low` / `Early improvement`, `15–29` → `moderate` / `Verified improvement`, `30+` → `high` / `Verified improvement`).
- **Rationale**: Capping `Before` to the last `100` pre-drill analyzed games prevents ancient rating eras from distorting baseline rates while still achieving high confidence whenever sufficient recent pre-drill history exists. Strict `n_after >= 10` honors Constitution Principle II unconditionally.

### Decision 6: 4-Tab Mobile `375px` Ergonomics & Navigation Contract

- **Decision**:
  - Update `TopStudioBar` primary nav to render `Overview | Games | Study | Train`.
  - Mobile `< sm` spacing adjustments: `px-2.5 sm:px-5`, `gap-1.5 sm:gap-4`, nav `pl-2 sm:pl-3 gap-0.5 sm:gap-1`, tab buttons `px-1.5 sm:px-3 text-xs`, account trigger `max-w-[78px] sm:max-w-[164px]`. Total width at `375px` is `~326px` (`49px` safety margin, zero overflow!).
  - Extend `navigation.ts` with:
    - `WorkspaceTab = "overview" | "games" | "study" | "train"`
    - `trainCategory?: TrainCategoryTab` (`all | tactics | strategic | endgames | openings`)
    - `trainTheme?: string | null`
    - `gamePly?: number | null` (parsed from `?tab=games&game=<id>&ply=<N>`, consumed once by `BoardStage` when opening a game from a Train drill so it lands on the exact mistake ply!)
- **Rationale**: Keeps all 4 tabs visible on mobile without hiding **Train** inside a hamburger menu, preserves browser Back/Forward history, and makes `"Open in Games"` land on the exact mistake move.

### Decision 7: Reusing Existing Coach Infrastructure for Drill Q&A

- **Decision**: On any solved/revealed drill in **Train**, clicking **Ask coach about this position** opens `FloatingCoachDrawer` configured with that drill's underlying `game_id` and `anchor_ply = drill.ply_number - 1` (plus optional `variation_moves_uci` if in sparring).
- **Rationale**: Reuses `POST /api/coach/games/{game_id}/ask` and existing `game` coaching threads untouched — zero schema changes to `coaching_threads`, zero new LLM prompt templates needed, and the player's question stays preserved in that game's coaching history!
