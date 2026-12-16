# Data Model, Configuration & Runtime Contracts: Spec 010

**Feature Branch**: `010-cloud-deploy-pwa`
**Date**: 2026-12-16
**Spec**: [spec.md](./spec.md) | **Research**: [research.md](./research.md)

---

## 1. Database Schema Impact

**Zero Alembic Migrations Required.**

Spec 010 reuses the existing canonical `users` table (`backend/app/models.py:59`) with zero DDL changes:
- `User.id` (`Integer`, PK)
- `User.slug` (`String(64)`, `UNIQUE`, `NOT NULL`; default personal row `slug = "local"`)
- `User.display_name` (`String(120)`, `NOT NULL`)

All authenticated session tokens carry `sub = User.slug`, and `get_current_user` resolves the `User` row by `User.slug`, preserving 100% compatibility with Spec 001–008 tables and leaving a clean extension point for future multi-user credentials.

---

## 2. Entity: `AuthConfiguration` (`backend/app/config.py`)

Loaded via Pydantic `Settings` (12-factor environment variables). Fail-closed auth validation (`validate_auth_settings()`) runs **strictly inside `create_app()` (`backend/app/main.py`)** and NEVER inside `Settings` initialization, so `worker`, `alembic`, and `auth_cli` never fail on missing HTTP auth secrets.

| Field (`Entity.field`) | Env Var | Type & Constraints | Default | Fail-Closed Validation Rules (`auth_mode == "password"`) |
|---|---|---|---|---|
| `AuthConfiguration.auth_mode` | `AUTH_MODE` | `Literal["local", "password"]` | `"local"` (local dev); `"password"` (prod compose) | Invalid strings fail immediately on `Settings` load. |
| `AuthConfiguration.auth_password_hash` | `AUTH_PASSWORD_HASH` | `str \| None` | `None` | **Required non-empty** when `auth_mode == "password"`. Must parse validly as `PasswordHashRecord` with safe work factors (`n >= 16384`, `r >= 8`, `p >= 1`). |
| `AuthConfiguration.auth_session_secret` | `AUTH_SESSION_SECRET` | `str \| None` | `None` | **Required non-empty** when `auth_mode == "password"`. Stripped length `>= 32` characters; MUST NOT contain known placeholder markers (`changeme`, `replace-me`, `placeholder`, `secret`, `example`). |
| `AuthConfiguration.auth_session_ttl_days` | `AUTH_SESSION_TTL_DAYS` | `int`, `1 <= v <= 365` | `30` | Bounded integer days; converted to `ttl_sec = auth_session_ttl_days * 86400`. |
| `AuthConfiguration.auth_cookie_name` | `AUTH_COOKIE_NAME` | `str`, non-empty ASCII token (`^[A-Za-z0-9_-]{1,64}$`) | `"chesscoach_session"` | Validated cookie name; host-only (`Domain` omitted), `Path=/`. |
| `AuthConfiguration.auth_cookie_secure` | `AUTH_COOKIE_SECURE` | `bool` | `True` | Defaults `True` (HTTPS-only cookie). Explicitly set `false` ONLY for localhost HTTP smoke tests. |
| `AuthConfiguration.auth_rate_limit_max_attempts` | `AUTH_RATE_LIMIT_MAX_ATTEMPTS` | `int`, `1 <= v <= 100` | `5` | Max failed login attempts per IP within `auth_rate_limit_window_sec` before `429`. |
| `AuthConfiguration.auth_rate_limit_window_sec` | `AUTH_RATE_LIMIT_WINDOW_SEC` | `int`, `60 <= v <= 86400` | `900` | Sliding window duration in seconds (default 15 minutes). |
| `AuthConfiguration.auth_trusted_proxies` | `AUTH_TRUSTED_PROXIES` | `str` (comma-separated IPs/CIDRs) | `"127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"` | Every non-empty entry MUST parse cleanly via `ipaddress.ip_network(entry, strict=False)`; malformed CIDRs fail startup. Evaluated directly against the real TCP peer IP (`request.client.host`) without Uvicorn `--proxy-headers` mutation. |
| `AuthConfiguration.auth_allowed_origins` | `AUTH_ALLOWED_ORIGINS` | `str` (comma-separated origins) | `""` | Optional extra allowed origins (`scheme://host[:port]`) merged with same-origin `Host`/`X-Forwarded-Host` and `CORS_ORIGINS` (`""` default in prod) for CSRF Origin checks. |
| `AuthConfiguration.enable_api_docs` | `ENABLE_API_DOCS` | `bool \| None` | `None` | Effective value: `True` if `auth_mode == "local"` else `False`, unless explicitly overridden. Controls `/docs`, `/redoc`, `/openapi.json`. |

