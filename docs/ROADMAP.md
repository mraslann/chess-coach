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
- **Status:** Complete (Merged — `9380991`)
- **Scope:**
  - Unified 2-adapter LLM layer (**Google Gemini API** via `google-genai`, defaulting to `gemini-3.5-flash`, + **OpenAI-compatible** supporting Groq, OpenRouter, Hugging Face Inference Router, Ollama, and OpenAI; zero-key graceful baseline) + 5 deterministic read-only chess tools (`evaluate_position`, `analyze_candidate_line`, `get_game_context`, `query_player_patterns`, `lookup_opening_or_tablebase` backed by bundled CC0 Lichess opening book + optional `<=2.5s` 7-piece Syzygy endgame tablebase with local Stockfish fallback) + pre-delivery legality/index/drill-down verifier.
  - Repeatable 29-scenario ~1500 coaching evaluation harness (`backend/app/coaching/evals/`) with 4 automated hard pass/fail gates (evaluated on raw pre-strip output) + 4/4 offline fault-injection self-tests comparing candidate models across openings, middlegames, endgames, clock usage, and trends.
  - **Balanced Game-by-Game LLM Coaching (Mobile-First):** Quiet `Moves | Coach` tablist in the Spec 004 workbench (`Review` + persistent `Ask coach` threads), deterministic endgame classification (6 categories + monotonic final endgame), 5-category clock think-quality diagnostics, reload-safe clickable variations, and mobile `375px` ergonomics.
  - **Trend-Level & Repertoire Coaching:** Prioritized coaching across Endgames, Middlegames, Time Management, and 4-mode Opening recommendations (Revise & Counter playing/facing, Double Down, Hidden Gems, and Style-Matched New Openings with book starter lines playable in a `<ChessBoard />` preview modal) with locked snapshot drill-down parity.
- **Exit Criteria:** 152 backend + 26 frontend tests passing, 29-scenario offline harness + 4/4 negative fault-injection checks passing, live `gemini-3.5-flash` smoke evaluation passing 100% of hard gates, reversible migration `0004_ai_coach_persistence`, and Playwright desktop/tablet/mobile verification clean.

---

## Phase 2: Adaptive Training & Platform Expansion

### Spec 006 — Recurring Strategic Leaks, Endgame Playbook & Tilt Analytics
- **Status:** Complete (Merged — `2db405a`)
- **Scope:** Deterministic `python-chess` + Stockfish pattern-mining and coaching across analyzed games (strictly recurrence-guarded with exact `n` and confidence thresholds so one-offs are never flagged as habits):
  - **Recurring "Looks Equal to the Naked Eye" Strategic Leaks & Trade Discipline:** Surrendering the bishop pair for a knight on an open board, weakening a castled king with shield pawn pushes, bad trade discipline (trading down when behind, avoiding simplification when ahead, unfavorable endgame transitions), and delayed development/castling, gated to `>= 3` distinct games.
  - **Tactical Blunder-Check Separation (*Checks, Captures, Threats*):** Distinguishing 1-move opponent-threat oversights (hung piece, fork, back-rank) from quiet positional leaks and deeper calculation errors via `net_opp_gain` SEE accounting.
  - **Endgame Playbook by Endgame Type:** Accuracy, winning conversion, and defensive save breakdown across Rook, Pawn, Minor-piece, Rook + Minor, and Queen endgames with expandable ~1500 golden rules, pitfalls, and slipped-winning game drill-downs.
  - **Tilt & Session Fatigue Detection:** True live inter-game session grouping (`<= 30 min` break between `played_at` and next `started_at`, excluding `daily`) measuring score, rating net change, and accuracy after 2+ consecutive losses and deep into sessions (`game 6+`), sample-guarded (`n >= 10`) with drill-downs.
  - **Overview `Habits` Sub-Tab & Coach Integration:** Calm 5th Overview lens (`Summary | Openings | Performance | Habits | Coach`), move-level drill-down landing, reversible migration `0005_strategic_leaks_tilt` with zero-Stockfish backfill, and `query_player_patterns` Coach enrichment.
- **Exit Criteria:** 176 backend + 33 frontend tests passing, live Postgres 16 `0004 → 0005 → 0004 → 0005` + `ON DELETE CASCADE` + zero-Stockfish backfill verified, independent Gate 2 review APPROVED, and Playwright desktop/mobile/drilldown visual QA clean.

