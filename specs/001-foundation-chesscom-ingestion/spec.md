# Feature Specification: Project Foundation & Chess.com Ingestion

**Feature Branch**: `001-foundation-chesscom-ingestion`

**Created**: 2026-12-02

**Status**: Draft

**Input**: Spec 001 — Project Foundation & Chess.com Ingestion: local-first containerized foundation with health-verified bundled chess engine runtime, canonical `user_id`-scoped relational model for users/accounts/games/moves/clocks, respectful idempotent Chess.com Published-Data API ingestion, and a restrained editorial web application shell with account sync and a filterable, paginated Game Library.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Local Workspace Boot & System Health Verification (Priority: P1)

A player running Chess Coach on their own computer clones the repository, copies the provided environment configuration template, and starts the entire local workspace with a single command. All core services — the web interface, the application service, the persistent data store with versioned schema migrations, and the bundled local chess engine runtime — start cleanly and report healthy, with zero external AI provider keys required.

**Why this priority**: Everything else in Chess Coach depends on a reliable, repeatable, zero-cost local foundation that is cloud-portable by design and confirms the bundled chess engine runtime is ready before downstream analysis features are built.

**Independent Test**: Can be fully tested on a clean checkout by copying the configuration template, running the single startup command, verifying the web application loads in a browser, and checking the system health report confirms persistent storage connectivity and bundled chess engine readiness without any AI credentials configured.

**Acceptance Scenarios**:

1. **Given** a clean repository checkout and a populated environment configuration file derived from the provided template, **When** the operator runs the documented single-command startup, **Then** the persistent data store, schema migrations, application service, bundled chess engine runtime, and web interface all initialize without manual intervention.
2. **Given** the local workspace is running with zero AI provider keys configured, **When** the operator queries the system health status, **Then** the system reports healthy across application service, persistent storage, and bundled chess engine readiness (including engine identification/version).
3. **Given** the workspace is stopped and restarted, **When** the operator opens the web interface again, **Then** all previously stored account links, archive sync checkpoints, and imported games persist intact.

---

### User Story 2 - Connect Chess.com Account & Sync Game History (Priority: P1)

A Chess.com player opens Chess Coach for the first time, enters their public Chess.com username, and initiates a sync. The system validates that the account exists on Chess.com, begins downloading monthly game archives respectfully in the background, displays clear live progress (archives processed, games imported, variants skipped), parses every standard game's moves and clock timestamps deterministically, and finishes with an honest summary of what was imported.

**Why this priority**: Importing a player's real game history reliably and respectfully is the core data foundation required for both the Game Library and all future analysis, trends, and coaching specs.

**Independent Test**: Can be fully tested by connecting a real or fixture-backed Chess.com username, running an initial sync, observing live progress transitions (`running` to `completed`), verifying compliant request headers and polite pacing, and confirming standard games and their parsed moves/clocks are persisted accurately.

**Acceptance Scenarios**:

1. **Given** no Chess.com account is connected yet, **When** the player enters a valid Chess.com username (regardless of letter casing) and triggers account connection and sync, **Then** the system verifies the account, saves the linked account scoped to the local user profile, starts an asynchronous background sync, and displays live progress until completion.
2. **Given** a Chess.com account contains both standard chess games (rated and unrated) and non-standard chess variants (such as Chess960, Bughouse, or Crazyhouse), **When** the sync completes, **Then** all valid standard chess games are imported with parsed moves, positions, and available clock times, non-standard variant games are skipped cleanly, and the sync summary explicitly reports both imported and skipped counts.
3. **Given** the system contacts Chess.com's Published-Data API during validation or archive download, **When** any outbound request is sent, **Then** it includes the configured compliant custom `User-Agent` with application identity and contact information and respects polite serial request pacing.

---

### User Story 3 - Browse, Filter, and Search the Game Library (Priority: P1)

After syncing their games, the player lands on a calm, editorial Game Library displaying their imported games ordered most-recent first. Each row presents clear, high-signal chess metadata (date, opponent and ratings, color played, outcome and termination, time control class, opening/ECO, rated status, move count, and a direct link to the original game on Chess.com). The player can paginate through large histories and filter by time control, color, result, date range, and opening/opponent search, with honest loading, empty, and error states and clear navigation showing upcoming sections without fake placeholder charts.

**Why this priority**: The Game Library is the primary user-facing deliverable of Spec 001, allowing the player to verify their imported history immediately and establishing the editorial design language for the entire application.