---

## 3. Entity: `PasswordHashRecord` (`backend/app/auth/passwords.py`)

Canonical serialized string stored in `AUTH_PASSWORD_HASH` (zero `$` characters to prevent Docker Compose `.env` interpolation corruption):

```text
scrypt:<n>:<r>:<p>:<salt_b64url>:<dk_b64url>
```

| Field (`Entity.field`) | Type & Constraints | Validation Rule |
|---|---|---|
| `PasswordHashRecord.algorithm` | `Literal["scrypt"]` | Must equal `"scrypt"`. |
| `PasswordHashRecord.n` | `int`, power of 2, `16384 <= n <= 32768` | Default `16384` (`2**14`). Rejects weak `n < 16384` and enforces memory budget `128 * n * r <= 32 * 1024 * 1024` (32 MiB) so every accepted hash fits cleanly inside `maxmem = 64 MiB`. |
| `PasswordHashRecord.r` | `int`, `8 <= r <= 16` | Default `8`. Constrained together with `n` by `128 * n * r <= 32 * 1024 * 1024`. |
| `PasswordHashRecord.p` | `int`, `1 <= p <= 4` | Default `1`. |
| `PasswordHashRecord.salt` | `bytes`, `16 <= len(salt) <= 64` | Generated via `secrets.token_bytes(16)`, encoded unpadded base64url. |
| `PasswordHashRecord.derived_key` | `bytes`, `len(derived_key) == 32` | `hashlib.scrypt(..., dklen=32, maxmem=64 * 1024 * 1024)`, verified via `hmac.compare_digest`. |

- **Parser Compatibility**: Canonical generator (`python -m app.auth_cli hash-password`) ALWAYS emits `scrypt:16384:8:1:<salt>:<dk>`. The parser MAY also accept `scrypt$n=<n>,r=<r>,p=<p>$<salt>$<dk>` with identical numeric/length bounds.
- **CLI Minimum Passphrase Rule**: `hash-password` enforces `len(password) >= 12` (stripped/non-blank) and interactive confirmation (or `--stdin` for scripted invocation), never accepting passwords on `sys.argv`.

---

## 4. Entity: `SessionTokenPayload` & `SessionCookieAttributes` (`backend/app/auth/session.py`)

### Token Wire Format

```text
<payload_b64url>.<signature_b64url>
```

- `payload_b64url`: unpadded URL-safe Base64 of compact sorted-key UTF-8 JSON.
- `signature_b64url`: unpadded URL-safe Base64 of 32-byte `HMAC-SHA256(signing_key, payload_b64url.encode("ascii"))`.
- `signing_key`: `HMAC-SHA256(auth_session_secret.encode("utf-8"), b"chesscoach-session-v1:" + SHA256(auth_password_hash.encode("utf-8")).digest())`.

### Payload Fields

| Field (`Entity.field`) | JSON Key | Type & Constraints | Validation Rule |
|---|---|---|---|
| `SessionTokenPayload.version` | `v` | `Literal[1]` | Must equal integer `1`. |
| `SessionTokenPayload.subject` | `sub` | `str`, `1 <= len <= 64` | Matches `User.slug` (`"local"` in single-user mode). |
| `SessionTokenPayload.issued_at` | `iat` | `int` (UTC Unix seconds) | Must satisfy `iat <= now + 60` (60s clock-skew tolerance). |
| `SessionTokenPayload.expires_at` | `exp` | `int` (UTC Unix seconds) | Must satisfy `exp > now` and `exp >= iat`. Set to `iat + auth_session_ttl_days * 86400` (fixed TTL). |

### Cookie Attributes (`SessionCookieAttributes`)

| Attribute | Login (`Set-Cookie`) | Logout (`Set-Cookie` clear) |
|---|---|---|
| `name` | `AuthConfiguration.auth_cookie_name` (`chesscoach_session`) | Same |
| `value` | Signed token string | `""` |
| `httponly` | `True` | `True` |
| `samesite` | `"lax"` | `"lax"` |
| `secure` | `AuthConfiguration.auth_cookie_secure` (`True` default) | Same |
| `path` | `"/"` | `"/"` |
| `domain` | Omitted (host-only cookie) | Omitted |
| `max_age` | `auth_session_ttl_days * 86400` | `0` |

---

## 5. Entity: `LoginRateLimitState` (`backend/app/auth/rate_limit.py`)

In-memory, thread-safe (`threading.Lock`) sliding-window map protected against unbounded memory growth.

