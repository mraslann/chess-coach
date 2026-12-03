# Feature Specification: Deterministic Stockfish Analysis Pipeline & Move-by-Move Replay

**Feature Branch**: `002-stockfish-analysis-pipeline`

**Created**: 2026-12-03

**Status**: Draft

**Input**: Spec 002 — Deterministic Stockfish Analysis Pipeline & Move-by-Move Replay: resource-respectful background analysis queue with smart auto-analysis, priority preemption, and pause/resume/batch user controls; 100% deterministic per-ply Stockfish MultiPV evaluation, win-probability scoring, move classification, game phase segmentation, critical-moment selection, time-trouble tagging, and persisted game-level summary metrics; and board-first main-line move-by-move replay with a restrained evaluation bar, move annotations, best-move hints, and workspace popover controls.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Automatic, Resource-Respectful Background Analysis of Recent Games (Priority: P1)

After a player syncs their Chess.com archive (whether an initial multi-year import of hundreds of games or a routine incremental sync after playing a few new games), Chess Coach automatically queues a bounded set of the player's newest unanalyzed games for background Stockfish analysis without pegging the computer's CPU or slowing down browsing. A dedicated background analysis worker processes queued games sequentially under configurable resource limits (threads, memory hash, search depth, candidate-line count, and per-position hang-protection timeout), persisting deterministic per-ply evaluations and game-level summaries. Even if the application or worker restarts unexpectedly mid-game, interrupted jobs recover cleanly back to `queued` (or `failed` once retries are exhausted) without leaving games stuck or creating duplicate data.

**Why this priority**: Players need recent games analyzed automatically and ready to study immediately after syncing, while keeping laptop CPU usage modest and guaranteeing a reliable, persistent foundation for both game review and Spec 003's longitudinal trends.

**Independent Test**: Can be fully tested by importing a fixture archive larger than the auto-analysis cap (e.g., 30 games with default cap 20), observing that only the newest 20 unanalyzed games are auto-enqueued, verifying the background worker processes them cleanly under configured resource bounds, confirming an incremental sync of 3 new games auto-enqueues those new games, and simulating a mid-job restart to verify automatic lease recovery, status synchronization, and idempotent persistence.

**Acceptance Scenarios**:

