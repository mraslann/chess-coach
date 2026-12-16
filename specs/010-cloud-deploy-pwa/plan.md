# Implementation Plan: Cloud Deployment Packaging, Personal Auth & Installable Mobile PWA

**Branch**: `010-cloud-deploy-pwa` | **Date**: 2026-12-16 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `/specs/010-cloud-deploy-pwa/spec.md`

---

## Summary

Package ChessCoach for portable, always-on personal cloud hosting (`linux/arm64` + `linux/amd64`) behind Caddy 2 automatic HTTPS, add zero-dependency fail-closed personal authentication (`AUTH_MODE=local | password`) with a public-multi-user-ready `get_current_user` chokepoint, deliver an installable Warm Study Room mobile PWA (iOS Safari + Android Chrome) with zero API caching, provide one-command checksum-verified database backup/restore scripts for migrating the user's existing 5,500+ analyzed games, and publish a concrete multi-provider deployment playbook (`docs/DEPLOY.md`).

---

## Technical Context

**Language/Version**: Python 3.12 (Backend, Auth CLI, Icon Generator) · TypeScript 5.6 / React 18 / Vite 6 (Frontend) · POSIX Bash (Backup/Restore scripts) · Caddyfile v2 (Edge Proxy)
**Primary Dependencies**: Existing stack only — FastAPI, Uvicorn (`--workers 1`, without `--proxy-headers` so `backend/app/auth/` is the single source of truth for trusted-proxy header parsing), SQLAlchemy/Alembic, Pydantic Settings, React, Tailwind CSS, Radix Popover/Dialog, Python stdlib (`hashlib.scrypt`, `hmac`, `secrets`, `ipaddress`, `zlib`, `struct`). **Zero new Python or npm runtime dependencies.**
**Storage**: Existing PostgreSQL 16 schema (zero Alembic migrations; stateless HMAC-SHA256 signed session cookie referencing existing `users.slug`) + persistent Docker volumes `pgdata`, `caddy_data`, `caddy_config`.
**Testing**: `pytest` + FastAPI `TestClient` (unit + integration + security regression suite), `ruff`, `vitest` + `tsc --noEmit` + `vite build`, live `docker-compose.prod.yml` HTTP smoke test + backup/restore round-trip against Postgres 16, and Playwright desktop + `375px` mobile PWA verification.
**Target Platform**: Linux ARM64 (primary: Oracle Cloud Always Free Ampere A1) & Linux x86_64 (AWS/Azure/GCP/Hetzner/home Linux) · Desktop browsers + iOS Safari & Android Chrome standalone PWA.
**Project Type**: Modular monolith web application (`backend/` + `frontend/` + `deploy/` + `scripts/`).
**Performance Goals**: Sign-in `< 250ms` (scrypt `N=16384` ~50–90ms), zero latency regression on existing endpoints, `< 512 MB` total container footprint possible under 1 GB VPS low-RAM preset, immutable CDN-grade caching on Vite `/assets/*`.
**Constraints**: Zero database schema migration; zero breaking changes in `AUTH_MODE=local`; zero `/api/*` caching in Service Worker; zero published host ports for `db`/`backend`/`worker` in production Compose; strict Warm Study Room brand adherence (`docs/BRAND.md`).
**Scale/Scope**: Single personal owner now (~5,500+ games, ~400k+ plies, hundreds of drills), cleanly scoped on `User.slug` / `user_id` for future multi-user release.

---

## Constitution Check

*Pre-Design & Post-Design Gate Evaluation:*

| Principle | Status | Verification Notes |
|---|---|---|
| **I. Deterministic Engine Truth Before AI Interpretation** | PASS | Native Stockfish remains isolated in `backend` (interactive) and `worker` (batch) containers on both `amd64` and `arm64`. Interactive position evaluation (`POST /api/analysis/evaluate-position`) is now properly auth-gated in `password` mode. |
| **II. Statistical Honesty & Evidence-Backed Coaching** | PASS | No analytics formulas altered; backup/restore preserves 100% of historical games, plies, error patterns, and drills with row-count verification. |
| **III. Provider-Independent AI & Zero-Key Graceful Baseline** | PASS | Production Compose keeps all AI env vars optional (`zero-key` baseline intact); unauthenticated `/api/health` no longer leaks AI provider/model details. |
| **IV. Simplicity First & Modular Monolith Discipline** | PASS | Zero new Python or npm dependencies; zero DB migrations; stateless HMAC-SHA256 cookies; single `uvicorn` worker + separate `worker` container; minimal ~70-line vanilla `sw.js` instead of Workbox; Caddy 2 single edge container instead of nginx+certbot. |
| **V. Design & Craft as a First-Class Engineering Requirement** | PASS | `<SignInView />`, mobile safe-area framing, Sightline Knight PNG icons, Account `Sign out`, and `/offline.html` strictly follow `docs/BRAND.md` Warm Study Room palette (`#121110`, `#161513`, `#EFECE6`, `#C89B54`, Figtree + `tabular-nums`, zero gradients/monospace/sparkles). |
| **VI. Test-First Verification & Evidence Before Completion** | PASS | TDD tasks cover password hashing, session token signing/expiry/revocation, fail-closed startup, complete `/api/*` route auth coverage, CSRF Origin rejection, right-to-left proxy IP rate limiting, redacted `/api/health`, frontend auth/401/sign-out flows, backup/restore parity, and Playwright desktop/mobile PWA QA. |
| **VII. Platform Compliance & IP Hygiene** | PASS | Non-affiliation notice preserved on `<SignInView />` and Account popover; Sightline Knight icons are 100% bespoke; `CHESSCOM_USER_AGENT` validation unchanged in `.env.prod.example` and `docs/DEPLOY.md`. |

