# Tasks: Spec 010 — Cloud Deployment Packaging, Personal Auth & Installable Mobile PWA

**Input**: Design documents from `/specs/010-cloud-deploy-pwa/`
**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, `contracts/api.md`

**Tests**: Test-first verification is explicitly required by Constitution Principle VI (`TDD where practical` + fresh test, lint, typecheck, production Docker smoke, backup/restore parity, and Playwright desktop/mobile PWA QA before completion).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Maps each user story phase to `spec.md` (`US1`–`US5`)

---

## Phase 1: Setup (Shared Repository Hygiene)

**Purpose**: Prepare ignore rules and directory scaffolding for production packaging, scripts, and PWA static assets without breaking local development.

- [ ] T001 Update `.gitignore` to track `!.env.prod.example` while ignoring `backups/`, `*.dump`, `*.dump.tmp`, and `*.dump.sha256`
- [ ] T002 [P] Update `.dockerignore` to exclude `backups/`, `specs/`, `docs/`, and `.env.prod` from Docker build contexts while preserving `deploy/Caddyfile`

---

## Phase 2: Foundational (Blocking Auth Configuration & Crypto Primitives)

**Purpose**: Establish 12-factor auth settings, stdlib scrypt password hashing, stateless HMAC-SHA256 session cookies, and bounded trusted-proxy rate limiting required before any US1 route or UI work begins.

**⚠️ CRITICAL**: Write tests first (T003) and verify they fail before implementing T004–T008.

- [ ] T003 [P] Write failing unit tests for password hashing (`maxmem=64MiB`, `128*n*r<=32MiB` startup bound, `$`-free colon format + PHC compatibility), stateless session signing/expiry/password-rotation revocation, single-source-of-truth trusted-proxy header (`X-Forwarded-Proto` first comma-value, `X-Forwarded-Host`, right-to-left `X-Forwarded-For`) parsing, bounded rate-limit eviction, fail-closed `create_app()` startup validation (while `Settings()` alone succeeds for worker/CLI), and CLI helper in `backend/tests/test_auth_crypto_and_cli.py`
- [ ] T004 Implement stdlib `hashlib.scrypt` (`maxmem=64*1024*1024`) password hashing, verification, and strict parser validating `PasswordHashRecord.algorithm`, `PasswordHashRecord.n`, `PasswordHashRecord.r`, `PasswordHashRecord.p`, `PasswordHashRecord.salt`, `PasswordHashRecord.derived_key`, and `128 * n * r <= 32 * 1024 * 1024` (per `data-model.md`) in `backend/app/auth/passwords.py`
- [ ] T005 [P] Implement stateless HMAC-SHA256 session token signing/verification bound to `AUTH_SESSION_SECRET` + `SHA256(AUTH_PASSWORD_HASH)` and cookie helpers validating `SessionTokenPayload.version`, `SessionTokenPayload.subject`, `SessionTokenPayload.issued_at`, `SessionTokenPayload.expires_at`, and `SessionCookieAttributes` (per `data-model.md`) in `backend/app/auth/session.py`
- [ ] T006 [P] Implement single-source-of-truth trusted-proxy parsing (`X-Forwarded-Proto` first trimmed comma-separated value, `X-Forwarded-Host`, right-to-left `X-Forwarded-For` checked against real TCP peer `request.client.host`) and bounded sliding-window `LoginRateLimiter` enforcing `LoginRateLimitState.entries`, `LoginRateLimitState.max_attempts`, `LoginRateLimitState.window_sec`, `LoginRateLimitState.max_tracked_ips`, and `LoginRateLimitState.retry_after_sec` (per `data-model.md`) in `backend/app/auth/rate_limit.py`
- [ ] T007 Add auth settings fields (`AuthConfiguration.auth_mode`, `AuthConfiguration.auth_password_hash`, `AuthConfiguration.auth_session_secret`, `AuthConfiguration.auth_session_ttl_days`, `AuthConfiguration.auth_cookie_name`, `AuthConfiguration.auth_cookie_secure`, `AuthConfiguration.auth_rate_limit_max_attempts`, `AuthConfiguration.auth_rate_limit_window_sec`, `AuthConfiguration.auth_trusted_proxies`, `AuthConfiguration.auth_allowed_origins`, `AuthConfiguration.enable_api_docs` per `data-model.md`) in `backend/app/config.py` (NO fail-closed validation inside `Settings` init so worker/alembic/CLI remain isolated) and fail-closed `validate_auth_settings()` in `backend/app/auth/__init__.py`
- [ ] T008 Implement non-echoing `python -m app.auth_cli` (`hash-password [--stdin]` enforcing `>= 12` chars and emitting `$`-free colon scrypt format, plus `generate-secret`) per `contracts/api.md` in `backend/app/auth_cli.py`

