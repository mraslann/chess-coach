# Feature Specification: Deterministic Stockfish Analysis Pipeline & Move-by-Move Replay

**Feature Branch**: `002-stockfish-analysis-pipeline`

**Created**: 2026-12-03

**Status**: Draft

**Input**: Spec 002 — Deterministic Stockfish Analysis Pipeline & Move-by-Move Replay: resource-respectful background analysis queue with smart auto-analysis, priority preemption, and pause/resume/batch user controls; 100% deterministic per-ply Stockfish MultiPV evaluation, win-probability scoring, move classification, game phase segmentation, critical-moment selection, time-trouble tagging, and persisted game-level summary metrics; and board-first main-line move-by-move replay with a restrained evaluation bar, move annotations, best-move hints, and workspace popover controls.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Automatic, Resource-Respectful Background Analysis of Recent Games (Priority: P1)

After a player syncs their Chess.com archive (whether an initial multi-year import of hundreds of games or a routine incremental sync after playing a few new games), Chess Coach automatically queues a bounded set of the player's newest unanalyzed games for background Stockfish analysis without pegging the computer's CPU or slowing down browsing. A dedicated background analysis worker processes queued games sequentially under configurable resource limits (threads, memory hash, search depth, candidate-line count, and per-position time safety cap), persisting deterministic per-ply evaluations and game-level summaries. Even if the application or worker restarts unexpectedly mid-game, interrupted jobs recover cleanly without manual intervention or duplicate data.

**Why this priority**: Players need recent games analyzed automatically and ready to study immediately after syncing, while keeping laptop CPU usage modest and guaranteeing a reliable, persistent foundation for both game review and Spec 003's longitudinal trends.

**Independent Test**: Can be fully tested by importing a fixture archive larger than the auto-analysis cap (e.g., 30 games with default cap 20), observing that only the newest 20 unanalyzed games are auto-enqueued, verifying the background worker processes them cleanly under configured resource bounds, confirming an incremental sync of 3 new games auto-enqueues those new games, and simulating a mid-job restart to verify automatic recovery and idempotent persistence.

**Acceptance Scenarios**:

