# Feature Specification: Cloud Deployment Packaging, Personal Auth & Installable Mobile PWA

**Feature Branch**: `010-cloud-deploy-pwa`
**Created**: 2026-12-16
**Status**: Draft — Awaiting Gate 1 Approval
**Input**: Spec 010 — Portable multi-arch production Docker Compose with automatic HTTPS, optional personal single-user authentication (`local` vs. `password` mode) on a public-multi-user-ready architecture, installable mobile Progressive Web App (iOS Safari + Android Chrome), one-command database backup and restore for existing analyzed game archives, and a concrete cloud deployment playbook.

## User Scenarios & Testing *(mandatory)*

### User Story 1 — Personal Cloud Sign-In & Zero-Friction Local Mode (Priority: P1)

As the owner of a ChessCoach deployment hosted on the public internet, I want my personal game archive, Stockfish evaluator, and AI coaching history protected behind a calm passphrase sign-in screen so nobody else can view my games, trigger engine CPU load, or spend my AI quota — while keeping local development on my own computer completely zero-login by default.

**Why this priority**: Putting an unauthenticated personal workbench on a public IP or domain exposes private coaching threads, Chess.com account controls, AI API keys, and CPU-intensive Stockfish endpoints to the entire internet. Access control is the non-negotiable security foundation before any cloud deployment goes live.

**Independent Test**: Start the application in `local` mode and verify every workspace view loads immediately with no sign-in screen and no sign-out control. Restart in `password` mode and verify: (a) missing or weak credentials prevent startup, (b) every private API route rejects unauthenticated requests, (c) signing in with the configured passphrase unlocks the full workspace and persists across reloads, (d) repeated wrong passphrases trigger a timed lockout, (e) cross-origin state-changing requests are blocked, and (f) signing out immediately locks the session and returns to the Sign-In screen.

**Acceptance Scenarios**:

1. **Given** the application runs in default `local` mode, **When** I open ChessCoach on my computer, **Then** the workspace loads directly with zero sign-in prompt, zero sign-out button, and full compatibility with all existing local workflows.
2. **Given** the application is configured for `password` mode with a missing, malformed, or weak password hash or session signing secret, **When** the server starts, **Then** startup fails immediately with a clear configuration error and refuses to serve traffic.
3. **Given** the application runs in `password` mode and I have no active session, **When** I visit the application URL, **Then** I see a calm, editorial Warm Study Room Sign-In screen (Sightline Knight mark, single passphrase field, primary brass Sign in button, non-affiliation notice), and no private game, account, overview, analysis, or coaching data is fetched or exposed.
4. **Given** I am on the Sign-In screen in `password` mode, **When** I submit the correct passphrase, **Then** my browser receives an authenticated session valid for the configured lifetime (default 30 days) and transitions smoothly into my preserved workspace route (for example, returning to a deep-linked game or drill).
5. **Given** I am on the Sign-In screen in `password` mode, **When** I submit an incorrect passphrase, **Then** I see a clear inline error without leaking whether any internal account exists; after exceeding the configured failed-attempt limit (default 5 failures in 15 minutes from the same client address), further sign-in attempts are temporarily blocked with a clear wait duration.
6. **Given** I am signed in during `password` mode, **When** I open the Account menu (or the top studio bar when no Chess.com account is linked yet) and choose **Sign out**, **Then** my session cookie is cleared, in-memory workspace state is wiped, and I am returned cleanly to the Sign-In screen.
7. **Given** I am signed in during `password` mode and my session expires or is revoked by rotating the server secret or passphrase, **When** any background poll or user action receives an unauthorized response, **Then** active polling stops cleanly and I am returned to the Sign-In screen with a clear session-expired message instead of broken panels or alert spam.
8. **Given** the application runs in `password` mode, **When** an unauthenticated caller probes the system health endpoint, **Then** the endpoint returns only a minimal non-sensitive availability status (`ok` or `degraded`) without exposing database error strings, local binary paths, usernames, game counts, or AI provider details.
9. **Given** the application runs in `password` mode, **When** a state-changing request arrives from an untrusted cross-site origin, **Then** the server rejects it as forbidden before modifying any state.