**Checkpoint**: `pytest backend/tests/test_auth_crypto_and_cli.py` passes cleanly.

---

## Phase 3: User Story 1 — Personal Cloud Sign-In & Zero-Friction Local Mode (Priority: P1) 🎯 MVP

**Goal**: Protect every private `/api/*` endpoint in `AUTH_MODE=password` with defense-in-depth auth + CSRF Origin checks, redact unauthenticated `/api/health`, disable public API docs in `password` mode, and deliver the Warm Study Room `<SignInView />`, global `401` handling, and quiet `Sign out` flow — while keeping `AUTH_MODE=local` 100% zero-friction.

**Independent Test**: Run backend security tests (`test_auth_api_security.py`), full existing 221-test suite in `local` mode, and frontend auth tests (`authAndPwa.test.tsx`).

### Tests for User Story 1 ⚠️

- [ ] T009 [P] [US1] Write failing integration & security tests covering `GET /api/auth/status`, `POST /api/auth/login` (200/401/403/429/400), `POST /api/auth/logout`, complete `/api/*` protection (explicitly including `POST /api/accounts/chesscom`, `POST /api/analysis/evaluate-position`, `GET /api/coach/status`), CSRF Origin/Referer/Sec-Fetch-Site rejection, CORS preflight `OPTIONS` ordering, spoofed `X-Forwarded-For` immunity, password/secret rotation revocation, `GET` + `HEAD /api/health` redaction & TTL engine-probe cache (verifying repeated calls invoke `engine_health_fn` only once within TTL), `/docs` disablement in `password` mode, and `local` mode zero-regression in `backend/tests/test_auth_api_security.py`
- [ ] T010 [P] [US1] Write failing frontend unit tests for `local` mode direct boot, `password` mode `<AuthGate>` gating (verifying zero private API fetches before auth and clean unmount teardown on sign-out/`401`), wrong-passphrase error (ensuring `/api/auth/*` `401` does not fire session-expired), `429` countdown message, global `401` session-expired recovery preserving deep-link URL, and Account popover / onboarding `Sign out` flow in `frontend/src/__tests__/authAndPwa.test.tsx`

### Backend Implementation for User Story 1

- [ ] T011 [US1] Add `AuthStatusResponse`, `LoginRequest`, and `MinimalHealthResponse` Pydantic schemas per `contracts/api.md` in `backend/app/schemas.py`
- [ ] T012 [US1] Refactor `get_local_user` to `get_current_user` (resolving `User` by verified session `sub` in `password` mode or default local user in `local` mode, keeping `get_local_user = get_current_user` alias) in `backend/app/api/__init__.py`
- [ ] T013 [US1] Implement defense-in-depth HTTP middleware guarding `/api/*` (strict 4-route public allowlist) and enforcing Origin/Referer/`Sec-Fetch-Site` CSRF validation on `POST`/`PUT`/`PATCH`/`DELETE` in `password` mode in `backend/app/auth/middleware.py`
- [ ] T014 [US1] Implement `GET /api/auth/status`, synchronous (`def`, threadpool-executed) `POST /api/auth/login` (with rate-limit check before `scrypt`, `Retry-After` header, cookie issuance), and `POST /api/auth/logout` per `contracts/api.md` in `backend/app/api/auth.py`
- [ ] T015 [US1] Update `/api/health` to `@router.api_route("/health", methods=["GET", "HEAD"], response_model=HealthResponse | MinimalHealthResponse)` using an app-scoped lock-protected TTL cache (`30s` healthy / `5s` degraded) around `engine_health_fn()` and returning `MinimalHealthResponse` (`{"status": "ok" | "degraded"}`) when unauthenticated in `password` mode in `backend/app/api/health.py`
- [ ] T016 [US1] Wire `Depends(get_current_user)` on all protected routes — explicitly closing `POST /api/accounts/chesscom`, `POST /api/analysis/evaluate-position`, and `GET /api/coach/status` — across `backend/app/api/accounts.py`, `backend/app/api/analysis.py`, `backend/app/api/coach.py`, `backend/app/api/games.py`, `backend/app/api/overview.py`, `backend/app/api/study.py`, and `backend/app/api/training.py`
- [ ] T017 [US1] Wire fail-closed `validate_auth_settings()`, `LoginRateLimiter` + lock-protected `HealthProbeCache` on `application.state`, `AuthMiddleware` registered **before** `CORSMiddleware` (Starlette LIFO puts `CORSMiddleware` outermost), `auth_router`, and `enable_api_docs` gating (`/docs`, `/redoc`, `/openapi.json`) inside `create_app()` in `backend/app/main.py`

