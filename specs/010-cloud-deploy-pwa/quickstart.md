# Quickstart Validation Guide: Spec 010 — Cloud Deployment, Auth & Mobile PWA

**Feature Branch**: `010-cloud-deploy-pwa`
**Date**: 2026-12-16
**References**: [spec.md](./spec.md) · [data-model.md](./data-model.md) · [contracts/api.md](./contracts/api.md)

Use these end-to-end validation scenarios during Gate 2 verification to prove every acceptance criterion with fresh command evidence.

---

## Scenario 1 — Local Mode Zero-Regression (`AUTH_MODE=local`)

1. Run the complete backend suite (defaults to `AUTH_MODE=local`):
   ```bash
   cd backend && pytest -q && ruff check .
   ```
   - **Expected**: All 221+ existing tests plus new Spec 010 auth/packaging tests pass; `ruff` reports 0 errors.
2. Run frontend unit tests, typecheck, and production build:
   ```bash
   cd frontend && npm test && npm run typecheck && npm run build
   ```
   - **Expected**: All tests pass, `tsc --noEmit` exits 0, and `frontend/dist/` contains `manifest.webmanifest`, `sw.js`, `offline.html`, and all 5 files under `icons/`.

---

## Scenario 2 — Credential Generation & Fail-Closed Startup

1. Generate a session secret and `$`-free scrypt password hash:
   ```bash
   cd backend
   python -m app.auth_cli generate-secret
   printf 'MyStudyPassphrase123!\n' | python -m app.auth_cli hash-password --stdin
   ```
   - **Expected**: Secret is `>= 32` URL-safe chars; hash starts with `scrypt:16384:8:1:` and contains zero `$` characters.
2. Verify fail-closed startup in `AUTH_MODE=password` with missing/weak secret or malformed hash (covered automatically in `test_auth_crypto_and_cli.py`).
   - **Expected**: `create_app()` raises `ValueError` immediately before serving any request.

---

## Scenario 3 — Isolated Production Stack Smoke Test (`docker-compose.prod.yml`)

Run under an isolated Compose project name (`chesscoach_spec010_test`) and temporary `.env.prod.test` (NEVER touching live `pgdata`!):

1. Prepare `.env.prod.test` (in `/tmp`, deleted after test) with:
   - `APP_SITE_ADDRESS=:80`, `CADDY_TRUSTED_PROXIES=127.0.0.1/32 ::1/128`
   - `HTTP_BIND=127.0.0.1`, `HTTP_PORT=18080`
   - `AUTH_MODE=password`, `AUTH_COOKIE_SECURE=false` (HTTP smoke test only), `CORS_ORIGINS=` (empty)
   - Generated `AUTH_PASSWORD_HASH` & `AUTH_SESSION_SECRET`
   - URL-safe test `POSTGRES_PASSWORD` (e.g., `openssl rand -hex 24`)
2. Build and start isolated stack:
   ```bash
   docker compose -p chesscoach_spec010_test -f docker-compose.prod.yml --env-file /tmp/.env.prod.test up -d --build
   ```
3. Verify network isolation & non-root execution:
   ```bash
   docker compose -p chesscoach_spec010_test -f docker-compose.prod.yml ps
   docker compose -p chesscoach_spec010_test -f docker-compose.prod.yml exec -T backend id
   ```
   - **Expected**: ONLY `web` publishes host port `127.0.0.1:18080->80`; `db`, `backend`, `worker` publish ZERO host ports; `backend id` prints `uid=10001(chesscoach)`.