---

### User Story 2 — Portable Multi-Arch Production Packaging & Automatic HTTPS (Priority: P1)

As a self-hosting player deploying to an Always Free ARM64 cloud VM (or an x86_64 VPS / home tunnel), I want a portable, single-command production container stack that serves the built web app and backend over automatic HTTPS, keeps the database and engine worker strictly off the public network, and adapts cleanly to both generous ARM64 VMs and constrained 1 GB RAM servers.

**Why this priority**: Without hardened production packaging (isolated internal database, non-root processes, automatic TLS, log rotation, and tunable memory budgets), deploying the development stack directly to a cloud VM risks exposing Postgres publicly, filling small VPS disks with logs, or crashing on ARM64 / 1 GB hardware.

**Independent Test**: Build and launch the production stack locally in HTTP test mode (simulating tunnel/localhost deployment) and verify: (a) only the web edge service exposes host ports while database, API, and analysis worker remain internal-only, (b) static web assets serve with immutable caching while app entry and service worker revalidate immediately, (c) `/api/*` proxies cleanly to the backend while unknown frontend routes fall back to the SPA without hijacking unknown `/api/*` 404 responses, (d) the backend runs as a non-root user and verifies native Stockfish readiness, and (e) resource limits and log rotation caps are configured on every service.

**Acceptance Scenarios**:

1. **Given** a fresh ARM64 or x86_64 Linux host with a domain pointed at the server IP and production environment values configured, **When** I run the production compose launch command, **Then** the web proxy serves the built ChessCoach frontend and `/api/*` over automatic HTTPS with automatic certificate renewal, while the database, API, and worker services expose zero public ports.
2. **Given** a host running behind a tunnel (such as Cloudflare Tunnel) or undergoing local production verification without a public domain, **When** the site address is configured for HTTP mode, **Then** the same production stack starts cleanly without attempting external TLS certificate issuance.
3. **Given** a small 1 GB RAM cloud VM, **When** I apply the documented low-memory environment settings for engine threads, hash size, and container memory limits, **Then** background and interactive Stockfish analysis operate within the server's memory envelope without crashing the database or web server.
4. **Given** the production stack runs continuously for months on a small VPS disk, **When** containers emit normal operational logs, **Then** container log rotation bounds disk growth automatically per service.

---

### User Story 3 — Installable Mobile Phone App (PWA) (Priority: P2)

As a chess player studying my games and mistake drills on my phone, I want to install ChessCoach directly onto my iPhone or Android Home Screen as a full-screen standalone app with our crisp Sightline Knight icon, proper notch and home-indicator spacing, fast asset loading, and a calm offline message when my connection drops — without ever caching private API data on the device.

**Why this priority**: Once ChessCoach is hosted online, mobile phone access for reviewing recent games, reading Study Guides, and doing daily spaced-repetition drills becomes a primary daily workflow. Native-feeling standalone installability delivers that experience with zero app-store overhead.

**Independent Test**: Open the production build in a mobile viewport (`375px` width) and inspect: (a) valid web app manifest with standalone display mode and Warm Study Room theme colors, (b) valid static Sightline Knight PNG icons across standard, maskable, and Apple touch sizes, (c) safe-area spacing keeps the Top Studio Bar clear of the top notch and the Ask Coach launcher/drawer clear of the bottom home indicator, (d) the service worker caches static assets and serves the Warm Study Room offline screen when navigation fails offline, and (e) `/api/*` requests are strictly network-only and never stored in the service worker cache.

**Acceptance Scenarios**:

