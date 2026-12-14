# Chess Coach — Architectural & Product Decisions (ADR Log)

Append-only record of approved product, architectural, and process decisions. Spec Sessions must conform to these decisions and escalate any proposed reversal to the Judge.

---

### ADR-001: Personal-First Scope Calibrated to ~1500 Elo Chess.com (Amended 2026-12-10 for Rating-Adaptive Coaching)
- **Date:** 2026-12-02 (Amended 2026-12-10, Spec 007) | **Status:** Approved
- **Decision:** Build v1 as a personal project with `club` (~1400–1799 Elo) as the default ~1500 benchmark baseline, while keeping the schema `user_id`-scoped and ingestion abstracted for Lichess and future external users. **Spec 007 Addendum:** Extend coaching prompts and Study Guide prioritization deterministically across four rating bands (`beginner <900`, `improver 900–1399`, `club 1400–1799`, `advanced 1800+`) auto-calibrated from recent rated games with a persisted optional manual override (`analysis_settings.coaching_level`).
- **Rationale:** Avoids premature auth/billing/multi-tenancy complexity while delivering immediate, testable coaching calibrated from 400 Elo beginners to 2000+ advanced players (preserving `club` as the ~1500 evaluation harness baseline).

### ADR-002: Dual-Pillar v1 — Game-by-Game AI Coaching Connected to Overall vs. Recent Trends
- **Date:** 2026-12-02 | **Status:** Approved (Amended 2026-12-02)
- **Decision:** Build v1 around **two co-equal, tightly linked LLM-assisted pillars**: (1) deep individual game-by-game analysis & interactive AI coaching (explaining critical moves, missed ideas, phase performance, and "what-if" variations grounded in Stockfish), and (2) Player Overview + Overall vs. Recent Trends with actionable coaching suggestions and strict sample-size honesty. Individual game coaching incorporates the player's longitudinal trend context rather than analyzing games in isolation.
- **Rationale:** Clarified by user: single-game LLM coaching is a core requirement, not dropped. Connecting game-by-game AI coaching to longitudinal baseline-vs-recent trends is what differentiates Chess Coach from disconnected review tools and raw stat dashboards.

### ADR-003: Responsive Desktop-First Web Application
- **Date:** 2026-12-02 | **Status:** Approved
- **Decision:** Build a desktop-first, responsive web application rather than native desktop or mobile apps.
- **Rationale:** Deep chess study benefits from side-by-side board, variation tree, trend charts, and coaching dialogue. Web provides zero-install portability and seamless transition from local Docker to cloud hosting.

### ADR-004: Modular Monolith Stack (FastAPI + Python + PostgreSQL + Vite/React)
- **Date:** 2026-12-02 | **Status:** Approved
- **Decision:** Use Python (FastAPI, `python-chess`, native Stockfish UCI) + PostgreSQL (including a Postgres-backed job queue) for the backend, and Vite + React + TypeScript + Tailwind + Radix for the frontend.
- **Rationale:** `python-chess` is the strongest chess PGN/FEN/UCI library; Python excels at statistical trend analysis and LLM evaluation harnesses; Postgres handles relational game/move data plus background queueing without requiring Redis/Celery.

### ADR-005: Server/Worker Native Stockfish Only in v1 (No Browser WASM)
- **Date:** 2026-12-02 | **Status:** Approved
- **Decision:** Run Stockfish exclusively as a native binary in the backend worker for v1; defer browser Stockfish WASM.
- **Rationale:** In a local-first deployment, the backend runs on `localhost` with full multi-core CPU performance, making WASM redundant complexity. Native Stockfish guarantees consistent analysis across Chess.com and Lichess games.

### ADR-006: Lichess `chessground` Wrapped Behind an Isolated Adapter
- **Date:** 2026-12-02 | **Status:** Approved
- **Decision:** Use Lichess `chessground` (GPLv3) for the interactive chessboard in v1, encapsulated behind a clean internal `<ChessBoard />` component interface.
- **Rationale:** Gives best-in-class board ergonomics immediately for a personal/open-source project while keeping a clean swap boundary if a closed-source commercial path is chosen later.

### ADR-007: Provider-Independent AI Layer with Zero-Key Baseline & Benchmark-Driven Selection
- **Date:** 2026-12-02 | **Status:** Approved
- **Decision:** Abstract LLM access behind a thin provider-independent interface supporting Gemini (free tier / Google AI Pro credits), Amazon Bedrock (Amazon Ergo via AWS Free Tier credits), and OpenAI-compatible APIs. Select the primary model via a repeatable evaluation harness rather than assumption. Keep all deterministic features fully functional with no LLM configured.
- **Rationale:** User currently has no paid LLM API provider; prevents vendor lock-in and avoids committing to Amazon Ergo (code-specialized, forced always-on reasoning) before empirical coaching benchmarks.

