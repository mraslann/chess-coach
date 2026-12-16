# Technical & Security Research: Spec 010 — Cloud Deployment Packaging, Personal Auth & Installable Mobile PWA

**Feature Branch**: `010-cloud-deploy-pwa`
**Date**: 2026-12-16
**Spec**: [spec.md](./spec.md)

---

## 1. Codebase Security Audit Findings (Pre-Design)

Auditing every FastAPI router under `backend/app/api/` revealed **three existing endpoints that bypassed `get_local_user`** and one public endpoint exposing internal diagnostics:

| Endpoint | File | Current Auth Dependency | Risk in `AUTH_MODE=password` | Resolution in Spec 010 |
|---|---|---|---|---|
| `POST /api/accounts/chesscom` | `backend/app/api/accounts.py:124` | None (called `ensure_default_local_user(db)` manually) | Unauthenticated attacker could link/trigger Chess.com sync | Wire `Depends(get_current_user)` AND enforce app-level `/api/*` auth middleware |
| `POST /api/analysis/evaluate-position` | `backend/app/api/analysis.py:112` | None | Unauthenticated CPU DoS against interactive Stockfish subprocess | Wire `Depends(get_current_user)` AND enforce app-level `/api/*` auth middleware |
| `GET /api/coach/status` | `backend/app/api/coach.py:86` | None | Leaks configured LLM provider/model info to anonymous callers | Wire `Depends(get_current_user)` AND enforce app-level `/api/*` auth middleware |
| `GET /api/health` | `backend/app/api/health.py:21` | Intentionally public | Exposes `database.error`, `engine.path`, `engine.error`, `chesscom_user_agent.warning`, `ai_provider`, `ai_model` | Return minimal `{"status": "ok" \| "degraded"}` when unauthenticated in `password` mode; return full `HealthResponse` when authenticated or in `local` mode |

Additionally, FastAPI exposes `/docs`, `/redoc`, and `/openapi.json` by default. In `AUTH_MODE=password`, these MUST default to disabled (`docs_url=None, redoc_url=None, openapi_url=None`) unless `ENABLE_API_DOCS=true` is explicitly set.

---

## 2. Password Hashing & `.env` Interpolation Safety

- **Decision**: Use Python 3.12 standard library `hashlib.scrypt` (`n=16384`, `r=8`, `p=1`, `maxmem=32*1024*1024`, `dklen=32`) with a 16-byte `secrets.token_bytes(16)` salt and `hmac.compare_digest` verification, encoded in a **colon-delimited `$`-free format**:
  `scrypt:16384:8:1:<base64url-salt>:<base64url-dk>`
  (While also optionally parsing `$`-delimited `scrypt$n=...,r=...,p=...$<salt>$<dk>` if manually supplied and properly escaped, `python -m app.auth_cli hash-password` always emits the colon format.)
- **Rationale**:
  1. **Zero new Python dependencies** (Constitution Principle IV: Simplicity First; avoids `argon2-cffi` / `bcrypt` C-extension wheel issues on ARM64 Alpine/Debian variants).
  2. **Memory-hard & OWASP-aligned**: `scrypt(N=2^14, r=8, p=1)` requires ~16 MiB RAM per hash computation, runs in ~40–90 ms on ARM64/x86_64, and fits comfortably even on a 1 GB RAM VPS without OOM risk (whereas `N=2^17` consumes 128 MiB per login attempt).
  3. **Eliminates the Docker Compose `.env` `$`-interpolation footgun**: Docker Compose interprets `$token` inside `.env` files as variable substitution. Standard PHC strings like `$scrypt$...` or `$2b$12$...` are notoriously silently corrupted unless users double every `$` to `$$`. Using `:` as the delimiter and unpadded URL-safe Base64 (`A-Za-z0-9-_`) guarantees zero shell or Compose metacharacters.
  4. **No secret in `argv` or shell history**: `python -m app.auth_cli hash-password` prompts via `getpass.getpass()` with confirmation (or reads `--stdin` for scripted use), never via positional CLI arguments, and enforces a minimum 12-character passphrase length.
