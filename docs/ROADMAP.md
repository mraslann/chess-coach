# Chess Study Room — Development Roadmap

Feature delivery log from initial local prototype through live invite-only beta at [chessstudyroom.com](https://chessstudyroom.com).

---

## Phase 1: Core Personal Workbench & Trend Wedge (v1)

### Spec 001 — Project Foundation & Chess.com Ingestion
- **Status:** Complete (`bb69468`)
- **Scope:** Docker Compose stack (Postgres 16 + FastAPI + Stockfish 17.1 + Vite/React), Alembic migrations, `user_id`-scoped game/ply schema, respectful Chess.com PubAPI incremental sync (`User-Agent`, closed-month skip, `ETag`/`Last-Modified`, clock/termination parsing, deduplication), and the Board-First Studio workspace (Sightline Knight emblem, 52px Top Studio Bar, collapsible 2-line Game Rail, Hero `chessground` board + scoresheet, on-demand popovers).

### Spec 002 — Deterministic Stockfish Analysis Pipeline & Move-by-Move Replay
- **Status:** Complete (`41d9ebd`)
- **Scope:** PostgreSQL-backed (`SKIP LOCKED`) background Stockfish worker, configurable depth (`10–24`, default `14`), recent-20 auto-queue + priority preemption + Pause/Resume, deterministic per-ply MultiPV evaluations, win-probability drops, 6-rule move classification, phase segmentation, critical-moment flags, time-trouble tagging, and move-by-move replay with evaluation bar and best-move hints.

### Spec 003 — Player Overview & Overall vs. Recent Trends
- **Status:** Complete (`0d9ede8`)
- **Scope:** Primary `Overview` lens comparing strictly disjoint **Recent** vs. **Prior Baseline** windows sliced by Time Control, Color, and Rated Scope: Rating Trajectory, canonical Opening Family consolidation, Termination Profile, Phase Accuracy, Move Error profile, Winning-Position Conversion, Defensive Resilience, Time-Trouble rollups, sample-size/confidence guards, ranked `Notable shifts`, and count-parity drill-downs into `Games`.

### Spec 004 — Interactive Game Workbench
- **Status:** Complete (`ccd67e6`)
- **Scope:** Drag-and-drop & click-to-move "what-if" exploration on `chessground`, pawn promotion picker, nested variation trees, dedicated thread-safe interactive Stockfish evaluator (`POST /api/analysis/evaluate-position`), toggleable best-move arrow, Flip Board (`F`), Evaluation & Clock SVG charts, Critical-Moment Stepper (`[`/`]`), Per-Game Phase Breakdown, and turning-point deep links.

### Spec 005 — Provider-Agnostic AI Coach & Model Evaluation Harness
- **Status:** Complete (`9380991`)
- **Scope:** 2-adapter LLM layer (Google Gemini via `google-genai` + OpenAI-compatible + deterministic zero-key baseline), 5 read-only chess tools, pre-delivery legality/index verifier, 29-scenario coaching evaluation harness, game-by-game `Review` + persistent `Ask coach` threads, and trend/repertoire coaching.

---

## Phase 2: Adaptive Training & Cloud Deployment

### Spec 006 — Recurring Strategic Leaks, Endgame Playbook & Tilt Analytics
- **Status:** Complete (`2db405a`)
- **Scope:** Deterministic `python-chess` + Stockfish pattern mining across analyzed games: strategic leaks (bishop pair surrender, king-shield weakens, trade discipline, delayed development), tactical blunder-check separation, Endgame Playbook by endgame type, live inter-game tilt & session fatigue detection, and `Overview → Habits`.

### Spec 007 — Interactive Phase Study Guides & Rating-Adaptive Coaching
- **Status:** Complete (`d7b1dd1`)
- **Scope:** Rating-adaptive calibration (`Beginner`, `Improver`, `Club`, `Advanced`), 34 multi-response Opening Study Guides (`121` validated lines), 18 interactive Checkmate/Tactics/Middlegame/Endgame playbooks, animated Play/Pause walkthroughs with arrows and plain-English captions, Study Coach Q&A, and zero-Stockfish checkmate/tactical pattern tagging.

### Spec 008 — Mistake-Replay Drills, "Quiz Me" Study & Verified Improvement Loop
- **Status:** Complete (`09a724a`)
- **Scope:** `Train` tab with deep links, zero-spoiler `Quiz Me` mode in `Games`, SM-2 spaced-repetition mistake drills harvested from analyzed games, Hint ladder, drill-anchored Coach Q&A, level-matched "Play It Out vs. Engine" sparring, and live-game theme progress tracking.

### Spec 010 — Cloud Deployment Packaging, Personal Auth & Mobile PWA
- **Status:** Complete (`adb7331`)
- **Scope:** Multi-arch (`arm64` + `amd64`) `docker-compose.prod.yml` with Caddy 2 auto-HTTPS, fail-closed `AUTH_MODE=password` with scrypt + HMAC-SHA256 cookies + CSRF/Origin & rate-limit guards, installable Mobile PWA (`manifest.webmanifest`, Sightline Knight icons, API-bypassing `sw.js`, `offline.html`), and 1-command Postgres backup/restore scripts.

---

## Phase 3: Multi-User Beta, Multi-Source & Study Studio

### CI/CD Pipeline & Security Hardening
- **Status:** Complete (`79bb487`, `39292bf`)
- **Scope:** GitHub Actions CI (`ruff`, `pytest` + Stockfish, `tsc`, `vitest`, `vite build`, `caddy validate`) with automatic SSH deployment to OCI VM on `main`; CSP/HSTS headers, SSRF guards, external link hardening, non-root container hardening, and AI Coach prompt-injection & topic-boundary defenses.

### Spec 011 — Invite-Only Multi-User Beta, Email Invites, BYOK & Guardrails
- **Status:** Complete (`6f31b13`)
- **Scope:** `AUTH_MODE=multiuser` with invite-request queue, Admin Console (approve/revoke/direct-invite/member quotas), single-use invite & password-reset tokens, pluggable email delivery (`console`, `smtp`, `resend`), encrypted per-user BYOK AI keys, and per-member sync/queue/AI quota guardrails.

### Spec 012 — Lichess Public API Sync, Manual PGN/OTB Upload & Multi-Source Filtering
- **Status:** Complete (`90b3387`) — *supersedes earlier Spec 009 plan*
- **Scope:** Lichess public NDJSON streaming ingestion alongside Chess.com, manual PGN/OTB game uploads for connected accounts, and unified cross-source filtering across Overview, Games, and Training.

### Spec 013 — Personal Opening Repertoire Tree, Smart Auto-Sync & Weekly Brief
- **Status:** Complete (`3386b66`)
- **Scope:** Interactive personal Opening Repertoire Tree inside `Overview → Openings`, smart automatic background sync on login/visit, and rolling 7-day Weekly Coaching Brief modal & email digest.

### Spec 014 — Analysis Lab, Free-Play Sparring, Annotated PGN Export & Unified UI
- **Status:** Complete (`b9747eb`)
- **Scope:** Dedicated Analysis Lab & free-play Stockfish sparring inside `Train`, annotated PGN export with evaluations and variations, unified studio visual hierarchy across all tabs, and frontend/backend performance improvements.

### Specs 016 & 017 — Repertoire Trainer, Board Editor, 7-Piece Tablebase, Floating Tour & Coach Navigator
- **Status:** Complete (`9e4c4c5`)
- **Scope:** Custom repertoire editor & spaced-repetition Repertoire Trainer, visual FEN/board editor, 7-piece Lichess Syzygy endgame tablebase panel with Stockfish fallback, lightweight floating newcomer tab tour, and Coach Navigator recommendations pointing players to their highest-leverage next step.

### Pre-Beta Polish, Calm Summary-First UX, Performance & Launch
- **Status:** Complete (`17253dd`, `af24d6e`, `691b0ce`, `4e7e0f1`, `a6bbd5e`)
- **Scope:**
  - Honest 95%-confidence statistical live-game impact verdicts (Fisher's exact / two-proportion z-test & Welch's t-test, `MIN_VERIFIED_PRACTICE_ATTEMPTS = 20`), calm local-day 10-drill daily goal, and mobile safe-area pagination fix.
  - Calm Summary-First UX redesign: single hero `Today's focus` home card, collapsible filters, progressive disclosure (`CollapsibleSection`) across Overview/Openings/Performance/Habits/Study/Train.
  - Load-time optimizations: tuple-based repertoire indexing, shared LRU analytics cache (`archive_state_version`), parallel Overview + focus fetches, and client-side read cache + idle tab prefetch.
  - Full rebrand to **Chess Study Room**, custom domain launch at `https://chessstudyroom.com` (+ `www` redirect), Resend domain email (`no-reply@chessstudyroom.com`), and Open Graph / Twitter Card link preview metadata + `og-image.png`.

---

## Future Ideas (Post-Beta)

- **Arabic RTL Edition (Evaluating):** Modern Standard Arabic (*الفصحى المبسطة*) UI + RTL layout, locked chess glossary, LTR-isolated SAN moves (`<bdi dir="ltr">`), and native Arabic AI coaching — to be validated after initial beta feedback.
- **Public Self-Serve Signup & Cloudflare Proxy Hardening:** When moving beyond invite-only beta, add Cloudflare IP ranges to `CADDY_TRUSTED_PROXIES` under `Full (strict)` SSL and wire scheduled `worker` email env vars for automated weekly digests.