4. Verify API security & caching headers via `curl`:
   - `GET http://127.0.0.1:18080/api/health` → `200 OK`, body is strictly `{"status":"ok"}` (no `database`, `engine`, `ai_provider`, usernames); `HEAD http://127.0.0.1:18080/api/health` → `200 OK`.
   - `docker compose -p chesscoach_spec010_test -f docker-compose.prod.yml ps` → ALL 4 services (`db`, `backend`, `worker`, `web`) report `(healthy)`.
   - `GET http://127.0.0.1:18080/api/accounts` → `401 Unauthorized`.
   - `POST http://127.0.0.1:18080/api/analysis/evaluate-position` → `401 Unauthorized` (or `403` without `Origin`).
   - `GET http://127.0.0.1:18080/docs` → `404 Not Found`.
   - `POST http://127.0.0.1:18080/api/auth/login` with `Origin: https://evil.example` → `403 Forbidden`.
   - `POST http://127.0.0.1:18080/api/auth/login` with `Origin: http://127.0.0.1:18080` and wrong passphrase 6 times → 5 × `401`, then 6th returns `429 Too Many Requests` with `Retry-After` header.
   - `HEAD http://127.0.0.1:18080/sw.js` & `/manifest.webmanifest` & `/` → `Cache-Control: no-cache`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`.
   - `HEAD` on a hashed `/assets/*.js` file → `Cache-Control: public, max-age=31536000, immutable`.

---

## Scenario 4 — Backup & Restore Safety + Parity Round-Trip

Against the isolated `chesscoach_spec010_test` Postgres container:

1. Seed sample rows (user + linked account + games + plies + drill) and take a backup:
   ```bash
   ./scripts/backup-db.sh \
     --compose-file docker-compose.prod.yml \
     --env-file /tmp/.env.prod.test \
     --project-name chesscoach_spec010_test \
     --output-dir /tmp/chesscoach-backup-test
   ```
   - **Expected**: Creates `0600` `.dump` + `.dump.sha256`, prints exact row counts, echoes zero passwords.
2. Tamper test: modify 1 byte of a copy of the `.dump` file (keeping original `.sha256`) and run `restore-db.sh`.
   - **Expected**: Fails immediately on SHA-256 mismatch before stopping containers or altering DB.
3. Non-empty guard test: run `restore-db.sh <valid.dump>` WITHOUT `--force` against populated DB.
   - **Expected**: Exits non-zero (`2`) refusing to overwrite non-empty database.
4. Forced restore parity test: delete/modify a row in DB, then run `restore-db.sh <valid.dump> --force`.
   - **Expected**: Stops `worker` & `backend`, restores atomically, runs `alembic upgrade head`, restarts services, reports `backend` healthy, and prints 100% identical row counts to Step 1.
5. Tear down isolated test stack and delete temporary files:
   ```bash
   docker compose -p chesscoach_spec010_test -f docker-compose.prod.yml --env-file /tmp/.env.prod.test down -v
   rm -rf /tmp/.env.prod.test /tmp/chesscoach-backup-test
   ```

---

## Scenario 5 — Playwright Desktop & Mobile (`375px`) Auth + PWA Verification

Against `http://127.0.0.1:18080` (before teardown in Scenario 3):

1. **Desktop (`1440×900`)**:
   - Visit `/?tab=study` unauthenticated → renders `<SignInView />`, zero private `/api/*` calls issued, URL query `?tab=study` preserved.
   - Submit wrong passphrase → inline Warm Study Room error shown cleanly.
   - Submit valid passphrase → transitions cleanly into app with `?tab=study` preserved; reload retains session.
   - Open Account menu (or header Sign out if unlinked) → click **Sign out** → returns cleanly to `<SignInView />`.
2. **Mobile (`375×812`)**:
   - Verify `/manifest.webmanifest` loads with `display: "standalone"`, `#121110` colors, and all icon URLs return `200 OK` valid PNGs.
   - Verify `navigator.serviceWorker.ready` activates `/sw.js` and Cache Storage contains **0** entries with `/api/` URLs after browsing.
   - Simulate offline (`context.setOffline(true)`) and reload → renders `/offline.html` (`"You're offline"`) cleanly.
   - Verify zero horizontal overflow and zero overlap between safe-area insets, Top Studio Bar, and Floating Ask Coach launcher.