- **Alternatives considered**:
  - `argon2-cffi` / `pwdlib`: Strong KDF, but adds a compiled third-party dependency and still produces `$argon2id$...` strings vulnerable to `.env` `$`-mangling.
  - `pbkdf2_hmac`: Stdlib, but not memory-hard against GPU cracking. `hashlib.scrypt` is strictly stronger and equally zero-dependency in Python 3.12.

---

## 3. Stateless Signed Session Cookie & Instant Revocation

- **Decision**: Issue a stateless HMAC-SHA256 signed session cookie (`chesscoach_session`, `HttpOnly`, `SameSite=Lax`, `Path=/`, host-only with no `Domain`, `Secure=AUTH_COOKIE_SECURE` defaulting to `true`, fixed `Max-Age = AUTH_SESSION_TTL_DAYS * 86400`, default 30 days).
  - Payload: compact JSON `{"v":1,"sub":"local","iat":<int>,"exp":<int>}` base64url-encoded (no padding).
  - Signing key derivation:
    `signing_key = HMAC-SHA256(key=AUTH_SESSION_SECRET.encode("utf-8"), msg=b"chesscoach-session-v1:" + SHA256(AUTH_PASSWORD_HASH.encode("utf-8")).digest())`
  - Signature: base64url-encoded `HMAC-SHA256(key=signing_key, msg=payload_b64.encode("ascii"))`, verified with `hmac.compare_digest`.
- **Rationale**:
  1. **Zero Alembic DB migration**: No `sessions` table required, keeping schema parity with Spec 008 and zero migration risk during cloud rollout or backup restores.
  2. **Automatic revocation on password OR secret rotation**: Binding `signing_key` to `SHA256(AUTH_PASSWORD_HASH)` means rotating the user's password OR rotating `AUTH_SESSION_SECRET` immediately invalidates every active session cookie on every lost or old device.
  3. **Fixed TTL over rolling TTL**: Predictable maximum lifetime (30 days), zero `Set-Cookie` churn on concurrent polling `GET` requests, and clean user UX for a personal mobile PWA.
  4. **Public-multi-user ready**: The `sub` claim stores `User.slug` (`"local"` today); `get_current_user` resolves the `User` row by `sub` (and fails closed with `401` if the user does not exist), so future multi-user registration/login only needs to issue tokens with each user's `slug` or `id`.
- **Alternatives considered**:
  - Database-backed `sessions` table: Adds a new Alembic migration, DB write on every login/logout, and cleanup job — unnecessary overhead for personal single-user auth (Constitution Principle IV).
  - JWT via `PyJWT` / `python-jose`: Adds third-party dependency and algorithm-confusion attack surface (`alg: none`) when a 30-line stdlib `hmac` + `json` + `base64` implementation has only one fixed algorithm (`HMAC-SHA256`).
  - `__Host-` cookie prefix: Requires `Secure=true` strictly, which breaks `http://localhost:8080` local Docker production smoke testing when `AUTH_COOKIE_SECURE=false`. Standard host-only `chesscoach_session` with `Path=/`, no `Domain`, `HttpOnly`, `SameSite=Lax`, and `Secure=true` by default achieves equivalent host-locking over HTTPS while remaining testable locally.

---

## 4. Defense-in-Depth Auth Guard, CSRF Origin Check & Trusted-Proxy Rate Limiting