**Gate Result**: ALL 7 PRINCIPLES PASS (zero violations, zero waivers needed).

---

## Project Structure

### Documentation (this feature)

```text
specs/010-cloud-deploy-pwa/
├── spec.md                     # Feature specification (US1–US5, FR-001–FR-025, SC-001–SC-008)
├── research.md                 # Security audit, crypto/env decisions, Caddy/Uvicorn/PWA research
├── data-model.md               # Auth config, scrypt format, token/cookie/rate-limit/container/PWA specs
├── contracts/
│   └── api.md                  # Auth HTTP endpoints, redacted /api/health, CLI & script contracts
├── plan.md                     # This implementation plan
├── tasks.md                    # Dependency-ordered TDD task breakdown
├── quickstart.md               # End-to-end verification scenarios
└── checklists/
    └── requirements.md         # Spec quality checklist
```

### Source Code & Deployment Files (Planned in Gate 2 — ZERO created during Gate 1)

```text
.
├── .gitignore                          # Update: allow !.env.prod.example, ignore backups/ & *.dump*
├── .dockerignore                       # Update: exclude backups/, specs/, docs/ from Docker build contexts
├── .env.prod.example                   # New: prod env template (empty CORS_ORIGINS, CADDY_TRUSTED_PROXIES, URL-safe POSTGRES_PASSWORD note, Oracle/1GB presets)
├── docker-compose.prod.yml             # New: hardened 4-service prod stack (internal db/backend/worker w/o worker auth secrets, web depends_on backend healthy)
├── deploy/
│   └── Caddyfile                       # New: dual-mode auto-HTTPS / :80 Caddy 2 config + global trusted_proxies static + SPA/API/cache/security headers
├── docs/
│   └── DEPLOY.md                       # New: Oracle ARM64, 1 GB VPS, Cloudflare Tunnel (CADDY_TRUSTED_PROXIES=private_ranges), migration & phone PWA guide
├── scripts/
│   ├── backup-db.sh                    # New: atomic compressed pg_dump (db container env) + basename SHA-256 + row counts
│   ├── restore-db.sh                   # New: dir-scoped SHA-256 + non-empty guard + unconditional session termination + atomic pg_restore + alembic
│   └── generate_pwa_icons.py           # New: deterministic zero-dep Sightline Knight PNG/SVG icon generator
├── backend/
│   ├── Dockerfile                      # Update: non-root `chesscoach` user, multi-arch Stockfish, `CMD ["/app/entrypoint.sh"]` (NOT ENTRYPOINT)
│   ├── entrypoint.sh                   # New: passthrough `if [ "$#" -gt 0 ]; then exec "$@"; fi` + alembic upgrade head + exec uvicorn --workers 1
│   ├── app/
│   │   ├── config.py                   # Update: AuthConfiguration fields (no startup validation inside Settings)
│   │   ├── main.py                     # Update: fail-closed validate_auth_settings(), TTL-cached engine health, AuthMiddleware BEFORE CORSMiddleware, auth_router, docs gate
│   │   ├── schemas.py                  # Update: AuthStatusResponse, LoginRequest, MinimalHealthResponse
│   │   ├── auth_cli.py                 # New: `python -m app.auth_cli hash-password | generate-secret`
│   │   ├── auth/
│   │   │   ├── __init__.py             # New: exports & validate_auth_settings()
│   │   │   ├── passwords.py            # New: scrypt (`maxmem=64MiB`, `128*n*r<=32MiB`) hash/verify + `$`-free colon format parser
│   │   │   ├── session.py              # New: HMAC-SHA256 stateless token sign/verify + cookie helpers
│   │   │   ├── rate_limit.py           # New: single-source-of-truth trusted-proxy header/IP parsing + bounded sliding-window limiter
│   │   │   └── middleware.py           # New: defense-in-depth `/api/*` auth + CSRF Origin guard
│   │   └── api/
│   │       ├── __init__.py             # Update: `get_current_user` (+ `get_local_user` alias)
│   │       ├── auth.py                 # New: GET /api/auth/status, synchronous `def` POST /api/auth/login, POST /api/auth/logout
│   │       ├── health.py               # Update: GET+HEAD `/health`, `response_model=HealthResponse | MinimalHealthResponse`, TTL-cached engine probe, redacted unauth response
│   │       ├── accounts.py             # Update: wire `Depends(get_current_user)` on POST /chesscom & all routes
│   │       ├── analysis.py             # Update: wire `Depends(get_current_user)` on POST /evaluate-position & all routes
│   │       ├── coach.py                # Update: wire `Depends(get_current_user)` on GET /status & all routes
│   │       ├── games.py                # Update: migrate `get_local_user` → `get_current_user`
│   │       ├── overview.py             # Update: migrate `get_local_user` → `get_current_user`
│   │       ├── study.py                # Update: migrate `get_local_user` → `get_current_user`
│   │       └── training.py             # Update: migrate `get_local_user` → `get_current_user`
│   └── tests/
│       ├── test_auth_crypto_and_cli.py # New: scrypt, session signing/expiry/revocation, CLI, fail-closed startup
│       ├── test_auth_api_security.py   # New: route coverage, login/logout, CSRF Origin, rate limit, proxy IP, health redaction
│       └── test_deploy_packaging.py    # New: static validation of compose prod invariants, Caddyfile & script syntax
└── frontend/
    ├── Dockerfile.prod                 # New: multi-stage node:20-alpine build → caddy:2-alpine runtime
    ├── index.html                      # Update: viewport-fit=cover, manifest, apple-touch-icon, theme-color, meta tags
    ├── public/
    │   ├── manifest.webmanifest        # New: standalone PWA manifest
    │   ├── sw.js                       # New: minimal network-only `/api/*`, network-first nav + offline shell SW
    │   ├── offline.html                # New: self-contained Warm Study Room offline page
    │   └── icons/
    │       ├── sightline-knight.svg    # New: crisp Sightline Knight SVG favicon
    │       ├── icon-192.png            # New: 192×192 standard icon
    │       ├── icon-512.png            # New: 512×512 standard icon
    │       ├── icon-maskable-512.png   # New: 512×512 maskable icon (safe-zone inset)
    │       └── apple-touch-icon.png    # New: 180×180 opaque `#141311` Apple icon
    └── src/
        ├── main.tsx                    # Update: register `/sw.js` in `import.meta.env.PROD` only
        ├── index.css                   # Update: safe-area utility helpers (`100dvh`, safe-area padding)
        ├── api/
        │   ├── types.ts                # Update: `AuthMode`, `AuthStatusResponse`
        │   └── client.ts               # Update: `credentials: "same-origin"`, `getAuthStatus`, `login`, `logout`, `ApiError.code/retryAfterSec`, global `401` handler (exempting `/api/auth/*`)
        ├── components/
        │   ├── SignInView.tsx          # New: Warm Study Room single-passphrase sign-in screen
        │   ├── TopStudioBar.tsx        # Update: outer sticky `<header>` w/ `pt-[env(safe-area-inset-top,0px)]` wrapping `h-[52px]` nav row + quiet `Sign out`
        │   └── coach/
        │       └── FloatingCoachDrawer.tsx # Update: safe-area bottom clearance + `100dvh` minus safe-area height
        ├── App.tsx                     # Update: thin `<AuthGate>` mounting `<AuthenticatedWorkspace />` ONLY when authenticated (preserves deep links & guarantees clean teardown)
        └── __tests__/
            └── authAndPwa.test.tsx     # New: frontend auth boot, login/error/429, 401 redirect, sign-out, manifest/SW invariants
```

**Structure Decision**: Extends the existing two-package modular monolith (`backend/` + `frontend/`) with thin `deploy/` (`Caddyfile`) and `scripts/` (`backup-db.sh`, `restore-db.sh`, `generate_pwa_icons.py`) directories. Zero new top-level frameworks or services beyond the Caddy edge container.

---

## Complexity Tracking

No Constitution violations or exceptions. Every architectural decision chooses the simplest secure approach (stdlib `scrypt`, stateless HMAC cookie, single uvicorn worker, vanilla SW, single Caddy edge container, zero DB migrations).
