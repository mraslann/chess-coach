# Spec 011: Invite-Only Multi-User Beta, Email Invites, BYOK & Resource Fairness — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extend ChessCoach with an invite-only multi-user mode (`AUTH_MODE=multiuser`) featuring email-based invite requests & admin approval, lightweight email+password accounts (`8–256` chars), pluggable SMTP/Resend email delivery, self-service password reset, encrypted BYOK AI keys, account deletion, privacy notice, and multi-user VM/billing fairness guardrails — while preserving `local` and `password` modes and all 5,524 existing owner games intact.

**Architecture:** Builds cleanly on existing `user_id`-scoped ORM models (`users`, `linked_accounts`, `games`, `training_drills`, `coaching_threads`). Adds Alembic migration `0009_invite_only_multiuser` (`users` auth/role columns + `invite_requests`, `auth_tokens`, `user_llm_credentials`, `ai_usage_daily`), v2 per-user signed session cookies checked against `User.session_version` & `is_active`, a zero-SMTP-server `EmailSender` (`console | smtp | resend`), Fernet-encrypted BYOK credentials with SSRF validation, and fair round-robin worker scheduling + shared Chess.com pacing.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16 / SQLite (tests), stdlib `scrypt` + `smtplib`, `cryptography` (Fernet AEAD), `httpx`, React 19 + TypeScript + Tailwind + Radix UI + Vitest.

**Spec:** `/home/mohamed-raslan/.gemini/antigravity/brain/a1e333bd-3d66-4fbb-9042-1c93de7d0e26/spec-011-invite-only-multiuser-design.md`

## Global Constraints
- `AUTH_MODE=local` (zero-login dev) and `AUTH_MODE=password` (single-user passphrase) MUST remain 100% backward-compatible with all 254 existing backend tests and 55 frontend tests.
- Lightweight password rules for multi-user accounts: minimum `8` chars, maximum `256` chars (checked before `scrypt` KDF), zero forced symbol/case complexity rules.
- Plaintext tokens (`invite`, `password_reset`) and plaintext BYOK API keys MUST NEVER be stored in Postgres, logged, or returned by any API endpoint after creation/save.
- Worker container MUST NEVER mount `AUTH_SESSION_SECRET`, `BYOK_ENCRYPTION_KEY`, `SMTP_PASSWORD`, or `RESEND_API_KEY`.
- NEVER wipe `pgdata`; promoting `users.slug = 'local'` to `role = 'admin'` MUST preserve all 5,524 existing games, plies, drills, and coaching threads.
- Keep editorial Warm Study Room UI (`#121110` canvas, `#EFECE6` text, `#C89B54` brass accent, no vibecoded gradients/clutter).

## Review Focus
1. **Cross-tenant IDOR & suspended/revoked sessions:** A second user (`User B`) must get 404 on `User A`'s games/drills/threads, and bumping `session_version` or setting `is_active=False` must reject existing cookies immediately on the next request.
2. **Email/account enumeration & token replay:** `/api/auth/login`, `/api/auth/request-invite`, and `/api/auth/forgot-password` must return identical generic responses regardless of whether an email exists; invite & reset tokens must be single-use, expire cleanly, and never store plaintext in DB.
3. **BYOK SSRF & key leakage:** Custom `openai_compatible` `base_url` pointing to `http://`, `127.0.0.1`, `169.254.169.254`, or private RFC1918 networks must be rejected; plaintext API key must never appear in GET responses, error messages, or audit logs.
4. **Last-admin lockout & email outage resilience:** Admin cannot self-suspend or self-delete if they are the last active admin; SMTP/Resend failure must not crash request-invite or admin-approve, and Admin UI must still surface the copyable invite/reset URL once.
5. **Multi-user starvation:** One member queuing 25 games or syncing a 50,000-game account must hit member caps (`25` jobs, `24` archives / `2,000` games) and alternate fairly in round-robin with other users, while admin remains uncapped.

---

### Task 1: Schema, Migration `0009`, Settings & `cryptography` Dependency

**Files:**
- Modify: `backend/pyproject.toml`
- Modify: `backend/app/config.py`
- Modify: `backend/app/models.py`
- Create: `backend/alembic/versions/0009_invite_only_multiuser.py`
- Test: `backend/tests/test_multiuser_schema.py`

**Interfaces:**
- Produces: Extended `Settings` (`auth_mode="local"|"password"|"multiuser"`, email/SMTP/Resend, `byok_encryption_key`, `member_*` limits); extended `User` (`email`, `password_hash`, `role`, `is_active`, `session_version`, `ai_daily_quota_override`, `last_login_at`); ORM models `InviteRequest`, `AuthToken`, `UserLLMCredential`, `AIUsageDaily`; Alembic revision `0009_invite_only_multiuser`.

