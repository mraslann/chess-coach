# Chess Coach — System Architecture

## Architectural Style
A **Modular Monolith** designed to run **local-first via Docker Compose** for v1, while maintaining strict 12-factor boundaries so cloud deployment later requires configuration rather than re-architecture.

```text
┌──────────────────────────────────────────────────────────────────────┐
│ Frontend (Vite + React + TypeScript + Tailwind + Radix)              │
│  ├─ Player Overview & Trends (Baseline vs. Recent)                   │
│  ├─ Game Browser & Interactive Workbench (chessground wrapper)       │
│  └─ Coaching Suggestions & Interactive Position Q&A                  │
└───────────────────────────────┬──────────────────────────────────────┘
                                │ REST / SSE (OpenAPI typed contract)
┌───────────────────────────────▼──────────────────────────────────────┐
│ Backend API (Python + FastAPI)                                       │
│  ├─ Ingestion Module (Chess.com PubAPI; Lichess adapter-ready)       │
│  ├─ Analytics & Trend Engine (Baseline vs. Recent, confidence guards)│
│  ├─ Analysis Coordinator (enqueues & queries engine evaluations)     │
│  └─ AI Coaching Module (Provider-agnostic adapter + 5 chess tools)   │
└───────────┬───────────────────────────────────────┬──────────────────┘
            │                                       │
            ▼                                       ▼
┌───────────────────────────┐       ┌──────────────────────────────────┐
│ PostgreSQL                │       │ Background Analysis Worker       │
│  ├─ users / accounts      │◀─────▶│ (Python + python-chess +         │
│  ├─ games / moves / clocks│ queue │  native Stockfish UCI binary)    │
│  ├─ engine_evaluations    │       │  ├─ Batch game analysis          │
│  ├─ player_patterns       │       │  ├─ Phase & mistake tagging      │
│  └─ coaching_threads      │       │  └─ Incremental account sync     │
└───────────────────────────┘       └──────────────────────────────────┘
```

## Core Subsystems & Separation of Concerns

### 1. Ingestion Layer (`backend/ingestion`)
- **Platform Adapter Interface:** Normalizes external platforms into a canonical game record (PGN, headers, ratings, time control, parsed `[%clk]` timestamps, ECO/opening metadata, platform game ID for idempotent deduplication).
- **v1 Implementation (Chess.com PubAPI):** Incremental monthly archive sync (`/pub/player/{user}/games/{YYYY}/{MM}`) with mandatory custom `User-Agent`, `ETag`/`Last-Modified` conditional requests, polite serial/rate-limited polling, and exponential backoff on `429`.
- **Future Lichess Adapter:** Plugs into the same interface using NDJSON streaming (`/api/games/user/{user}?since=...&clocks=true&evals=true&opening=true`).

### 2. Deterministic Chess Analysis Engine (`backend/engine` + Worker)
- Runs **native Stockfish** via `python-chess` UCI inside the backend worker container (multi-threaded, consistent depth/nodes budget).
- **No browser Stockfish WASM in v1** (unnecessary complexity when the backend is on `localhost`).
- Persists per-ply evaluation (centipawns/mate), MultiPV top candidate lines, win-probability / expected-points drop (more meaningful than raw centipawn loss in already-won/lost positions), game phase (opening / middlegame / endgame), mistake severity, critical-moment flags, and time-spent / time-trouble tags.
- Backed by a **PostgreSQL job queue** (`SKIP LOCKED` / Procrastinate) to avoid adding Redis/Celery infrastructure in v1.

### 3. Longitudinal Analytics & Trend Engine (`backend/analytics`)
- Computes structured metrics comparing **Overall / Baseline** vs. **Recent Window** (configurable by last $N$ games or last $D$ days) across:
  - Opening families & ECO groups (as White and Black)
  - Game phases (opening, middlegame, endgame accuracy/error rates)
  - Advantage conversion (winning positions lost/drawn) & defensive holds
  - Time management (blunder rate under low clock, time spent on critical moves)
  - Rating trajectory and error-type distribution