### Frontend Implementation for User Story 1

- [ ] T018 [P] [US1] Add `AuthMode` and `AuthStatusResponse` types in `frontend/src/api/types.ts` and implement explicit `credentials: "same-origin"`, `getAuthStatus`, `login`, `logout`, `ApiError.code`/`retryAfterSec`, and global `onUnauthorized` (`401`) handler (strictly exempting `/api/auth/*`) in `frontend/src/api/client.ts`
- [ ] T019 [P] [US1] Build Warm Study Room `<SignInView />` (Sightline Knight mark, single passphrase input with Show/Hide toggle, brass primary button, inline wrong-passphrase / session-expired / `429` countdown errors, non-affiliation notice, strictly compliant with `docs/BRAND.md`) in `frontend/src/components/SignInView.tsx`
- [ ] T020 [US1] Add quiet **Sign out** action to the Account popover (and to the right side of the header when `authMode === "password"` and no Chess.com account is linked yet) in `frontend/src/components/TopStudioBar.tsx`
- [ ] T021 [US1] Split `frontend/src/App.tsx` into a thin `<AuthGate>` (`App`) checking `GET /api/auth/status` first and mounting `<AuthenticatedWorkspace />` ONLY when `authenticated === true` (preserving URL deep links across sign-in, preventing pre-auth fetches, and guaranteeing clean unmount teardown on sign-out or global `401`)

**Checkpoint**: User Story 1 passes `pytest` (including all existing 221+ tests in `local` mode + new `test_auth_api_security.py`), `vitest`, `tsc --noEmit`, and `ruff`.

---

## Phase 4: User Story 2 — Portable Multi-Arch Production Packaging & Automatic HTTPS (Priority: P1)

**Goal**: Deliver hardened, multi-arch (`arm64` + `amd64`) production containers (`backend/Dockerfile`, `frontend/Dockerfile.prod`), dual-mode Caddy 2 reverse proxy (`deploy/Caddyfile`), and internal-network `docker-compose.prod.yml` + `.env.prod.example` with tunable low-RAM/high-RAM engine presets and log rotation.

**Independent Test**: Validate static config invariants (`test_deploy_packaging.py`) and run live `docker compose -f docker-compose.prod.yml` smoke test in HTTP `:80` mode confirming only `web` exposes host ports, non-root backend runs Stockfish cleanly, cache/security headers match contract, and `/api/*` proxies cleanly without SPA hijack.

### Tests for User Story 2 ⚠️

- [ ] T022 [P] [US2] Write static configuration & security invariant tests checking `docker-compose.prod.yml` (zero host ports on `db`/`backend`/`worker`, `AUTH_MODE` defaults to `password`, `CORS_ORIGINS` defaults to empty `""`, `worker` mounts zero auth secrets, `web` depends on `backend: service_healthy`, pure-Python `worker` healthcheck & Caddy admin `web` healthcheck, memory limits & log rotation on all 4 services, persistent `caddy_data`/`pgdata` volumes), `deploy/Caddyfile` (global `trusted_proxies static`, `handle /api/*` precedes SPA fallback, cache & security headers), and `backend/Dockerfile` (`USER chesscoach`, `CMD ["/app/entrypoint.sh"]`, zero `ENTRYPOINT` override) in `backend/tests/test_deploy_packaging.py`

### Implementation for User Story 2

