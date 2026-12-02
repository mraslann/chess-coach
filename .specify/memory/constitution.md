# Chess Coach Constitution

## Core Principles

### I. Deterministic Engine Truth Before AI Interpretation (NON-NEGOTIABLE)
Chess legality, board state, move evaluations, principal variations, phase classification, clock calculations, and longitudinal statistics MUST be computed deterministically by `python-chess`, Stockfish, and PostgreSQL queries. The LLM MUST NEVER be treated as an authoritative source for legal moves, tactical calculations, evaluations, or statistical counts. Every AI coaching explanation or interactive follow-up MUST ground tactical claims in stored engine output or live read-only engine tools.

### II. Statistical Honesty & Evidence-Backed Coaching
The application MUST distinguish meaningful recurring patterns from isolated mistakes. Every trend, weakness claim, or coaching recommendation MUST expose its underlying sample size, time window, and filters, and MUST refuse strong conclusions when sample size is insufficient. Users MUST be able to drill down from any aggregated trend directly to the concrete games and moves that produced it.

### III. Provider-Independent AI & Zero-Key Graceful Baseline
All LLM calls MUST pass through a thin, provider-agnostic adapter interface (supporting Gemini, Amazon Bedrock/Ergo, and OpenAI-compatible endpoints without application-level coupling). Core ingestion, Stockfish analysis, player overview, trend dashboards, and interactive game replay MUST work completely and reliably with zero LLM API keys configured.

### IV. Simplicity First & Modular Monolith Discipline
Build the simplest architecture that satisfies approved requirements. Prefer a clean modular monolith (FastAPI + PostgreSQL + background worker + Vite/React) over premature microservices, message brokers, or multi-agent frameworks. Any new dependency, abstraction layer, or infrastructure service MUST be justified against concrete requirements; unnecessary complexity is grounds for Judge rejection even if the implementation works.

### V. Design & Craft as a First-Class Engineering Requirement
Visual quality and chess usability are non-negotiable engineering requirements, not post-hoc polish. The UI MUST embody a restrained, editorial chess-workbook aesthetic with clear hierarchy, deliberate typography, responsive layouts, and complete loading, empty, error, and success states. Avoid generic AI dashboards, gratuitous gradients, decorative metrics, and cluttered card grids. Isolate `chessground` behind a clean wrapper component so board rendering remains maintainable and swappable.

### VI. Test-First Verification & Evidence Before Completion
Follow TDD where practical for domain logic (PGN/clock parsing, Stockfish UCI integration, phase/blunder classification, statistical trend computations, and API contracts). No feature or fix may be submitted as complete without fresh verification output from automated tests, linters/type checks, and Playwright UI verification for user-facing changes.

### VII. Platform Compliance & IP Hygiene
Strictly respect Chess.com Published-Data API and Lichess API terms of service: identify requests with a compliant custom `User-Agent`, honor conditional caching (`ETag`/`Last-Modified`), respect rate limits and backoff (`429`), never scrape HTML, never build live-game assistance, explicitly disclaim non-affiliation with Chess.com, and never copy Chess.com proprietary board themes, piece sets, sounds, move glyphs, or trademarked terms (such as "Game Review").

## Technical & Architectural Constraints

- **Stack (v1):** Python (FastAPI, `python-chess`, native Stockfish binary via UCI, SQLAlchemy/Alembic) + PostgreSQL (including a Postgres-backed job queue) + TypeScript/React (Vite, Tailwind CSS, Radix primitives, Lichess `chessground`).
- **Deployment Portability:** Local-first via Docker Compose for v1, strictly 12-factor (env-var configuration, stateless API, containerized Stockfish worker, schema designed with `user_id` scoping) so cloud deployment (PaaS or VPS) requires configuration, not a rewrite.
- **License Awareness:** `chessground` and Stockfish are GPLv3. Stockfish runs as an isolated subprocess/container; `chessground` is encapsulated behind a dedicated frontend adapter so commercial closed-source migration remains feasible if needed later.

## Development Workflow & Governance

- **Spec-Driven Delivery:** Every feature follows Spec Kit (`speckit-specify` → Judge & User approval gate → `speckit-plan` → `speckit-tasks` → `speckit-implement`). No production code may be written before the feature specification and acceptance criteria are approved.
- **3-Tier Orchestration:**
  1. **User:** Final decision-maker on product direction, trade-offs, and specification/release sign-off.
  2. **Judge / Orchestrator Session:** Maintains `constitution.md` and `docs/`, scopes features, spawns one isolated **Spec Session** per feature, runs an independent **Adversarial Reviewer** pass against acceptance criteria and simplicity standards, and gates merges into `main`.
  3. **Spec Session:** Owns one Spec in an isolated workspace/branch, dispatches specialist subagents (research, implementation, testing, UI verification), synthesizes results, and reports back to the Judge.
- **Source of Truth:** Persistent decisions live in `docs/DECISIONS.md` and `docs/ARCHITECTURE.md`, never solely in conversation history. Spec Sessions MUST NOT silently alter approved requirements or architecture; any proposed change MUST be escalated to the Judge.
- **Amendments:** Changes to this Constitution require explicit User approval, an updated version number (semantic versioning), and a corresponding entry in `docs/DECISIONS.md`.

**Version**: 1.0.0 | **Ratified**: 2026-12-02 | **Last Amended**: 2026-12-02