- **Confidence Guard:** Every metric includes `sample_size`, `window`, and a minimum threshold check so low-N slices are flagged as *insufficient data* rather than surfaced as actionable weaknesses.

### 4. Provider-Independent AI Coaching Layer (`backend/coaching`)
- **Strict Separation:**
  1. Deterministic engine & statistical truth (Stockfish + Postgres)
  2. Provider-agnostic LLM adapter (Gemini API, Amazon Bedrock / Ergo, OpenAI-compatible endpoints)
  3. Persistent player context & coaching history
  4. Offline evaluation harness for benchmarking models head-to-head
- **Single Constrained Tool-Calling Loop (No Multi-Agent Swarm):**
  The coach receives structured context and has access to 5 read-only deterministic tools:
  - `evaluate_position(fen, multipv)`
  - `analyze_candidate_line(fen, san_moves)`
  - `get_game_context(game_id, ply)`
  - `query_player_patterns(filters)`
  - `lookup_opening_or_tablebase(fen)`
- **Zero-Key Baseline:** If no LLM provider key is configured, all deterministic features (sync, Stockfish analysis, overview/trends, interactive board) remain 100% functional, and AI panels show a clear configuration prompt.

### 5. Frontend (`frontend/`)
- **Vite + React + TypeScript + Tailwind CSS + Radix UI** primitives.
- **Lichess `chessground`** wrapped behind an isolated `<ChessBoard />` adapter component (`frontend/src/components/board/`) so application logic never couples directly to `chessground` internals.
- Typed API client generated from FastAPI's OpenAPI schema.

## Core Data Model (High-Level)
All tables include `user_id` from day one (defaulting to a single local user in v1) so multi-user support later requires zero schema migrations of core entities:
- `users` & `linked_accounts` (platform, username, sync cursor, `etag` cache)
- `games` (canonical metadata, PGN, result, time control, opening/ECO, analysis status)
- `game_plies` (ply, FEN, SAN, UCI, clock remaining, time spent, phase, eval_cp/mate, win_prob_delta, classification, top_pv_json, is_critical)
- `analysis_jobs` (Postgres-backed queue for Stockfish batching & retries)
- `trend_snapshots` / materialized queries (cached baseline vs. recent aggregates)
- `coaching_threads` & `coaching_messages` (context links to game/ply or trend report, model metadata, tool call audit log)

## Hosting & Deployment Path (No Personal Server Required)

| Stage | How It Runs | Cost | Why |
| :--- | :--- | :--- | :--- |
| **Stage 1: Personal v1 (Now)** | **Your own PC/laptop** via `docker compose up` (`http://localhost:5173`) | **\$0/mo** | Zero ops overhead, fastest Stockfish speed on local CPU, private by default. |
| **Stage 1b: Remote Access from Phone (Optional)** | Same local Docker stack accessed privately over **Tailscale** when PC is on | **\$0/mo** | Private encrypted access from anywhere without exposing ports or paying for cloud hosting. |
| **Stage 2: Always-On Personal Cloud** | **Option A (Simplest PaaS):** Frontend on Cloudflare Pages / Vercel (free) + Backend/Stockfish Docker container on **Railway** or **Fly.io** (auto-sleep when idle) + Postgres on **Neon** / **Supabase** (free tier).<br>**Option B (Best CPU/$ for Stockfish):** Single small VPS (**Hetzner Cloud** ~€4/mo or **DigitalOcean** \$6/mo) running the exact same `docker-compose.yml` behind Caddy HTTPS or Tailscale. | **\$0–\$7/mo** | Native Stockfish is CPU-bound and cannot run on serverless functions (Vercel/Lambda). Containerized Docker deployment moves cleanly to either option without code changes. |
| **Stage 3: Multi-User Public Product (Future)** | Managed Postgres + dedicated autoscaling Stockfish worker pool + optional browser Stockfish WASM for ad-hoc exploration + auth/billing. | Usage-scaled | Clean modular boundaries and `user_id` scoping prevent a rewrite. |
