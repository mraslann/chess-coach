# Interface Contracts: Spec 010 — Auth API, Health Redaction, CLI & Backup Scripts

**Feature Branch**: `010-cloud-deploy-pwa`
**Date**: 2026-12-16
**Spec**: [spec.md](./spec.md) | **Data Model**: [data-model.md](./data-model.md)

---

## 1. Authentication HTTP Endpoints (`backend/app/api/auth.py`)

All endpoints live under `/api/auth`. Every JSON response uses `Content-Type: application/json` and `Cache-Control: no-store`.

### 1.1 `GET /api/auth/status` (Public — Always Accessible)

Returns current authentication mode and whether the caller holds a valid session. Called first on frontend boot before any private workspace request.

**Response `200 OK` (`AuthStatusResponse`)**:
```json
{
  "auth_mode": "password",
  "authenticated": false
}
```
- In `AUTH_MODE=local`:
  ```json
  {
    "auth_mode": "local",
    "authenticated": true
  }
  ```
- In `AUTH_MODE=password` with valid session cookie:
  ```json
  {
    "auth_mode": "password",
    "authenticated": true
  }
  ```
- **Security invariant**: NEVER leaks usernames, game counts, password hints, or session secret/token material.

---

### 1.2 `POST /api/auth/login` (Public in `password` mode; CSRF Origin-Protected)

Authenticates the owner passphrase, clears any failed-attempt window for the client IP, and sets the `HttpOnly` signed session cookie.

**Request Body (`LoginRequest`)**:
```json
{
  "password": "my-personal-study-passphrase"
}
```
- `password`: required `str`, `min_length=1`, `max_length=512`.

**Responses**:
- **`200 OK` (`AuthStatusResponse`)**: Valid passphrase.
  - Response header: `Set-Cookie: chesscoach_session=<token>; HttpOnly; Max-Age=2592000; Path=/; SameSite=Lax; Secure` (`Secure` omitted only when `AUTH_COOKIE_SECURE=false`).
  - Response header: `Cache-Control: no-store`.
  - Body:
    ```json
    {
      "auth_mode": "password",
      "authenticated": true
    }
    ```
- **`401 Unauthorized`**: Invalid passphrase (increments client IP rate-limit failure window).
  ```json
  {
    "detail": {
      "code": "invalid_credentials",
      "message": "Incorrect passphrase. Please try again."
    }
  }
  ```
- **`429 Too Many Requests`**: Client IP has reached `AUTH_RATE_LIMIT_MAX_ATTEMPTS` failures within `AUTH_RATE_LIMIT_WINDOW_SEC` (returned **before** `scrypt` execution).
  - Response header: `Retry-After: <integer seconds>`
  - Body:
    ```json
    {
      "detail": {
        "code": "rate_limited",
        "message": "Too many sign-in attempts. Try again in 14 minutes.",
        "retry_after_sec": 840
      }
    }
    ```
- **`403 Forbidden`**: Missing or mismatched `Origin` / `Referer` / `Sec-Fetch-Site` header.
  ```json
  {
    "detail": {
      "code": "csrf_origin_rejected",
      "message": "Request origin is not allowed."
    }
  }
  ```
- **`400 Bad Request`**: Called while `AUTH_MODE=local`.
  ```json
  {
    "detail": {
      "code": "auth_not_enabled",
      "message": "Password sign-in is disabled in local mode."
    }
  }
  ```
- **`422 Unprocessable Content`**: Empty or missing `password` field (standard FastAPI validation error).

---

### 1.3 `POST /api/auth/logout` (Public — CSRF Origin-Protected in `password` mode)

Clears the session cookie immediately (idempotent even if already signed out).

**Request Body**: Empty / none.

**Response `200 OK` (`AuthStatusResponse`)**:
- Response header (in `password` mode): `Set-Cookie: chesscoach_session=; HttpOnly; Max-Age=0; Path=/; SameSite=Lax; Secure`
- Response header: `Cache-Control: no-store`
- Body (in `password` mode):
  ```json
  {
    "auth_mode": "password",
    "authenticated": false
  }
  ```
- Body (in `local` mode):
  ```json
  {
    "auth_mode": "local",
    "authenticated": true
  }
  ```

---

## 2. System Health Endpoint (`GET /api/health`) — Redacted vs. Full Contract

Always accessible (`200 OK` when DB & Stockfish are healthy; `503 Service Unavailable` when degraded) so Docker healthchecks and load-balancer probes work without credentials.

### 2.1 Unauthenticated Caller in `AUTH_MODE=password` (Minimal Non-Sensitive Payload)

```json
{
  "status": "ok"
}
```
or when degraded (`503 Service Unavailable`):
```json
{
  "status": "degraded"
}
```
- **Zero leakage**: Omits `database.error`, `engine.name`, `engine.path`, `engine.error`, `chesscom_user_agent`, `ai_configured`, `ai_provider`, `ai_model`, usernames, and game counts.

### 2.2 Authenticated Caller in `AUTH_MODE=password` OR Any Caller in `AUTH_MODE=local`

