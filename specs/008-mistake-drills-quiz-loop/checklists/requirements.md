# Specification Quality Checklist: Mistake-Replay Drills, "Quiz Me" Study & Verified Improvement Loop

**Purpose**: Validate Spec 008 specification completeness, clarity, cross-artifact consistency, and governance alignment before Gate 1 approval.  
**Created**: 2026-12-15  
**Feature**: [spec.md](../spec.md)

## Content Quality

- [x] User-facing requirements in `spec.md` focus on player outcomes across all 4 pillars ("Quiz me" in Games, personal spaced-repetition drills in `Train`, optional "Play it out vs. engine" sparring, and Verified Improvement Loop)
- [x] Zero `[NEEDS CLARIFICATION]` markers remain
- [x] All mandatory sections completed (User Scenarios & Testing, Edge Cases, Requirements, Key Entities, Success Criteria, Assumptions & Scope Boundaries)

## Requirement Completeness & Determinism

- [x] Exact deterministic Game "Quiz me" extraction rules (`FR-002`: severe player mistakes `win_prob_loss >= 10%`, garbage-time filter + mate exception + top-3 fallback, top-8 chronological ordering, zero-spoiler payload)
- [x] Exact deterministic fair-tolerance local Stockfish grading rubric (`FR-004`: stored MultiPV fast-path, mate-in-1 / mate-in-2 guards, `<= 4.0%` solved / `4.0–8.0%` playable / `> 8.0%` missed, non-spoiler 1st-miss nudge, `step_visualizer` arrows & plain-English captions on reveal)
- [x] Zero-Stockfish harvesting & deduplication (`FR-005`: up to 3 drills/game, multi-theme `theme_tags`, forced 2-move sequence detection from persisted `top_pvs[0]["san_line"]`, bounded incremental batches + `commit_game_analysis` hook, `< 500ms` at 5,000+ games)
- [x] Transparent SM-2 spaced-repetition schedule (`FR-006`: `1d → 3d → 7d → 14d → 30d..90d`, mastered at `rep >= 4`, hinted/playable `1d learning`, failed/revealed `rep = 0 + 1d + session requeue`)
- [x] Thread-safe, zero-race sparring (`FR-008`: stateless MultiPV candidate selection calibrated to `active_band` or `full` strength — NEVER mutates UCI `Skill Level` / `UCI_LimitStrength` on shared `InteractivePositionEvaluator`)
- [x] Strict Constitution Principle II statistical honesty (`FR-009`: disjoint before/after `first_practiced_at` live Chess.com games, mandatory `n_before >= 10` & `n_after >= 10` gate, honest `"Collecting live games (X/10)"` state, `Early improvement` vs. `Verified improvement`, `query_player_patterns` Coach enrichment)

## Cross-Artifact Consistency & Governance Alignment

- [x] Every constrained column in `data-model.md` is cited explicitly in `tasks.md`
- [x] Every endpoint in `contracts/api.md` maps cleanly to `plan.md` and `tasks.md`
- [x] Migration revision ID `0008_mistake_drills_loop` is `24` characters (`<= 32` chars for Postgres 16 `alembic_version.version_num VARCHAR(32)`), builds on `down_revision = "0007_study_guides_tactics"`, enforces `ON DELETE CASCADE` on `users`, `linked_accounts`, and `games`, and has lossless `downgrade()`
- [x] Strictly honors `docs/BRAND.md`, `docs/VISION.md`, and Constitution Principles I–VII (Warm Study Room palette, Figtree + `tabular-nums`, zero gradients/sparkles/monospace/ALL-CAPS/`border-l-2`, zero streaks/XP/gamification, zero Chess.com trademarks, zero `"cp"`/`"pp"`/`"plies"`/`"ACPL"` in copy, zero new dependencies, 100% zero-key local operation, 4 tabs cleanly fitting `375px` mobile)
- [x] Zero production files under `backend/app/` or `frontend/src/` modified during Gate 1

## Adversarial Gate 1 Revision Log

All **6 P0 blockers**, **5 P1 improvements**, and **2 P2 polish items** from the Independent Adversarial Spec Reviewer have been resolved consistently across all 8 Spec Kit artifacts and the interactive HTML preview:

- **P0-1**: Widened `theme_tags` to `String(512)` on `training_drills`, snapshotted `theme_tags: String(512)` onto `training_attempts`, mandated `_escape_like()` + `ESCAPE '\\'` on all SQL `LIKE` filters (`_`, `%`, `\`), and updated `impact.py` to credit EVERY canonical theme in `theme_tags` for `first_practiced_at` and all practice/mastery stats.
- **P0-2**: Explicitly specified `step_index = 1` rules for 2-move forced tactical drills (`next_step_fen` active board, never consulting `drill.top_pvs_json`, fast-path matching only `best_line_uci[2]` or immediate checkmate else live `InteractivePositionEvaluator`, mate guard decremented by 1 full move, `visual_shapes`/`action="reveal"`/`sparring_start_fen` targeting `best_line_uci[2]` on `next_step_fen`, `repeated_game_blunder = False`, and `next_step_hint_origin_square` added to `DrillAttemptResponse`).
- **P0-3**: Added `FloatingCoachDrawer.tsx` explicitly to `plan.md` and `tasks.md` (drill-anchored game context + programmatic `gameOpenRequest` when `activeTab === "train"`) and mandated `onLiveCoachContextChange(null)` in `BoardStage.tsx` whenever Quiz Me is active on an unsolved item so existing game coaching threads cannot leak spoilers.
- **P0-4**: Enumerated full `verdict` literal (`collecting | insufficient_baseline | improving | steady | needs_work`) with uniform `±2.0` percentage-point deadband (`Early improvement` at `10–14` vs. `Verified improvement` at `15+` within `improving`), mandated applying the 100-game `Before` cap AFTER filtering to eligible denominator games, specified `error_nature` themes over `game_error_patterns`, and added `drilldown: GameDrilldownDescriptor | null` to `ThemeImpactItemRead`.
- **P0-5**: Mandated idempotent per-game `SAVEPOINT` (`db.begin_nested()`) + `IntegrityError` recovery for concurrent `GET /api/training/queue` loads (with concurrency test in `T011`), and kept all 5 provenance fields strictly intact on the original card on deduplication.
- **P0-6**: Defined `due_count` unambiguously as ALL actionable drills (`status == 'new'` OR `(status IN ('learning', 'review', 'mastered') AND due_at <= now)`), added `review_due_count`, and gated the caught-up empty state strictly on `due_count == 0`.
- **P1-1..P1-5**: Omitted answer/arrow/sparring fields whenever `resolved == false` (BOTH 1st `missed` and unaccepted `playable`), added `action: "accept_playable"` to `GameQuizGradeRequest`, dropped unused `is_multi_move` from `GameQuizItemRead`, documented sparring per-step Stockfish call budget + `None` client-disconnect handling in `grader.py`/`sparring.py`, mandated already-loaded ORM collections in `commit_game_analysis()`, mandated 2-query scalar `JOIN` in `impact.py` + category-aware bounded harvesting + inclusive multi-theme category filtering + joined `Game.opening_name`, and removed `"stateless MultiPV"` jargon from the HTML preview.
- **P2-1 & P2-2**: Dropped redundant `history_uci_to_pre_move` from `GET /api/games/{game_id}/quiz` and omitted `<EvalBar />` completely during unsolved Quiz Me (zero 14px `"Hidden"` placeholder bar) for full board width on `375px` mobile.
