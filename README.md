# Chess Study Room

A personal, engine-grounded chess improvement workbench ([chessstudyroom.com](https://chessstudyroom.com)) that connects to your **Chess.com**, **Lichess**, and **PGN/OTB** games and turns your history into clear analysis, habit trends, opening prep, and mistake drills.

> **Disclaimer:** Chess Study Room is an independent project and is **not affiliated with, endorsed by, or connected to Chess.com or Lichess**.

---

## Core Capabilities

1. **Overview & Coach Navigation (Summary-First Home)**
   - **Today's Focus:** Coach navigator highlights the highest-impact place to spend your session based on recent shifts, with quiet links to secondary areas.
   - **Trends & Performance:** Compares your **Baseline** vs. **Recent Play** across ratings, colors, time controls, game phases, advantage conversion, defensive resilience, and clock trouble, with strict sample-size and confidence guards.
   - **Openings & Repertoire:** Opening family performance, interactive personal **Opening Repertoire Tree**, custom repertoire editor/trainer, and multi-response opening study guides.
   - **Habits, Endgames & Tilt:** Recurring strategic leaks, tactical blunder patterns, endgame playbooks by endgame type, and session fatigue/tilt analysis with 1-click drill-downs to exact games and moves.

2. **Interactive Game Workbench (`Games`)**
   - Background and interactive **Stockfish 17.1** analysis, nested "what-if" variation trees, evaluation and clock charts, critical-moment stepper, 7-piece Lichess Syzygy endgame tablebase lookup, and annotated PGN export.
   - **Quiz Me** zero-spoiler mistake replay mode and move-anchored **AI Coach** reviews and Q&A grounded in live engine tools.

3. **Guided Study & Adaptive Training (`Study` & `Train`)**
   - **Study Guides:** Rating-adaptive (`Beginner` through `Advanced`) opening, tactical, middlegame, and endgame walkthroughs with animated arrows and plain-English captions.
   - **Mistake Drills:** Spaced-repetition (SM-2) drills harvested automatically from your own analyzed games, paired with a calm local-day **10-drill goal** and statistically verified live-game progress tracking (95% confidence + minimum attempt gates).
   - **Analysis Lab & Sparring:** Free-form board editor, position analysis, and level-matched Stockfish sparring.

4. **Multi-Source Ingestion & Invite-Only Multi-User Beta**
   - Incremental Chess.com PubAPI sync, Lichess NDJSON streaming sync, manual PGN/OTB uploads, and smart auto-sync.
   - Local zero-login mode (`AUTH_MODE=local`), single-user passphrase mode (`AUTH_MODE=password`), and invite-only multi-user beta (`AUTH_MODE=multiuser`) with admin approval console, Resend/SMTP email delivery, encrypted BYOK AI keys, and an installable Mobile PWA.

---

## Tech Stack

- **Backend & Engine:** Python 3.12, FastAPI, SQLAlchemy + Alembic, `python-chess`, native Stockfish 17.1 (UCI), PostgreSQL 16 (with `SKIP LOCKED` background worker queue)
- **Frontend:** TypeScript, React 18, Vite, Tailwind CSS, Radix UI, Lichess `chessground` (wrapped), self-hosted `Figtree` font
- **AI Layer:** Provider-independent 2-adapter layer (Google Gemini API via `google-genai` + OpenAI-compatible for Groq, OpenRouter, Ollama, OpenAI) with read-only chess tools, legality/index verification, prompt-boundary hardening, and a full deterministic zero-key baseline
- **Runtime & Deployment:** Multi-arch Docker Compose (`linux/amd64` + `linux/arm64`), Caddy 2 auto-HTTPS, GitHub Actions CI/CD auto-deploy

---

## Project Documentation

- [Constitution](.specify/memory/constitution.md) — Engineering, engine-truth, statistical-honesty, UX, and workflow rules
- [Brand](docs/BRAND.md) — Chess Study Room visual identity, Sightline Knight emblem, Warm Study Room palette, and calm UX hierarchy
- [Deployment & Mobile PWA](docs/DEPLOY.md) — Cloud setup (OCI Always Free ARM64, low-RAM VPS, Cloudflare Tunnel), Caddy HTTPS, Resend email, multi-user beta, CI/CD, and DB backup/restore
- [Roadmap](docs/ROADMAP.md) — Feature history from Spec 001 through live beta launch
- [Vision](docs/VISION.md) | [Architecture](docs/ARCHITECTURE.md) | [Decisions (ADRs)](docs/DECISIONS.md) | [Research](docs/RESEARCH.md) — Foundational design and technical notes

---

## Quick Start (Local Docker)

```bash
cp .env.example .env
# Set CHESSCOM_USER_AGENT in .env with a real contact email/URL
docker compose up --build
```

Open `http://localhost:5173` (no login required in default `AUTH_MODE=local`; no AI API key required).

---

## Cloud Hosting & Phone App (PWA)

For production hosting on Oracle Cloud Always Free ARM64 (`$0/mo`), Hetzner/VPS, or Cloudflare Tunnel (with Caddy auto-HTTPS, invite-only multi-user auth, Resend email, CI/CD auto-deploy, 1-command Postgres backup/restore, and iOS/Android PWA install), see **[docs/DEPLOY.md](docs/DEPLOY.md)**.

---

## Status

- **Live in Invite-Only Beta:** [chessstudyroom.com](https://chessstudyroom.com)
- **Shipped:** Specs 001–008 (Foundation, Stockfish Pipeline, Overview Trends, Interactive Workbench, AI Coach, Strategic Leaks/Habits, Interactive Study Guides, Mistake Drills & Quiz Me), Spec 010 (Cloud Packaging, Auth & PWA), Security Hardening & CI/CD, Spec 011 (Invite-Only Multi-User & BYOK), Spec 012 (Lichess Sync & PGN Upload), Spec 013 (Repertoire Tree, Auto-Sync & Weekly Brief), Spec 014 (Analysis Lab, Sparring & Annotated PGN Export), Specs 016–017 (Repertoire Trainer, Visual Board Editor, 7-Piece Tablebase, Floating Tour & Coach Navigator), Pre-Beta Statistical/Goal Fixes, Calm Summary-First UX Redesign, Performance Optimizations, and **Chess Study Room** rebrand.