- [ ] T023 [US2] Create safe production startup script with command passthrough (`if [ "$#" -gt 0 ]; then exec "$@"; fi`) followed by `alembic upgrade head` and `exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1` (NO `--proxy-headers`) in `backend/entrypoint.sh`, and harden `backend/Dockerfile` with dedicated non-root `chesscoach` user (`UID 10001`), multi-arch Stockfish, and `CMD ["/app/entrypoint.sh"]`
- [ ] T024 [P] [US2] Create dual-mode Caddy 2 reverse proxy config (`servers { trusted_proxies static {$CADDY_TRUSTED_PROXIES:127.0.0.1/32 ::1/128} }`, `{$APP_SITE_ADDRESS::80}`, `handle /api/*` reverse proxy, SPA `try_files` fallback, immutable `/assets/*`, `no-cache` on `index.html`/`manifest.webmanifest`/`sw.js`/`offline.html`, baseline security headers) in `deploy/Caddyfile`
- [ ] T025 [P] [US2] Create multi-stage `node:20-alpine` → `caddy:2-alpine` production image copying Vite `dist/` to `/srv` and `deploy/Caddyfile` to `/etc/caddy/Caddyfile` in `frontend/Dockerfile.prod`
- [ ] T026 [US2] Create hardened 4-service production Compose stack implementing `ProductionContainerTopology` (per `data-model.md`: internal-only `db`/`backend`/`worker`, zero auth secrets on `worker`, `web` `depends_on: backend: service_healthy`, `AUTH_MODE=${AUTH_MODE:-password}`, `CORS_ORIGINS=${CORS_ORIGINS:-}`, Caddy loopback admin `web` healthcheck, pure-Python `/proc/1/cmdline` + Stockfish `worker` healthcheck, tunable memory limits & engine vars, `json-file` log rotation, `caddy_data`/`caddy_config`/`pgdata` volumes) in `docker-compose.prod.yml`
- [ ] T027 [P] [US2] Create documented production environment template with empty `CORS_ORIGINS=`, `CADDY_TRUSTED_PROXIES`, optional `AUTH_ALLOWED_ORIGINS`, URL-safe `POSTGRES_PASSWORD` generation guidance (`openssl rand -hex 24` / `auth_cli generate-secret`), Oracle Cloud ARM64 defaults, 1 GB VPS low-RAM preset comments, Cloudflare Tunnel notes, and `AUTH_PASSWORD_HASH` / `AUTH_SESSION_SECRET` generation instructions in `.env.prod.example`

**Checkpoint**: `docker compose -f docker-compose.prod.yml --env-file ... config` validates cleanly, `test_deploy_packaging.py` passes, and live production build serves cleanly over HTTP test mode.

---

## Phase 5: User Story 3 — Installable Mobile Phone App (PWA) (Priority: P2)

**Goal**: Ship deterministic Sightline Knight PWA icons (`180`, `192`, `512`, `maskable-512`, SVG), standalone Web App Manifest, mobile safe-area framing for notch & home indicator, Warm Study Room `/offline.html`, and a minimal production-only Service Worker that strictly never caches `/api/*`.

**Independent Test**: Verify icon dimensions/alpha via Python test, validate manifest & SW routing logic in `vitest`, and run Playwright `375px` mobile verification against the production build confirming manifest load, icon rendering, safe-area layout, `0` `/api/*` Cache Storage entries, and offline fallback screen.

### Tests for User Story 3 ⚠️

- [ ] T028 [P] [US3] Extend `frontend/src/__tests__/authAndPwa.test.tsx` with tests asserting `manifest.webmanifest` fields (`PWAManifestContract.*`), `sw.js` strict `/api/*` bypass & offline fallback rules, and safe-area CSS/meta hooks, plus add PNG dimension/opaque-Apple-icon assertions in `backend/tests/test_deploy_packaging.py`

### Implementation for User Story 3