1. **Given** a player completes an initial sync importing more unanalyzed games than the configured auto-analysis cap (default `20`), **When** the sync finishes, **Then** the system automatically enqueues only the newest `N` (default `20`) unanalyzed games (ordered most-recent first) at normal background priority, leaving older historical games in `pending` status until requested.
2. **Given** a player runs a routine incremental re-sync that imports newly played games, **When** those new games are committed, **Then** the system automatically enqueues the newly imported unanalyzed games (newest-first, bounded by the configured auto-analysis cap) at normal background priority without re-enqueueing already-analyzed games.
3. **Given** games are queued for background analysis, **When** the dedicated background worker runs, **Then** it processes queued jobs under the configured Stockfish CPU/memory/depth limits while web browsing, filtering, and game loading remain responsive, updating each game's status cleanly (`pending` → `queued` → `running` → `analyzed`) with zero external AI keys required.
4. **Given** the background worker terminates unexpectedly while analyzing a game, **When** the worker restarts (or the job's lease expires), **Then** both the job and the game's analysis status are recovered automatically from `running` back to `queued` (or `failed` once max retries are exhausted) without leaving the game permanently stuck or creating duplicate evaluation records.

---

### User Story 2 - Deterministic Per-Ply Evaluation, Classification & Game Summary Metrics (Priority: P1)

For every analyzed game, the analysis pipeline computes 100% deterministic chess-engine truth using native Stockfish (evaluated with cumulative move history from the starting position so repetition draws are recognized) and canonical chess rules: per-ply evaluations (with an unambiguous White-perspective sign convention including explicit delivered-checkmate representation), top candidate continuations (MultiPV), win-probability conversion from centipawns/mate so mistake severity reflects real winning-chance drops rather than noisy centipawn swings in already-decided games, mutually exclusive move classifications (`best`, `good`, `inaccuracy`, `mistake`, `blunder`, `missed_opportunity`), monotonic game phase segmentation (`opening`, `middlegame`, `endgame`), turning-point critical-moment flags, live-clock time-trouble tagging, and persisted game-level summary metrics (overall accuracy, phase accuracies, average centipawn loss, classification counts, and peak advantage / worst deficit from the linked player's perspective).

**Why this priority**: Deterministic engine truth is Chess Coach's core architectural invariant (Constitution Principle I); every UI annotation in Spec 002, every longitudinal trend in Spec 003, and every AI explanation in Spec 005 relies on these exact persisted metrics.

**Independent Test**: Can be fully tested against curated golden PGN fixtures (covering sharp tactical blunders, missed forced mates, repetition draws, queenless middlegames vs. true endgames, 1-ply games, custom `initial_fen` games, zero-move games, live games with time trouble, and Daily/clockless games) verifying exact sign conventions, win-probability math, classification boundaries, monotonic phases, critical-moment flags, time-trouble tags, game summaries, and idempotent re-runs.

**Acceptance Scenarios**:

1. **Given** a standard chess game with legal moves (from standard starting position or a custom `initial_fen`), **When** analysis completes, **Then** the system persists the initial-position evaluation and every ply's White-perspective evaluation, top MultiPV candidate lines, win-probability values, win-probability loss, capped centipawn loss, move classification, monotonic game phase, critical-moment flag, and time-trouble tag.
2. **Given** a move where the player drops substantial winning probability in an equal/contested position versus a move that drops centipawns while still completely winning (e.g., `+8.0` to `+6.0`), **When** classification runs, **Then** the contested collapse is classified as a `mistake` or `blunder` while the still-decisively-winning move is classified proportionally (`best` or `good`) based on its small win-probability drop.
3. **Given** a position where the player had a clear winning opportunity (forced mate, winning advantage, or sharp unique winning move) and played a move that let the win slip below a decisive edge without collapsing into a clearly lost position, **When** classification runs, **Then** the move is classified as `missed_opportunity`.
4. **Given** a live game with clock timestamps versus a Daily or clockless game, **When** analysis computes time-trouble tags, **Then** live plies below the time-class low-clock threshold are tagged `true`, live plies above the threshold are tagged `false`, and Daily or clockless plies have their time-trouble tag set to `null`.
5. **Given** an already-analyzed game is explicitly forced to re-analyze, **When** the re-analysis runs and completes, **Then** prior evaluation data remains readable until atomic replacement upon completion, yielding zero duplicate records and identical deterministic classifications for identical engine scores.

---

### User Story 3 - Main-Line Move-by-Move Replay, Evaluation Bar & Restrained Annotations (Priority: P1)

Inside the Hero Chess Study Stage, the player can step cleanly through any game's main line from the starting position (`ply 0`) to the final move using clicks on the two-column scoresheet, keyboard navigation (`←`, `→`, `Home`, `End`), or quiet replay buttons (`|<`, `<`, `>`, `>|`) below the scoresheet. Stepping updates the read-only chessboard position, last-move square highlight, both players' remaining clocks as of that ply, and the active move highlight in the scoresheet. When the selected game has been analyzed, a slim Warm Study Room evaluation bar beside the board tracks the position's evaluation at every ply, restrained editorial move markers highlight inaccuracies, mistakes, blunders, and missed opportunities in the scoresheet, selecting an imperfect move reveals a concise best-move continuation hint, and a compact accuracy summary appears in the stage. When viewing an unanalyzed game, the player can trigger immediate high-priority analysis right from the stage with one click, and live completion refreshes the annotations seamlessly without snapping the player away from the ply they are currently studying.

**Why this priority**: Move-by-move replay paired with calm evaluation feedback turns the Hero Chess Study Stage into a genuine study workbook while strictly honoring the Warm Study Room brand identity and IP hygiene rules.

**Independent Test**: Can be fully tested in the browser across both analyzed and `pending` games (including zero-move and clockless games) by clicking moves, pressing `←`/`→`/`Home`/`End`, using `|< < > >|` controls, verifying board FEN/last-move/clock/eval-bar synchronization, verifying best-move hint visibility on error plies, clicking **Analyze** on a `pending` game while stepped to an intermediate ply to observe live status transition to `analyzed` without losing `selectedPly`, and verifying clean responsive layout at desktop, tablet, and mobile viewports.

**Acceptance Scenarios**:

1. **Given** a game is selected in the Hero Chess Study Stage (and the board stage is visible with no text input, modal, or popover intercepting focus), **When** the player clicks any move in the scoresheet, uses the `|<`, `<`, `>`, `>|` controls, or presses `←`, `→`, `Home`, or `End`, **Then** the read-only chessboard updates to that exact ply's position (or starting position at `ply 0`), updates the last-move square highlight (none at `ply 0`), updates both players' displayed remaining clocks to that ply, and highlights and keeps visible the active move in the scoresheet.
2. **Given** the selected game has `analysis_status == "analyzed"`, **When** the player steps through the game, **Then** the slim vertical evaluation bar beside the board reflects the current ply's evaluation oriented to the board's perspective using restrained alabaster/obsidian tones (with signed `+M`/`-M` and `#` readouts for mates/checkmates, or calm neutral state for 0-move games), noteworthy moves display subtle non-Chess.com classification markers in the scoresheet, selecting an `inaccuracy`, `mistake`, `blunder`, or `missed_opportunity` displays a concise best-move line/hint, and the stage displays a compact per-game accuracy summary.
3. **Given** the selected game has `analysis_status == "pending"` or `"failed"`, **When** the player views the stage, **Then** move-by-move replay works normally without fabricated evaluations, and a quiet on-demand **Analyze** (or **Retry analysis**) action is available in the stage; **When** the player clicks it and continues stepping through moves, **Then** the game is queued at high priority, displays calm live progress (`Queued` / `Analyzing…`), and automatically reveals the evaluation bar, annotations, and accuracy summary upon completion while preserving the player's currently selected ply.

---

### User Story 4 - Priority Preemption & Workspace Popover Analysis Controls (Priority: P2)

When a player wants full control over local CPU usage and historical archive coverage, they open the Top Studio Bar's Account/Workspace popover without cluttering the main board canvas. Inside the popover, they see quiet analysis progress (`Analyzed X of Y`, plus active/queued or paused status), can **Pause** or **Resume** background batch analysis at any time, and can opt into larger historical batch runs (`Analyze latest 50` or `Analyze all remaining`). While a large background batch is queued, clicking **Analyze** on any individual unanalyzed game preempts the queue by promoting or enqueuing that game at high priority so it runs next — even if background batch analysis is currently paused.

**Why this priority**: Serious players with 500–2,000+ historical games need effortless control over laptop noise/battery and historical coverage for Spec 003 trends without turning the quiet main canvas into a noisy job-queue dashboard.

**Independent Test**: Can be fully tested by queuing a background batch via `Analyze latest 50`, toggling **Pause** (verifying normal background jobs stop starting and state persists across restarts), clicking **Analyze** on a specific unanalyzed game (verifying high-priority preemption runs that single game while background batch jobs remain paused), clicking **Resume** (verifying background batch resumes), and verifying `Analyze all remaining` enqueues remaining unanalyzed games without duplicating already-queued or analyzed games.

**Acceptance Scenarios**:

1. **Given** a player has imported games with a mix of analyzed and unanalyzed statuses, **When** they open the Account/Workspace popover in the Top Studio Bar, **Then** they see quiet analysis coverage progress (`Analyzed X of Y`), a **Pause** / **Resume** background analysis toggle, and opt-in batch triggers (`Analyze latest 50` and `Analyze all remaining`) with zero permanent analysis banners added to the main board canvas.
2. **Given** normal-priority background analysis jobs are queued, **When** the player clicks **Analyze** on an older `pending` game in the stage (or an already-queued game at normal priority), **Then** that game is enqueued or promoted to high priority and is picked up by the worker strictly ahead of remaining normal-priority background jobs.
3. **Given** the player clicks **Pause** inside the Account/Workspace popover, **When** the worker finishes any currently running game or polls for work, **Then** no further normal-priority background jobs are claimed until the player clicks **Resume** (and the paused preference survives service restarts), while an explicit single-game **Analyze** click still executes that one requested game on demand.
4. **Given** the player clicks **Analyze latest 50** or **Analyze all remaining**, **When** the action is submitted, **Then** the system enqueues up to 50 (or all) remaining `pending`/`failed` games newest-first at normal priority without creating duplicate jobs for already-analyzed, queued, or running games, and the popover updates progress accurately.

---

### Edge Cases

- **Zero-Move Games (`ply_count == 0`)**: A valid imported game with zero recorded moves (such as an abandoned/forfeited game with headers only) is marked `analyzed` immediately with zero engine searches, `null` initial evaluation, `null` accuracy/ACPL/advantage extremes, zero classification counts, calm neutral eval bar state (never fabricating `0.0`), an empty scoresheet message, and replay controls cleanly disabled at `ply 0`.
- **Single-Ply Games (`ply_count == 1`)**: A game where only one side moved (e.g., White played 1. e4 and Black aborted/resigned) computes accuracy and ACPL for the side with `>= 1` ply and sets the side with `0` plies (`player_accuracy`, `opponent_accuracy`, or `player_acpl` as applicable) to `null` without division by zero.
- **Custom Starting Position (`initial_fen` non-null)**: Standard chess games starting from a custom FEN (thematic tournaments, odds games) initialize board state and Stockfish move history from `initial_fen`, correctly respecting whichever side (`white` or `black`) moves on Ply 1 — including odd-ply Black-first scoresheet alignment and `ply 0` board rendering.
- **Terminal Positions (Exact 5 Automatic Terminal States)**: When a ply reaches `checkmate`, `stalemate`, `insufficient material`, `fivefold repetition`, or `75-move rule`, the pipeline does not request an engine search; instead, it deterministically records delivered checkmate as `eval_cp = null`, `eval_mate = 0`, `eval_win_prob_white = 100.0` (White checkmated Black) or `0.0` (Black checkmated White), and the 4 automatic draw states as `eval_cp = 0`, `eval_mate = null`, `eval_win_prob_white = 50.0`.
- **Threefold Repetition & Perpetual Check Context**: Because Stockfish receives the cumulative move sequence from $B_0$ rather than isolated FENs, positions heading toward repetition draws or perpetual checks are evaluated accurately instead of treating repeating positions as fresh.
- **Forced Single Legal Move & Played Best Move Horizon Effect**: When a position has only 1 legal move, or when the player's actual move matches Stockfish's #1 candidate (`played_uci == best_move_uci`), `win_prob_loss` is strictly `0.0`, `cpl` is `0`, and classification is `best` — preventing false inaccuracies caused by depth-horizon noise between consecutive positions.
- **Missing MultiPV #2 (Single Legal Move or `multipv == 1`)**: When fewer than 2 legal moves exist (or MultiPV is configured to 1), `pv1_pv2_win_prob_gap` defaults deterministically to `0.0` so sharpness-based critical-moment or missed-opportunity rules never divide by zero or fail.
- **Clockless, Daily & Zero-Base Custom Games**: Games with `time_class == "daily"` or plies where `clock_remaining_sec` is `null` receive `is_time_trouble = null` (never falsely marked `false` so downstream Spec 003 time-trouble rates stay statistically honest). Live games with missing or zero `base_sec` (e.g., `0+5`) safely fall back to the time-class default threshold without collapsing to `0.0`. During replay, missing clocks render gracefully as `—`.
- **Worker Crash, Engine Crash & Bounded Retries**: If the Stockfish subprocess crashes, times out abnormally, or the worker container restarts mid-game, the job's stale lease is detected and recovered automatically up to `max_attempts` (default `3`), synchronizing both `AnalysisJob.status` and `Game.analysis_status` back to `queued`. If all retries fail, both transition cleanly to `failed` with a concise user-readable error message, and the user can click **Retry analysis** later.
- **Concurrent Enqueue / Double-Click / Single-Flight Safety**: Rapidly clicking **Analyze** twice, or clicking `Analyze latest 50` while auto-analysis is active, never creates duplicate active jobs for the same game; at most one `queued` or `running` job exists per game at any time. Requesting Analyze on an already-`analyzed` game is an idempotent no-op unless forced re-analysis is explicitly requested.
- **Unlinking an Account During Analysis**: If the user unlinks their Chess.com account while background analysis jobs are queued or running, cascading deletion removes the account's games, plies, summaries, and analysis jobs cleanly; before committing results, the worker verifies that the game and job still exist and aborts cleanly without crashing or retrying if deleted mid-flight.
- **Keyboard Focus & Mobile Visibility Safety During Replay**: Pressing `←`, `→`, `Home`, or `End` while focus is inside a text input, search box, select, open modal/dialog, open popover, or while on the mobile `< 900px` list view (board hidden) does NOT hijack typing or unexpectedly step the board.
- **Long Games & Narrow Viewports**: Games exceeding 100+ moves remain scrollable inside the scoresheet with the active move auto-scrolled into view, and the board + slim evaluation bar + replay controls remain free of horizontal overflow across desktop (`1280px+`), tablet (`768px`), and mobile (`375px`) viewports.

## Requirements *(mandatory)*

### Functional Requirements

#### Resource-Respectful Background Analysis Queue & Worker

- **FR-001**: The system MUST run chess engine analysis inside a dedicated low-impact background worker process separate from the request-serving web application, coordinated solely through a relational database-backed job queue (no external message broker or cache server required).
- **FR-002**: All engine and worker resource budgets MUST be 12-factor configurable via environment variables with conservative, laptop-safe defaults:
  - Stockfish CPU threads (default `2`; setting `1` yields bit-for-bit reproducible fixed-depth searches)
  - Stockfish hash memory in MB (default `128`)
  - Stockfish search depth in plies (default `14`)
  - Stockfish MultiPV candidate line count (default `3`, range `1–5`)
  - Per-position hang-protection safety timeout in milliseconds (default `8000` ms, sized comfortably above normal depth-`14` completion so searches terminate deterministically by `depth` rather than wall-clock jitter)
  - Initial/incremental auto-analysis cap `N` (default `20`, `0` disables auto-enqueue)
  - Stale job lease recovery timeout (default `180` seconds) and maximum retry attempts (default `3`).
- **FR-003 (Smart Auto-Analysis Policy)**: Upon completion of a sync run (including partial completion) that imports newly added standard games, the system MUST automatically enqueue up to the configured auto-analysis cap `N` (default `20`) of the newly imported unanalyzed games (ordered newest-first by game completion timestamp with deterministic tie-breaking) at normal background priority (`priority = 0`). Already-analyzed, already-queued, or already-running games MUST NOT be re-enqueued automatically, and a sync importing zero new games MUST enqueue zero jobs.
- **FR-004 (Priority Preemption, Single-Flight Queueing & Forced Re-Analysis)**: The system MUST enforce at most one active (`queued` or `running`) analysis job per game:
  - Requesting on-demand analysis for a `pending` or `failed` game MUST enqueue a new high-priority job (`priority = 10`) and set `Game.analysis_status = "queued"`.
  - Requesting on-demand analysis for a game that already has a normal-priority `queued` job MUST promote that existing job to high priority (`priority = 10`) without creating a duplicate job, so the worker claims it strictly ahead of normal-priority background jobs (ordered highest priority first, then oldest queued first).
  - Requesting on-demand analysis for a game already in `analyzed` status MUST be an idempotent no-op returning the current status unless explicit re-analysis (`force = true`) is requested; during forced re-analysis, `Game.analysis_status` transitions cleanly (`queued` → `running` → `analyzed`) while preserving existing evaluation data intact until atomic replacement on commit.
- **FR-005 (Explicit Pause/Resume & Opt-In Batch Controls)**: The system MUST persist a user-scoped background analysis pause preference (`background_paused: true | false`) that survives application and worker restarts:
  - When `background_paused == true`, the worker MUST NOT claim normal-priority background jobs (`priority <= 0`), while still claiming explicit single-game on-demand high-priority jobs (`priority > 0`).
  - Users MUST be able to trigger opt-in batch enqueue actions for their unanalyzed (`pending` or `failed`) games: **Analyze latest 50** (up to 50 newest unanalyzed games) and **Analyze all remaining** (all remaining unanalyzed games, newest-first), both at normal background priority without duplicating active jobs.
- **FR-006 (Crash Recovery, Status Sync, Deletion Safety & Idempotency)**:
  - The worker MUST record job ownership/heartbeat timestamps when claiming a job and automatically recover stale `running` jobs whose lease has expired: resetting BOTH `AnalysisJob.status` and `Game.analysis_status` back to `queued` when `attempts < max_attempts`, or transitioning BOTH to `failed` with a concise error message once `attempts >= max_attempts`.
  - When committing analysis results, the worker MUST verify within the commit transaction that both the target `Game` and `AnalysisJob` still exist; if either was deleted concurrently (for example, by account unlink cascading deletion), the worker MUST abort that game cleanly without crashing, raising unhandled errors, or retrying.
  - Each game's per-ply analysis fields and game-level summary metrics MUST be committed atomically so forced re-analysis of any game is 100% idempotent with zero duplicate records.
- **FR-007 (Zero-Key Baseline)**: All Spec 002 analysis queueing, worker processing, deterministic scoring, replay, and UI controls MUST operate completely with zero AI/LLM API keys configured.

#### Deterministic Engine Evaluation, Formulas & Classification

- **FR-008 (Evaluation Sign Convention, Move-History Context, Terminal States & MultiPV Capture)**: For every game with `ply_count >= 1`, the analysis pipeline MUST evaluate the initial board state $B_0$ (`initial_fen` or standard start) and every post-move board state $B_1 \dots B_P$ using native Stockfish:
  - **Cumulative Move History**: Every engine evaluation of $B_k$ MUST supply the full move sequence from $B_0$ through ply $k$ (not an isolated FEN) so threefold-repetition draws and perpetual checks are evaluated accurately.
  - **Exact Automatic Terminal States (Skip Engine Search)**: If $B_k$ is in any of these 5 terminal board states, the pipeline MUST skip engine search and record deterministically:
    1. `checkmate`: `eval_cp = null`, `eval_mate = 0`, `eval_win_prob_white = 100.0` (if White delivered checkmate) or `0.0` (if Black delivered checkmate).
    2. `stalemate`, `insufficient material`, `fivefold repetition`, or `75-move rule`: `eval_cp = 0`, `eval_mate = null`, `eval_win_prob_white = 50.0`.
  - **White-Perspective Sign Convention**: All stored evaluations MUST use White's perspective: positive `eval_cp` favors White, negative `eval_cp` favors Black; positive `eval_mate` ($M \ge 1$) means White forces mate in $M$ moves, negative `eval_mate` ($-M, M \ge 1$) means Black forces mate in $M$ moves, and `eval_mate = 0` denotes delivered checkmate (winner given by `eval_win_prob_white`).
  - **MultiPV Budget & Bounds**: Evaluate $B_0 \dots B_{P-1}$ with the configured MultiPV count (default `3`), bounding each stored PV line's SAN continuation to at most `8` plies; for a non-terminal final position $B_P$ (where no subsequent game move exists), evaluate with `multipv = 1`.
  - **Persisted Outputs**: Store `B_0`'s White-perspective initial evaluation on the game summary (so `ply 0` renders accurately; `null` for 0-move games), and for each ply $k$ store post-move White-perspective evaluation (`eval_cp`, `eval_mate`, `eval_win_prob_white`), pre-move best move (`best_move_uci`, `best_move_san`), and the top MultiPV candidate lines from pre-move position $B_{k-1}$ (rank, first move in UCI & SAN, up to `8`-ply SAN continuation, and White-perspective evaluation).
- **FR-009 (Deterministic Win-Probability, Sharpness Gap & Capped CPL Formulas)**:
  - White win probability (`[0.0, 100.0]`) MUST be computed deterministically from White-perspective evaluation as:
    - Non-mate position: $\text{WinProb}_{\text{white}}(cp) = \frac{100}{1 + e^{-0.00368208 \cdot \text{clamp}(cp, -10000, 10000)}}$
    - Forced mate for White (`eval_mate > 0`) or delivered checkmate by White (`eval_mate == 0` with White mating): `100.0`
    - Forced mate for Black (`eval_mate < 0`) or delivered checkmate by Black (`eval_mate == 0` with Black mating): `0.0`
    - Automatic draw (`stalemate`, `insufficient material`, `fivefold repetition`, `75-move rule`): `50.0`
  - Mover win probability MUST be `WinProb_white` when mover is White and `100.0 - WinProb_white` when mover is Black.
  - Pre-move sharpness gap `pv1_pv2_win_prob_gap` MUST be `max(0.0, win_prob_mover(pv1) - win_prob_mover(pv2))` in `[0.0, 100.0]` when at least `2` MultiPV candidate lines exist for $B_{k-1}$, and `0.0` otherwise.
  - Pre-move forced-mate indicator `mover_had_forced_mate_before` MUST be `true` if (mover is White and `eval_mate_before > 0`) or (mover is Black and `eval_mate_before < 0`), and `false` otherwise.
  - Per-ply `win_prob_loss`: `0.0` if `played_uci == best_move_uci` or only 1 legal move existed in $B_{k-1}$; otherwise `max(0.0, win_prob_mover_before - win_prob_mover_after)`.
  - Per-ply capped centipawn loss (`cpl`): convert White-perspective evaluation to capped White centipawns in `[-1000, +1000]` by mapping forced mate (`eval_mate > 0` → `+1000`, `eval_mate < 0` → `-1000`), delivered checkmate (`eval_mate == 0` → `+1000` if `eval_win_prob_white == 100.0` else `-1000`), and clamping non-mate `eval_cp` to `[-1000, +1000]`; negate for Black's perspective; set `cpl = 0` if `played_uci == best_move_uci` or only 1 legal move existed in $B_{k-1}$; otherwise `max(0, mover_cp_before_capped - mover_cp_after_capped)`.
- **FR-010 (Deterministic Move Classification)**: Each ply MUST be assigned exactly one classification using the following strict, mutually exclusive precedence rules:
  1. `best`: `played_uci == best_move_uci`, OR only 1 legal move existed in $B_{k-1}$, OR `win_prob_loss < 2.0`.
  2. `good`: `2.0 <= win_prob_loss < 5.0`.
  3. `missed_opportunity`: `win_prob_loss >= 10.0` AND `win_prob_mover_after >= 40.0` AND `(win_prob_mover_after < 75.0 OR mover_had_forced_mate_before)` AND at least one of:
     - `mover_had_forced_mate_before`, OR
     - `win_prob_mover_before >= 75.0`, OR
     - (`pv1_pv2_win_prob_gap >= 15.0` AND `win_prob_mover_before >= 65.0`).
  4. `inaccuracy`: `5.0 <= win_prob_loss < 10.0`.
  5. `mistake`: `10.0 <= win_prob_loss < 20.0` (when not `missed_opportunity`).
  6. `blunder`: `win_prob_loss >= 20.0` (when not `missed_opportunity`).
- **FR-011 (Deterministic Monotonic Game Phase Segmentation)**: Each ply $k$ MUST be tagged with one monotonic phase (`opening`, `middlegame`, `endgame`) computed purely from static pre-move board $B_{k-1}$ using standard non-pawn, non-king material values (`N=3, B=3, R=5, Q=9`):
  - Enters `endgame` at the first ply where:
    - (a) neither side has a Queen AND total non-pawn material `<= 26`, OR
    - (b) total non-pawn material `<= 20`, OR
    - (c) **at least one side has a Queen**, AND every side that has a Queen has `0` rooks and at most `1` minor piece, AND total non-pawn material `<= 26`.
  - Otherwise enters `middlegame` at the first ply where:
    - (a) `ply_number >= 21` (after 10 full moves), OR
    - (b) total non-pawn material `<= 48`, OR
    - (c) `ply_number >= 11` AND at least `6` total non-king, non-pawn pieces currently occupy non-starting ranks (`White N/B/R/Q on ranks 2–8 + Black N/B/R/Q on ranks 1–7 >= 6`).
  - Otherwise `opening`.
  - **Monotonicity**: Once a game enters `middlegame`, no subsequent ply may revert to `opening`; once it enters `endgame`, all subsequent plies remain `endgame`.
- **FR-012 (Deterministic Critical-Moment Selection)**: Each ply $k$ MUST be assigned `is_critical = true` if and only if:
  - The position was not already hopelessly decided in the same direction both before and after the move (i.e., NOT `(win_prob_white_before >= 92.0 AND win_prob_white_after >= 92.0)` AND NOT `(win_prob_white_before <= 8.0 AND win_prob_white_after <= 8.0)`), AND
  - Either (a) `win_prob_loss >= 15.0` (major turning-point swing), OR (b) `pv1_pv2_win_prob_gap >= 20.0` AND `win_prob_mover_before >= 25.0` (sharp single-resource tactical/defensive decision).
- **FR-013 (Deterministic Time-Trouble Tagging)**: Each ply MUST be assigned `is_time_trouble` deterministically using Spec 001's `time_class`, `time_control`, `clock_remaining_sec`, and `time_spent_sec`:
  - If `time_class == "daily"` OR `clock_remaining_sec` is `null`: `is_time_trouble` MUST be `null`.
  - For live games (`bullet`, `blitz`, `rapid`) with non-null `clock_remaining_sec`, parse `base_sec` and `increment_sec` (defaulting to `0`) from `time_control` and compute the time-trouble threshold (only scaling by `base_sec` when `base_sec` is parsed and `> 0`):
    - `bullet`: `min(15.0, 0.20 * base_sec)` if `base_sec > 0`, else `15.0`
    - `blitz`: `min(30.0, 0.15 * base_sec)` if `base_sec > 0`, else `30.0`
    - `rapid`: `min(60.0, 0.10 * base_sec)` if `base_sec > 0`, else `60.0`
  - Compute the player's effective low-clock watermark for that ply: when `time_spent_sec` is non-null, `pre_move_clock_sec = max(0.0, clock_remaining_sec + time_spent_sec - increment_sec)` and `effective_clock_sec = min(clock_remaining_sec, pre_move_clock_sec, max(0.0, clock_remaining_sec - increment_sec))` (so low-clock moves are not masked by a post-move increment); when `time_spent_sec` is `null`, `effective_clock_sec = clock_remaining_sec`.
  - `is_time_trouble = (effective_clock_sec <= threshold_sec)`.
- **FR-014 (Persisted Game-Level Summary Metrics for Spec 003)**: Upon completing analysis of a game, the system MUST persist a canonical game-level analysis summary containing:
  - Provenance: `engine_name`, `analysis_depth`, `multipv_count`, `analyzed_at`, and `initial_eval_cp` / `initial_eval_mate` / `initial_eval_win_prob_white` for `ply 0` (`null` for 0-ply games).
  - Accuracy metrics derived from per-ply move accuracy $\text{MoveAccuracy}(k) = \text{clamp}_{[0, 100]}(103.1668 \cdot e^{-0.04354 \cdot \text{win\_prob\_loss}_k} - 3.1669)$ (with `0.0` loss equal to `100.0`):
    - `player_accuracy` (linked player's overall mean move accuracy; `null` if the linked player played `0` plies)
    - `opponent_accuracy` (opponent's overall mean move accuracy; `null` if the opponent played `0` plies)
    - `opening_accuracy`, `middlegame_accuracy`, `endgame_accuracy` (linked player's mean move accuracy within each phase; `null` if the linked player played `0` plies in that phase)
  - `player_acpl` (mean capped centipawn loss over linked player's plies; `null` if the linked player played `0` plies)
  - Linked player's classification counts: `best_count`, `good_count`, `inaccuracy_count`, `mistake_count`, `blunder_count`, `missed_opportunity_count`
  - Linked player's `critical_moments_count` and `time_trouble_moves_count` (`null` for Daily or games with zero clocked linked-player plies)
  - Linked player's advantage/deficit extremes across post-move positions $B_1 \dots B_P$ (`null` for 0-ply games): `peak_win_prob`, `worst_win_prob`, `peak_advantage_cp`, and `worst_deficit_cp` (using the same `[-1000, +1000]` capped centipawn mapping from `FR-009`, where forced mate or delivered checkmate maps to `+1000` for the linked player and `-1000` for the opponent).

#### Board-First Studio UI Integration & Compliance

- **FR-015 (Main-Line Move-by-Move Replay)**: Within the Hero Chess Study Stage, users MUST be able to replay any game's main line from `ply 0` (starting position / `initial_fen`) through `ply N` (final position):
  - Click any move cell in the two-column scoresheet to jump directly to that ply.
  - Press `←` (previous ply), `→` (next ply), `Home` (start / `ply 0`), and `End` (final ply) ONLY when the board stage is actively visible (not hidden behind the mobile `< 900px` list view) and focus is not inside an editable input, textarea, select, open dialog/modal, or open popover.
  - Use quiet replay controls (`|<`, `<`, `>`, `>|`) below the scoresheet, disabled cleanly at `ply 0` and `ply N`.
  - Stepping MUST synchronize the isolated read-only chessboard position, last-move highlight (cleared at `ply 0`), both players' displayed remaining clocks as of the selected ply (most recent clock recorded up to that ply for each side, or `—` when absent), active move highlight (auto-scrolled into view), and scoresheet header position indicator.
  - When the currently viewed game finishes background/on-demand analysis and refreshes its detail payload, the stage MUST preserve the user's current `selectedPly` rather than snapping back to `ply N`.
- **FR-016 (Slim Warm Study Room Evaluation Bar)**: Beside the hero chessboard, the stage MUST display a slim vertical evaluation bar aligned to the board height and oriented to `player_color` (alabaster tone for White advantage, deep obsidian tone for Black advantage, hairline border, zero neon or gradients):
  - When the selected game is `analyzed` and the selected ply has a non-null evaluation (including `ply 0`), the bar fill MUST reflect `eval_win_prob_white` with a concise signed White-perspective tabular evaluation readout (`+1.4`, `-0.8`, `0.0`, `+M3` / `-M3` for forced mate, and `#` whenever `eval_mate == 0` for delivered checkmate).
  - When the selected game is not yet analyzed (`pending`, `queued`, `running`, `failed`) OR is an `analyzed` zero-move game whose initial evaluation is `null`, the bar MUST remain in a calm unanalyzed/neutral visual state without fabricating a `0.0` evaluation.
- **FR-017 (Restrained Move Annotations, Best-Move Hint & Stage Analysis Controls)**:
  - On analyzed games, the two-column scoresheet MUST display restrained, IP-clean classification indicators for `inaccuracy`, `mistake`, `blunder`, and `missed_opportunity` (using classical algebraic markers and Warm Study Room semantic inks — zero copied Chess.com glyphs, circular badge icons, or trademarked labels such as `"Game Review"` or `"Brilliant"`), with critical moments marked ultra-restrainedly (e.g., a subtle hairline or muted dot, never stacked badges).
  - When an analyzed game is positioned on a ply classified as `inaccuracy`, `mistake`, `blunder`, or `missed_opportunity`, the stage MUST display a concise best-move hint showing the classification label and the engine's recommended continuation from stored MultiPV #1.
  - The stage MUST display a compact per-game accuracy summary when `analyzed`, a quiet on-demand **Analyze** (or **Retry analysis**) action when `pending` or `failed`, and live non-blocking status (`Queued` / `Analyzing…`) when `queued` or `running` that refreshes automatically upon completion while preserving `selectedPly`.
- **FR-018 (Workspace Popover Analysis Controls & Brand Discipline)**: The Top Studio Bar's Account/Workspace popover MUST house quiet analysis progress (`Analyzed X of Y`, plus active/queued/paused state), a **Pause** / **Resume** background analysis toggle, and opt-in batch triggers (**Analyze latest 50** and **Analyze all remaining**). Main-canvas chrome MUST remain uncluttered in strict accordance with `docs/BRAND.md` and `ADR-010`: zero permanent analysis status banners on the canvas, zero monospace fonts, zero developer jargon, and zero unfinished placeholder tabs/controls.

### Non-Functional Requirements

- **NFR-001 (API Responsiveness Under Load)**: Background Stockfish analysis runs in an isolated worker process with bounded thread/memory limits so interactive web requests (browsing, filtering, loading game details, stepping moves, triggering sync) remain responsive while batch analysis is active.
- **NFR-002 (Strict Determinism & Reproducibility)**: All post-engine domain calculations (win-probability conversion, sharpness gap, capped CPL, move classification, monotonic game phase transitions, critical-moment flags, time-trouble tags, and game-level summary aggregations) MUST be 100% deterministic pure functions verifiable via automated unit tests without live network access. Fixed-depth searches with `Threads = 1` guarantee bit-for-bit reproducible engine scores, while `Threads = 2` is the default for responsive local throughput.
- **NFR-003 (Responsive Craft & Accessibility)**: All new UI elements (slim evaluation bar, replay controls, clickable scoresheet moves, best-move hint strip, on-demand Analyze control, and Account popover analysis controls) MUST uphold `docs/BRAND.md` (brand proportional typography with tabular numerals, zero monospace fonts, Warm Study Room palette, WCAG AA contrast), provide full keyboard accessibility and screen-reader labels, and render with zero horizontal overflow at desktop (`1280px+`), tablet (`768px`), and mobile (`375px`).
- **NFR-004 (IP Hygiene & 12-Factor Portability)**: Zero Chess.com proprietary move glyphs, color motifs, or trademarked terms (`"Game Review"`) may appear anywhere. All worker and engine tuning parameters MUST remain 12-factor environment-configured for seamless local-to-cloud portability.

### Key Entities *(include if feature involves data)*

- **AnalysisJob**: `user_id`-scoped relational job queue entry representing a single game analysis request (`id`, `user_id` cascading FK, `game_id` cascading FK, `priority` [normal `0` vs. high `10`], `status` [`queued`, `running`, `completed`, `failed`], `attempts`, `max_attempts`, `locked_at` / heartbeat timestamp, `started_at`, `finished_at`, `error_message`, `created_at`). Cascades cleanly on `Game` or `User` deletion and enforces at most one active (`queued` or `running`) job per `game_id`.
- **AnalysisSettings**: `user_id`-scoped persistent control record storing the user's background analysis pause state (`background_paused: bool`, `updated_at`) so Pause/Resume survives restarts cleanly.
- **GameAnalysisSummary**: `game_id`-owned (1:1 cascading child of `Game`) persisted summary record storing engine provenance (`engine_name`, `analysis_depth`, `multipv_count`, `analyzed_at`), `ply 0` initial evaluation (`initial_eval_cp`, `initial_eval_mate`, `initial_eval_win_prob_white`), overall and per-phase accuracy metrics (`player_accuracy`, `opponent_accuracy`, `opening_accuracy`, `middlegame_accuracy`, `endgame_accuracy`), `player_acpl`, linked-player classification counts (`best_count`, `good_count`, `inaccuracy_count`, `mistake_count`, `blunder_count`, `missed_opportunity_count`), `critical_moments_count`, `time_trouble_moves_count`, and linked-player extremes (`peak_win_prob`, `worst_win_prob`, `peak_advantage_cp`, `worst_deficit_cp`).
- **GamePly (Enriched from Spec 001)**: Extends the existing per-ply canonical entity with deterministic analysis fields (`eval_cp`, `eval_mate` [including `0` for delivered checkmate], `eval_win_prob_white`, `win_prob_loss`, `cpl`, `best_move_uci`, `best_move_san`, `top_pvs` ordered candidate lines bounded to 8 plies per line, `phase`, `classification`, `is_critical`, `is_time_trouble`), all nullable until the parent game is analyzed.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: After an initial sync importing 30+ standard games, the system automatically enqueues exactly the configured auto-analysis cap (default `20`, newest-first), processes them cleanly in the background without degrading interactive browsing/filtering responsiveness (game list and detail views continue responding in under 1 second during active analysis), and completes analysis of a typical 40-move (80-ply) game in under 35 seconds under default laptop-safe settings (`2` threads, depth `14`).
- **SC-002**: 100% of deterministic domain test cases — covering White-perspective sign conversion, delivered checkmate (`eval_mate = 0`) and exact 5 automatic terminal states, cumulative move-history repetition recognition, win-probability logistic curve and sharpness gap, all 6 move classification rules (including tightened `missed_opportunity` vs. `blunder`, single legal move, and played-best-move horizon-noise guard), monotonic phase transitions across queenless middlegames and pawn promotions, critical-moment turning points, Bullet/Blitz/Rapid/Daily/clockless/zero-base time-trouble tagging, game-level accuracy/ACPL/extremes aggregation (including 1-ply games), custom `initial_fen` games, and zero-move games — produce exact expected outputs with zero nondeterminism.
- **SC-003**: Triggering an explicit on-demand **Analyze** on a `pending` game while a 20+ game background batch is queued (or while background analysis is paused) preempts normal background jobs and starts analyzing the requested game as the very next job picked up by the worker.
- **SC-004**: Simulating a worker termination mid-analysis recovers the stale `running` job automatically after lease expiration (synchronizing both job and game status back to `queued`) and completes analysis cleanly on retry with zero stuck games and zero duplicate ply or summary rows; forced re-analysis of an already-analyzed game produces idempotent records, and unlinking an account mid-analysis aborts cleanly without crashing the worker.
- **SC-005**: Users can step smoothly through 100% of plies (`ply 0` through final move) via scoresheet clicks, `←`/`→`/`Home`/`End` keys (safely guarded against inputs, dialogs, popovers, and hidden mobile list views), and `|< < > >|` buttons with immediate synchronization of the chessboard position, last-move highlight, remaining clocks, slim evaluation bar (with signed `+M`/`-M`/`#` readouts), active move highlight, and best-move hint on error plies — preserving `selectedPly` across live analysis completion — verified end-to-end across desktop (`1280px+`), tablet (`768px`), and mobile (`375px`) viewports with zero horizontal overflow, zero runtime errors, zero monospace fonts, and strict Chess.com IP hygiene.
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
- **Default Evaluation Budget**: Default Stockfish settings (`2` threads, `128` MB hash, depth `14`, MultiPV `3`, `8000` ms per-position hang-protection timeout) balance strong ~2900–3000+ tactical accuracy for ~1500 Elo games with deterministic depth termination and snappy laptop throughput (~8–20s per typical game), and every parameter is tunable via environment variables (including `Threads = 1` for bit-for-bit reproducible searches).
- **Pause Behavior for On-Demand Analysis**: Pausing background analysis halts automatic and batch jobs (`priority <= 0`) while still permitting an explicit single-game **Analyze** click (`priority > 0`) to execute that one requested game immediately on demand before the worker returns to paused idle.
- **Default Replay Landing Ply**: Selecting a game opens on the final position (`ply N`, preserving Spec 001 continuity so the game's conclusion is immediately visible) with instant one-click or keyboard navigation (`|<`, `Home`, `←`, or clicking move 1) to step from `ply 0`.
- **Incremental Auto-Analysis Cap**: Both initial syncs and incremental re-syncs bound automatic enqueueing by the same configurable cap (`default 20`, newest-first), guaranteeing instant readiness for routine sessions while preventing sudden CPU spikes if a player syncs after months away.