### Spec 007 — Interactive Phase Study Guides, Visual Animations & Rating-Adaptive Coaching
- **Status:** Complete (Merged — `d7b1dd1`)
- **Scope:** Board-first interactive Study Guides across all three phases with auto-calibrated rating bands (`400 → 2000+`), zero-Stockfish checkmate/tactical pattern tagging, and visual board storytelling:
  - **Rating-Adaptive Calibration (`400 → 2000+`):** Auto-detects `Beginner (<900)`, `Improver (900–1399)`, `Club (1400–1799)`, or `Advanced (1800+)` from recent rated games with optional manual level override (`AnalysisSettings.coaching_level`), dynamically calibrating all 5 AI Coach prompts and Study Guide ordering.
  - **34 Multi-Response Opening Study Guides + Bounded Fallback:** Every opening includes Goal, Pawn structure & breaks, Ideal piece squares, 4-band Level focus, Pitfall, and 3–4 realistic opponent replies (`121` `python-chess`-validated lines), plus non-catalog fallback using lines from the player's own games — reachable from `Overview → Openings`, `Games` header, `Coach`, and the new `Study` tab.
  - **18 Interactive Checkmates/Tactics, Middlegame & Endgame Playbooks (`53` Scenarios):** Covers checkmate patterns, tactical motifs, 5-factor position evaluation, strategic leaks, Basic Checkmates (K+Q, K+R, Ladder), and all 5 practical endgame families with 100% count-parity single-filter `"Review N games"` drill-downs.
  - **Animated Visual Walkthroughs & Plain-English Captions:** Play / Pause / Replay controls (`Normal` / `Slow` pace), multi-color board arrows & rings (`Plan`, `Active / safe`, `Threat / target`), plain-English per-move narration requiring zero algebraic notation fluency, local Stockfish free-move `"what if?"` exploration, and dedicated Study Coach Q&A (`POST /api/coach/study/ask`).
  - **Zero-Stockfish Checkmate & Tactical Breakdown (`0007_study_guides_tactics`, `PATTERNS_VERSION = 3`):** Tags `missed_or_allowed_mate`, `back_rank_weakness`, `hung_piece`, and `fork_or_double_attack` across analyzed games in `Overview → Habits` with direct drill-downs and `Study guide` launchers.
- **Exit Criteria:** 201 backend + 36 frontend tests passing, live Postgres 16 `0004 → 0007` & `0006 → 0007 → 0006 → 0007` + `VARCHAR(64)` + `ON DELETE CASCADE` verified, independent Gate 2 review APPROVED (7/7 Constitution Principles), and desktop/mobile (`375px`) Playwright QA clean.

### Spec 008 — Mistake-Replay Drills, "Quiz Me" Study & Verified Improvement Loop
- **Status:** Complete (Merged — `09a724a`)
- **Scope:** Zero-key local interactive training loop grounded in Stockfish and the user's own analyzed archive:
  - **4th Top Studio Bar Tab (`Train`) + Deep Links:** Dedicated `Overview | Games | Study | Train` navigation (`?tab=train&category=...&theme=...`), `?tab=games&game=<id>&ply=<N>` exact-ply return links, and 1-click `"Practice drills"` launchers from `Overview → Habits` and `Study` guides.
  - **Zero-Spoiler "Quiz Me" Mode in `Games`:** Hides `<EvalBar />`, engine arrows, move badges, charts, future moves, and `FloatingCoachDrawer` game spoilers while stepping through a game's serious mistakes (`>= 10%` win-chance drop). Grades with fair local Stockfish tolerance (`<= 4.0%` solved, `4.0–8.0%` playable with retry or accept, `> 8.0%` missed + forced mate-in-1/2 guards) and visual threat/plan arrows on reveal.
  - **Adaptive Spaced-Repetition Mistake Drills (`0008_mistake_drills_loop`):** Zero-Stockfish bounded incremental harvesting (live hook in `commit_game_analysis` + `SAVEPOINT`-safe queue batching, provenance-preserving deduplication, `theme_tags` `VARCHAR(512)` multi-theme indexing), single-move and 2-move forced tactical drills, SM-2 intervals (`1d → 3d → 7d → 14d → 30d..90d`), Hint ladder, and drill-anchored `FloatingCoachDrawer` Q&A.
  - **Optional "Play It Out vs. Engine" Sparring:** Stateless, thread-safe 8–10 move local Stockfish sparring calibrated to the active coaching band (`Match my level | Full strength`) with honest `Converted` / `Held` / `Slipped` outcomes.
  - **Verified Improvement Loop & Coach Enrichment:** Disjoint pre-drill vs. post-drill live Chess.com outcome tracking across every theme tag (denominator-first 100-game baseline cap, strict `n_before >= 10` & `n_after >= 10` gate, `±2.0%` deadband, `Early` vs. `Verified improvement`, 1-click drill-downs, and compact `training` summary inside `query_player_patterns`).