- [ ] T029 [P] [US3] Write deterministic zero-dependency Sightline Knight icon generator in `scripts/generate_pwa_icons.py` and generate static icons (`sightline-knight.svg`, `icon-192.png`, `icon-512.png`, `icon-maskable-512.png`, opaque `#141311` `apple-touch-icon.png` per `data-model.md`) into `frontend/public/icons/`
- [ ] T030 [P] [US3] Create `frontend/public/manifest.webmanifest` implementing `PWAManifestContract.name`, `PWAManifestContract.short_name`, `PWAManifestContract.start_url`, `PWAManifestContract.scope`, `PWAManifestContract.display`, `PWAManifestContract.background_color`, `PWAManifestContract.theme_color`, and `PWAManifestContract.icons` (per `data-model.md`)
- [ ] T031 [P] [US3] Create self-contained Warm Study Room offline page in `frontend/public/offline.html` and minimal Service Worker enforcing `ServiceWorkerCachePolicy` (per `data-model.md`: strict `pathname === "/api" || pathname.startsWith("/api/")` bypass, network-first navigations with `/offline.html` fallback, cache-first `/assets/*` & `/icons/*`, old-cache purge on `activate`) in `frontend/public/sw.js`
- [ ] T032 [US3] Update `frontend/index.html` with `viewport-fit=cover`, `theme-color`, `manifest`, `apple-touch-icon`, `apple-mobile-web-app-capable`, `apple-mobile-web-app-status-bar-style="black-translucent"`, and register `/sw.js` strictly under `import.meta.env.PROD` in `frontend/src/main.tsx`
- [ ] T033 [US3] Add mobile safe-area inset handling (`pt-[env(safe-area-inset-top,0px)]` on an outer sticky `<header>` wrapping the `h-[52px]` inner nav row in `frontend/src/components/TopStudioBar.tsx`, bottom clearance + `100dvh` minus top/bottom safe-area height in `frontend/src/components/coach/FloatingCoachDrawer.tsx`, and `100dvh`/safe-area helpers in `frontend/src/index.css` & `frontend/src/App.tsx`)

**Checkpoint**: Production frontend build (`npm run build`) bundles `manifest.webmanifest`, `sw.js`, `offline.html`, and all 5 icons cleanly; mobile `375px` Playwright check passes.

---

## Phase 6: User Story 4 — One-Command Archive Backup & Safe Restore (Priority: P2)

**Goal**: Provide reliable, checksum-verified, lock-free `scripts/backup-db.sh` and `scripts/restore-db.sh` scripts for migrating existing 5,500+ analyzed games to the cloud and taking repeatable backups safely.

**Independent Test**: Run shell syntax checks (`bash -n`) and execute a real Postgres 16 backup → tampered-checksum rejection → non-empty no-`--force` refusal → `--force` atomic restore round-trip verifying 100% exact row-count parity.

### Tests for User Story 4 ⚠️

- [ ] T034 [P] [US4] Add shell syntax (`bash -n`), permission (`+x`), and CLI flag/safety guard checks for `scripts/backup-db.sh` and `scripts/restore-db.sh` in `backend/tests/test_deploy_packaging.py`

### Implementation for User Story 4

- [ ] T035 [P] [US4] Implement `scripts/backup-db.sh` (`chmod +x`) implementing `BackupArtifact.dump_path`, `BackupArtifact.checksum_path`, and `BackupArtifact.row_counts` (per `data-model.md` & `contracts/api.md`: conditional `--env-file` only when supplied/existing, `umask 077`, atomic `.dump.tmp` + `trap` cleanup, `db` container `$POSTGRES_USER`/`$POSTGRES_DB` via `sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -Z6 --no-owner --no-acl'`, basename-relative `.sha256` generation, row counts, zero password echo)
- [ ] T036 [US4] Implement `scripts/restore-db.sh` (`chmod +x`) implementing `RestoreSafetyGuard.force_flag`, `RestoreSafetyGuard.checksum_verification`, and `RestoreSafetyGuard.atomic_restore` (per `data-model.md` & `contracts/api.md`: conditional `--env-file`, `dump_dir`-scoped `sha256sum -c` / `shasum -a 256 -c` fallback, non-empty DB guard without `--force`, stop `worker`+`backend`, unconditional termination of lingering DB sessions, atomic `pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner --no-acl --single-transaction --exit-on-error`, `alembic upgrade head`, restart `backend`+`worker`, post-restore row counts)

**Checkpoint**: Live Postgres 16 backup/restore round-trip passes with 100% row parity and both safety guards verified.

---

## Phase 7: User Story 5 — Cloud Deployment & Phone Install Playbook (Priority: P3)

**Goal**: Deliver a concise, copy-pasteable, 100%-accurate `docs/DEPLOY.md` covering Oracle Cloud Always Free ARM64, 1 GB low-RAM VPS tuning, Cloudflare Tunnel zero-port hosting, archive migration, phone PWA install, updates, and credential rotation.

**Independent Test**: Audit every command, path, env var, and CLI subcommand in `docs/DEPLOY.md` against actual repo files.