1. **Given** I open my hosted ChessCoach URL in Android Chrome or iOS Safari, **When** I use "Install app" or "Add to Home Screen", **Then** the phone installs ChessCoach with the Sightline Knight app icon, "ChessCoach" title, `#121110` Warm Study Room splash/status styling, and standalone full-screen framing without browser chrome.
2. **Given** I launch the installed ChessCoach app on a modern notched iPhone or Android phone, **When** I navigate across Overview, Games, Study, Train, Account menu, and Ask Coach drawer, **Then** neither the top notch/Dynamic Island nor the bottom home-indicator bar overlaps interactive controls.
3. **Given** I have visited ChessCoach online and later open the installed app with airplane mode enabled, **When** navigation cannot reach the server, **Then** I see a calm Warm Study Room offline screen explaining that a connection to my ChessCoach server is required, with a working "Try again" control.
4. **Given** the service worker is active while I browse my games and sign out, **When** any `/api/*` endpoint is requested, **Then** the service worker bypasses cache completely (network-only) so zero private game, auth, or coaching responses persist in browser Cache Storage.
5. **Given** I deploy a newer version of ChessCoach to my server, **When** I reopen the installed phone app online, **Then** navigation fetches the fresh app entry and updates static bundles cleanly without getting stuck on an outdated cached version.

---

### User Story 4 — One-Command Archive Backup & Safe Restore (Priority: P2)

As a player who already has 5,500+ locally synced and Stockfish-analyzed games, I want reliable one-command backup and restore scripts so I can move my entire existing database (games, move evaluations, patterns, coaching history, and drills) to my cloud server — and take repeatable backups afterward — without re-analyzing thousands of games or accidentally wiping live data.

**Why this priority**: Re-analyzing 5,500+ games with Stockfish takes many hours of CPU time. A safe, checksum-verified backup and restore path makes cloud migration practically effortless and protects the player's accumulated study data.

**Independent Test**: Run the backup script against a populated database and confirm it creates a compressed backup archive plus SHA-256 checksum and reports exact row counts without printing database passwords. Run the restore script against (a) a non-empty target database without `--force` and confirm it refuses safely, and (b) a target database with `--force` (or empty target) and confirm it pauses background services, restores atomically, applies schema migrations, restarts services, and matches source row counts 100%.

**Acceptance Scenarios**:

1. **Given** a running local or production ChessCoach stack with analyzed games, **When** I run the backup command, **Then** it produces a timestamped compressed backup file (with restrictive owner-only file permissions) and matching SHA-256 checksum file, prints file size and exact row counts (games, plies, drills, linked accounts), and never echoes secrets.
2. **Given** a target ChessCoach stack whose database already contains games, **When** I run the restore command without the explicit force confirmation flag, **Then** the script aborts safely before modifying any data and explains how to override intentionally.
3. **Given** a valid backup file (and its checksum file) and a target stack (either empty or with `--force`), **When** I run the restore command, **Then** the script verifies the SHA-256 checksum, stops the backend and worker cleanly to prevent lock conflicts, restores the dump atomically, runs database migrations to current head, restarts backend and worker, and prints verified post-restore row counts matching the backup.
4. **Given** a corrupted or tampered backup file whose SHA-256 checksum does not match, **When** I run the restore command, **Then** the script aborts immediately before stopping services or altering the target database.

---

### User Story 5 — Cloud Deployment & Phone Install Playbook (Priority: P3)

As a player deploying ChessCoach to the cloud for the first time, I want a concise, copy-pasteable deployment playbook covering free ARM64 hosting, low-RAM VPS tuning, zero-port home tunneling, archive migration, phone installation, and ongoing upgrades so I can get online smoothly without guessing firewall rules, proxy settings, or secret generation commands.

**Why this priority**: Packaging only succeeds when the owner can actually go from local laptop to live HTTPS phone app in under 30 minutes without hitting provider-specific gotchas (such as OCI Ubuntu firewall rules or 1 GB VM swap setup).

