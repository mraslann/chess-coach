# Chess Coach — Architectural & Product Decisions (ADR Log)

Append-only record of approved product, architectural, and process decisions. Spec Sessions must conform to these decisions and escalate any proposed reversal to the Judge.

---

### ADR-001: Personal-First Scope Calibrated to ~1500 Elo Chess.com
- **Date:** 2026-12-02 | **Status:** Approved
- **Decision:** Build v1 as a personal project calibrated first to a ~1500 Elo Chess.com player, while keeping the schema `user_id`-scoped and ingestion abstracted for Lichess and future external users.
- **Rationale:** Avoids premature auth/billing/multi-tenancy complexity while delivering immediate, testable value on real games.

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
