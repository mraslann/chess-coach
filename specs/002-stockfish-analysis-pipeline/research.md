# Research & Architectural Design Decisions: Spec 002

**Feature**: Deterministic Stockfish Analysis Pipeline & Move-by-Move Replay  
**Date**: 2026-12-03  
**Spec**: [spec.md](./spec.md)

## 1. PostgreSQL-Backed Job Queue (`SKIP LOCKED`) Without Redis/Celery

- **Decision**: Implement the background analysis queue directly in PostgreSQL using `AnalysisJob` rows claimed via `SELECT ... FOR UPDATE SKIP LOCKED` inside a dedicated `worker` container (`python -m app.worker`), backed by a partial unique index enforcing single-flight (`status IN ('queued', 'running')`) per `game_id`.
- **Rationale**: Strictly honors `ADR-004` (Modular Monolith Discipline — zero Redis/Celery operational overhead), matches Spec 001's `SyncRun` partial-unique-index pattern, and gives transactional consistency between `AnalysisJob` and `Game.analysis_status`. On SQLite (used in fast unit tests), SQLAlchemy's `.with_for_update(skip_locked=True)` is safely ignored by the dialect while preserving identical query semantics.
- **Alternatives Considered**:
  - *Redis + Celery / RQ*: Rejected by `ADR-004` and Constitution Principle IV as unnecessary infrastructure complexity for a local-first single-worker deployment.
  - *FastAPI in-process `BackgroundTasks`*: Rejected because Stockfish is CPU-bound and long-running; isolating it in a separate `worker` process protects API latency and allows clean independent restarts and CPU/memory budgeting.

## 2. Pluggable Local UCI Engine Boundary & Cumulative Move History (`ADR-011`)

- **Decision**: Introduce an `EngineAnalyzer` protocol and a concrete `UCIEngineAnalyzer` in `backend/app/engine/uci_analyzer.py` wrapping `python-chess` `SimpleEngine.popen_uci()`. Always pass a `chess.Board` initialized from `initial_fen` (or standard start) with the full cumulative `move_stack` pushed sequentially so `python-chess` sends `position [startpos|fen <root>] moves <u1> ... <uk>` to Stockfish.
- **Rationale**:
  - Passing cumulative move history enables Stockfish to detect threefold repetitions and perpetual checks accurately (which isolated FEN evaluation loses).
  - Keeping a persistent Stockfish subprocess across positions in the worker eliminates repeated process-launch overhead while respecting `Threads` and `Hash` UCI options.
  - Isolating UCI behind `EngineAnalyzer` allows swapping Stockfish 17.1 for any local UCI engine via `STOCKFISH_PATH` and makes deterministic unit tests fast and isolated via fake analyzers.
- **Alternatives Considered**:
  - *Cloud Stockfish API / Browser WASM*: Explicitly rejected by `ADR-005` and `ADR-011`.
  - *Isolated FEN evaluation*: Rejected during Gate 1 Adversarial Review (`B2`) because it mis-evaluates threefold repetition draws.

## 3. Depth Presets (`Standard` D14 vs. `Deep` D20) & Deterministic Termination

- **Decision**: Configure two local depth presets via 12-factor environment variables:
  - `Standard`: `STOCKFISH_STANDARD_DEPTH=14`, `STOCKFISH_STANDARD_TIMEOUT_MS=8000`
  - `Deep`: `STOCKFISH_DEEP_DEPTH=20`, `STOCKFISH_DEEP_TIMEOUT_MS=20000`
  Pass `chess.engine.Limit(depth=target_depth, time=timeout_sec)` so normal positions always terminate deterministically by `depth`, with `time` acting purely as a hang-protection ceiling. Default `STOCKFISH_THREADS=2` for responsive laptop throughput, while `STOCKFISH_THREADS=1` guarantees bit-for-bit reproducible fixed-depth searches.
- **Rationale**: A tight wall-clock cap (e.g., 1500ms) cuts off MultiPV-3 searches prematurely under laptop load and injects noise across adjacent plies. Depth 14 at 2 threads analyzes a typical 40-move game in ~8–20 seconds while delivering ~2900–3000+ Elo tactical accuracy; Depth 20 gives serious games and complex endgames deeper horizon verification on demand.
- **Alternatives Considered**:
  - *Single fixed depth or nodes-only limit*: Less ergonomic for users who want fast quiet auto-analysis on 20 games plus deeper on-demand inspection of key games.

## 4. Database Session Discipline & Concurrent Account Unlink Safety

- **Decision**: Never hold a SQLAlchemy session open during Stockfish UCI searches or worker sleep intervals. Use three short-lived transactional phases per job:
  1. **Claim**: Short transaction recovers stale leases, claims the next eligible job, increments `attempts`, sets `status='running'`, `locked_at=now`, `game.analysis_status='running'`, extracts an immutable in-memory game snapshot, and closes the session.
  2. **Compute**: Run Stockfish evaluation and pure deterministic scoring strictly in memory with zero DB connections held (issuing a tiny heartbeat transaction every 15 plies to refresh `locked_at` during long/Deep games).
  3. **Commit**: Single atomic transaction re-fetches `Game` and `AnalysisJob`; if either no longer exists (e.g., concurrent account unlink cascaded deletion), abort cleanly without error or retry. Otherwise write all `GamePly` analysis columns, upsert `GameAnalysisSummary`, mark `Game.analysis_status='analyzed'` and `AnalysisJob.status='completed'`.
- **Rationale**: Eliminates connection-pool exhaustion, avoids long-held PostgreSQL row locks, and cleanly eliminates race conditions if the user unlinks their Chess.com account mid-analysis.

## 5. Open-Source Win-Probability & Move Accuracy Formulas (Strict IP Hygiene)

- **Decision**: Use the published open-source Lichess logistic win-probability curve (`WinProb_white(cp) = 100 / (1 + exp(-0.00368208 * clamp(cp, -10000, 10000)))`) and move accuracy curve (`clamp(103.1668 * exp(-0.04354 * win_prob_loss) - 3.1669, 0, 100)`), paired with classical public-domain algebraic markers (`?!`, `?`, `??`) and a restrained Warm Study Room brass diamond (`◇`) for `missed_opportunity`.
- **Rationale**: Completely transparent, mathematically calibrated to real chess winning chances, 100% pure/deterministic, and strictly compliant with Constitution Principle VII (zero Chess.com proprietary glyphs, colors, or terms like `"Game Review"` / `"Brilliant"`).
