# Specification Quality Checklist: Interactive Phase Study Guides & Rating-Adaptive Coaching

**Purpose**: Validate Spec 007 specification completeness, clarity, cross-artifact consistency, and governance alignment before Gate 1 approval.
**Created**: 2026-12-10
**Feature**: [spec.md](../spec.md)

## Content Quality

- [x] No implementation details (languages, frameworks, raw SQL/API internals) leak into user-facing requirements in `spec.md`
- [x] Focused on concrete player value across all rating levels (`400 -> 2000+`) and all three phases (Openings, Tactics/Middlegames, Endgames)
- [x] Written clearly for product & engineering stakeholders
- [x] All mandatory sections completed (User Scenarios & Testing, Edge Cases, Requirements, Key Entities, Success Criteria, Assumptions)

## Requirement Completeness

- [x] No `[NEEDS CLARIFICATION]` markers remain
- [x] Requirements (`FR-001`–`FR-012`, `NFR-001`–`NFR-005`) are testable and unambiguous:
  - Exact rating-band thresholds (`< 900`, `900–1399`, `1400–1799`, `>= 1800`) + primary live-pool median algorithm + daily/unrated fallback
  - Exact deterministic rules & false-positive guards for all 4 `tactical_motif` patterns (`missed_or_allowed_mate`, `back_rank_weakness`, `hung_piece`, `fork_or_double_attack`)
  - Exact inventory of 34 curated multi-response openings (`3–4` responses each) + non-catalog graceful fallback + 18 non-opening guides (6 Checkmates/Tactics, 6 Middlegame, 6 Endgame incl. Basic Checkmates + 5 practical families)
  - Dedicated Study Coach contract (`POST /api/coach/study/ask` + `GET /api/coach/study/threads`) with `scope = 'study'` thread isolation and FEN-anchored variation verification
- [x] Success criteria (`SC-001`–`SC-005`) are measurable, verifiable, and technology-agnostic
- [x] All acceptance scenarios are defined across all 5 prioritized user stories
- [x] Edge cases are thoroughly identified (unrated/daily-only accounts, rating band boundaries, rare/unclassified openings, tactical false-positive traps, final-ply `k == N` parity, Postgres 16 `<= 32`-char revision ID & delete-before-narrow downgrade safety, terminal positions & abort handling on free-move Stockfish eval, mobile `375px` 3-tab fit, zero-key baseline, untrusted-data isolation)
- [x] Scope is clearly bounded (spaced-repetition "Quiz me on my mistakes" drills remain deferred to a separate subsequent spec; zero live-game assistance; zero Stockfish re-runs for tactical backfill)
- [x] Dependencies and assumptions identified (reuses Spec 002 evals/PVs, Spec 004 `POST /api/analysis/evaluate-position` & `<ChessBoard />` + `PromotionPicker`, Spec 005 5-tool coaching loop & verifier, Spec 006 `game_error_patterns` & Endgame Playbook)

## Feature Readiness & Cross-Artifact Consistency

- [x] All functional requirements (`FR-001`–`FR-012`) and non-functional requirements (`NFR-001`–`NFR-005`) map cleanly to tasks in `tasks.md` and endpoints in `contracts/study-guides-api.md`
- [x] Every constrained field in `data-model.md` is explicitly cited (`Entity.field`) in `tasks.md`
- [x] Migration revision ID `0007_study_guides_tactics` is `25` characters (`<= 32` chars for Postgres 16 `VARCHAR(32)`), builds on `down_revision = "0006_strategic_leak_severity"`, and includes delete-before-narrow `downgrade()` safety
- [x] Feature strictly honors Constitution Principles I–VII, `docs/BRAND.md`, and `ADR-001`–`ADR-011` (quiet 3rd Top Studio Bar tab `Study`, 5 Overview sub-tabs untouched, zero gradients/sparkles/monospace/jargon, zero Chess.com trademarks, zero new dependencies)
- [x] Zero contradictions across all 8 Spec Kit artifacts (`spec.md`, `plan.md`, `research.md`, `data-model.md`, `contracts/study-guides-api.md`, `quickstart.md`, `tasks.md`, `checklists/requirements.md`)

## Notes

- **Architectural Decision Highlight (Study Coach Q&A)**: Chosen dedicated `POST /api/coach/study/ask` + `GET /api/coach/study/threads` backed by `scope = 'study'` on `coaching_threads` (rather than overloading `POST /api/coach/overview/ask`) so Study conversations stay cleanly isolated from Overview filter-slice threads, persist per study guide (`anchor_fen`, `anchor_label`, `variation_moves_uci` already exist on `coaching_messages`), and support deterministic `python-chess` verification of FEN-anchored continuation lines playable directly on `<InteractiveStudyBoard />`.
- **Unrated Fallback Default**: Accounts with 0 rated games default to `improver` (`detected_rating = null`, `rating_source = "unrated_default"`) with an immediately accessible level selector in both the Account popover and Study header.
- **Ready for Gate 1 Judge Review**: Zero implementation code has been written; all 8 Spec Kit artifacts are committed cleanly on branch `007-interactive-study-guides`.