1. **Given** a player completes an initial sync importing more unanalyzed games than the configured auto-analysis cap (default `20`), **When** the sync finishes, **Then** the system automatically enqueues only the newest `N` (default `20`) unanalyzed games (ordered most-recent first) at normal background priority, leaving older historical games in `pending` status until requested.
2. **Given** a player runs a routine incremental re-sync that imports newly played games, **When** those new games are committed, **Then** the system automatically enqueues the newly imported unanalyzed games (newest-first, bounded by the configured auto-analysis cap) at normal background priority without re-enqueueing already-analyzed games.
3. **Given** games are queued for background analysis, **When** the dedicated background worker runs, **Then** it processes queued jobs under the configured Stockfish CPU/memory/depth limits while web browsing, filtering, and game loading remain responsive, updating each game's status cleanly (`pending` → `queued` → `running` → `analyzed`) with zero external AI keys required.
4. **Given** the background worker terminates unexpectedly while analyzing a game, **When** the worker restarts (or the job's lease expires), **Then** the interrupted `running` job is recovered automatically and retried up to the configured retry bound without leaving the game permanently stuck or creating duplicate evaluation records.

---

### User Story 2 - Deterministic Per-Ply Evaluation, Classification & Game Summary Metrics (Priority: P1)

For every analyzed game, the analysis pipeline computes 100% deterministic chess-engine truth using native Stockfish and canonical chess rules: per-ply evaluations (with an unambiguous White-perspective sign convention), top candidate continuations (MultiPV), win-probability conversion from centipawns/mate so mistake severity reflects real winning-chance drops rather than noisy centipawn swings in already-decided games, mutually exclusive move classifications (`best`, `good`, `inaccuracy`, `mistake`, `blunder`, `missed_opportunity`), monotonic game phase segmentation (`opening`, `middlegame`, `endgame`), turning-point critical-moment flags, live-clock time-trouble tagging, and persisted game-level summary metrics (overall accuracy, phase accuracies, average centipawn loss, classification counts, and peak advantage / worst deficit from the linked player's perspective).

**Why this priority**: Deterministic engine truth is Chess Coach's core architectural invariant (Constitution Principle I); every UI annotation in Spec 002, every longitudinal trend in Spec 003, and every AI explanation in Spec 005 relies on these exact persisted metrics.

**Independent Test**: Can be fully tested against curated golden PGN fixtures (covering sharp tactical blunders, missed forced mates, queenless middlegames vs. true endgames, custom `initial_fen` games, zero-move games, live games with time trouble, and Daily/clockless games) verifying exact sign conventions, win-probability math, classification boundaries, monotonic phases, critical-moment flags, time-trouble tags, game summaries, and idempotent re-runs.

**Acceptance Scenarios**:

1. **Given** a standard chess game with legal moves (from standard starting position or a custom `initial_fen`), **When** analysis completes, **Then** the system persists the initial-position evaluation and every ply's White-perspective evaluation, top MultiPV candidate lines, win-probability values, win-probability loss, capped centipawn loss, move classification, monotonic game phase, critical-moment flag, and time-trouble tag.
2. **Given** a move where the player drops substantial winning probability in an equal/contested position versus a move that drops centipawns while still completely winning (e.g., `+8.0` to `+6.0`), **When** classification runs, **Then** the contested collapse is classified as a `mistake` or `blunder` while the still-decisively-winning move is classified proportionally (`best` or `good`) based on its small win-probability drop.
3. **Given** a position where the player had a clear winning opportunity (forced mate, winning advantage, or sharp unique winning move) and played a move that let the win slip without collapsing into a clearly lost position, **When** classification runs, **Then** the move is classified as `missed_opportunity`.
4. **Given** a live game with clock timestamps versus a Daily or clockless game, **When** analysis computes time-trouble tags, **Then** live plies below the time-class low-clock threshold are tagged `true`, live plies above the threshold are tagged `false`, and Daily or clockless plies have their time-trouble tag set to `null`.
5. **Given** an already-analyzed game is explicitly re-analyzed, **When** the re-analysis completes, **Then** its per-ply evaluations and game-level summary metrics are updated atomically with zero duplicate records and identical deterministic classifications for identical engine scores.

---

### User Story 3 - Main-Line Move-by-Move Replay, Evaluation Bar & Restrained Annotations (Priority: P1)

Inside the Hero Chess Study Stage, the player can step cleanly through any game's main line from the starting position (`ply 0`) to the final move using clicks on the two-column scoresheet, keyboard navigation (`←`, `→`, `Home`, `End`), or quiet replay buttons (`|<`, `<`, `>`, `>|`) below the scoresheet. Stepping updates the read-only chessboard position, last-move square highlight, both players' remaining clocks as of that ply, and the active move highlight in the scoresheet. When the selected game has been analyzed, a slim Warm Study Room evaluation bar beside the board tracks the position's evaluation at every ply, restrained editorial move markers highlight inaccuracies, mistakes, blunders, and missed opportunities in the scoresheet, selecting an imperfect move reveals a concise best-move continuation hint, and a compact accuracy summary appears in the stage. When viewing an unanalyzed game, the player can trigger immediate high-priority analysis right from the stage with one click.

**Why this priority**: Move-by-move replay paired with calm evaluation feedback turns the Hero Chess Study Stage into a genuine study workbook while strictly honoring the Warm Study Room brand identity and IP hygiene rules.

**Independent Test**: Can be fully tested in the browser across both analyzed and `pending` games (including zero-move and clockless games) by clicking moves, pressing `←`/`→`/`Home`/`End`, using `|< < > >|` controls, verifying board FEN/last-move/clock/eval-bar synchronization, verifying best-move hint visibility on error plies, clicking **Analyze** on a `pending` game to observe live status transition to `analyzed`, and verifying clean responsive layout at desktop, tablet, and mobile viewports.

**Acceptance Scenarios**:

1. **Given** a game is selected in the Hero Chess Study Stage, **When** the player clicks any move in the scoresheet, uses the `|<`, `<`, `>`, `>|` controls, or presses `←`, `→`, `Home`, or `End` (while not typing in a text field), **Then** the read-only chessboard updates to that exact ply's position (or starting position at `ply 0`), updates the last-move square highlight (none at `ply 0`), updates both players' displayed remaining clocks to that ply, and highlights and keeps visible the active move in the scoresheet.
2. **Given** the selected game has `analysis_status == "analyzed"`, **When** the player steps through the game, **Then** the slim vertical evaluation bar beside the board reflects the current ply's evaluation oriented to the board's perspective using restrained alabaster/obsidian tones, noteworthy moves display subtle non-Chess.com classification markers in the scoresheet, selecting an `inaccuracy`, `mistake`, `blunder`, or `missed_opportunity` displays a concise best-move line/hint, and the stage displays a compact per-game accuracy summary.
3. **Given** the selected game has `analysis_status == "pending"` or `"failed"`, **When** the player views the stage, **Then** move-by-move replay works normally without fabricated evaluations, and a quiet on-demand **Analyze** (or **Retry analysis**) action is available in the stage; **When** the player clicks it, **Then** the game is queued at high priority, displays calm live progress (`Queued` / `Analyzing…`), and automatically reveals the evaluation bar, annotations, and accuracy summary upon completion.

---

### User Story 4 - Priority Preemption & Workspace Popover Analysis Controls (Priority: P2)

When a player wants full control over local CPU usage and historical archive coverage, they open the Top Studio Bar's Account/Workspace popover without cluttering the main board canvas. Inside the popover, they see quiet analysis progress (`Analyzed X of Y`, plus active/queued or paused status), can **Pause** or **Resume** background batch analysis at any time, and can opt into larger historical batch runs (`Analyze latest 50` or `Analyze all remaining`). While a large background batch is queued, clicking **Analyze** on any individual unanalyzed game preempts the queue by promoting or enqueuing that game at high priority so it runs next — even if background batch analysis is currently paused.

**Why this priority**: Serious players with 500–2,000+ historical games need effortless control over laptop noise/battery and historical coverage for Spec 003 trends without turning the quiet main canvas into a noisy job-queue dashboard.

**Independent Test**: Can be fully tested by queuing a background batch via `Analyze latest 50`, toggling **Pause** (verifying normal background jobs stop starting and state persists across restarts), clicking **Analyze** on a specific unanalyzed game (verifying high-priority preemption runs that single game while background batch jobs remain paused), clicking **Resume** (verifying background batch resumes), and verifying `Analyze all remaining` enqueues remaining unanalyzed games without duplicating already-queued or analyzed games.

**Acceptance Scenarios**:

1. **Given** a player has imported games with a mix of analyzed and unanalyzed statuses, **When** they open the Account/Workspace popover in the Top Studio Bar, **Then** they see quiet analysis coverage progress (`Analyzed X of Y`), a **Pause** / **Resume** background analysis toggle, and opt-in batch triggers (`Analyze latest 50` and `Analyze all remaining`) with zero permanent analysis banners added to the main board canvas.
2. **Given** normal-priority background analysis jobs are queued, **When** the player clicks **Analyze** on an older `pending` game in the stage (or an already-queued game at normal priority), **Then** that game is enqueued or promoted to high priority and is picked up by the worker strictly ahead of remaining normal-priority background jobs.
3. **Given** the player clicks **Pause** inside the Account/Workspace popover, **When** the worker finishes any currently running move/game or polls for work, **Then** no further normal-priority background jobs are claimed until the player clicks **Resume** (and the paused preference survives service restarts), while an explicit single-game **Analyze** click still executes that one requested game on demand.
4. **Given** the player clicks **Analyze latest 50** or **Analyze all remaining**, **When** the action is submitted, **Then** the system enqueues up to 50 (or all) remaining `pending`/`failed` games newest-first at normal priority without creating duplicate jobs for already-analyzed, queued, or running games, and the popover updates progress accurately.

---

### Edge Cases

- **Zero-Move Games (`ply_count == 0`)**: A valid imported game with zero recorded moves (such as an abandoned/forfeited game with headers only) is marked `analyzed` immediately with zero engine searches, `null` accuracy/ACPL/advantage extremes, zero classification counts, an empty scoresheet message, and replay controls cleanly disabled at `ply 0`.
- **Custom Starting Position (`initial_fen` non-null)**: Standard chess games starting from a custom FEN (thematic tournaments, odds games) initialize board state and Stockfish evaluation from `initial_fen`, correctly respecting whichever side (`white` or `black`) moves on Ply 1 — including odd-ply Black-first scoresheet alignment and `ply 0` board rendering.
- **Terminal Positions (Checkmate, Stalemate, Automatic Draw)**: When a ply delivers checkmate, stalemate, or insufficient-material draw, the pipeline does not request an engine search on a position with zero legal moves; instead, it deterministically records delivered checkmate as `win_prob_white = 100.0` (White checkmated Black) or `0.0` (Black checkmated White), and stalemate/automatic draws as `eval_cp = 0`, `win_prob_white = 50.0`.
- **Forced Single Legal Move & Played Best Move Horizon Effect**: When a position has only 1 legal move, or when the player's actual move matches Stockfish's #1 candidate (`played_uci == best_move_uci`), `win_prob_loss` is strictly `0.0`, `cpl` is `0`, and classification is `best` — preventing false inaccuracies caused by depth-horizon noise between consecutive positions.
- **Missing MultiPV #2 (Single Legal Move or `multipv == 1`)**: When fewer than 2 legal moves exist (or MultiPV is configured to 1), `pv1_pv2_win_prob_gap` defaults deterministically to `0.0` so sharpness-based critical-moment or missed-opportunity rules never divide by zero or fail.
- **Clockless & Daily Games**: Games with `time_class == "daily"` or plies where `clock_remaining_sec` is `null` receive `is_time_trouble = null` (never falsely marked `false` so downstream Spec 003 time-trouble rates stay statistically honest). During replay, missing clocks render gracefully as `—`.
- **Worker Crash, Engine Crash & Bounded Retries**: If the Stockfish subprocess crashes, times out abnormally, or the worker container restarts mid-game, the job's stale lease is detected and recovered automatically up to `max_attempts` (default `3`). If all retries fail, both the job and the game's `analysis_status` transition cleanly to `failed` with a concise user-readable error message, and the user can click **Retry analysis** later.
- **Concurrent Enqueue / Double-Click / Single-Flight Safety**: Rapidly clicking **Analyze** twice, or clicking `Analyze latest 50` while auto-analysis is active, never creates duplicate active jobs for the same game; at most one `queued` or `running` job exists per game at any time.
- **Unlinking an Account During Analysis**: If the user unlinks their Chess.com account while background analysis jobs are queued or running, cascading deletion removes the account's games, plies, summaries, and jobs cleanly; if the worker is mid-flight on a deleted game, it aborts that game cleanly without crashing the worker loop.
- **Keyboard Focus Safety During Replay**: Pressing `←`, `→`, `Home`, or `End` while focus is inside a text input, search box, date picker, or open modal/popover does NOT hijack typing or unexpectedly step the board.
- **Long Games & Narrow Viewports**: Games exceeding 100+ moves remain scrollable inside the scoresheet with the active move auto-scrolled into view, and the board + slim evaluation bar + replay controls remain free of horizontal overflow across desktop (`1280px+`), tablet (`768px`), and mobile (`375px`) viewports.

## Requirements *(mandatory)*

### Functional Requirements

#### Resource-Respectful Background Analysis Queue & Worker

- **FR-001**: The system MUST run chess engine analysis inside a dedicated low-impact background worker process separate from the request-serving web application, coordinated solely through a relational database-backed job queue (no external message broker or cache server required).
- **FR-002**: All engine and worker resource budgets MUST be 12-factor configurable via environment variables with conservative, laptop-safe defaults:
  - Stockfish CPU threads (default `2`)
  - Stockfish hash memory in MB (default `128`)
  - Stockfish search depth in plies (default `16`)
  - Stockfish MultiPV candidate line count (default `3`, range `1–5`)
  - Per-position safety time cap in milliseconds (default `1500` ms, acting as an upper bound alongside depth so pathological positions cannot hang the worker)
  - Initial/incremental auto-analysis cap `N` (default `20`, `0` disables auto-enqueue)
  - Stale job lease recovery timeout (default `180` seconds) and maximum retry attempts (default `3`).
- **FR-003 (Smart Auto-Analysis Policy)**: Upon completion of a sync run (including partial completion) that imports newly added standard games, the system MUST automatically enqueue up to the configured auto-analysis cap `N` (default `20`) of the newly imported unanalyzed games (ordered newest-first by game completion timestamp with deterministic tie-breaking) at normal background priority (`priority = 0`). Already-analyzed, already-queued, or already-running games MUST NOT be re-enqueued automatically, and a sync importing zero new games MUST enqueue zero jobs.
- **FR-004 (Priority Preemption & Single-Flight Queueing)**: The system MUST enforce at most one active (`queued` or `running`) analysis job per game. Requesting on-demand analysis for a specific game MUST either enqueue a new high-priority job (`priority = 10`) or promote an existing normal-priority `queued` job for that game to high priority so the worker claims it strictly ahead of normal-priority background jobs (ordered highest priority first, then oldest queued first).
- **FR-005 (Explicit Pause/Resume & Opt-In Batch Controls)**: The system MUST persist a user-scoped background analysis pause preference (`paused: true | false`) that survives application and worker restarts:
  - When `paused == true`, the worker MUST NOT claim normal-priority background jobs (`priority <= 0`), while still claiming explicit single-game on-demand high-priority jobs (`priority > 0`).
  - Users MUST be able to trigger opt-in batch enqueue actions for their unanalyzed (`pending` or `failed`) games: **Analyze latest 50** (up to 50 newest unanalyzed games) and **Analyze all remaining** (all remaining unanalyzed games, newest-first), both at normal background priority without duplicating active jobs.
- **FR-006 (Crash Recovery, Retries & Idempotency)**: The worker MUST record job ownership/heartbeat timestamps when claiming a job, automatically recover stale `running` jobs whose lease has expired back to `queued` (or mark `failed` once `attempts >= max_attempts`), handle deleted games gracefully if an account is unlinked mid-run, and commit each game's per-ply analysis fields and game-level summary metrics atomically so re-analyzing any game is 100% idempotent with zero duplicate records.
- **FR-007 (Zero-Key Baseline)**: All Spec 002 analysis queueing, worker processing, deterministic scoring, replay, and UI controls MUST operate completely with zero AI/LLM API keys configured.

#### Deterministic Engine Evaluation, Formulas & Classification

- **FR-008 (Evaluation Sign Convention & MultiPV Capture)**: For every game with `ply_count >= 1`, the analysis pipeline MUST evaluate the initial board state $B_0$ (`initial_fen` or standard start) and every post-move board state $B_1 \dots B_P$ using native Stockfish with the configured MultiPV count (skipping engine search on terminal checkmate/stalemate/automatic-draw states):
  - All stored evaluations MUST use an explicit **White-perspective sign convention**: positive `eval_cp` favors White, negative `eval_cp` favors Black; positive `eval_mate` ($M \ge 1$) means White forces mate in $M$ moves, negative `eval_mate` ($-M, M \ge 1$) means Black forces mate in $M$ moves.
  - For each ply $k$, the pipeline MUST store: post-move White-perspective evaluation (`eval_cp`, `eval_mate`, `eval_win_prob_white`), the pre-move best move (`best_move_uci`, `best_move_san`), and the top MultiPV candidate lines from pre-move position $B_{k-1}$ (rank, first move in UCI & SAN, short SAN continuation line, and White-perspective evaluation).
  - For `B_0`, the pipeline MUST store the initial position's White-perspective evaluation so the evaluation bar renders accurately at `ply 0`.
- **FR-009 (Deterministic Win-Probability & Capped CPL Formulas)**:
  - White win probability (`[0.0, 100.0]`) MUST be computed deterministically from White-perspective evaluation as:
    - Non-mate position: $\text{WinProb}_{\text{white}}(cp) = \frac{100}{1 + e^{-0.00368208 \cdot \text{clamp}(cp, -10000, 10000)}}$
    - Forced mate for White (`eval_mate > 0`) or delivered checkmate by White: `100.0`
    - Forced mate for Black (`eval_mate < 0`) or delivered checkmate by Black: `0.0`
    - Stalemate or automatic draw: `50.0`
  - Mover win probability MUST be `WinProb_white` when mover is White and `100.0 - WinProb_white` when mover is Black.
  - Per-ply `win_prob_loss`: `0.0` if `played_uci == best_move_uci` or only 1 legal move existed in $B_{k-1}$; otherwise `max(0.0, win_prob_mover_before - win_prob_mover_after)`.
  - Per-ply capped centipawn loss (`cpl`): map forced/delivered mate to `±1000` cp and clamp all non-mate centipawns to `[-1000, +1000]` from the mover's perspective; `0` if `played_uci == best_move_uci` or only 1 legal move existed; otherwise `max(0, mover_cp_before_capped - mover_cp_after_capped)`.
- **FR-010 (Deterministic Move Classification)**: Each ply MUST be assigned exactly one classification using the following strict, mutually exclusive precedence rules:
  1. `best`: `played_uci == best_move_uci`, OR only 1 legal move existed in $B_{k-1}$, OR `win_prob_loss < 2.0`.
  2. `good`: `2.0 <= win_prob_loss < 5.0`.
  3. `missed_opportunity`: `win_prob_loss >= 10.0` AND `win_prob_mover_after >= 40.0` AND at least one of:
     - mover had a forced mate before the move (`mover_had_forced_mate_before`), OR
     - mover had a clear winning position before the move (`win_prob_mover_before >= 75.0`), OR
     - the best move was uniquely sharp (`pv1_pv2_win_prob_gap >= 15.0` AND `win_prob_mover_before >= 65.0`).
  4. `inaccuracy`: `5.0 <= win_prob_loss < 10.0`.
  5. `mistake`: `10.0 <= win_prob_loss < 20.0` (when not `missed_opportunity`).
  6. `blunder`: `win_prob_loss >= 20.0` (when not `missed_opportunity`).
- **FR-011 (Deterministic Monotonic Game Phase Segmentation)**: Each ply $k$ MUST be tagged with one monotonic phase (`opening`, `middlegame`, `endgame`) computed from pre-move position $B_{k-1}$ using standard non-pawn, non-king material values (`N=3, B=3, R=5, Q=9`):
  - Enters `endgame` at the first ply where: (a) neither side has a Queen AND total non-pawn material `<= 26`, OR (b) total non-pawn material `<= 20`, OR (c) every side that has a Queen has `0` rooks and at most `1` minor piece.
  - Otherwise enters `middlegame` at the first ply where: (a) `ply_number >= 21` (after 10 full moves), OR (b) total non-pawn material `<= 48`, OR (c) `ply_number >= 11` and at least `6` total non-king, non-pawn pieces have moved off their starting back ranks (White rank 1 / Black rank 8).
  - Otherwise `opening`.
  - **Monotonicity**: Once a game enters `middlegame`, no subsequent ply may revert to `opening`; once it enters `endgame`, all subsequent plies remain `endgame`.
- **FR-012 (Deterministic Critical-Moment Selection)**: Each ply $k$ MUST be assigned `is_critical = true` if and only if:
  - The position was not already hopelessly decided in the same direction both before and after the move (i.e., NOT `(win_prob_white_before >= 92.0 AND win_prob_white_after >= 92.0)` AND NOT `(win_prob_white_before <= 8.0 AND win_prob_white_after <= 8.0)`), AND
  - Either (a) `win_prob_loss >= 15.0` (major turning-point swing), OR (b) `pv1_pv2_win_prob_gap >= 20.0` AND `win_prob_mover_before >= 25.0` (sharp single-resource tactical/defensive decision).
- **FR-013 (Deterministic Time-Trouble Tagging)**: Each ply MUST be assigned `is_time_trouble` deterministically using Spec 001's `time_class`, `time_control`, `clock_remaining_sec`, and `time_spent_sec`:
  - If `time_class == "daily"` OR `clock_remaining_sec` is `null`: `is_time_trouble` MUST be `null`.
  - For live games (`bullet`, `blitz`, `rapid`) with non-null `clock_remaining_sec`, parse `base_sec` and `increment_sec` (defaulting to `0`) from `time_control` and compute the time-trouble threshold:
    - `bullet`: `min(15.0, 0.20 * base_sec)` if `base_sec` is parsed, else `15.0`
    - `blitz`: `min(30.0, 0.15 * base_sec)` if `base_sec` is parsed, else `30.0`
    - `rapid`: `min(60.0, 0.10 * base_sec)` if `base_sec` is parsed, else `60.0`
  - Compute the player's effective low-clock watermark for that ply: when `time_spent_sec` is non-null, `pre_move_clock_sec = max(0.0, clock_remaining_sec + time_spent_sec - increment_sec)` and `effective_clock_sec = min(clock_remaining_sec, pre_move_clock_sec)` (so players who entered a move in time trouble are not masked by a post-move increment); when `time_spent_sec` is `null`, `effective_clock_sec = clock_remaining_sec`.
  - `is_time_trouble = (effective_clock_sec <= threshold_sec)`.
- **FR-014 (Persisted Game-Level Summary Metrics for Spec 003)**: Upon completing analysis of a game, the system MUST persist a canonical game-level analysis summary containing:
  - Provenance: `engine_name`, `analysis_depth`, `multipv_count`, `analyzed_at`, and `initial_eval_cp` / `initial_eval_mate` / `initial_eval_win_prob_white` for `ply 0`.
  - Accuracy metrics derived from per-ply move accuracy $\text{MoveAccuracy}(k) = \text{clamp}_{[0, 100]}(103.1668 \cdot e^{-0.04354 \cdot \text{win\_prob\_loss}_k} - 3.1669)$ (with `0.0` loss equal to `100.0`):
    - `player_accuracy` (linked player's overall mean move accuracy, `null` if 0 plies)
    - `opponent_accuracy` (opponent's overall mean move accuracy, `null` if 0 plies)
    - `opening_accuracy`, `middlegame_accuracy`, `endgame_accuracy` (linked player's mean move accuracy within each phase; `null` if the linked player played 0 plies in that phase)
  - `player_acpl` (mean capped centipawn loss over linked player's plies; `null` if 0 plies)
  - Linked player's classification counts: `best_count`, `good_count`, `inaccuracy_count`, `mistake_count`, `blunder_count`, `missed_opportunity_count`
  - Linked player's `critical_moments_count` and `time_trouble_moves_count` (`null` for Daily or games with zero clocked player plies)
  - Linked player's advantage/deficit extremes across post-move positions $B_1 \dots B_P$ (`null` for 0-ply games): `peak_win_prob`, `worst_win_prob`, `peak_advantage_cp`, and `worst_deficit_cp` (capped to `[-1000, +1000]`).

#### Board-First Studio UI Integration & Compliance

- **FR-015 (Main-Line Move-by-Move Replay)**: Within the Hero Chess Study Stage, users MUST be able to replay any game's main line from `ply 0` (starting position / `initial_fen`) through `ply N` (final position):
  - Click any move cell in the two-column scoresheet to jump directly to that ply.
  - Press `←` (previous ply), `→` (next ply), `Home` (start / `ply 0`), and `End` (final ply) whenever keyboard focus is not inside an editable input, select, or dialog.
  - Use quiet replay controls (`|<`, `<`, `>`, `>|`) below the scoresheet, disabled cleanly at `ply 0` and `ply N`.
  - Stepping MUST synchronize the isolated read-only chessboard position, last-move highlight (cleared at `ply 0`), both players' displayed remaining clocks as of the selected ply (most recent clock recorded up to that ply for each side, or `—` when absent), active move highlight (auto-scrolled into view), and scoresheet header position indicator.
- **FR-016 (Slim Warm Study Room Evaluation Bar)**: Beside the hero chessboard, the stage MUST display a slim vertical evaluation bar aligned to the board height and oriented to `player_color` (alabaster tone for White advantage, deep obsidian tone for Black advantage, hairline border, zero neon or gradients):
  - When the selected game is `analyzed`, the bar fill MUST reflect `eval_win_prob_white` for the currently selected ply (including `ply 0`) with a concise tabular evaluation readout (e.g., `+1.4`, `-0.8`, `M3`, `#`, `0.0`).
  - When the selected game is not yet analyzed (`pending`, `queued`, `running`, `failed`), the bar MUST remain in a calm unanalyzed visual state without fabricating a `0.0` evaluation.
- **FR-017 (Restrained Move Annotations, Best-Move Hint & Stage Analysis Controls)**:
  - On analyzed games, the two-column scoresheet MUST display restrained, IP-clean classification indicators for `inaccuracy`, `mistake`, `blunder`, and `missed_opportunity` (using classical algebraic markers and Warm Study Room semantic inks — zero copied Chess.com glyphs, circular badge icons, or trademarked labels such as `"Game Review"` or `"Brilliant"`), along with a subtle indicator for critical moments.
  - When an analyzed game is positioned on a ply classified as `inaccuracy`, `mistake`, `blunder`, or `missed_opportunity`, the stage MUST display a concise best-move hint showing the classification label and the engine's recommended continuation from stored MultiPV #1.
  - The stage MUST display a compact per-game accuracy summary when `analyzed`, a quiet on-demand **Analyze** (or **Retry analysis**) action when `pending` or `failed`, and live non-blocking status (`Queued` / `Analyzing…`) when `queued` or `running` that refreshes automatically upon completion.
- **FR-018 (Workspace Popover Analysis Controls & Brand Discipline)**: The Top Studio Bar's Account/Workspace popover MUST house quiet analysis progress (`Analyzed X of Y`, plus active/queued/paused state), a **Pause** / **Resume** background analysis toggle, and opt-in batch triggers (**Analyze latest 50** and **Analyze all remaining**). Main-canvas chrome MUST remain uncluttered in strict accordance with `docs/BRAND.md` and `ADR-010`: zero permanent analysis status banners on the canvas, zero monospace fonts, zero developer jargon, and zero unfinished placeholder tabs/controls.

### Non-Functional Requirements

- **NFR-001 (API Responsiveness Under Load)**: Background Stockfish analysis runs in an isolated worker process with bounded thread/memory limits so interactive web requests (browsing, filtering, loading game details, stepping moves, triggering sync) remain responsive while batch analysis is active.
- **NFR-002 (Strict Determinism & Reproducibility)**: All win-probability calculations, capped CPL calculations, move classifications, monotonic game phase transitions, critical-moment flags, time-trouble tags, and game-level summary aggregations MUST be pure deterministic functions fully verifiable via automated unit tests without live network access.
- **NFR-003 (Responsive Craft & Accessibility)**: All new UI elements (slim evaluation bar, replay controls, clickable scoresheet moves, best-move hint strip, on-demand Analyze control, and Account popover analysis controls) MUST uphold `docs/BRAND.md` (brand proportional typography with tabular numerals, zero monospace fonts, Warm Study Room palette, WCAG AA contrast), provide full keyboard accessibility and screen-reader labels, and render with zero horizontal overflow at desktop (`1280px+`), tablet (`768px`), and mobile (`375px`).
- **NFR-004 (IP Hygiene & 12-Factor Portability)**: Zero Chess.com proprietary move glyphs, color motifs, or trademarked terms (`"Game Review"`) may appear anywhere. All worker and engine tuning parameters MUST remain 12-factor environment-configured for seamless local-to-cloud portability.

### Key Entities *(include if feature involves data)*

- **AnalysisJob**: `user_id`-scoped relational job queue entry representing a single game analysis request (`id`, `user_id`, `game_id`, `priority` [normal `0` vs. high `10`], `status` [`queued`, `running`, `completed`, `failed`], `attempts`, `max_attempts`, `locked_at` / heartbeat timestamp, `started_at`, `finished_at`, `error_message`, `created_at`). Enforces at most one active (`queued` or `running`) job per `game_id`.
- **AnalysisSettings**: `user_id`-scoped persistent control record storing the user's background analysis pause state (`background_paused: bool`, `updated_at`) so Pause/Resume survives restarts cleanly.
- **GameAnalysisSummary**: `game_id`-owned (1:1 cascading child of `Game`) persisted summary record storing engine provenance (`engine_name`, `analysis_depth`, `multipv_count`, `analyzed_at`), `ply 0` initial evaluation (`initial_eval_cp`, `initial_eval_mate`, `initial_eval_win_prob_white`), overall and per-phase accuracy metrics (`player_accuracy`, `opponent_accuracy`, `opening_accuracy`, `middlegame_accuracy`, `endgame_accuracy`), `player_acpl`, linked-player classification counts (`best_count`, `good_count`, `inaccuracy_count`, `mistake_count`, `blunder_count`, `missed_opportunity_count`), `critical_moments_count`, `time_trouble_moves_count`, and linked-player extremes (`peak_win_prob`, `worst_win_prob`, `peak_advantage_cp`, `worst_deficit_cp`).
- **GamePly (Enriched from Spec 001)**: Extends the existing per-ply canonical entity with deterministic analysis fields (`eval_cp`, `eval_mate`, `eval_win_prob_white`, `win_prob_loss`, `cpl`, `best_move_uci`, `best_move_san`, `top_pvs` ordered candidate lines, `phase`, `classification`, `is_critical`, `is_time_trouble`), all nullable until the parent game is analyzed.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: After an initial sync importing 30+ standard games, the system automatically enqueues exactly the configured auto-analysis cap (default `20`, newest-first), processes them cleanly in the background without degrading interactive browsing/filtering responsiveness (game list and detail views continue responding in under 1 second during active analysis), and completes analysis of a typical 40-move (80-ply) game in under 45 seconds under default laptop-safe settings (`2` threads, depth `16`).
- **SC-002**: 100% of deterministic domain test cases — covering White-perspective sign conversion, win-probability logistic curve and mate boundaries, all 6 move classification rules (including `missed_opportunity` vs. `blunder`, single legal move, and played-best-move horizon-noise guard), monotonic phase transitions across queenless middlegames and pawn promotions, critical-moment turning points, Bullet/Blitz/Rapid/Daily/clockless time-trouble tagging, game-level accuracy/ACPL/extremes aggregation, custom `initial_fen` games, and zero-move games — produce exact expected outputs with zero nondeterminism.
- **SC-003**: Triggering an explicit on-demand **Analyze** on a `pending` game while a 20+ game background batch is queued (or while background analysis is paused) preempts normal background jobs and starts analyzing the requested game as the very next job picked up by the worker.
- **SC-004**: Simulating a worker termination mid-analysis recovers the stale `running` job automatically after lease expiration and completes analysis cleanly on retry with zero stuck games and zero duplicate ply or summary rows; re-analyzing an already-analyzed game produces idempotent records.
- **SC-005**: Users can step smoothly through 100% of plies (`ply 0` through final move) via scoresheet clicks, `←`/`→`/`Home`/`End` keys, and `|< < > >|` buttons with immediate synchronization of the chessboard position, last-move highlight, remaining clocks, slim evaluation bar, active move highlight, and best-move hint on error plies — verified end-to-end across desktop (`1280px+`), tablet (`768px`), and mobile (`375px`) viewports with zero horizontal overflow, zero runtime errors, zero monospace fonts, and strict Chess.com IP hygiene.
- **SC-006**: All Spec 002 capabilities (auto-analysis, manual single/batch analysis, pause/resume, move-by-move replay, evaluation bar, annotations, and accuracy summaries) work 100% end-to-end with zero AI/LLM API keys configured.

## Out of Scope

The following capabilities belong to subsequent roadmap specifications and MUST NOT be built in Spec 002:

- **Player Overview & Longitudinal Trends (Spec 003)**: Baseline vs. Recent comparisons, statistical confidence guards, opening/phase/conversion/time-management trend dashboards, and Overview navigation tabs. (Spec 002 only persists the canonical game-level summary metrics and per-ply tags that Spec 003 will aggregate.)
- **Interactive Variation Exploration & Charts (Spec 004)**: Dragging pieces on the board to play custom "what-if" lines, branching variation trees, live ad-hoc Stockfish evaluation of custom user moves, evaluation/clock line charts, critical-moment stepper UI, and trend-to-move deep links. (Spec 002 keeps the chessboard read-only and supports main-line replay only.)
- **Provider-Agnostic AI Coach (Spec 005)**: LLM provider adapters, natural-language move/game/trend explanations, interactive coaching chat, and the model evaluation harness.
- **Adaptive Training & Multi-Platform Expansion (Specs 006–007)**: Mistake-replay spaced-repetition drills, sparring bots, and Lichess ingestion.
- **Cloud Deployment Packaging & Multi-User Auth (Spec 008)**: Login/auth flows and production cloud hosting templates.
- **Prohibited / Non-Goal Capabilities**: Browser-side engine execution (`ADR-005`), external message brokers or cache servers (`ADR-004`), live-game assistance, or copied Chess.com glyphs/terminology (`Constitution Principle VII`).

## Assumptions

- **Single Local User Scope**: Consistent with Spec 001 and `ADR-001`, v1 operates with the auto-provisioned default local user while keeping `AnalysisJob` and `AnalysisSettings` strictly `user_id`-scoped so multi-user support later requires no schema rewrite.
- **Default Evaluation Budget**: Default Stockfish settings (`2` threads, `128` MB hash, depth `16`, MultiPV `3`, `1500` ms per-position safety ceiling) balance high tactical accuracy for ~1500 Elo games against modest laptop CPU/heat impact, and every parameter can be tuned via environment variables.
- **Pause Behavior for On-Demand Analysis**: Pausing background analysis halts automatic and batch jobs (`priority <= 0`) while still permitting an explicit single-game **Analyze** click (`priority > 0`) to execute that one requested game immediately on demand before the worker returns to paused idle.
- **Default Replay Landing Ply**: Selecting a game opens on the final position (`ply N`, preserving Spec 001 continuity so the game's conclusion is immediately visible) with instant one-click or keyboard navigation (`|<`, `Home`, `←`, or clicking move 1) to step from `ply 0`.
- **Incremental Auto-Analysis Cap**: Both initial syncs and incremental re-syncs bound automatic enqueueing by the same configurable cap (`default 20`, newest-first), guaranteeing instant readiness for routine sessions while preventing sudden CPU spikes if a player syncs after months away.