- **Decision**:
  1. **Dual-Layer Auth Enforcement**:
     - **Layer 1 (Middleware — `backend/app/auth/middleware.py`)**: When `AUTH_MODE=password`, an HTTP middleware guards ALL `/api/*` paths before routing. Only 4 exact public routes bypass cookie verification:
       - `GET` / `HEAD` `/api/health`
       - `GET` `/api/auth/status`
       - `POST` `/api/auth/login`
       - `POST` `/api/auth/logout`
       Any other `/api/*` request without a valid signed session cookie immediately receives `401 Unauthorized` (`{"detail": {"code": "auth_required", "message": "Sign in to access ChessCoach."}}`). This guarantees future endpoints (e.g., Spec 009 Lichess routes) fail closed even if a developer forgets a dependency.
     - **Layer 2 (Dependency — `get_current_user` in `backend/app/api/__init__.py`)**: Replaces `get_local_user` on EVERY protected route (including the 3 previously missing routes: `POST /api/accounts/chesscom`, `POST /api/analysis/evaluate-position`, `GET /api/coach/status`), keeping `get_local_user = get_current_user` as a backward-compatible alias. In `local` mode it returns `ensure_default_local_user(db)`; in `password` mode it verifies the session cookie (or reads verified `request.state.auth_user_slug`) and resolves the `User` row.
  2. **CSRF / Origin Validation (Middleware)**:
     - Enforced on ALL state-changing requests (`POST`, `PUT`, `PATCH`, `DELETE`) under `/api/*` when `AUTH_MODE=password` (including login and logout to prevent login/logout CSRF).
     - Checks `Origin` header first; falls back to origin extracted from `Referer`; if both absent, permits ONLY when `Sec-Fetch-Site: same-origin` is present, otherwise rejects with `403 Forbidden`.
     - Computes expected target origin from effective scheme (`X-Forwarded-Proto` honored ONLY from trusted proxy peers, else `request.url.scheme`) + effective host (`X-Forwarded-Host` honored ONLY from trusted proxy peers, else `Host` header), plus explicit allowlist (`CORS_ORIGINS` + `AUTH_ALLOWED_ORIGINS`), normalizing default ports (`:80` for http, `:443` for https).
  3. **Trusted-Proxy Client IP Extraction & Sliding-Window Login Rate Limiter**:
     - Uvicorn runs with `--proxy-headers --forwarded-allow-ips="${UVICORN_FORWARDED_ALLOW_IPS:-127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16}"` (verified via Uvicorn 0.31+ CIDR support in `ProxyHeadersMiddleware`).
     - Additionally, `extract_client_ip(request, settings)` independently parses `AUTH_TRUSTED_PROXIES` CIDRs and performs **right-to-left peeling** of `X-Forwarded-For` ONLY when the direct peer IP is trusted (preventing header spoofing both in production AND in ASGI `TestClient` tests where Uvicorn's middleware isn't active).
     - `LoginRateLimiter` maintains a thread-safe (`threading.Lock`), memory-bounded (`max_tracked_ips=10_000`) dict of client-IP failure timestamps. Default: `5` failed attempts per `900s` window. Lockout checks run **before** `scrypt` verification to prevent CPU DoS; successful sign-in clears that IP's failure record; locked-out responses return `429 Too Many Requests` with standard `Retry-After` integer header and structured JSON detail.
- **Rationale**: Combines OWASP-recommended SameSite cookies + Origin verification + right-to-left proxy peeling + pre-KDF rate limiting with zero external infrastructure (no Redis needed).
- **Alternatives considered**:
  - Double-submit CSRF cookie token: Extra frontend header plumbing and cookie sync complexity for zero extra security over `SameSite=Lax` + strict `Origin`/`Referer`/`Sec-Fetch-Site` validation on a modern JSON SPA.

---

## 5. Multi-Arch Container Packaging, Single Uvicorn Worker & Caddy 2 Edge Proxy