### ADR-008: Local-First Execution via Docker Compose, Cloud-Portable by Design
- **Date:** 2026-12-02 | **Status:** Approved
- **Decision:** Run v1 locally on the user's machine via Docker Compose (\$0/mo). Keep configuration 12-factor and Stockfish containerized so migrating later to Railway/Fly.io + Neon/Cloudflare Pages or a small VPS (e.g., Hetzner) requires no code rewrite.
- **Rationale:** User has no personal server; avoids cloud ops friction during early development while preserving an inexpensive (\$0–\$7/mo) always-on hosting path later.

### ADR-009: 3-Tier Spec-Driven Orchestration (`Judge → Spec Session → Subagents`)
- **Date:** 2026-12-02 | **Status:** Approved
- **Decision:** Maintain one persistent Judge/Orchestrator session owning governance docs and final quality gates. For each roadmap Spec, the Judge spawns one isolated Spec Session (with its own shared/branched workspace and subagent dispatch capabilities) running Spec Kit (`specify → approval gate → plan → tasks → implement`). An independent read-only Reviewer audits completed work before merge approval.
- **Rationale:** Enforces independent review, prevents requirement drift, isolates feature work cleanly, and keeps context focused without manual copy-paste overhead.

### ADR-010: Visual Identity — ChessCoach Brand Direction & Board-First Studio Workspace
- **Date:** 2026-12-03 | **Status:** Approved (Amended 2026-12-03)
- **Decision:** Adopt the **ChessCoach Brand Direction & Board-First Studio Workspace** (`docs/BRAND.md`):
  - **Brand Emblem & Wordmark:** Bespoke **Sightline Knight** geometric SVG mark paired with the two-weight **`ChessCoach`** wordmark (`Figtree` `700` + `400`).
  - **Chrome & Layout:** Replace any permanent left sidebar with a single `52px` **Top Studio Bar** (`#161513`), dedicating ~75% of the desktop viewport to the **Hero Chess Study Stage** (`~480–520px` isolated `chessground` board + aligned player/clock bars + side-by-side full-height two-column proportional scoresheet) alongside a **collapsible left Game Rail** (`268–316px`, clean 2-line scannable rows, toggled via `Games (N)` or keyboard `L` for Focus Mode). Below `900px`, switch cleanly between the full-width game list and a dedicated full-width board view with a `← Games` back control.
  - **Material Palette & Typography:** Warm Study Room palette (`#121110` canvas, `#161513` chrome, `#EFECE6` alabaster ink, single muted brass `#C89B54`, `#DFD5C5`/`#8C6F55` birch & walnut board squares, `#D6C68E`/`#A1894F` last-move tint, thin `2px` outcome edge bars + bold `W`/`L`/`D` without pastel badges), self-hosted `@fontsource/figtree` with `tabular-nums`, **zero monospace fonts**, and **zero unfinished placeholder UI** (no `"Overview — Soon"` tab or `"Coming next"` banners; Overview joins primary navigation in Spec 003 when live).
  - **On-Demand Popovers:** Multi-criteria Filters, sync diagnostics, local Stockfish readiness, account actions, and non-affiliation notice live inside crisp Radix Popovers (with non-affiliation also visible on Onboarding, and critical UA/partial-sync warnings surfaced inline).
- **Rationale:** Gives the chessboard and game notation unmistakable visual authority from Spec 001 onward, eliminates sidebar bloat and truncated multi-column tables, removes fake/placeholder chrome, keeps `chessground` strictly isolated behind `<ChessBoard />` (ADR-006), and maintains complete Chess.com IP hygiene (Constitution Principles V & VII).

### ADR-011: Configurable Local Analysis Depth Slider (`10`–`24`) & Pluggable Local UCI Engine Boundary
- **Date:** 2026-12-03 | **Status:** Approved (Amended 2026-12-03)
- **Decision:** Keep chess engine execution strictly local (no cloud Stockfish APIs in v1), let users configure their preferred local Stockfish search depth directly via a `10`–`24` slider (`Fast` 10–13, `Balanced` 14–16, `Deep` 17–20, `Maximum` 21–24; default `14`, backend-validated `8`–`26`, with automatic `8000` ms / `20000` ms hang-protection timeout scaling at depth `>= 18`) persisted as `AnalysisSettings.default_depth` alongside per-game re-analysis/deep-upgrade controls (`target_depth` stored per `AnalysisJob`), and isolate all UCI engine communication behind a pluggable `UCIEngineAnalyzer` interface (`backend/app/engine/`) so the bundled Stockfish 17.1 binary can be swapped for any local UCI binary via environment configuration with zero code changes.
- **Rationale:** Delivers fast, quiet, laptop-respectful default background analysis (depth `14`, ~8–20s/game) while giving ~1500+ improvers direct, continuous control over speed vs. tactical depth on both background batches and individual key games without external API costs, latency, or engine lock-in.