| Field (`Entity.field`) | Type & Constraints | Behavior |
|---|---|---|
| `LoginRateLimitState.entries` | `dict[str, deque[float]]` | Keyed by normalized client IP string; values are monotonic/epoch failure timestamps within `[now - window_sec, now]`. |
| `LoginRateLimitState.max_attempts` | `int` (`AuthConfiguration.auth_rate_limit_max_attempts`, default `5`) | Lockout activates when `len(valid_timestamps) >= max_attempts`. |
| `LoginRateLimitState.window_sec` | `int` (`AuthConfiguration.auth_rate_limit_window_sec`, default `900`) | Timestamps older than `now - window_sec` are pruned on check/record. |
| `LoginRateLimitState.max_tracked_ips` | `int`, fixed cap `10000` | When capacity is reached, expired keys are swept first; if still full, oldest-updated IP entry is evicted to prevent memory exhaustion on 1 GB VMs. |
| `LoginRateLimitState.retry_after_sec` | `int`, `>= 1` | Computed as `max(1, math.ceil(oldest_in_window + window_sec - now))` when locked out. |

**State Transitions**:
1. `check(client_ip)` → prunes expired timestamps; if `count >= max_attempts`, returns `(allowed=False, retry_after_sec)` BEFORE password hashing runs.
2. `record_failure(client_ip)` → appends `now` (only called on wrong password).
3. `reset(client_ip)` → deletes key immediately on successful sign-in.

---

## 6. Entity: `ProductionContainerTopology` (`docker-compose.prod.yml` + `deploy/Caddyfile`)

| Service | Image / Build | Exposed Host Ports | Networks | Persistent Volumes | Default `mem_limit` Env | Log Rotation | Healthcheck |
|---|---|---|---|---|---|---|---|
| `db` | `postgres:16-alpine` | **None** | `internal` | `pgdata:/var/lib/postgresql/data` | `DB_MEM_LIMIT` (`512m`) | `json-file` `10m × 3` | `pg_isready` |
| `backend` | `./backend/Dockerfile` (`CMD ["/app/entrypoint.sh"]`, non-root `chesscoach`) | **None** | `internal` | None | `BACKEND_MEM_LIMIT` (`512m`) | `json-file` `10m × 3` | HTTP GET `127.0.0.1:8000/api/health` |
| `worker` | `./backend/Dockerfile` (`command: ["python", "-m", "app.worker"]`, zero auth secrets mounted) | **None** | `internal` | None | `WORKER_MEM_LIMIT` (`1024m`) | `json-file` `10m × 3` | Pure Python check: `/proc/1/cmdline` contains `app.worker` & `STOCKFISH_PATH` is executable |
| `web` | `frontend/Dockerfile.prod` (`node:20-alpine` → `caddy:2-alpine`, `depends_on: backend: service_healthy`) | `${HTTP_BIND:-0.0.0.0}:${HTTP_PORT:-80}:80`, `${HTTPS_BIND:-0.0.0.0}:${HTTPS_PORT:-443}:443` | `internal` | `caddy_data:/data`, `caddy_config:/config` | `WEB_MEM_LIMIT` (`256m`) | `json-file` `10m × 3` | `wget -q --spider http://127.0.0.1:2019/config/` (Caddy loopback admin API; works in both `:80` and auto-HTTPS) |

### Edge & Environment Security Defaults (`.env.prod.example` & `docker-compose.prod.yml`)

