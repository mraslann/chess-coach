# Chess Coach — Development Roadmap

Each roadmap item corresponds to one Spec Kit feature directory (`specs/NNN-<short-name>/`) owned by a dedicated Spec Session and gated by the Judge + User before implementation and before merge.

---

## Phase 1: Core Personal Workbench & Trend Wedge (v1)

### Spec 001 — Project Foundation & Chess.com Ingestion
- **Status:** Complete (Merged — `bb69468`)
- **Scope:** Docker Compose setup (Postgres 16 + FastAPI + native Stockfish 17.1 + Vite/React), Alembic migrations, canonical `user_id`-scoped game/ply schema, respectful Chess.com PubAPI incremental sync (`User-Agent`, closed-month skip, `ETag`/`Last-Modified`, deterministic clock/termination parsing, deduplication), and the ChessCoach Board-First Studio workspace (Sightline Knight brand mark, 52px Top Studio Bar, collapsible 2-line Game Rail with local-date filtering, Hero `chessground` final-position board + two-column scoresheet, and on-demand Account/Filter popovers).
- **Exit Criteria:** User enters their Chess.com username, syncs their game history reliably without rate-limit errors, re-syncing fetches only new games, and games appear cleanly in the Board-First Studio workspace.

### Spec 002 — Deterministic Stockfish Analysis Pipeline & Move-by-Move Replay
- **Status:** Complete (Merged — `41d9ebd`)
- **Scope:** Dedicated PostgreSQL-backed (`SKIP LOCKED`) background Stockfish worker (`worker` service), pluggable local UCI engine interface (`ADR-011`), configurable depth slider (`10–24`, default `14`), gentle recent-20 auto-queue + priority preemption + persistent Pause/Resume & opt-in batch triggers in Account popover, 100% deterministic per-ply MultiPV evaluations, win-probability drops, 6-rule move classification, monotonic phase segmentation, critical-moment flags, time-trouble tagging, persisted game summaries, and main-line move-by-move replay (`ply 0..N`) with slim Warm Study Room evaluation bar and best-move hints.
- **Exit Criteria:** Imported games analyze cleanly in the background with user-controlled depth and pause/resume, 90 automated tests (including real Stockfish 17.1 UCI integration) pass, and users can step through every move with synchronized board, clocks, eval bar, and annotations.

### Spec 003 — Player Overview & Overall vs. Recent Trends (The Wedge)
- **Status:** Complete (Merged — `0d9ede8`)
- **Scope:** The primary landing experience: two-tab (`Overview` | `Games`) Top Studio Bar, dual-layer Archive-Wide + Engine-Backed longitudinal analytics comparing strictly disjoint **Recent** vs. **Prior Baseline** windows (`Last 30/50 games`, `Last 30/90 days`) sliced by Time Control, Color, and Rated Scope. Includes single-pool Rating Trajectory with `By color | By speed` score splits, two-pass canonical Opening Family consolidation (`opening_family_key`) with stacked W/D/L bars, Termination Profile, Phase Accuracy bars with prior-baseline ticks, Move Error profile, Winning-Position Conversion, Defensive Resilience, live-clock Time-Trouble rollups, strict sample-size/confidence guards, deterministic ranked `Notable shifts` (`KeySignal` contract), honest partial-coverage UX with one-click `Analyze latest 50`, and 100% count-parity one-click drill-downs into the Board-First Studio.
- **Exit Criteria:** User immediately sees *where* their recent ~1500 play is improving or slipping compared to their baseline, with zero misleading low-N claims, `< 1.0s` performance at 5,000+ analyzed games, 121 passing tests, and direct links to the exact games behind every insight.

### Spec 004 — Interactive Game Workbench
- **Status:** Complete (Merged — `ccd67e6`)
- **Scope:** Interactive drag-and-drop & click-to-move "what-if" exploration on the encapsulated Lichess `chessground` Hero board (`ADR-006`) with smooth reduced-motion-safe piece & EvalBar animations, inline `Q`/`R`/`B`/`N` pawn promotion picker, session-scoped nested variation trees with one-click `"Better:"` & MultiPV line previews, dedicated thread-safe local Stockfish 17.1 interactive position evaluator (`POST /api/analysis/evaluate-position`, full move-stack repetition/50-move history, zero-subprocess terminal fast path, hang watchdog), toggleable Warm Study Room brass best-move arrow, synchronized Flip Board (`F`), interactive Evaluation & Clock Usage SVG charts, Critical-Moment Stepper (`[`/`]`), Per-Game Phase Breakdown, and 8-rule deterministic Overview-to-Move turning-point deep links.
- **Exit Criteria:** Fast, responsive, keyboard-navigable game replay and "what-if" move exploration backed by server-side Stockfish evaluation, 129 backend + 22 frontend tests passing, verified visually across desktop/tablet/mobile with Playwright.

### Spec 005 — Provider-Agnostic AI Coach (Game-by-Game + Trends) & Model Evaluation Harness
- **Status:** Planned (Next)
- **Scope:**
  - Unified 2-adapter LLM layer (**Google Gemini API** via `google-genai` + **OpenAI-compatible** supporting Groq, OpenRouter, Hugging Face Inference Router, Ollama, and OpenAI; zero-key graceful baseline) + 5 deterministic read-only chess tools (`evaluate_position`, `analyze_candidate_line`, `get_game_context`, `query_player_patterns`, `lookup_opening_or_tablebase` backed by bundled CC0 Lichess opening book + Syzygy endgame tablebase with local Stockfish fallback).
  - Repeatable 25–30 case coaching benchmark harness comparing candidate models (e.g., Gemini Flash / Pro / Groq / OpenRouter) on real ~1500 games across openings, middlegames, endgames, clock usage, and trends.
  - **Balanced Game-by-Game LLM Coaching (Mobile-First):** Opening, middlegame, and dedicated endgame coaching (deterministic endgame type classification + tablebase truth), "justified vs. wasted think" clock analysis, critical-moment explanations, and interactive Q&A on any move or variation inside the Spec 004 workbench.
  - **Trend-Level & Repertoire Coaching:** Prioritized coaching across Endgames, Middlegames, Time Management, and 4-mode Opening recommendations (Double Down, Revise & Counter playing/facing, Hidden Gems, and Style-Matched New Openings with book starter lines clickable onto the board) with direct links to supporting games.
- **Exit Criteria:** Benchmark report compares candidate models on accuracy, zero-hallucination hard gates, latency, and cost; both game-by-game AI coaching and trend-level coaching work cleanly on desktop and mobile (`375px`) when configured and degrade gracefully when absent.

---

## Phase 2: Adaptive Training & Platform Expansion

### Spec 006 — Mistake-Replay Drills & Verified Improvement Loop
- **Status:** Future
- **Scope:** Spaced-repetition exercises generated directly from recurring weakness positions identified in Spec 003, interactive play-out drills against Stockfish, and longitudinal tracking measuring whether those error patterns actually decline in subsequent live Chess.com games.

### Spec 007 — Lichess Ingestion Adapter & Multi-Account Support
- **Status:** Future
- **Scope:** Lichess NDJSON streaming sync (`clocks`, `evals`, `opening`), unified cross-platform player overview, and OAuth/token settings.

### Spec 008 — Cloud Deployment Packaging & Mobile PWA
- **Status:** Future
- **Scope:** Production Dockerfiles, free-tier cloud deployment templates (e.g., Cloudflare Pages/Vercel frontend + Neon/Supabase Postgres + container host for FastAPI/Stockfish), installable mobile PWA manifest/icons ("Add to Home Screen" phone experience), and multi-user authentication for public release.