- **Decision**:
  - **`backend/Dockerfile`**: `python:3.12-slim` (multi-arch `amd64` + `arm64`), installs native Debian `stockfish` via `apt-get` (available on both `amd64` and `arm64` at `/usr/games/stockfish`), creates non-root user `chesscoach` (`UID 10001`), copies application + Alembic files, installs package, uses a small `backend/entrypoint.sh` that runs `alembic upgrade head` (for web mode) before `exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 --proxy-headers --forwarded-allow-ips="${UVICORN_FORWARDED_ALLOW_IPS:-...}"`.
  - **Why `--workers 1` for `uvicorn`**: `backend` holds three intentionally in-process components: `SyncManager` active sync tasks (`self._tasks`), `InteractivePositionEvaluator` long-lived Stockfish subprocess (`STOCKFISH_INTERACTIVE_HASH_MB` RAM), and `LoginRateLimiter`. Running multiple uvicorn workers would duplicate Stockfish memory, break active-sync tracking across requests, and fragment rate-limit counters. CPU-heavy batch analysis is already isolated in the separate `worker` container (`python -m app.worker`), making `--workers 1` the exact right modular-monolith configuration.
  - **`frontend/Dockerfile.prod` + `deploy/Caddyfile`**:
    - Multi-stage `node:20-alpine` (`npm ci && npm run build`) → `caddy:2-alpine` (both official multi-arch `amd64` + `arm64` images).
    - `deploy/Caddyfile` uses site address `{$APP_SITE_ADDRESS::80}`:
      - Setting `APP_SITE_ADDRESS=chess.example.com` automatically enables Let's Encrypt HTTPS + HTTP→HTTPS redirect.
      - Setting `APP_SITE_ADDRESS=:80` runs cleanly in HTTP mode for Cloudflare Tunnel or localhost production smoke testing (`http://localhost:8080`).
    - Uses mutually exclusive `handle /api/* { reverse_proxy backend:8000 }` and `handle { root * /srv; try_files {path} /index.html; file_server }` blocks (verified against Caddy 2 directive ordering docs so `try_files` never hijacks `/api/*`).
    - Cache headers:
      - `/assets/*`: `Cache-Control "public, max-age=31536000, immutable"`
      - `/icons/*`: `Cache-Control "public, max-age=604800"`
      - `/index.html`, `/`, `/manifest.webmanifest`, `/sw.js`, `/offline.html`: `Cache-Control "no-cache"`
    - Security headers: `X-Content-Type-Options "nosniff"`, `Referrer-Policy "strict-origin-when-cross-origin"`, `X-Frame-Options "DENY"`, `Permissions-Policy "camera=(), microphone=(), geolocation=()"`, and removing `Server` header (`-Server`). Note: We intentionally avoid a restrictive `Content-Security-Policy` that would break `chessground` inline `transform` styles and `data:image/svg+xml` piece/chevron assets unless carefully tested; baseline non-breaking security headers are applied cleanly.
    - Persists `caddy_data:/data` and `caddy_config:/config` volumes so Let's Encrypt certificates survive container rebuilds without hitting ACME rate limits.
  - **`docker-compose.prod.yml`**:
    - `db`, `backend`, `worker` sit strictly on an internal Docker bridge network with ZERO `ports:` published to the host.
    - Only `web` publishes `${HTTP_BIND:-0.0.0.0}:${HTTP_PORT:-80}:80` and `${HTTPS_BIND:-0.0.0.0}:${HTTPS_PORT:-443}:443` (making Cloudflare Tunnel `127.0.0.1:8080` binding a 1-line env change!).
    - Every service specifies `logging: driver: json-file, options: { max-size: "10m", max-file: "3" }`, `restart: unless-stopped`, `mem_limit` via configurable env vars, and `healthcheck`.
    - `worker` runs with `depends_on: backend: condition: service_healthy` so `alembic upgrade head` completes once inside `backend` before `worker` starts polling Postgres.
- **Alternatives considered**:
  - `nginx` + `certbot` sidecar: Two containers, manual cron renewal hooks, more brittle TLS setup than Caddy 2's built-in ACME automation.
  - `gunicorn -k uvicorn.workers.UvicornWorker`: Unnecessary extra dependency when `--workers 1` is required; `uvicorn` directly has lower RAM overhead on 1 GB VMs.

---

## 6. Installable Mobile PWA & Zero-API-Cache Service Worker

