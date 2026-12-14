# Implementation Plan: Interactive Phase Study Guides & Rating-Adaptive Coaching

**Branch**: `007-interactive-study-guides` | **Date**: 2026-12-10 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/007-interactive-study-guides/spec.md`

---

## Summary

Build Spec 007 inside the existing ChessCoach modular monolith (`FastAPI` + `SQLAlchemy`/PostgreSQL 16 + `python-chess` + native Stockfish 17.1 + `Vite`/`React`/`TypeScript`/`Tailwind` + encapsulated Lichess `chessground`) delivering a calm, board-first **Interactive Phase Study Guides & Rating-Adaptive Coaching** experience across all three phases of chess and all ratings from Beginner (400 Elo) to Advanced (2000+):

1. **Deterministic Rating-Band Calibration & Dynamic AI Coach Prompts (`backend/app/coaching/rating_profile.py`, `prompts.py`, `service.py`)**:
   - Auto-detects `beginner (<900)`, `improver (900–1399)`, `club (1400–1799)`, or `advanced (1800+)` by filtering strictly in SQL for non-null positive player ratings (`> 0`) BEFORE `LIMIT 30` across rated live games (`rapid -> blitz -> bullet` tie-break) and taking `int(round(statistics.median(ratings)))` of up to 10 recent games in the primary pool, falling back cleanly to rated `daily` or `unrated_default` (`improver`).
   - Persists `AnalysisSettings.coaching_level` (`auto | beginner | improver | club | advanced`) via `PATCH /api/analysis/settings` (short-circuiting rating queries inside `get_analysis_status()` when `coaching_level != "auto"`), synced immediately between the Account popover and Study header.
   - Replaces hardcoded `"~1500 Elo"` prompts with band-calibrated prompt builders across Game Review, Game Q&A, Overview Brief, Overview Q&A, and Study Q&A (retaining backward-compatible default exports for existing Spec 005 evals), exposes active `coaching_level` / `active_band` / `detected_rating` in `query_player_patterns`, and records a brief ADR-001 addendum in `docs/DECISIONS.md`.
2. **Zero-Stockfish Tactical & Checkmate Pattern Breakdown (`backend/app/analysis/patterns.py` v3, `backfill_patterns.py`, migration `0007_study_guides_tactics.py`, `habits_service.py`)**:
   - Extends deterministic `python-chess` classification (`PATTERNS_VERSION = 3`) so Step 1 (`one_move_tactical_oversight`) aligns 100% with verified non-capture double attacks (`_pv_has_double_attack`) and tags `one_move_tactical_oversight` plies with `pattern_kind = 'tactical_motif'` (`missed_or_allowed_mate`, `back_rank_weakness` evaluated on `board_after_reply`, `hung_piece` subtracting `_move_material_gain`, and tightened `fork_or_double_attack` excluding checkmate/interposition captures) with bit-for-bit live-vs-backfill parity.
   - Guards `backfill_patterns.py` to skip `pattern_kind == "tactical_motif"` whenever `target_version < 3` (ensuring `0004 -> 0007` and `0005 -> 0007` upgrades on DBs with pre-seeded analyzed games never fail `ck_game_error_patterns_pattern_kind`).
   - Reversible Alembic migration `0007_study_guides_tactics` (25 chars `<= 32` for Postgres 16) adds `analysis_settings.coaching_level`, updates `game_error_patterns` & `coaching_threads` check constraints safely (with clean delete-before-narrow downgrade), and executes Core-table-isolated zero-Stockfish backfill (`target_version = 3`).
   - Surfaces `tactical_breakdown` in `GET /api/overview/habits`, supports `tactical_motif` in `GET /api/games` + `deepLinkTarget.ts` + Coach `tools.py`/`verifier.py`, and adds direct `"Review N games"` + `"Study guide"` actions in `HabitsView.tsx`.
3. **Bundled Offline Multi-Response Opening Catalog & 18-Guide Phase Study Library (`cc0_openings.json`, `study_guides.json`, `opening_book.py`, `study_catalog.py`, `study_service.py`, `api/study.py`)**:
   - Enriches all 34 CC0 openings with `goal`, `pawn_structure`, `piece_squares`, `level_focus` (4 bands), `pitfall`, and `3–4` `python-chess`-validated opponent `responses` (`id`, `label`, `opponent_move_hint`, `san_moves`, `plan`, `key_break`).
   - Synthesizes a clean, honest non-curated fallback guide for any played opening outside the 34 curated entries using strictly bounded indexed queries (`LIMIT 6` recent `Game` rows via `ix_games_user_opening_family` with `initial_fen IS NULL AND ply_count >= 4`, then `game_plies` `WHERE game_id IN (<=6 ids) AND ply_number <= 10` via `uq_game_plies_game_ply_number` — zero PGN parsing, zero full-archive scans, zero 404s).
   - Ships `study_guides.json` with 18 `python-chess`-validated interactive guides: 6 Checkmates & Tactics, 6 Middlegame Plans & Position Evaluation, and 6 Endgames (Basic Checkmates + Rook, Pawn, Minor-piece, Rook+Minor, Queen), personalized by rating band + analyzed archive leaks using a deterministic single-filter highest-count drill-down rule guaranteeing 100% `matching_games_count === drilldown.expected_count` parity with `GET /api/games`.
4. **Interactive Study Board, Free-Move Stockfish Exploration & Study Coach Handoff (`InteractiveStudyBoard.tsx`, `StudyGuideModal.tsx`, `StudyView.tsx`, `POST /api/coach/study/ask`)**:
   - One encapsulated `<InteractiveStudyBoard />` wrapping `<ChessBoard />` (`ADR-006`) + `PromotionPicker` supports curated response/scenario stepping AND free-move *"what if opponent plays X?"* drag/click exploration backed by existing `POST /api/analysis/evaluate-position` (plain-pawn eval, clickable best reply, brass best-move arrow, 1-click reset), suppressing arrow/flip shortcuts strictly when an input/select/textarea/contentEditable is focused, `PromotionPicker` is open, or `FloatingCoachDrawer` is open.
   - Dedicated `POST /api/coach/study/ask` + `GET /api/coach/study/threads` widen `CoachingThreadRead.scope` to `game | overview | study`, truncate `anchor_label <= 64` & `title <= 160`, sanitize prose via `_sanitize_coach_prose()`, and attach `anchor_fen` on `VerifiedVariationAttachment` so cross-scenario `"Play on board"` clicks either extend the active scenario or snap cleanly to `anchor_fen` with a 1-click `"Back to guide"` reset.
5. **Quiet 3-Tab Top Studio Bar & Contextual Entry Points Everywhere**:
   - Adds quiet 3rd primary tab **`Overview | Games | Study`** (`TopStudioBar.tsx` tightened for `375px` mobile fit + `navigation.ts` URL sync `?tab=study&phase=...&guide=...` including `phase=tactics` ↔ `tactics_checkmates` and omitted-`phase` guide resolution), keeping `Overview` at its clean 5 sub-tabs and `App.tsx` using `min-h-screen` for both `overview` and `study`.
   - Contextual `Guide` / `Opening guide` / `Study` actions in `OpeningsSection.tsx`, `BoardStage.tsx`, `OverviewCoachBrief.tsx` (repertoire cards with `family_key`, keeping `OpeningBookPreviewModal` for ad-hoc Q&A book lines without `family_key`), and `HabitsView.tsx` open `StudyGuideModal` (`z-40`, beneath `FloatingCoachDrawer` `z-50` with layered `Escape`) without losing context.

---

## Technical Context

**Language/Version**: Python 3.12 (backend), TypeScript 5 / React 18 (frontend)

**Primary Dependencies**:
- Backend: FastAPI, SQLAlchemy 2, Alembic, psycopg 3, Pydantic v2, `python-chess` (zero new Python dependencies).
- Frontend: Vite, React, TypeScript, Tailwind CSS, Radix Popover, Lucide icons, Lichess `chessground` (behind `<ChessBoard />`), `@fontsource/figtree` (zero new npm dependencies).

**Storage**: PostgreSQL 16 (production/Docker) and SQLite (unit tests), migrated via reversible Alembic migration `0007_study_guides_tactics.py` (`<= 32` char revision ID).

**Testing**:
- Backend: `pytest` + `ruff check .` (rating-band auto-detection & override, all 4 tactical motifs + false-positive traps + live-vs-backfill parity, 100% `python-chess` validation of all 34 opening guides + 18 phase guides, non-catalog opening fallback, `/api/study/*` & `/api/coach/study/*` endpoints including Postgres `anchor_label <= 64` truncation, 100% multi-motif & Habits drill-down count parity, zero-key baseline, Postgres 16 `0004 -> 0007` with pre-seeded analyzed games AND `0006 -> 0007 -> 0006 -> 0007` reversibility & cascade delete).
- Frontend: `vitest` (`deepLinkTarget` `tactical_motif` rules, `navigation.ts` `?tab=study&phase=...&guide=...` round-trips, study custom-line state), `npm run typecheck`, `npm run build`, Warm Study Room hygiene grep, and Playwright E2E + visual verification across desktop (`1280×800`), tablet (`768×1024`), and mobile (`375×812`).

**Target Platform**: Desktop-first responsive web application (`localhost` via Docker Compose, cloud-portable 12-factor).

**Project Type**: Modular monolith web application (`backend/` + `frontend/`).

**Performance Goals**:
- `GET /api/study/guides` and `GET /api/study/openings/{family_key}`: `< 300ms` (hard budget `< 1.0s`) on `5,000+` game archives with zero full-archive `game_plies` scans (non-catalog opening fallback fetches strictly `LIMIT 6` recent games via `ix_games_user_opening_family` and `ply_number <= 10` via `uq_game_plies_game_ply_number`) and zero unbounded `IN (...)` clauses.
- Catalog load & validation: once in memory (`< 5ms` per lookup).
- Migration `0007` backfill: `0` Stockfish calls, `< 10s` for `5,000+` analyzed games.
- Free-move Stockfish evaluation: `< 2s` locally via existing `POST /api/analysis/evaluate-position` (debounced `180ms`, `AbortController`-cancelled on rapid moves).

**Constraints**: Zero LLM keys required for core Study Guides & Stockfish exploration; strict Warm Study Room design hygiene (`docs/BRAND.md`, `ADR-010`); strict `chessground` encapsulation (`ADR-006`).

**Scale/Scope**: 34 curated multi-response openings (+ graceful synthesis for any played opening), 18 curated Checkmates/Tactics, Middlegame, and Endgame interactive guides, 4 tactical patterns, 4 rating bands (`400 -> 2000+`), 5,000+ game archive scale.

---

## Constitution Check

*Pre-Design & Post-Design Gate Evaluation:*

- **I. Deterministic Engine Truth Before AI Interpretation**: PASS — 100% of opening responses, study guide scenarios, tactical pattern tags, rating bands, and free-move Stockfish evaluations are computed deterministically by `python-chess`, Stockfish 17.1, and PostgreSQL queries. Study Coach Q&A grounds every claim in the 5 read-only deterministic tools and verifies proposed variations against the exact FEN.
- **II. Statistical Honesty & Evidence-Backed Coaching**: PASS — Rating band exposes exact `sample_games`, `rating_source`, and `source_time_class`; Study Hub recommendations cite exact archive `matching_games_count` (`n`) and never invent leak counts; Habits tactical breakdown maintains 100% count parity with `GET /api/games?tactical_motif=...`.
- **III. Provider-Independent AI & Zero-Key Graceful Baseline**: PASS — Every Study Guide, rating-band calibration, tactical breakdown, and free-move Stockfish exploration works completely with zero LLM keys configured; Study Q&A reuses the thin 2-adapter provider layer cleanly.
- **IV. Simplicity First & Modular Monolith Discipline**: PASS — Zero new dependencies, zero new containers, zero unnecessary tables (reuses `analysis_settings`, `game_error_patterns`, `coaching_threads`, `POST /api/analysis/evaluate-position`, and `<ChessBoard />`).
- **V. Design & Craft as a First-Class Engineering Requirement**: PASS — Quiet 3rd Top Studio Bar tab (`Overview | Games | Study`), clean 5-tab `Overview` preserved, Warm Study Room palette (`#121110` / `#161513` / `#1A1916` / `#23201C` / `#EFECE6` / `#C89B54`), `Figtree` + `tabular-nums`, zero gradients/sparkles/monospace/jargon, `<ChessBoard />` isolation preserved.
- **VI. Test-First Verification & Evidence Before Completion**: PASS — Comprehensive TDD test suites for classifier, catalog legality, rating calibration, API contracts, Postgres 16 migration reversibility, frontend unit tests, and Playwright multi-viewport visual QA.
- **VII. Platform Compliance & IP Hygiene**: PASS — Post-game study only, bundled CC0 opening content, zero Chess.com proprietary assets or trademarks.

---

## Project Structure & File Map

### Documentation (this feature)
```text
specs/007-interactive-study-guides/
├── spec.md
├── research.md
├── data-model.md
├── contracts/
│   └── study-guides-api.md
├── plan.md
├── quickstart.md
├── tasks.md
└── checklists/
    └── requirements.md
```

### Source Code (worktree root)
```text
docs/
└── DECISIONS.md                              # Brief ADR-001 addendum recording Spec 007 rating-adaptive extension (400 -> 2000+)

backend/
├── alembic/versions/
│   └── 0007_study_guides_tactics.py          # analysis_settings.coaching_level + game_error_patterns tactical_motif + coaching_threads study scope + v3 backfill
├── app/
│   ├── main.py                               # Mount study_router (/api/study)
│   ├── models.py                             # AnalysisSettings.coaching_level, widened GameErrorPattern & CoachingThread constraints
│   ├── schemas.py                            # CoachingLevelProfile, Study Guide DTOs, TacticalBreakdownRead, AskStudyCoachRequest, CoachingThreadRead.scope, VerifiedVariationAttachment.anchor_fen, GameSummary.opening_family_key
│   ├── analysis/
│   │   ├── patterns.py                       # PATTERNS_VERSION = 3 + Step 1 double-attack alignment + 4 guarded tactical_motif detectors (100% live-vs-backfill parity)
│   │   ├── backfill_patterns.py              # Skip tactical_motif rows whenever target_version < 3 (safe 0004/0005 -> 0007 upgrades)
│   │   └── queue.py                          # Persist/read AnalysisSettings.coaching_level & short-circuit rating detection in get_analysis_status() when != "auto"
│   ├── analytics/
│   │   ├── endgame_playbook.py               # Add TACTICAL_MOTIF_CATALOG + study_guide_slug mapping on strategic motifs & endgame types
│   │   ├── partitioning.py                   # Add tactical_motif to build_drilldown_descriptor
│   │   └── habits_service.py                 # Aggregate tactical_breakdown + attach study_guide_slug on leaks & endgames
│   ├── coaching/
│   │   ├── data/
│   │   │   ├── cc0_openings.json             # Enrich all 34 openings with goal, pawn_structure, piece_squares, level_focus (4 bands), & 3–4 legal responses
│   │   │   └── study_guides.json             # New 18-guide offline catalog (6 Checkmates/Tactics, 6 Middlegame, 6 Endgames incl. Basic Checkmates)
│   │   ├── rating_profile.py                 # Deterministic rating-band calibration (live_pool -> daily_fallback -> unrated_default) + active band resolver
│   │   ├── opening_book.py                   # Compile & python-chess-validate OpeningResponseLine entries + enriched study fields
│   │   ├── study_catalog.py                  # Load & python-chess-validate study_guides.json once in memory (<5ms)
│   │   ├── study_service.py                  # Personalized Study Hub ranking, archive matching counts, curated & graceful non-catalog opening guide synthesis
│   │   ├── prompts.py                        # Dynamic band-calibrated prompt builders (beginner/improver/club/advanced) + STUDY_QA_SYSTEM_PROMPT
│   │   ├── tools.py                          # Expose tactical_breakdown, tactical_motif drilldowns & active coaching_level/band/rating in query_player_patterns / get_game_context
│   │   ├── verifier.py                       # Whitelist tactical_motif drilldowns + verify study FEN-anchored SAN variations
│   │   └── service.py                        # Inject active_band into all coaching loops + add list_study_threads & ask_study_coach
│   └── api/
│       ├── analysis.py                       # Forward coaching_level in PATCH /api/analysis/settings
│       ├── games.py                          # Support tactical_motif query filter + expose opening_family_key on GameSummary
│       ├── coach.py                          # Add GET /api/coach/study/threads & POST /api/coach/study/ask
│       └── study.py                          # New router: GET /api/study/profile, GET /api/study/guides, GET /api/study/guides/{slug}, GET /api/study/openings/{family_key}
└── tests/
    ├── test_rating_profile.py                # Auto-band boundaries, live pool tie-breaks, daily/unrated fallbacks, manual override persistence, band prompt tests
    ├── test_tactical_motifs.py               # All 4 tactical motifs, false-positive traps, k==N parity, backfill v2->v3, Habits & GET /api/games parity
    ├── test_study_catalog.py                 # 100% python-chess legality of all 34 openings (3-4 responses each) & 18 phase guides (2-4 scenarios each) + copy hygiene
    ├── test_study_api.py                     # /api/study/* endpoints, archive personalization, non-catalog opening fallback, 5,000-game perf check
    └── test_study_coach_api.py               # /api/coach/study/ask & /threads, FEN/move validation, verified variations, unlink 409, zero-key 503, band calibration

frontend/
└── src/
    ├── api/
    │   ├── types.ts                          # Study types, CoachingLevelProfile, TacticalBreakdown, WorkspaceTab="overview"|"games"|"study", GameSummary.opening_family_key
    │   └── client.ts                         # getStudyProfile, getStudyGuides, getStudyGuideDetail, getOpeningStudyGuide, getStudyCoachThreads, askStudyCoach, tactical_motif param
    ├── utils/
    │   └── navigation.ts                     # Add "study" tab + studyPhase & studyGuide URL/History sync
    ├── workbench/
    │   ├── deepLinkTarget.ts                 # Add Rule 0b-tactical for tactical_motif drilldowns
    │   └── __tests__/
    │       ├── deepLinkTarget.test.ts        # Tests for tactical_motif deep links
    │       └── navigation.test.ts            # Tests for ?tab=study&phase=...&guide=... History serialization/parsing
    └── components/
        ├── TopStudioBar.tsx                  # Add quiet 3rd tab ("Study") + quiet Coaching level selector in Account popover
        ├── BoardStage.tsx                    # Add quiet "Opening guide" button beside opening title
        ├── overview/
        │   ├── OpeningsSection.tsx           # Add quiet "Guide" button on every opening row
        │   ├── HabitsView.tsx                # Add Tactical & checkmate breakdown + "Study guide" links + Endgame Playbook "Study" action
        │   └── OverviewView.tsx              # Wire contextual Study Guide modal opener props down to Openings/Habits/Coach
        ├── coach/
        │   ├── FloatingCoachDrawer.tsx       # Support studyContext (guide, scenario, FEN, moves_uci, playVariationOnStudyBoard) + /api/coach/study/*
        │   └── OverviewCoachBrief.tsx        # Upgrade repertoire recommendation previews to open interactive Opening Study Guide
        └── study/
            ├── InteractiveStudyBoard.tsx     # Encapsulated <ChessBoard /> + PromotionPicker + response/scenario tabs + move chips + free-move Stockfish eval + Ask Coach button
            ├── StudyGuideModal.tsx           # Contextual modal wrapper (openings + phase guides) with "Open in Study tab" & Escape/focus handling
            └── StudyView.tsx                 # Dedicated Study hub: level calibration header, "Recommended for you", phase filter tabs, played & curated openings, inline stage
```

**Structure Decision**: Clean modular monolith extension following exact Spec 001–006 conventions (`backend/app/{analysis,analytics,coaching,api}` + `frontend/src/components/study/`). Zero new services or dependencies.

---

## Complexity Tracking

No Constitution violations — zero justification rows required.