**Independent Test**: Follow every documented step in a dry-run audit against the repository's actual file paths, environment variable names, CLI subcommands, and script flags to confirm 100% accuracy and zero stale references.

**Acceptance Scenarios**:

1. **Given** I choose Oracle Cloud Always Free ARM64, **When** I follow the playbook from VM creation through firewall setup, DNS record, secret generation, stack startup, and archive migration, **Then** every command matches the actual repository scripts and environment variables with zero undocumented steps.
2. **Given** I choose a 1 GB RAM cloud VM (AWS, Azure, GCP) or Hetzner VPS, **When** I follow that provider section, **Then** the playbook gives exact swapfile setup and low-RAM Stockfish/container tuning values.
3. **Given** I prefer zero open ports at home via Cloudflare Tunnel, **When** I follow the tunnel section, **Then** the playbook explains how to run the web service in local HTTP mode behind the tunnel while keeping secure cookies active over Cloudflare's HTTPS edge.
4. **Given** my cloud instance is running, **When** I follow the phone installation, upgrade, and credential rotation sections, **Then** I have clear instructions for iOS Safari, Android Chrome, pulling updates, and rotating my passphrase or session secret to sign out all devices.

---

### Edge Cases

- **Dollar signs in password hashes inside `.env` files**: Standard PHC hash strings containing `$` characters get silently mangled by Compose environment interpolation unless doubled (`$$`). Password hash generation MUST produce an environment-file-safe delimiter format free of `$` characters so copying a generated hash into `.env.prod` works reliably on the first try.
- **Unlinked account while signed in (`password` mode)**: If the owner signs in before linking a Chess.com username, the Onboarding view must still provide a quiet way to **Sign out** from the Top Studio Bar.
- **Session expiration during active sync/analysis polling**: Background polls (`1.2s` sync poll / `1.8s` analysis poll) receiving `401 Unauthorized` MUST stop polling cleanly and transition to the Sign-In view once (no infinite retry storm or error toast loop).
- **Protected endpoints that do not query user rows directly**: Compute-heavy or metadata endpoints (such as live position evaluation, AI coach status, and account creation) MUST enforce the exact same authentication and origin checks as user-scoped endpoints so unauthenticated callers cannot trigger Stockfish CPU work or probe configuration.
- **Spoofed `X-Forwarded-For` headers on rate-limited login**: Untrusted external clients sending forged `X-Forwarded-For` headers MUST NOT bypass login rate limiting; forwarded client IP headers are honored strictly when the direct connection comes from configured trusted proxy ranges.
- **Deep-link preservation across sign-in**: Opening a bookmarked URL such as `/?tab=games&game=412&ply=34` while unauthenticated MUST display Sign-In without rewriting/destroying the query string, and land on that exact view after signing in.
- **Public API documentation exposure**: Interactive API schema/docs endpoints (`/docs`, `/redoc`, `/openapi.json`) MUST be disabled by default in `password` mode so anonymous internet scanners cannot enumerate internal routes.
- **Public health probe DoS amplification**: Repeated unauthenticated `GET`/`HEAD` probes to the system health endpoint MUST NOT spawn a fresh Stockfish subprocess on every request; engine health checks MUST be protected by a short lock-guarded TTL cache.
- **Interrupted backup or restore**: If a backup fails midway (disk full or database down), no half-written `.dump` file should remain at the final output path; if a restore fails midway, the database transaction rolls back cleanly rather than leaving a half-dropped schema.
- **iOS transparent icon black-box artifact**: Apple's Home Screen fills transparent PNG pixels with pure black; the Apple touch icon MUST render on a solid opaque Warm Study Room background (`#141311`).
- **Stale Service Worker in local development**: The service worker MUST NOT register during local hot-reload development so developer rebuilds never hit stale cache loops.

## Requirements *(mandatory)*

### Functional Requirements

#### Authentication & Access Control