- `CORS_ORIGINS=${CORS_ORIGINS:-}` (explicitly empty default in prod so `http://localhost:5173` is never trusted).
- `CADDY_TRUSTED_PROXIES=${CADDY_TRUSTED_PROXIES:-127.0.0.1/32 ::1/128}` (`private_ranges` when behind Cloudflare Tunnel so `cloudflared`'s `X-Forwarded-Proto: https` and `X-Forwarded-For` are preserved).
- `POSTGRES_PASSWORD`: recommend URL-safe generation (`openssl rand -hex 24` or `python -m app.auth_cli generate-secret`) so `DATABASE_URL` URI parsing never breaks on `/`, `@`, `:`, `#`, or `%`.
- `HealthProbeCache` (`application.state`): lock-protected TTL cache around `engine_health_fn()` (`30s` when `ok=True`, `5s` when `ok=False`).

### Engine Resource Tuning Presets (`.env.prod.example`)

| Env Var | Oracle Cloud Always Free ARM64 (12–24 GB RAM) | 1 GB Low-RAM VPS (AWS/Azure/GCP + 2 GB swap) |
|---|---|---|
| `STOCKFISH_THREADS` | `2` (or `3`) | `1` |
| `STOCKFISH_HASH_MB` | `256` | `32` |
| `STOCKFISH_INTERACTIVE_THREADS` | `1` | `1` |
| `STOCKFISH_INTERACTIVE_HASH_MB` | `64` | `16` |
| `DB_MEM_LIMIT` | `1024m` | `256m` |
| `BACKEND_MEM_LIMIT` | `768m` | `256m` |
| `WORKER_MEM_LIMIT` | `2048m` | `384m` |
| `WEB_MEM_LIMIT` | `256m` | `128m` |

---

## 7. Entity: `PWAManifestContract` & `ServiceWorkerCachePolicy` (`frontend/public/`)

### `PWAManifestContract` (`frontend/public/manifest.webmanifest`)

| Field (`Entity.field`) | Required Value |
|---|---|
| `PWAManifestContract.name` | `"ChessCoach"` |
| `PWAManifestContract.short_name` | `"ChessCoach"` |
| `PWAManifestContract.start_url` | `"/"` |
| `PWAManifestContract.scope` | `"/"` |
| `PWAManifestContract.display` | `"standalone"` |
| `PWAManifestContract.background_color` | `"#121110"` |
| `PWAManifestContract.theme_color` | `"#121110"` |
| `PWAManifestContract.icons` | Array containing `/icons/icon-192.png` (`192x192`, `any`), `/icons/icon-512.png` (`512x512`, `any`), `/icons/icon-maskable-512.png` (`512x512`, `maskable`) |

### Icon Assets (`frontend/public/icons/`)

| File | Dimensions | Purpose / Surface |
|---|---|---|
| `sightline-knight.svg` | `24×24` viewBox | Favicon SVG matching `BrandMark.tsx` |
| `icon-192.png` | `192×192` | Standard Android/browser PWA icon (`#1B1916` rounded square, `#C89B54` frame, `#EFECE6` knight, `#C89B54` eye) |
| `icon-512.png` | `512×512` | High-res PWA splash/install icon |
| `icon-maskable-512.png` | `512×512` | Full-bleed `#141311` background; Sightline Knight centered inside `<= 72%` safe zone (strictly within W3C 80% safe circle) |
| `apple-touch-icon.png` | `180×180` | Opaque full-bleed `#141311` background (zero transparency to prevent iOS black-fill artifacts) |

### `ServiceWorkerCachePolicy` (`frontend/public/sw.js`)

| Path Pattern | Method | Strategy | Cached? |
|---|---|---|---|
| `/api` and `/api/*` | Any | **Strict Network-Only Bypass** (`url.pathname === "/api" \|\| url.pathname.startsWith("/api/")` → `return;` without `respondWith`) | **NEVER** |
| Non-`GET` or cross-origin | Any | Bypass | **NEVER** |
| Navigation (`request.mode === "navigate"`) | `GET` | Network-first → on failure return pre-cached `/offline.html` | Only `/offline.html` pre-cached; live HTML NOT cached |
| `/assets/*`, `/icons/*` | `GET` | Cache-first → network fallback & cache `200` basic responses | Yes (`chesscoach-shell-v1`) |
| `/manifest.webmanifest`, `/sw.js` | `GET` | Network-first (also `Cache-Control: no-cache` from Caddy) | Not served stale |

---

## 8. Entity: `BackupArtifact` & `RestoreSafetyGuard` (`scripts/backup-db.sh`, `scripts/restore-db.sh`)

| Field (`Entity.field`) | Constraint / Specification |
|---|---|
| `BackupArtifact.dump_path` | `<output_dir>/chesscoach_<YYYYMMDDTHHMMSSZ>.dump`, `pg_dump --format=custom --compress=6 --no-owner --no-acl`, permissions `0600` (`umask 077`), written atomically via `.dump.tmp` + `mv`. |
| `BackupArtifact.checksum_path` | `<dump_path>.sha256` produced by `sha256sum` (basename-relative for portable `scp` + verification on remote host). |
| `BackupArtifact.row_counts` | Reported on stdout after dump and after restore: `games`, `game_plies`, `training_drills`, `linked_accounts`, and `alembic_version`. |
| `RestoreSafetyGuard.force_flag` | Boolean (`--force`). When `false` and target `games` table exists with `COUNT(*) > 0`, restore MUST exit non-zero before stopping containers or modifying data. |
| `RestoreSafetyGuard.checksum_verification` | If `<dump_path>.sha256` exists, MUST pass verification from `dirname "$dump_path"` via `sha256sum -c` (with `shasum -a 256 -c` fallback) before stopping containers or altering DB. |
| `RestoreSafetyGuard.atomic_restore` | Stops `worker` and `backend`, unconditionally terminates lingering non-self sessions on `"$POSTGRES_DB"`, restores inside `db` using its own `$POSTGRES_USER`/`$POSTGRES_DB` via `pg_restore --clean --if-exists --no-owner --no-acl --single-transaction --exit-on-error`, runs `alembic upgrade head`, restarts `backend` & `worker`, verifies post-restore row counts. |
