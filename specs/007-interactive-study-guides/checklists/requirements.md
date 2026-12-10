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

## Notes (Adversarial Gate 1 Revision Log)

All **5 P0 blockers**, **7 P1 architecture/edge-case fixes**, and **4 P2 improvements** from the Independent Adversarial Spec Reviewer have been resolved across all 8 Spec 007 artifacts:

- **P0-1**: Added `backfill_patterns.py` `target_version < 3` guard skipping `tactical_motif` rows when invoked by earlier migrations (`0004`/`0005` → `0007`) and added explicit Postgres 16 `0004 -> 0007` pre-seeded analyzed-game migration verification (`plan.md`, `data-model.md`, `research.md`, `quickstart.md`, `tasks.md`).
- **P0-2**: Explicitly widened `CoachingThreadRead.scope` to `Literal["game", "overview", "study"]` across backend `schemas.py` and frontend `types.ts` (`data-model.md`, `contracts/study-guides-api.md`, `plan.md`, `tasks.md`).
- **P0-3**: Aligned Step 1 (`one_move_tactical_oversight`) with `_pv_has_double_attack` and tightened `fork_or_double_attack` (`m2` not checkmate, `m2.to_square != m1.to_square`, `m2.from_square == m0.to_square` capturing one of `>= 2` high-value attacked targets, `_see_gain_for_capture >= 2`) across `spec.md`, `research.md`, `plan.md`, and `tasks.md`.
- **P0-4**: Added strict `CoachingMessage.anchor_label <= 64` & `CoachingThread.title <= 160` truncation rules + Postgres 16 test, and added `VerifiedVariationAttachment.anchor_fen` with cross-scenario `playVariationOnStudyBoard(anchorFen, variation)` snap + `"Back to guide"` reset (`spec.md`, `research.md`, `data-model.md`, `contracts/study-guides-api.md`, `plan.md`, `tasks.md`).
- **P0-5**: Defined deterministic single-filter highest-count drill-down rule for multi-motif Study Guides (`rated = None`, `analyzed_only = True`, `matching_games_count === drilldown.expected_count`, honest pattern-specific button label) with 100% `GET /api/games` parity test (`spec.md`, `data-model.md`, `contracts/study-guides-api.md`, `plan.md`, `quickstart.md`, `tasks.md`).
- **P1-1**: Reordered `tasks.md` Phase 2 so `patterns.py` v3 (`T003`) + `backfill_patterns.py` guard (`T004`) strictly precede Alembic migration `0007_study_guides_tactics.py` (`T007`).
- **P1-2**: Tightened `back_rank_weakness` escape-rank containment check onto `board_after_reply`, enforced `not _opp_mate_in_1_or_2(eval_mate_before)` on `k == N` `final_ply_mate_in_1`, and updated `hung_piece` to subtract `_move_material_gain` for net-positive promotion trades (`spec.md`, `research.md`, `plan.md`, `tasks.md`).
- **P1-3**: Specified strictly bounded 2-step indexed non-catalog opening fallback query (`LIMIT 6` recent `Game` rows via `ix_games_user_opening_family` + `game_plies` `ply_number <= 10` via `uq_game_plies_game_ply_number`, zero PGN parsing) (`research.md`, `plan.md`, `tasks.md`).
- **P1-4**: Updated `App.tsx` task for `min-h-screen` on `overview` & `study`, 3-way `<StudyView />` render, and instant `coaching_level` sync between Account popover and Study header (`research.md`, `plan.md`, `tasks.md`).
- **P1-5**: Specified `StudyGuideModal` `z-40` beneath `FloatingCoachDrawer` `z-50`, layered `Escape` handling, and exact `<InteractiveStudyBoard />` keyboard shortcut suppression rules (`spec.md`, `research.md`, `plan.md`, `quickstart.md`, `tasks.md`).
- **P1-6**: Specified exact mobile `< sm` `TopStudioBar` tightening (`px-2 sm:px-3`, `pl-2 sm:pl-3`, `gap-2 sm:gap-4`, `max-w-[96px] sm:max-w-[164px]`) for zero overflow on `375px` (`research.md`, `plan.md`, `tasks.md`).
- **P1-7**: Specified Study Q&A LLM JSON schema + `_sanitize_coach_prose()`, `GET /api/coach/study/threads` `404`, exact `AskStudyCoachRequest` bounds, SQL `> 0` rating pre-filter before `LIMIT 30` + `int(round(statistics.median(ratings)))`, and `OpeningBookPreviewModal` retention for ad-hoc Q&A book lines without `family_key` (`spec.md`, `research.md`, `data-model.md`, `contracts/study-guides-api.md`, `plan.md`, `tasks.md`).
- **P2-1..P2-4**: Added ADR-001 addendum task (`docs/DECISIONS.md`), explicit `phase=tactics` ↔ `tactics_checkmates` & omitted-`phase` `?tab=study&guide=<slug>` resolution, `get_analysis_status()` rating-detection short-circuit when `coaching_level != "auto"`, and active `coaching_level`/`active_band`/`detected_rating` exposure in `query_player_patterns` (`tools.py`).

- **Ready for Gate 1 Re-Review**: Zero implementation code has been written; all amended Spec 007 artifacts are committed cleanly on branch `007-interactive-study-guides`.