- **Decision**:
  - **Deterministic Sightline Knight PNG Icon Generator (`scripts/generate_pwa_icons.py`)**: Pure Python script (zero external image-library dependencies required during Docker builds; outputs committed statically under `frontend/public/icons/`). Renders exact anti-aliased Sightline Knight geometry from `frontend/src/components/BrandMark.tsx`:
    - `frontend/public/icons/sightline-knight.svg`
    - `frontend/public/icons/icon-192.png` (`192×192`, `purpose: "any"`)
    - `frontend/public/icons/icon-512.png` (`512×512`, `purpose: "any"`)
    - `frontend/public/icons/icon-maskable-512.png` (`512×512`, `purpose: "maskable"`, full-bleed `#141311` background with Sightline Knight scaled to ~72% centered inside the W3C 80% safe circle so Android circular/squircle masks never clip the brass border)
    - `frontend/public/icons/apple-touch-icon.png` (`180×180`, opaque full-bleed `#141311` background — prevents iOS transparent-pixel black fill)
  - **Service Worker (`frontend/public/sw.js`)**:
    - Registered ONLY when `import.meta.env.PROD && "serviceWorker" in navigator` inside `frontend/src/main.tsx` (zero interference with Vite HMR dev server).
    - **Hard rule**: `if (request.method !== "GET" || url.origin !== self.location.origin || url.pathname.startsWith("/api/")) return;` — `/api/*` is 100% network-only and NEVER enters Cache Storage.
    - **Navigations (`request.mode === "navigate"`)**: Network-first; on network error, return pre-cached `/offline.html` (standalone self-contained Warm Study Room HTML page with inline Sightline Knight SVG and "Try again" button).
    - **Hashed assets & icons (`/assets/*`, `/icons/*`)**: Cache-first with background/miss populate of `200` same-origin responses.
    - **Manifest / SW**: Network-first (also served `Cache-Control: no-cache` by Caddy).
    - **Update lifecycle**: `install` pre-caches `/offline.html` + `/icons/icon-192.png` + `/icons/sightline-knight.svg` and calls `self.skipWaiting()`; `activate` deletes old cache keys and calls `self.clients.claim()`.
  - **Safe-Area Ergonomics**:
    - `viewport-fit=cover` + `apple-mobile-web-app-status-bar-style="black-translucent"` + `theme-color="#121110"`.
    - `TopStudioBar`: top padding `pt-[env(safe-area-inset-top,0px)]` on the `#161513` sticky header shell while keeping the inner nav row `h-[52px]`.
    - `FloatingCoachDrawer`: launcher button and drawer bottom offset + footer input padding incorporate `env(safe-area-inset-bottom, 0px)`.
    - `App.tsx`: `min-h-[100dvh]` / `h-[100dvh]` so mobile Safari viewport height adjusts cleanly.
- **Alternatives considered**:
  - `vite-plugin-pwa` / Workbox: Adds heavy build-time plugin and Workbox runtime abstractions with complex default precaching rules that can accidentally cache HTML or API routes if misconfigured. A ~70-line, crystal-clear, auditable vanilla `sw.js` aligns far better with Constitution Principle IV (Simplicity First) and security auditability.

---

## 7. Backup & Restore Mechanics (`pg_dump` / `pg_restore`)

- **Decision**:
  - `scripts/backup-db.sh`: Runs `pg_dump --format=custom --compress=6 --no-owner --no-acl` inside the running `db` container (`docker compose ... exec -T db ...`), writing to `<output>.dump.tmp` under `umask 077` and atomically moving to `<output>.dump` on exit 0 (with `trap` cleanup of `.tmp`), generating `<output>.dump.sha256`, and querying row counts for `games`, `game_plies`, `training_drills`, `linked_accounts`, and `alembic_version`.
  - `scripts/restore-db.sh`: Validates dump readability + optional `.sha256` verification FIRST, checks if target `games` table is non-empty (aborting unless `--force` is passed), stops `worker` and `backend` via `docker compose ... stop worker backend`, terminates lingering sessions if `--force`, restores via `pg_restore --clean --if-exists --no-owner --no-acl --single-transaction --exit-on-error`, runs `docker compose ... run --rm --no-deps backend alembic upgrade head`, starts `backend` and `worker` and waits for `backend` healthcheck, then prints verified post-restore row counts.
- **Rationale**: Custom-format (`-Fc`) compressed dumps are ~5–10× smaller than plain SQL for 5,500+ PGN + ply tables (making `scp` to Oracle Cloud take seconds), support `--single-transaction --clean --if-exists` atomic restores, and strip role ownership (`--no-owner --no-acl`) so restoring between different `POSTGRES_USER` names succeeds cleanly.
- **Alternatives considered**:
  - Plain `.sql.gz` dump: Cannot use `pg_restore --clean --if-exists` cleanly and is harder to inspect/restore selectively.
  - Copying raw `pgdata` volume directory: Unsafe on a live Postgres instance and architecture/version-fragile across `amd64 → arm64` migrations (`pg_dump`/`pg_restore` is 100% architecture-independent across x86_64 laptop → ARM64 Oracle Cloud VM!).