- [ ] **Step 1:** Add `"cryptography>=43.0.0,<47.0.0"` to `backend/pyproject.toml`.
- [ ] **Step 2:** Extend `Settings` in `backend/app/config.py` with Spec 011 config fields & helper methods (`is_multiuser_mode()`, `is_byok_enabled()`, `validate_auth_startup()`).
- [ ] **Step 3:** Extend `User` and add `InviteRequest`, `AuthToken`, `UserLLMCredential`, `AIUsageDaily` to `backend/app/models.py` (with cascading deletes and check/unique constraints).
- [ ] **Step 4:** Write `backend/alembic/versions/0009_invite_only_multiuser.py` (revising `0008_mistake_drills_loop`, safe for existing populated `users` table!).
- [ ] **Step 5:** Write `backend/tests/test_multiuser_schema.py` testing defaults, constraints, cascade deletes, and migration upgrade/downgrade on SQLite. Run pytest to verify green.

---

### Task 2: Pluggable Email Sender (`console` | `smtp` | `resend`) & BYOK Crypto + SSRF Guard

**Files:**
- Create: `backend/app/notifications/__init__.py`
- Create: `backend/app/notifications/email.py`
- Create: `backend/app/auth/byok_crypto.py`
- Test: `backend/tests/test_email_and_byok_crypto.py`

**Interfaces:**
- Consumes: `Settings` from Task 1.
- Produces:
  - `EmailMessage`, `EmailSendResult`, `EmailSender` protocol, `build_email_sender(settings)` (`ConsoleEmailSender`, `SmtpEmailSender`, `ResendEmailSender`), and template helpers (`send_invite_request_alert`, `send_invite_email`, `send_password_reset_email`).
  - `generate_byok_key() -> str`, `encrypt_api_key(plaintext, master_key) -> str`, `decrypt_api_key(ciphertext, master_key) -> str`, `mask_key_hint(plaintext) -> str`, `validate_byok_base_url(url) -> str` (SSRF-hardened `https://` public host validator).

- [ ] **Step 1:** Write `backend/tests/test_email_and_byok_crypto.py` covering console/SMTP/Resend delivery + graceful failure handling, Fernet encrypt/decrypt round-trip, wrong-key failure, key masking, and SSRF blocking (`http://`, `127.0.0.1`, `169.254.169.254`, `10.0.0.1`, `localhost`, credentials in URL).
- [ ] **Step 2:** Implement `backend/app/notifications/email.py` and `backend/app/auth/byok_crypto.py`.
- [ ] **Step 3:** Run pytest on `test_email_and_byok_crypto.py` and verify green.

---

### Task 3: Multi-User Session v2, Middleware, `get_current_user`, `require_admin` & CLI `setup-admin`

**Files:**
- Modify: `backend/app/auth/session.py`
- Modify: `backend/app/auth/middleware.py`
- Modify: `backend/app/api/__init__.py`
- Modify: `backend/app/auth_cli.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_multiuser_auth_core.py`

**Interfaces:**
- Consumes: `User` model & `Settings` from Task 1; `build_email_sender` from Task 2.
- Produces:
  - `MultiUserSessionPayload`, `create_multiuser_session_token(...)`, `verify_multiuser_session_token(...)` (`v: 2`).
  - `require_admin(user: User = Depends(get_current_user)) -> User`.
  - `promote_or_create_admin(db, *, email, password_hash, display_name)` helper used by both `auth_cli.py setup-admin` and optional `ADMIN_EMAIL`/`ADMIN_PASSWORD_HASH` boot bootstrap.
  - `app.state.email_sender`, `app.state.invite_rate_limiter`, `app.state.interactive_rate_limiter`.

- [ ] **Step 1:** Implement v2 per-user session tokens in `backend/app/auth/session.py` (keeping v1 untouched).
- [ ] **Step 2:** Update `AuthMiddleware` (`middleware.py`) & `get_current_user` / `require_admin` (`api/__init__.py`) to support `multiuser` mode with live `is_active` + `session_version` verification and public invite/reset routes.
- [ ] **Step 3:** Update `backend/app/main.py` startup validation (`multiuser` requires `AUTH_SESSION_SECRET`, disables API docs by default, registers `email_sender` and limiters, optional admin bootstrap) and add `setup-admin` + `generate-byok-key` subcommands to `backend/app/auth_cli.py`.
- [ ] **Step 4:** Write & run `backend/tests/test_multiuser_auth_core.py` (v2 verify, session revocation via `session_version`, suspended user rejection, `require_admin` 403, `local` user promotion preserving existing games).