- **FR-001**: System MUST support two explicit authentication modes configured via environment variable: `local` (default, zero-login for local workstation use) and `password` (passphrase-protected single-user mode for hosted deployments).
- **FR-002**: In `local` mode, all existing user flows, API endpoints, and automated test suites MUST continue working without requiring sign-in, and the UI MUST hide sign-in screens and sign-out actions.
- **FR-003**: In `password` mode, the backend MUST fail closed during application startup and refuse to boot if the password hash is missing or malformed, or if the session signing secret is missing, shorter than 32 characters, or uses a placeholder value.
- **FR-004**: System MUST provide a non-echoing command-line helper to generate cryptographically strong salted password hashes (using strong memory-hard key derivation with environment-file-safe formatting) and high-entropy session signing secrets without accepting passwords as command-line arguments.
- **FR-005**: System MUST authenticate users in `password` mode via an `HttpOnly`, `SameSite=Lax`, host-only signed session cookie with configurable `Secure` flag (defaulting to `true`) and configurable fixed session lifetime (defaulting to 30 days).
- **FR-006**: Rotating either the session signing secret OR the configured password hash MUST automatically invalidate all previously issued session cookies across all devices without requiring database schema changes.
- **FR-007**: In `password` mode, EVERY API endpoint MUST require an authenticated session EXCEPT four explicitly public endpoints: system health check, authentication status check, sign-in submission, and sign-out submission.
- **FR-008**: System MUST route user resolution across all protected endpoints through a unified current-user dependency boundary backed by the existing `User` entity, keeping the architecture cleanly extensible to multi-user accounts in a future release.
- **FR-009**: In `password` mode, unauthenticated calls to the system health endpoint (supporting both `GET` and `HEAD`) MUST return only minimal non-sensitive availability status (`ok` or `degraded` with appropriate HTTP 200/503 status) and MUST NOT leak database errors, binary paths, usernames, game counts, or AI provider/model details; authenticated calls and `local` mode calls MUST retain the full diagnostic health payload. Engine health probes MUST be TTL-cached (`30s` healthy / `5s` degraded) so repeated unauthenticated health checks cannot trigger engine subprocess exhaustion.
- **FR-010**: In `password` mode, the backend MUST disable public interactive API documentation endpoints by default unless explicitly opted in via configuration.
- **FR-011**: System MUST enforce per-client-IP sliding-window brute-force rate limiting on sign-in failures (default maximum 5 failed attempts per 15-minute window), clearing failures for that IP upon successful sign-in, bounding tracked IP memory, returning a clear retry wait duration on lockout, and honoring forwarded IP headers ONLY from configured trusted proxy ranges.
- **FR-012**: In `password` mode, the backend MUST enforce Origin/Referer (and same-origin fetch metadata) verification on all state-changing API requests (`POST`, `PUT`, `PATCH`, `DELETE`), rejecting cross-origin or missing-origin mutation attempts with `403 Forbidden`.
- **FR-013**: On boot, the frontend MUST check authentication status before requesting private workspace endpoints; when `password` mode is active and unauthenticated, it MUST render a calm Warm Study Room Sign-In screen (consistent with `docs/BRAND.md`), preserve the current URL route across sign-in, handle `401 Unauthorized` responses globally by clearing sensitive in-memory state and returning cleanly to Sign-In, and expose a quiet **Sign out** control in the Account menu (and Top Studio Bar when no Chess.com account is linked yet).

#### Production Packaging & Hosting