- [ ] T037 [US5] Author comprehensive cloud deployment & phone install playbook in `docs/DEPLOY.md` (Oracle Cloud Always Free ARM64 primary guide incl. PAYG tip, OCI VCN + Ubuntu `iptables`/`ufw` ports `80`/`443`, and URL-safe `POSTGRES_PASSWORD` generation via `openssl rand -hex 24` / `auth_cli generate-secret`; AWS/Azure `B1s`/GCP `e2-micro` 1 GB RAM + 2 GB swapfile + Hetzner fallback; Cloudflare Tunnel `$0` zero-port home hosting with `CADDY_TRUSTED_PROXIES=private_ranges` + optional `AUTH_ALLOWED_ORIGINS`; `backup-db.sh` + `scp` + `restore-db.sh` migration; iOS Safari & Android Chrome PWA install; upgrades & passphrase/secret rotation)
- [ ] T038 [P] [US5] Update `README.md` with a concise link to `docs/DEPLOY.md` and note on `AUTH_MODE` / mobile PWA

---

## Phase 8: Polish, Full Verification & Independent QA Gate

**Purpose**: Run full automated test suites, linters, live production Docker Compose smoke test, live Postgres backup/restore verification, and Playwright desktop + `375px` mobile PWA QA before Gate 2 submission.

- [ ] T039 Run full backend verification (`pytest`, `ruff check`, `ruff format --check`) in `backend/` and full frontend verification (`npm test`, `npm run typecheck`, `npm run build`) in `frontend/`
- [ ] T040 Execute end-to-end `quickstart.md` validation: live `docker-compose.prod.yml` HTTP smoke test (`AUTH_MODE=password`), curl checks for `401`/`403`/`429`/redacted `/api/health`/cache headers, and live Postgres 16 `backup-db.sh` → `restore-db.sh` parity test (strictly against an isolated test Compose project name, NEVER touching live `pgdata`)
- [ ] T041 Execute Playwright visual & functional QA against the live production Caddy stack across Desktop (`1440×900`) and Mobile (`375×812` standalone PWA emulation): Sign-In default/error/lockout, signed-in workspace + Account `Sign out`, deep-link preservation across sign-in, safe-area framing, manifest/icons load, `0` `/api/*` Cache Storage entries, and offline fallback screen
- [ ] T042 Run `code-simplifier` pass on modified Spec 010 files, re-run verification commands to confirm green after any cleanup, and commit cleanly to branch `010-cloud-deploy-pwa`

---

## Dependencies & Execution Order

### Phase Dependencies
- **Phase 1 (Setup)** → no dependencies.
- **Phase 2 (Foundational)** → depends on Phase 1; BLOCKS Phase 3 (US1).
- **Phase 3 (US1 — Auth)** → depends on Phase 2; delivers the core security MVP.
- **Phase 4 (US2 — Prod Packaging)** → can be authored in parallel with Phase 3 after Phase 2 (`backend/entrypoint.sh` depends only on existing `alembic`/`uvicorn`), verified live once US1 is merged.
- **Phase 5 (US3 — Mobile PWA)** → independent of backend auth; touches `TopStudioBar.tsx` and `App.tsx`, so sequence T033 right after T020/T021 to avoid merge conflicts.
- **Phase 6 (US4 — Backup/Restore)** → fully independent of US1/US3; depends only on `docker-compose.prod.yml` naming from US2.
- **Phase 7 (US5 — Playbook)** → authored after US1–US4 file paths and flags are finalized so every command is 100% verified.
- **Phase 8 (Polish & Verification)** → depends on Phases 1–7 completion.

### Parallel Opportunities
- Inside Phase 2: T004 (`passwords.py`), T005 (`session.py`), and T006 (`rate_limit.py`) are completely independent files and can run in parallel.
- Inside Phase 3: Backend tests (T009) & frontend tests (T010) in parallel; frontend `client.ts` (T018) & `SignInView.tsx` (T019) in parallel with backend routes.
- Inside Phase 4: `deploy/Caddyfile` (T024), `frontend/Dockerfile.prod` (T025), and `.env.prod.example` (T027) in parallel.
- Inside Phase 5: Icon generator (T029), `manifest.webmanifest` (T030), and `sw.js`/`offline.html` (T031) in parallel.

### MVP Scope
- **Phase 1 + Phase 2 + Phase 3 (US1) + Phase 4 (US2)** form the complete, deployable, HTTPS-protected personal cloud MVP. US3 (Mobile PWA), US4 (Backup/Restore), and US5 (Playbook) layer cleanly on top with zero rework.
