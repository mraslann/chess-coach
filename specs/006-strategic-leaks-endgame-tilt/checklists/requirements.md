# Specification Quality Checklist: Recurring Strategic Leaks, Endgame Playbook & Tilt Analytics

**Purpose**: Validate Spec 006 specification completeness, clarity, and governance alignment before proceeding to implementation.
**Created**: 2026-12-08
**Feature**: [spec.md](../spec.md)

## Content Quality

- [x] No implementation details (languages, frameworks, raw SQL/API payloads) leak into user-facing requirements
- [x] Focused on concrete ~1500 chess improvement value and user outcomes
- [x] Written clearly for product & engineering stakeholders
- [x] All mandatory sections completed (User Scenarios & Testing, Edge Cases, Requirements, Key Entities, Success Criteria)

## Requirement Completeness

- [x] No `[NEEDS CLARIFICATION]` markers remain
- [x] Requirements are testable and mathematically unambiguous (exact net-material SEE gain, non-circular 3-step evaluation order, recurrence `>= 3` games, tilt/fatigue `n >= 10` in both groups, `<= 30 min` true inter-game break)
- [x] Success criteria are measurable and verifiable with automated tests + benchmarks
- [x] Success criteria are technology-agnostic
- [x] All acceptance scenarios are defined across all 4 user stories
- [x] Edge cases are thoroughly identified (normal equal trades, final-move fallback, trapped corner rook, long Rapid games + midnight rollover, 0 analyzed games, partial coverage, 0/1-move games, forced single legal moves, garbage time, late promotions, custom FEN, Daily exclusion, same-timestamp ties, concurrent unlink/re-analysis, 5,441+ game latency & bind-overflow safety)
- [x] Scope is clearly bounded (no puzzle bank, no live-game assistance, no Stockfish re-runs)
- [x] Dependencies and assumptions identified (reuses Spec 002 evaluations/PVs, Spec 003 partitioning & confidence guards, Spec 004 deep-link engine, Spec 005 deterministic endgame classifier & 5-tool coaching loop)

## Feature Readiness

- [x] All functional requirements (`FR-001`–`FR-010`) and non-functional requirements (`NFR-001`–`NFR-005`) have clear verification paths
- [x] User scenarios cover all 5 approved coaching dimensions
- [x] Feature strictly honors Constitution Principles I–VII, `docs/BRAND.md`, and `ADR-001`–`ADR-011`
- [x] Zero contradictions across `spec.md`, `research.md`, `plan.md`, `data-model.md`, `contracts/patterns-api.md`, `quickstart.md`, and `tasks.md`

## Notes (Adversarial Gate 1 Revision Log)

All 4 `P0`, 4 `P1`, and 3 `P2` findings from the Independent Adversarial Reviewer were resolved across all Spec 006 artifacts:
1. **P0-1**: Added `v_player_captured` subtraction (`net_opp_gain = opp_see_gain - v_player_captured`) in both `FR-001(1)(b)` and `FR-001(2)(b)` so normal equal trades (e.g., `B×N` recaptured by `P×B`) are never misclassified as hung pieces.
2. **P0-2**: Enforced non-circular 3-step evaluation order (Step 1 `is_tactical_oversight` → Step 2 6 strategic motifs → Step 3 `error_nature`) plus strict equal-value trade requirements on `bad_endgame_transition` & `avoided_simplification_when_ahead` and any-equal-trade exclusion on `traded_down_when_behind`.
3. **P0-3**: Added nullable `games.started_at` (parsed in `pgn_parser.py` with UTC midnight rollover handling + fast header-prefix regex backfill in migration `0005`) so `analytics/sessions.py` measures true inter-game breaks (`max(0, g[i].started_at - g[i-1].played_at)`) with clean fallback to `played_at` delta.
4. **P0-4**: Eliminated all unbounded `IN (...)` clauses — mandated `JOIN games` in `habits_service.py` and ordered `Game.id` Python intersection + bounded `<= 100` `page_ids` hydration in `GET /api/games`.
5. **P1-1**: Enforced identical persisted-ply inputs for live `pipeline.py` and backfill, exact `k == N` final-ply fallback on `B_N`, and defensive `parse_san()` + `len(san_line) >= 3` bounds checks.
6. **P1-2**: Enforced strict `(endgame_type, endgame_conversion_bucket)` pair matching + case-insensitive & string-form matching in `verifier.py`.
7. **P1-3**: Added `tilt_bucket`/`session_bucket` to `deepLinkTarget.ts` Rule 7 and pre-move entry board `B_{k-1}` WP to Rule `0c` (`winning_unconverted`).
8. **P1-4**: Mandated SQLAlchemy Core `sa.table(...)` isolation and 2-step selective `top_pvs` fetching in migration `0005` backfill.
9. **P2-1 / P2-2 / P2-3**: Standardized `capped_side_cp`, player-POV mate signs (excluding `0`), player-relative ranks + trapped corner rook guard, largest-remainder `100.0%` rounding, exact `player_accuracy`/`endgame_accuracy` denominators, shared `snap_now`, non-locked `tool_query_player_patterns` habits, and `OverviewView.tsx` auto-refresh deps.