- **FR-014**: System MUST provide multi-architecture (`linux/arm64` and `linux/amd64`) production container builds for the backend/worker (running as a dedicated non-root user with native Stockfish and safe migration-before-serve startup) and the static frontend served by a reverse proxy edge container.
- **FR-015**: The production edge reverse proxy MUST support both automatic HTTPS certificate provisioning when configured with a real domain and plain HTTP mode (`:80`) when deployed behind a tunnel (including configurable trusted proxy ranges so forwarded HTTPS scheme and client IP headers from a tunnel proxy are preserved) or tested locally, while proxying `/api/*` to the internal backend with forwarded headers, serving SPA routes via `index.html` fallback without intercepting `/api/*`, setting immutable caching for hashed static assets, setting `no-cache` for app entry/manifest/service worker files, and attaching baseline security headers (`X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options`).
- **FR-016**: System MUST provide a production Compose definition and production environment template where PostgreSQL, backend, and background worker remain strictly on an internal container network (zero published host ports), only the edge proxy publishes HTTP/HTTPS ports, every service defines health checks, memory limits, and log rotation caps, and production defaults to `password` authentication mode.
- **FR-017**: Production configuration MUST expose environment variables for low-RAM vs. high-RAM engine tuning (worker threads, worker hash MB, interactive threads, interactive hash MB, and per-service memory limits) without modifying application code.
- **FR-018**: Existing local development Compose configuration MUST remain intact and zero-login so local development workflows are unaffected.

#### Installable Mobile PWA

- **FR-019**: System MUST include deterministic, repository-generated static Sightline Knight icon assets (`192×192`, `512×512`, `512×512` maskable with safe-zone inset, opaque `180×180` Apple touch icon, and scalable SVG favicon) matching `docs/BRAND.md` colors (`#1B1916` / `#141311`, `#C89B54`, `#EFECE6`).
- **FR-020**: System MUST serve a valid Web App Manifest (`standalone` display mode, `#121110` background and theme colors, proper icon declarations) and mobile meta tags (`viewport-fit=cover`, iOS standalone web-app tags, theme color, Apple touch icon).
- **FR-021**: The web UI MUST respect mobile safe-area insets (`env(safe-area-inset-top)`, `env(safe-area-inset-bottom)`, left/right) on the sticky Top Studio Bar and Floating Ask Coach launcher/drawer so modern phone notches and home indicators never obscure controls.
- **FR-022**: System MUST register a minimal production-only Service Worker that strictly bypasses cache (network-only) for all `/api/*` paths, uses network-first for page navigations with a standalone Warm Study Room offline fallback page when unreachable, caches immutable hashed static assets and icons, purges stale caches on activation, and updates cleanly across deployments.

#### Backup, Restore & Deployment Playbook

- **FR-023**: System MUST provide a one-command backup script that creates a compressed custom-format PostgreSQL dump with owner-only permissions (`0600`) and a matching SHA-256 checksum file, cleans up partial temporary files on failure, prints exact archive size and key table row counts, and never echoes credentials.
- **FR-024**: System MUST provide a one-command restore script that validates backup presence and SHA-256 checksum before making changes, refuses to overwrite a non-empty database unless `--force` is explicitly provided, stops backend and worker services during restore to prevent lock conflicts, restores atomically inside a single transaction, runs database migrations to current head, restarts backend and worker cleanly, and prints verified post-restore row counts.
- **FR-025**: System MUST provide a deployment playbook (`docs/DEPLOY.md`) with copy-pasteable end-to-end instructions for Oracle Cloud Always Free ARM64 (primary), 1 GB low-RAM AWS/Azure/GCP/Hetzner tuning, Cloudflare Tunnel zero-port home hosting, migrating an existing local game archive, installing ChessCoach as a phone app on iOS Safari and Android Chrome, upgrading deployments, and rotating credentials.

### Key Entities *(data & configuration concepts)*