Retains 100% existing `HealthResponse` contract (`backend/app/schemas.py:39`) for full backwards compatibility with existing tests and signed-in Top Studio Bar diagnostics:
```json
{
  "status": "ok",
  "database": { "ok": true, "error": null },
  "engine": { "ok": true, "name": "Stockfish 17.1", "path": "/usr/games/stockfish", "error": null },
  "chesscom_user_agent": { "configured": true, "warning": null },
  "ai_configured": false,
  "ai_provider": "disabled",
  "ai_model": null
}
```

---

## 3. Protected `/api/*` Error Envelopes (`AUTH_MODE=password`)

Every `/api/*` endpoint NOT in the 4-route public allowlist (`GET/HEAD /api/health`, `GET /api/auth/status`, `POST /api/auth/login`, `POST /api/auth/logout`) enforces:

1. **Authentication (`401 Unauthorized`)** when session cookie is missing, malformed, tampered, expired, signed with a rotated secret/password hash, or references a non-existent user:
   ```json
   {
     "detail": {
       "code": "auth_required",
       "message": "Sign in to access ChessCoach."
     }
   }
   ```
   - Header: `Cache-Control: no-store`
2. **CSRF Origin Check (`403 Forbidden`)** on `POST`, `PUT`, `PATCH`, `DELETE` when `Origin` / `Referer` / `Sec-Fetch-Site` fails validation:
   ```json
   {
     "detail": {
       "code": "csrf_origin_rejected",
       "message": "Request origin is not allowed."
     }
   }
   ```

**Explicitly Verified Protected Routes (including previously unprotected routes)**:
- `POST /api/accounts/chesscom` → `401` when unauthenticated
- `POST /api/analysis/evaluate-position` → `401` when unauthenticated
- `GET /api/coach/status` → `401` when unauthenticated
- All routes under `/api/accounts/*`, `/api/games/*`, `/api/analysis/*`, `/api/overview/*`, `/api/coach/*`, `/api/study/*`, `/api/training/*` → `401` when unauthenticated

**Note on Frontend `extractErrorDetail` compatibility**: `frontend/src/api/client.ts:114-122` ALREADY parses `detail.message` from `{ "detail": { "code": "...", "message": "..." } }`! In addition, Spec 010 extends `ApiError` with optional `code?: string` and `retryAfterSec?: number` (read from `detail.retry_after_sec` or `Retry-After` header) so `<SignInView />` can show an accurate lockout countdown!

---

## 4. Auth CLI Helper Contract (`backend/app/auth_cli.py`)

Invoked as `python -m app.auth_cli <subcommand>`:

### 4.1 `python -m app.auth_cli hash-password [--stdin]`
- **Interactive mode (default)**: Prompts `"Passphrase (min 12 chars): "` and `"Confirm passphrase: "` via `getpass.getpass()` (never echoes). Rejects mismatch or `< 12` chars with exit code `1` and message on stderr.
- **`--stdin` mode**: Reads first line from stdin (for scripted/test use), enforces `>= 12` chars.
- **Output (stdout)**: Single line `scrypt:16384:8:1:<salt_b64url>:<dk_b64url>` (no trailing spaces, zero `$` characters).
- **Security rule**: Never accepts a password as a CLI positional/flag argument.

### 4.2 `python -m app.auth_cli generate-secret`
- **Output (stdout)**: Single line `secrets.token_urlsafe(32)` (43 URL-safe ASCII chars, 256 bits entropy).

---

## 5. Backup & Restore Script Contracts (`scripts/`)

### 5.1 `scripts/backup-db.sh`
```bash
./scripts/backup-db.sh \
  [--compose-file docker-compose.yml] \
  [--env-file .env] \
  [--project-name <name>] \
  [--output-dir ./backups] \
  [--service db]
```
- **Exit 0**: Writes `<output-dir>/chesscoach_<UTC>.dump` (`0600`) + `<output-dir>/chesscoach_<UTC>.dump.sha256`. Prints file path, size, SHA-256, and row counts (`games`, `game_plies`, `training_drills`, `linked_accounts`, `alembic_version`). Never prints `POSTGRES_PASSWORD`.
- **Exit non-zero**: Cleans up any `.dump.tmp` file and prints clear error to stderr.

### 5.2 `scripts/restore-db.sh`
```bash
./scripts/restore-db.sh <backup.dump> \
  [--compose-file docker-compose.prod.yml] \
  [--env-file .env.prod] \
  [--project-name <name>] \
  [--force]
```
- **Exit 0**:
  1. Verifies `<backup.dump>` exists/non-empty and passes `<backup.dump>.sha256` if present.
  2. Checks target DB row count (`games`); if `> 0` and `--force` omitted, aborts with exit code `2` before stopping containers or altering DB.
  3. Stops `worker` and `backend` (`docker compose ... stop worker backend`).
  4. Runs atomic `pg_restore --clean --if-exists --no-owner --no-acl --single-transaction --exit-on-error`.
  5. Runs `alembic upgrade head` inside a one-shot `backend` container.
  6. Starts `backend` and `worker` (`docker compose ... up -d backend worker`) and waits for `backend` healthcheck.
  7. Prints verified post-restore row counts (`games`, `game_plies`, `training_drills`, `linked_accounts`, `alembic_version`).
- **Exit non-zero**: Aborts on checksum mismatch (exit `1`), non-empty DB guard without `--force` (exit `2`), or `pg_restore` failure (rolls back transaction and prints recovery guidance).