- **Exit Criteria:** `221` backend + `44` frontend tests passing, live Postgres 16 `0007 → 0008 → 0007 → 0008` + `ON DELETE CASCADE` verified, independent Gate 2 review APPROVED (7/7 Constitution Principles), and desktop + `375px` mobile Playwright visual QA clean.

### Spec 009 — Lichess Ingestion Adapter & Multi-Account Support
- **Status:** Planned (Next)
- **Scope:** Lichess NDJSON streaming sync (`clocks`, `evals`, `opening`), unified cross-platform player overview, and OAuth/token settings.

### Spec 010 — Cloud Deployment Packaging, Personal Auth & Mobile PWA
- **Status:** Complete (Merged — `adb7331`)
- **Scope:** Zero-dependency, multi-arch (`arm64` + `amd64`) production cloud packaging, personal authentication, 1-command archive migration, and installable Mobile PWA:
  - **Production Multi-Arch Docker & Caddy Auto-HTTPS (`docker-compose.prod.yml`, `deploy/Caddyfile`, `.env.prod.example`, `frontend/Dockerfile.prod`, `backend/Dockerfile`):** Non-root `chesscoach` backend container (`CMD ["/app/entrypoint.sh"]`, native Debian Stockfish for ARM64 & AMD64), internal-only `db`/`backend`/`worker` with log rotation and pure-Python worker healthcheck, static Vite bundle + `/api/*` reverse proxy behind Caddy 2 with automatic Let's Encrypt HTTPS, Cloudflare Tunnel `trusted_proxies` support, and tunable low-RAM Stockfish presets.
  - **Personal Auth Now, Public-Ready Later (`AUTH_MODE=local | password`):** Zero-login local dev preserved; cloud `password` mode enforces fail-closed startup in `create_app()`, stdlib `scrypt` (`$`-free `.env`-safe format + `python -m app.auth_cli`), stateless HMAC-SHA256 `HttpOnly`/`SameSite=Lax`/`Secure` 30-day cookies with automatic cross-device revocation on password/secret rotation, Origin/CSRF defense, bounded per-IP login lockout, dual-layer middleware + `get_current_user` across all private routes, and TTL-cached minimal `/api/health`.
  - **Installable Mobile PWA:** `manifest.webmanifest`, deterministic Sightline Knight PNG icons (`192`, `512`, maskable, opaque `180` Apple touch icon), `#121110` standalone safe-area styling, Warm Study Room `<SignInView />` + `<AuthGate>` preserving deep links, and a minimal production-only `sw.js` that strictly bypasses `/api/*` and serves `offline.html`.
  - **1-Command Backup/Restore & Cloud Playbook (`scripts/backup-db.sh`, `scripts/restore-db.sh`, `docs/DEPLOY.md`):** Compressed `0600` `.dump` + `.sha256` checksum, safe non-empty DB guard (`--force`), fresh-DB restore support, and copy-pasteable guides for Oracle Cloud Always Free ARM64 (`$0`), AWS/Azure/GCP/Hetzner, Cloudflare Tunnel, and iOS/Android PWA install.
- **Exit Criteria:** `244` backend + `53` frontend tests passing, Caddyfile validated in both HTTP and auto-HTTPS/tunnel modes, live isolated production Compose smoke test + fresh-DB Postgres 16 backup/restore round-trip + Playwright desktop/`375px` mobile PWA QA clean, and independent Gate 2 security review APPROVED (7/7 Constitution Principles).
