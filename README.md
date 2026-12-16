# Chess Coach

A personalized, engine-grounded chess coaching workbench that combines **deep game-by-game analysis** with **longitudinal player trend insights** (comparing your overall baseline against your recent play).

> **Disclaimer:** Chess Coach is an independent project and is **not affiliated with, endorsed by, or connected to Chess.com or Lichess**.

---

## Core Pillars

1. **Deep Game-by-Game Analysis + AI Coaching**
   - Deterministic Stockfish analysis (blunders, mistakes, inaccuracies, missed opportunities, critical positions, phase scores, clock usage).
   - Interactive chessboard (`chessground`) with variation exploration and move-by-move coaching explanations grounded in live engine tools—never LLM guesswork.
2. **Player Overview & Overall vs. Recent Trends**
   - Statistically honest comparison of your **Baseline** vs. **Recent Play** across openings, colors, game phases, advantage conversion, defensive resilience, and time management.
   - Explicit sample sizes and confidence guards, actionable coaching suggestions, and direct drill-down to the exact games behind every trend.

## Tech Stack (v1 — Local-First)

- **Backend & Engine:** Python, FastAPI, `python-chess`, native Stockfish (UCI), PostgreSQL (with Postgres-backed worker queue)
- **Frontend:** TypeScript, React, Vite, Tailwind CSS, Radix UI, Lichess `chessground` (isolated behind a wrapper component)
- **AI Layer:** Provider-independent 2-adapter layer (Google Gemini API via `google-genai` + OpenAI-compatible for Groq, OpenRouter, Hugging Face Router, Ollama, and OpenAI) with 5 constrained read-only chess tools, pre-delivery legality/index verifier, and a full deterministic baseline when no API key is configured
- **Runtime:** Local-first via Docker Compose (12-factor & cloud-portable)

## Project Governance & Documentation

This project is built feature-by-feature using **Spec Kit** under a 3-tier `Judge → Spec Session → Subagents` workflow:

- [Constitution](.specify/memory/constitution.md) — Binding engineering, engine-truth, statistical-honesty, UX/craft, and workflow rules
- [Brand](docs/BRAND.md) — Visual identity, Sightline Knight emblem, typography, palette, and layout hierarchy
- [Vision](docs/VISION.md) — Product purpose, target audience, pillars, and v1 non-goals
- [Architecture](docs/ARCHITECTURE.md) — System design, data model, AI tool boundary, and local-to-cloud hosting path
- [Decisions (ADRs)](docs/DECISIONS.md) — Approved product, technical, and process decisions
- [Research](docs/RESEARCH.md) — Validated competitive, API, Amazon Ergo, and hosting findings
- [Roadmap](docs/ROADMAP.md) — Phased Spec Kit roadmap (`Spec 001` → `Spec 010`)
- [Cloud Deployment & Mobile PWA](docs/DEPLOY.md) — Production multi-arch Docker Compose (`Caddy` auto-HTTPS), personal passphrase auth (`AUTH_MODE=password`), archive backup/restore, and iOS/Android PWA install guide

## Quick Start (Local Docker)

```bash
cp .env.example .env
# Edit CHESSCOM_USER_AGENT in .env with your real contact email/URL
docker compose up --build
```

Open `http://localhost:5173` (zero login in default `AUTH_MODE=local`; no AI API keys required).

## Cloud Hosting & Phone App (PWA)

To deploy on Oracle Cloud Always Free ARM64 (`$0/mo`), AWS/Azure/GCP/Hetzner, or home hosting via Cloudflare Tunnel — with automatic HTTPS, personal passphrase protection (`AUTH_MODE=password`), one-command database backup/restore, and iOS/Android Home Screen installation — see **[docs/DEPLOY.md](docs/DEPLOY.md)**.

## Status

- **Completed:** Spec 001 (`Project Foundation, Chess.com Ingestion & Board-First Studio`), Spec 002 (`Deterministic Stockfish Analysis Pipeline, Depth Slider & Move-by-Move Replay`), Spec 003 (`Player Overview & Overall vs. Recent Trends`), Spec 004 (`Interactive Game Workbench`), Spec 005 (`Provider-Agnostic AI Coach & Model Evaluation Harness`), Spec 006 (`Recurring Strategic Leaks, Endgame Playbook & Tilt Analytics`), Spec 007 (`Interactive Phase Study Guides, Visual Animations & Rating-Adaptive Coaching`), Spec 008 (`Mistake-Replay Drills, "Quiz Me" Study & Verified Improvement Loop`), Spec 010 (`Cloud Deployment Packaging, Personal Auth & Mobile PWA`)
- **Planned (Next):** Spec 009 (`Lichess Ingestion Adapter & Multi-Account Support`) — plus optional public multi-user registration when ready to open beyond personal use