- **Auth Policy Configuration**: Runtime authentication mode (`local` or `password`), salted password hash, session signing secret, session lifetime, secure-cookie policy, rate-limit thresholds, and trusted reverse-proxy IP ranges.
- **Authenticated Session**: Stateless cryptographically signed token stored in an `HttpOnly` browser cookie, identifying the authenticated user (`User.slug`), issue time, and fixed expiration time, bound cryptographically to both the session secret and current password hash digest.
- **Login Rate-Limit Window**: Bounded in-memory per-client-IP record of recent failed authentication timestamps used to enforce temporary sign-in lockouts.
- **Production Service Topology**: Four-container deployment graph (`db`, `backend`, `worker`, `web`) with strict internal-vs-edge network separation, persistent data/TLS volumes, health checks, memory ceilings, and log rotation.
- **Installable Web App Bundle**: Static manifest, Sightline Knight icons, offline fallback page, and cache-versioned service worker delivering native-like mobile installation with zero API caching.
- **Database Backup Bundle**: Paired compressed database dump (`.dump`) and SHA-256 integrity file (`.dump.sha256`) capturing full user archive state for portable migration and recovery.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In `local` mode, 100% of existing automated backend and frontend tests pass with zero modifications required for authentication, and local users open the app with zero sign-in friction.
- **SC-002**: In `password` mode, 100% of protected API endpoints reject unauthenticated requests (`401`) and cross-origin state-changing requests (`403`), while unauthenticated health probes expose zero internal diagnostics or player data.
- **SC-003**: Startup in `password` mode fails deterministically in under 2 seconds whenever the password hash or session signing secret is missing, weak, or malformed.
- **SC-004**: Sign-in succeeds in under 1 second on valid credentials, persists across browser reloads, cleanly returns to Sign-In within 1 interaction upon Sign out or session expiration, and enforces lockout on the 6th consecutive failed attempt from the same client IP.
- **SC-005**: The production container stack builds cleanly, exposes only edge HTTP/HTTPS ports (`0` database, API, or worker ports exposed publicly), serves hashed static assets with immutable cache headers, revalidates app entry and service worker with `no-cache`, and passes end-to-end sign-in and workspace verification.
- **SC-006**: Backup and restore round-trip on a populated database achieves 100% exact row-count parity across games, plies, drills, and linked accounts, safely blocks non-forced overwrites of non-empty databases, and rejects tampered backups via SHA-256 mismatch.
- **SC-007**: Mobile (`375px`) standalone PWA inspection confirms valid manifest fields, all required Sightline Knight icon assets load with valid dimensions and non-transparent Apple touch background, safe-area insets prevent overlap on top/bottom chrome, `/api/*` requests store `0` entries in browser Cache Storage, and offline navigation renders the Warm Study Room offline fallback cleanly.
- **SC-008**: A player following the deployment playbook can configure secrets, start the production stack, migrate an existing local archive, and install the app on iOS or Android using only documented commands with zero undocumented workarounds.

## Assumptions

- **Single personal user in v1 cloud deployment**: Spec 010 secures the existing default `User` (`slug="local"`) with a personal passphrase while designing the `get_current_user` dependency and signed token `sub` claim so future multi-user registration/login (with per-user credentials) plugs in cleanly without rewriting route handlers or core tables.
- **No database schema migration required**: Because sessions are stateless HMAC-signed cookies and the single user record already exists in `users`, Spec 010 introduces zero Alembic migrations, eliminating migration risk during cloud rollout and backup restores.
- **Single backend HTTP worker process**: Because `SyncManager`, `InteractivePositionEvaluator`, and the in-memory login rate limiter run in-process inside the `backend` container (while CPU-heavy batch analysis runs in the separate `worker` container), production runs 1 async backend HTTP worker process per host, keeping memory footprint small and state coherent.
- **Reverse proxy terminates TLS**: On cloud VMs, Caddy manages Let's Encrypt TLS directly; behind Cloudflare Tunnel, Cloudflare terminates TLS at the edge and forwards to Caddy over local HTTP.
- **Non-Goals (Explicitly Deferred)**: Multi-user self-registration, OAuth/SSO login, billing/subscriptions, multi-node Redis rate-limit clustering, and full offline read/write game sync (offline support is intentionally limited to a calm offline notice and static asset caching, never caching private `/api/*` data).