---

### Task 4: Public Invite Request, Invite Accept, Password Reset & Admin Console APIs

**Files:**
- Modify: `backend/app/schemas.py`
- Modify: `backend/app/api/auth.py`
- Create: `backend/app/api/admin.py`
- Modify: `backend/app/main.py` (register `admin.router`)
- Test: `backend/tests/test_multiuser_invites_and_admin.py`

**Interfaces:**
- Consumes: `AuthToken`, `InviteRequest`, `User`, `EmailSender`, `require_admin`, `create_multiuser_session_token`, `ChessComAdapter`.
- Produces:
  - Extended `AuthStatusResponse` (`auth_mode`, `authenticated`, optional `user: AuthUserRead`, `byok_enabled`).
  - Auth endpoints: `POST /api/auth/login` (email+password in `multiuser`, passphrase in `password`), `POST /api/auth/request-invite`, `GET /api/auth/invite/{token}`, `POST /api/auth/accept-invite`, `POST /api/auth/forgot-password`, `POST /api/auth/reset-password`.
  - Admin endpoints: `GET /api/admin/invite-requests`, `POST /api/admin/invite-requests/{id}/approve`, `POST /api/admin/invite-requests/{id}/decline`, `POST /api/admin/invites`, `GET /api/admin/users`, `PATCH /api/admin/users/{id}`, `POST /api/admin/users/{id}/reset-password`.

- [ ] **Step 1:** Add Pydantic request/response schemas to `backend/app/schemas.py` (`MIN_MULTIUSER_PASSWORD_LEN = 8`, `MAX_PASSWORD_LENGTH = 256`).
- [ ] **Step 2:** Extend `backend/app/api/auth.py` with `multiuser` login (dummy scrypt anti-enumeration), request-invite, inspect/accept invite (graceful Chess.com auto-link when username provided), and forgot/reset password.
- [ ] **Step 3:** Create `backend/app/api/admin.py` (including last-admin protection on suspension and copyable link returned once on approve/direct-invite/reset).
- [ ] **Step 4:** Write & run `backend/tests/test_multiuser_invites_and_admin.py` testing full lifecycle, anti-enumeration, token hash-only storage, single-use expiry, email alerts, last-admin guard, and cross-tenant isolation between 2 users.

---

### Task 5: Account Settings, Encrypted BYOK API, Shared AI Quota & Account Deletion

**Files:**
- Create: `backend/app/api/account_settings.py`
- Modify: `backend/app/coaching/service.py`
- Modify: `backend/app/api/coach.py`
- Modify: `backend/app/main.py` (register `account_settings.router`)
- Test: `backend/tests/test_byok_quota_and_account.py`

**Interfaces:**
- Consumes: `UserLLMCredential`, `AIUsageDaily`, `byok_crypto`, `CoachService`.
- Produces:
  - `POST /api/account/change-password`, `POST /api/account/logout-all`, `DELETE /api/account`, `GET /api/account/ai-settings`, `PUT /api/account/ai-settings/byok`, `DELETE /api/account/ai-settings/byok`.
  - Per-user provider & quota resolution in `CoachService` (BYOK first -> zero shared quota usage; else shared key with atomic `ai_usage_daily` enforcement for non-admin members; `admin` unlimited; `429` with clear `daily_ai_quota_exceeded` message).

- [ ] **Step 1:** Create `backend/app/api/account_settings.py` (password change with fresh session cookie, logout-all, cascading self-delete with last-admin protection & active-sync cancellation, BYOK CRUD with SSRF validation and hint-only reads).
- [ ] **Step 2:** Wire `_resolve_provider_and_quota(user_id)` into `CoachService` (`generate_game_review`, `ask_game_question`, `generate_overview_brief`, `ask_overview_question`, `ask_study_question`) and update `GET /api/coach/status` to reflect active BYOK or remaining daily quota!
- [ ] **Step 3:** Write & run `backend/tests/test_byok_quota_and_account.py`.

---

### Task 6: Multi-User Resource Fairness (Round-Robin Worker, Queue Cap, Global Chess.com Pacer, Sync Cap, Interactive Rate Limit)

**Files:**
- Modify: `backend/app/analysis/queue.py`
- Modify: `backend/app/api/analysis.py`
- Modify: `backend/app/ingestion/chesscom.py`
- Modify: `backend/app/ingestion/sync_service.py`
- Modify: `backend/app/auth/rate_limit.py`
- Modify: `backend/app/api/training.py`
- Test: `backend/tests/test_multiuser_fairness.py`