**Independent Test**: Can be fully tested with a populated set of imported games across multiple time controls, colors, results, dates, and openings by navigating the library, combining filters, paginating, resetting filters, and inspecting navigation and empty/error states in the browser.

**Acceptance Scenarios**:

1. **Given** a player has synced games across Bullet, Blitz, Rapid, and Daily time controls, **When** they open the Games view, **Then** games appear in reverse chronological order with crisp metadata (played date, color, opponent username and both players' ratings, outcome and termination reason, time control/class, ECO code and opening name, rated indicator, move count, and external link to Chess.com) and responsive pagination controls.
2. **Given** the player applies any combination of filters (time control class, color, result, start/end date, and search text matching opening name, ECO code, or opponent username), **When** the filters change, **Then** the library updates to show only matching games, displays the total matching count, resets to page 1, and offers a one-click action to clear active filters.
3. **Given** the player inspects the application shell and navigation, **When** viewing the top-level layout, **Then** the **Games** view is active, **Overview & Trends** is clearly labeled as an upcoming capability (without fake charts or fabricated statistics), and an explicit *"Not affiliated with Chess.com"* disclaimer is visibly displayed with zero copied Chess.com branding, assets, or trademarked terms.

---

### User Story 4 - Fast, Idempotent Incremental Re-Sync (Priority: P2)

Days later, after playing several new games on Chess.com, the player clicks **Sync Now**. Instead of re-downloading years of historical archives, the system uses stored conditional HTTP cache validators (`ETag` / `Last-Modified`) to skip unchanged past months, fetches only new or modified monthly archives, deduplicates against already-stored games, and adds only the newly completed games to the top of the library.

**Why this priority**: Incremental, cache-respectful syncing keeps daily usage fast and prevents unnecessary load or rate-limit penalties on Chess.com's public servers.

**Independent Test**: Can be fully tested by running a sync twice against an unchanged archive set (verifying conditional cache hits and zero duplicates) and then adding a new game to the latest archive and re-syncing (verifying only the updated archive is processed and only the new game is inserted).

**Acceptance Scenarios**:

1. **Given** an account has already completed an initial sync with stored archive cache validators, **When** the player triggers a re-sync and no historical archives have changed, **Then** unchanged monthly archives respond as unmodified and are skipped without re-parsing, and zero duplicate games are created.
2. **Given** new games have been played in the current month (or a newly started month) since the last sync, **When** the player triggers a re-sync, **Then** only the new or modified monthly archives are downloaded and processed, previously imported games remain unchanged without duplicates, and the newly finished games appear at the top of the Game Library.
3. **Given** a sync is already in progress for a linked account, **When** the player attempts to trigger another sync for that same account, **Then** the system prevents a duplicate concurrent run and continues reporting progress for the active sync.

---

### User Story 5 - Resilient Error Recovery, Partial Syncs & Account Management (Priority: P2)

Real-world external data is messy: a player might mistype their username, hit a temporary Chess.com rate limit (`429`) or network outage midway through a multi-year sync, encounter a game with missing clocks or malformed PGN, or decide to unlink a mistakenly connected account. The system handles every failure transparently — backing off politely on rate limits, preserving already-completed monthly archives on partial failure so retries resume cleanly, isolating individual corrupt games without aborting the archive, and allowing safe account unlinking with confirmation.

**Why this priority**: A personal workbench that crashes on one weird historical PGN or loses 40 months of sync progress on a temporary network hiccup breaks user trust immediately.

**Independent Test**: Can be fully tested using simulated invalid usernames, HTTP `429` rate-limit responses, mid-sync network interruptions, malformed/clockless PGN fixtures, and account unlink flows.

**Acceptance Scenarios**:

1. **Given** a user submits an empty, invalid, or non-existent Chess.com username, **When** the system validates the username, **Then** no broken account link is created and the UI displays a clear, non-technical error explaining that the Chess.com username could not be found.
2. **Given** a multi-month sync receives HTTP `429 Too Many Requests` or transient upstream errors, **When** retries occur, **Then** the system applies exponential backoff (honoring `Retry-After` if present); if retries are exhausted mid-sync, all previously completed archives remain safely stored, the sync run is recorded as `partial` or `failed` with a clear explanation, and clicking **Sync Now** resumes without duplicating prior archives.
3. **Given** an archive contains an individual game with missing PGN text, malformed move notation, or missing clock tags, **When** the archive is processed, **Then** games with missing clocks are still imported with clock fields marked absent, while unparseable/corrupt games are logged and counted as skipped/failed in the sync summary without aborting the remaining valid games in the archive.
4. **Given** a Chess.com account is connected, **When** the player chooses to unlink/disconnect it and confirms the action, **Then** the linked account, its archive sync state, and its imported games are cleanly removed and the UI returns to the clean onboarding state.

---

### User Story 6 - Inspect Imported Game Metadata & Parsed Moves/Clocks (Priority: P3)

To verify that their games, openings, and move timestamps were imported faithfully before full interactive board analysis is built in a later phase, the player selects any game in the library to open a restrained read-only Game Summary panel showing full normalized metadata, the parsed move list with remaining clock times per move (when available), a link to view the original game on Chess.com, and a clear note that interactive board replay and engine analysis arrive in upcoming phases.

**Why this priority**: Provides immediate user confidence that PGN and clock ingestion worked accurately on real games while staying lean and avoiding premature board/engine UI work.

**Independent Test**: Can be fully tested by clicking a game row with clocks and a game row without clocks, confirming accurate move pairs, remaining clock formatting, metadata display, and clean dismissal.

**Acceptance Scenarios**:

1. **Given** the player clicks a live game row in the Game Library, **When** the read-only Game Summary panel opens, **Then** it displays the game's full metadata (players, ratings, time control, opening/ECO, result/termination, played date) alongside the parsed move sequence and remaining clock time per move.
2. **Given** the player opens a game that lacks embedded clock timestamps (such as certain daily or historical games), **When** the panel renders, **Then** the move list displays cleanly without broken time placeholders and clearly indicates that per-move clock data was not provided for this game.

---

### Edge Cases

- **Username Casing & Whitespace**: Chess.com usernames are case-insensitive (`MagnusCarlsen`, `magnuscarlsen`, leading/trailing spaces). The system trims whitespace, normalizes usernames consistently for matching/deduplication, and preserves readable display casing.
- **Zero-Game Account**: A valid Chess.com player exists (`200 OK`) but has an empty monthly archive list (`[]`) or zero standard games; sync completes cleanly with 0 games imported and the library shows a clear, helpful empty state distinct from "no account connected."
- **Non-Standard Variants**: Archives containing `chess960`, `bughouse`, `crazyhouse`, `kingofthehill`, `threecheck`, or other non-`"chess"` rules are skipped cleanly, never cause parsing crashes, and are counted explicitly in the sync summary.
- **Unrated & Bot Games**: Standard chess games marked `rated: false` (including casual or bot matches) are imported normally with `rated = false` clearly preserved and displayed so downstream analytics can filter them accurately.
- **Daily vs. Live Time Controls & Clocks**: Raw time controls vary across `"600"`, `"180+2"`, `"600|5"`, and correspondence formats like `"1/86400"` or `"1/259200"`. Clock annotations (`[%clk H:MM:SS]` or `[%clk H:MM:SS.d]`) may include tenths of a second, exceed 24 hours in daily games, or be completely absent; clock parsing handles all formats safely without failing game ingestion.
- **External Game Identifier Stability**: Chess.com game records include a `uuid` on modern games and a canonical game `url` on all games; deduplication uses the stable platform game identifier (`uuid` when present, falling back deterministically to the canonical game URL) so older archives without UUIDs never duplicate.
- **Clock Anomalies & Increment Arithmetic**: Elapsed time spent per ply accounts for move increments where applicable; if clock jitter, correspondence delays, or missing prior clocks would produce a negative or non-deterministic elapsed time, the system avoids storing nonsensical negative durations (clamping or recording elapsed time as absent).
- **Zero-Move / Aborted / Missing-PGN Games**: Games lacking a `pgn` field or ending before a single legal move is played are handled safely: games with missing/empty PGN are counted as skipped with a reason rather than crashing the sync; valid zero-move games (if present with headers) do not divide by zero or fail ply parsing.
- **Full Termination Spectrum**: All Chess.com player result codes (`win`, `checkmated`, `resigned`, `timeout`, `abandoned`, `lose`, `agreed`, `stalemate`, `repetition`, `insufficient`, `50move`, `timevsinsufficient`) map deterministically to canonical outcome (`win` / `loss` / `draw`) from the linked player's perspective plus a readable termination reason.
- **ECO & Opening Extraction**: Chess.com's top-level JSON `eco` field is often a URL slug rather than a 3-character ECO code; the parser extracts the canonical ECO code (e.g., `B90`) and human-readable opening name reliably from PGN headers and/or normalized opening slug, falling back gracefully when absent.
- **Current-Month Archive Mutation**: The current calendar month's archive changes as new games finish, whereas historical closed months rarely change. Conditional requests (`If-None-Match` / `If-Modified-Since`) automatically detect modified months (`200 OK`) while skipping unchanged months (`304 Not Modified`).
- **Mid-Sync Interruption & Resumability**: If the application restarts or upstream requests fail after archive 12 of 30, archives 1–12 remain committed with their cache validators; any stale `running` sync left behind by an unexpected process crash is reconciled cleanly on startup so the user is never permanently locked out of syncing.
- **Missing Contact `User-Agent` Configuration**: If the environment configuration omits a custom `User-Agent` contact string, the system warns clearly and refuses to send an unidentifiable default HTTP client header to Chess.com.
- **Zero-Match Filters vs. Unpopulated Library**: Applying restrictive filters that match zero games displays a "No games match your current filters" empty state with a "Reset filters" action — never misrepresenting the library as empty or disconnected.

## Requirements *(mandatory)*

### Functional Requirements

#### Local-First Foundation & Operational Readiness

- **FR-001**: The system MUST launch its full local environment (web interface, application service, persistent relational data store, and bundled local chess engine runtime) via a single documented containerized command from a clean checkout.
- **FR-002**: All runtime configuration (database connection, service ports, Chess.com `User-Agent` identity/contact, sync pacing limits, and optional future provider settings) MUST follow 12-factor environment-variable configuration with a checked-in `.env.example` template and zero hardcoded secrets or host-specific paths.
- **FR-003**: Database schema changes MUST be managed through versioned, repeatable migrations with an initial baseline migration establishing all Spec 001 entities cleanly on an empty database.
- **FR-004**: The system MUST expose a health verification capability that confirms (a) application service responsiveness, (b) persistent data store connectivity, and (c) bundled local chess engine runtime availability (by verifying the engine initializes and responds to a basic readiness handshake).
- **FR-005**: All Spec 001 capabilities — startup, health verification, account connection, Chess.com syncing, move/clock parsing, and browsing/filtering the Game Library — MUST operate completely with zero AI/LLM API keys configured.

#### Canonical Data Model & Extensibility Boundaries

- **FR-006**: Every core persisted record (linked accounts, games, parsed moves, archive sync states, and sync runs) MUST be scoped to a `user_id` from day one, with a single default local user profile automatically provisioned on first startup so no authentication or registration flow is required in v1.
- **FR-007**: The system MUST store linked external platform accounts using a platform-neutral representation (`platform`, normalized username, display username, last synced timestamp) and isolate Chess.com-specific ingestion behind a platform adapter boundary so future platforms (such as Lichess) can be added without modifying canonical game or move storage.
- **FR-008**: Imported games MUST be stored canonically and deduplicated idempotently by `(user_id, platform, external_game_id)` so repeated or overlapping syncs never create duplicate games. Each game record MUST capture: external URL, played/ended UTC timestamp, time control class (`bullet`, `blitz`, `rapid`, `daily`), raw time control string, rated flag, rules/variant identifier, player color (`white` / `black`), white and black usernames and ratings, normalized outcome from the linked player's perspective (`win` / `loss` / `draw`), normalized termination reason, ECO code, opening name, total ply count, raw PGN text, and an analysis readiness status initialized to `pending` (reserved for downstream engine analysis).
- **FR-009**: For every valid imported standard chess game, the system MUST deterministically parse and persist canonical per-ply move records containing: ply number (1-indexed), side to move, move in SAN and UCI notation, resulting board position (FEN), remaining clock time in seconds (nullable when absent), and elapsed time spent on that ply in seconds (nullable when not deterministically calculable from prior clock + increment). The per-ply record structure MUST leave a clean extension point for downstream engine evaluations without storing dummy evaluations in Spec 001.
- **FR-010**: The system MUST persist per-archive conditional cache metadata (`archive_url` / year-month, `ETag`, `Last-Modified`, last checked timestamp, last synced timestamp) and a `SyncRun` history record (status, timestamps, archive progress counts, imported/skipped/failed game counts, and error/warning summary) for each linked account.

#### Respectful Chess.com Ingestion & Deterministic Parsing

- **FR-011**: Before linking a Chess.com account, the system MUST trim and normalize the submitted username and verify that the public profile exists via Chess.com's Published-Data API, rejecting non-existent or invalid usernames with a clear, user-friendly error.
- **FR-012**: Every outbound request to Chess.com MUST include a configurable, compliant custom `User-Agent` header identifying the application name and operator contact information; the system MUST never scrape HTML pages or send anonymous default HTTP client headers.
- **FR-013**: Monthly archive synchronization MUST fetch archives serially (never firing concurrent bursts against Chess.com), enforce a configurable polite minimum delay between outbound requests, send conditional cache headers (`If-None-Match` and/or `If-Modified-Since`) whenever stored validators exist, and skip re-parsing archives that return `304 Not Modified`.
- **FR-014**: Upon receiving HTTP `429 Too Many Requests` or transient upstream network/5xx errors, the system MUST apply bounded exponential backoff (respecting `Retry-After` headers when provided) and, if retries are exhausted, persist a `partial` or `failed` sync status with a clear message while retaining all archives already committed during that run.
- **FR-015**: Account synchronization MUST run asynchronously without blocking web requests, enforce single-flight protection so at most one sync runs per linked account at a time, automatically recover stale interrupted runs after unexpected service restarts, and expose live progress updates (phase/status, archives processed out of total, games imported, variants skipped, games skipped/failed).
- **FR-016**: During ingestion, the system MUST import standard chess games (`rules == "chess"`), including both rated and unrated games, and MUST skip non-standard chess variants while explicitly recording and surfacing the count of skipped variant games in the sync run summary.
- **FR-017**: Move, board-state, ECO/opening, and `[%clk]` clock parsing MUST be 100% deterministic, gracefully handling missing clocks, sub-second clock precision, multi-hour daily clocks, increment-adjusted elapsed time calculations, and diverse termination codes. If an individual game has missing or malformed PGN that cannot be parsed, the system MUST isolate and log that failure, increment the sync run's failed/skipped count, and continue processing all remaining games in the archive.
- **FR-018**: Users MUST be able to trigger a manual incremental re-sync at any time for their connected account, and MUST be able to unlink/disconnect a connected account (after explicit confirmation), removing that linked account's stored games, plies, archive cache states, and sync runs cleanly.

#### Editorial Web Interface, Navigation & Compliance

- **FR-019**: The web interface MUST implement a restrained, desktop-first responsive editorial aesthetic with clear typographic hierarchy, calm neutral surfaces, high signal-to-noise ratio, and zero gratuitous gradients, decorative vanity cards, or gamification clutter.
- **FR-020**: Top-level navigation MUST present the application's core workbench structure clearly: **Games** as the active primary workspace in Spec 001, and **Overview & Trends** visibly labeled as an upcoming capability (clicking it opens a calm, honest upcoming-milestone notice describing what is planned, never rendering fake placeholder charts, dummy scores, or fabricated trend data).
- **FR-021**: The workspace MUST provide a clean Chess.com account connection and sync control area allowing the user to: connect a username when unlinked, view the connected username and last synced timestamp, trigger a manual incremental sync, monitor live sync progress and summary statistics (imported, skipped variants, errors/warnings), and unlink the account with confirmation.
- **FR-022**: The Game Library MUST display imported games in reverse chronological order (most recent first, with deterministic tie-breaking) with pagination controls (defaulting to 25 games per page), total result count, and crisp per-game metadata: date/time played, player color indicator, opponent username and both ratings, outcome (`Win` / `Loss` / `Draw`) with termination reason, time control class and raw time control, ECO code and opening name, rated/unrated indicator, move count, and an external link opening the original game on Chess.com in a new tab.
- **FR-023**: The Game Library MUST support combining filters across:
  - Time control class (All, Bullet, Blitz, Rapid, Daily)
  - Player color (All, White, Black)
  - Result (All, Win, Loss, Draw)
  - Date range (from date, to date)
  - Search query matching opening name, ECO code, or opponent username (case-insensitive)
  along with a clear active-filter indicator and one-click reset.
- **FR-024**: Selecting a game in the library MUST open a lightweight read-only Game Summary view showing full normalized metadata, the parsed move list with per-move remaining clock times (when available), a direct link to the original Chess.com game, and a clear note indicating that interactive board replay and engine analysis will arrive in upcoming phases.
- **FR-025**: Every user-facing view and interaction MUST implement complete, honest states: initial loading skeletons/indicators, onboarding empty state (no account connected), zero-games synced empty state, zero-matching-filters empty state, active syncing progress state, partial-sync warning state, and actionable error states with retry options.
- **FR-026**: The application shell MUST visibly display an explicit non-affiliation disclaimer (*"Chess Coach is an independent tool and is not affiliated with Chess.com"*) and strictly uphold IP hygiene: zero copied Chess.com visual themes, logos, icons, sounds, move glyphs, or trademarked terms (such as "Game Review").

### Non-Functional Requirements

- **NFR-001 (Cloud Portability)**: Container definitions and service wiring MUST keep application logic stateless and configuration externalized via environment variables so moving from local containerized execution to a cloud hosting platform or single virtual server requires configuration changes only.
- **NFR-002 (Rate-Limit Safety)**: Outbound Chess.com archive sync requests MUST execute serially with a configurable pacing interval keeping throughput well below Chess.com's burst rate limits (defaulting to polite serial pacing under 60 requests/minute).
- **NFR-003 (Responsive Usability & Accessibility)**: The web interface MUST render cleanly without horizontal overflow on desktop (1280px+) and smaller viewports (down to 768px tablet and 375px mobile), support keyboard navigation for forms, filters, pagination, and dialogs, and meet WCAG AA text contrast standards.
- **NFR-004 (Deterministic Verification)**: Core domain logic (PGN move/FEN parsing, `[%clk]` clock and elapsed-time extraction, Chess.com termination mapping, idempotent deduplication, and conditional archive sync state transitions) MUST be deterministically testable without live network access using curated fixture datasets.

### Key Entities *(include if feature involves data)*

- **User**: Logical owner boundary (`user_id`) for all accounts and game data. Auto-provisioned as a single default local user in v1 to preserve clean multi-user extensibility without premature authentication overhead.
- **LinkedAccount**: Represents a user's connection to an external chess platform (`user_id`, `platform`, `normalized_username`, `display_username`, `platform_profile_url`, `last_synced_at`, timestamps). Unique per `(user_id, platform, normalized_username)`.
- **ArchiveSyncState**: Tracks conditional HTTP caching and checkpoint status per monthly archive for a linked account (`linked_account_id`, `archive_url`, `year`, `month`, `etag`, `last_modified`, `last_checked_at`, `last_synced_at`, `games_count`).
- **SyncRun**: Records each sync attempt for transparent user feedback and troubleshooting (`linked_account_id`, `status` [`queued`, `running`, `completed`, `partial`, `failed`], `started_at`, `finished_at`, `archives_total`, `archives_processed`, `archives_unchanged`, `games_imported`, `games_skipped_duplicate`, `games_skipped_variant`, `games_failed`, `error_message`).
- **Game**: Canonical platform-neutral chess game record (`user_id`, `linked_account_id`, `platform`, `external_game_id`, `external_url`, `played_at`, `time_class`, `time_control`, `rated`, `rules`, `player_color`, `white_username`, `white_rating`, `black_username`, `black_rating`, `player_result`, `termination`, `eco_code`, `opening_name`, `ply_count`, `pgn`, `analysis_status`). Uniquely constrained by `(user_id, platform, external_game_id)`.
- **GamePly**: Canonical parsed half-move belonging to a `Game` (`game_id`, `ply_number`, `side_to_move`, `san`, `uci`, `fen`, `clock_remaining_sec`, `time_spent_sec`). Uniquely constrained by `(game_id, ply_number)` and structured cleanly for downstream engine evaluation enrichment.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Starting from a clean checkout with the environment template copied, an operator can launch the complete local application stack in a single command and verify that the web interface, application service, persistent storage, and bundled chess engine runtime all report healthy within 2 minutes, with zero AI provider keys configured.
- **SC-002**: Connecting a public Chess.com account with up to 1,000 games completes initial historical synchronization cleanly with zero unhandled rate-limit errors, importing 100% of valid standard chess games and accurately reporting the exact counts of skipped non-standard variants or unparseable entries.
- **SC-003**: Triggering a manual re-sync when no new games have been played completes in under 5 seconds for an account with up to 24 monthly archives by skipping unchanged archives via conditional HTTP caching, creating zero duplicate game records.
- **SC-004**: After new games are completed on Chess.com, running an incremental re-sync imports only the newly added game(s) with zero duplication of prior records and surfaces the new games at the top of the Game Library within 10 seconds of sync completion.
- **SC-005**: 100% of deterministic reference fixtures — covering live games with clocks, increment games, daily games without clocks, unrated games, non-standard variants, all Chess.com termination codes, and malformed PGNs — produce exact expected move sequences, board states, clock values, elapsed times, and error isolation outcomes.
- **SC-006**: Filtering, searching, and paginating a Game Library containing at least 1,000 games across any combination of time control, color, result, date range, and opening/opponent text returns accurate results and updates the interface in under 1 second.
- **SC-007**: Simulated mid-sync failures (rate-limit exhaustion or network interruption) retain 100% of already-completed monthly archives in persistent storage, surface a clear actionable error message in the interface, and resume cleanly on the next sync without data loss or duplication.
- **SC-008**: End-to-end user-interface verification confirms that every primary flow (onboarding, syncing, filtering, pagination, game summary inspection, account unlink, and error states) renders cleanly with editorial visual restraint, zero fake placeholder charts on upcoming navigation sections, and a visible Chess.com non-affiliation disclaimer using zero copied Chess.com branding or trademarked terminology.

## Out of Scope

The following capabilities belong to subsequent roadmap specifications and MUST NOT be built in Spec 001:

- **Engine Analysis Pipeline (Spec 002)**: Running automated chess engine evaluations over imported games, background analysis job queues, per-ply scores, win-probability deltas, phase segmentation, and mistake/blunder classification. (Spec 001 only verifies bundled engine runtime readiness and initializes each game's `analysis_status`.)
- **Player Overview & Longitudinal Trends (Spec 003)**: Overall vs. Recent comparisons, statistical confidence guards, opening/phase/conversion/time-trouble dashboards, and trend visualizations.
- **Interactive Game Workbench (Spec 004)**: Interactive chessboard, move-by-move board replay, variation exploration, evaluation bars/graphs, and clock charts.
- **AI Coaching Layer (Spec 005)**: LLM provider adapters, coaching tools, move explanations, interactive Q&A, and model evaluation harnesses.
- **Drills & Training Loops (Spec 006)**: Spaced-repetition mistake drills and sparring play-outs.
- **Lichess Ingestion Implementation (Spec 007)**: Lichess game streaming sync and token/OAuth management (only the platform-neutral data model and ingestion adapter boundary are established in Spec 001).
- **Multi-User Authentication & Cloud Deployment Templates (Spec 008)**: Login/registration, billing, and production cloud deployment manifests.
- **Prohibited / Non-Goal Capabilities**: Live-game assistance, HTML scraping of Chess.com, non-standard chess variant ingestion, social features, or gamification elements.

## Assumptions

- **Governance & Stack Alignment**: Architectural and technology choices (modular monolith, local containerized composition, relational database, backend/frontend frameworks, native bundled chess engine runtime, and strict 12-factor portability) are governed by `.specify/memory/constitution.md`, `docs/ARCHITECTURE.md`, and `docs/DECISIONS.md` (ADR-001 through ADR-009) and will be concretely specified during `/speckit-plan`.
- **Single Local User Default (ADR-001)**: A single local user profile is auto-provisioned on startup so the player goes straight into connecting their Chess.com account without login friction, while all tables maintain `user_id` scoping for future extensibility.
- **Standard Chess Focus**: Non-standard chess variants (`rules != "chess"`) are excluded from ingestion in v1 and reported transparently as skipped counts in sync summaries so downstream standard-chess engine analysis and statistical trends remain clean and accurate.
- **Rated & Unrated Inclusion**: Both rated and unrated standard chess games are ingested and tagged with their `rated` flag so players can inspect all standard games and future analytics can filter rated vs. unrated play.
- **Full History Initial Sync**: Initial sync processes all available monthly archives for the connected Chess.com account sequentially with per-archive checkpointing so complete baseline history is ready for Spec 003 without requiring manual date range selection during onboarding.
- **Account Unlink Semantics**: Unlinking a connected Chess.com account requires explicit user confirmation and cleanly removes that linked account, its archive cache state, sync runs, and imported games so a user who mistyped or wants to switch usernames starts cleanly.
- **Operator Environment**: The local user runs a standard container runtime on a machine with outbound HTTPS access to Chess.com's public Published-Data API and supplies a valid contact string in the configured `User-Agent` environment variable.