**Interfaces:**
- Consumes: `User.role`, `Settings.member_*` & `interactive_rate_limit_per_min`.
- Produces:
  - Per-member active queue cap (`member_max_queued_jobs`) enforced in `enqueue_game_analysis` / `enqueue_batch_analysis` (admin unlimited).
  - Fair round-robin `claim_next_analysis_job` across distinct `user_id`s (least-recently-started user first, high-priority single-game still ahead of batch per user).
  - Process-wide global Chess.com request pacer across all `ChessComAdapter` instances + per-member archive/game cap in `SyncManager`.
  - `SlidingWindowRateLimiter` applied to interactive Stockfish endpoints (`evaluate-position`, `quiz/grade`, `drills/*/attempt`, `sparring/step`).

- [ ] **Step 1:** Implement round-robin claiming and member queue cap in `backend/app/analysis/queue.py` and wire `user.role` in `backend/app/api/analysis.py`.
- [ ] **Step 2:** Add shared process-wide Chess.com pacer in `backend/app/ingestion/chesscom.py` (with clean test isolation when `min_request_interval_sec == 0.0`) and member archive/game caps in `backend/app/ingestion/sync_service.py`.
- [ ] **Step 3:** Add `SlidingWindowRateLimiter` in `backend/app/auth/rate_limit.py` and enforce it on interactive Stockfish endpoints (`analysis.py`, `training.py`).
- [ ] **Step 4:** Write & run `backend/tests/test_multiuser_fairness.py`.

---

### Task 7: Frontend Multi-User Auth, Invite/Reset Views, Account Settings (BYOK + Delete), Admin Console & Privacy Notice

**Files:**
- Modify: `frontend/src/api/types.ts`
- Modify: `frontend/src/api/client.ts`
- Modify: `frontend/src/components/SignInView.tsx`
- Create: `frontend/src/components/InviteAcceptView.tsx`
- Create: `frontend/src/components/ResetPasswordView.tsx`
- Create: `frontend/src/components/PrivacyNoticeModal.tsx`
- Create: `frontend/src/components/AccountSettingsModal.tsx`
- Create: `frontend/src/components/AdminConsoleModal.tsx`
- Modify: `frontend/src/components/TopStudioBar.tsx`
- Modify: `frontend/src/App.tsx`
- Test: `frontend/src/__tests__/multiuserAuthAndSettings.test.tsx`

- [ ] **Step 1:** Add Spec 011 TypeScript types and API client functions (`types.ts`, `client.ts`).
- [ ] **Step 2:** Extend `SignInView.tsx` for `multiuser` mode (Email + Password sign-in, inline Forgot Password, Request Invite tab, Privacy Notice link; preserve `password` mode cleanly).
- [ ] **Step 3:** Build `InviteAcceptView.tsx`, `ResetPasswordView.tsx`, `PrivacyNoticeModal.tsx`, `AccountSettingsModal.tsx` (Account + BYOK + Privacy), and `AdminConsoleModal.tsx` (Requests + Direct Invite + Members) in the Warm Study Room palette.
- [ ] **Step 4:** Wire `/invite` and `/reset-password` route handling in `App.tsx` and Account Settings + Admin Console entries in `TopStudioBar.tsx`.
- [ ] **Step 5:** Add Vitest tests in `frontend/src/__tests__/multiuserAuthAndSettings.test.tsx` and run `tsc --noEmit`, `vitest run`, and `vite build`.

---

### Task 8: Production Packaging, Deploy Docs & Full End-to-End Verification

**Files:**
- Modify: `.env.prod.example`
- Modify: `docker-compose.prod.yml`
- Modify: `docs/DEPLOY.md`
- Modify: `backend/tests/test_deploy_packaging.py`

- [ ] **Step 1:** Add Spec 011 env vars to `.env.prod.example` and `docker-compose.prod.yml` (verifying `worker` still NEVER mounts `AUTH_SESSION_SECRET`, `BYOK_ENCRYPTION_KEY`, `SMTP_PASSWORD`, or `RESEND_API_KEY`).
- [ ] **Step 2:** Document exact `password` → `multiuser` upgrade steps in `docs/DEPLOY.md` (Gmail App Password setup, Resend option, `generate-byok-key`, `setup-admin` preserving existing games).
- [ ] **Step 3:** Update `backend/tests/test_deploy_packaging.py` to enforce worker secret isolation for new secrets too.
- [ ] **Step 4:** Rebuild backend image (`cryptography` installed), run full backend `ruff check` + `pytest -q`, full frontend `tsc` + `vitest` + `vite build`, Caddy validate, and `docker compose -f docker-compose.prod.yml config --quiet`.
