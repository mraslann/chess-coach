# Specification Quality Checklist: Deterministic Stockfish Analysis Pipeline & Move-by-Move Replay

**Purpose**: Validate specification completeness and quality before proceeding to planning
**Created**: 2026-12-03
**Feature**: [spec.md](../spec.md)

## Content Quality

- [x] No implementation details (languages, frameworks, APIs)
- [x] Focused on user value and business needs
- [x] Written for non-technical stakeholders
- [x] All mandatory sections completed

## Requirement Completeness

- [x] No [NEEDS CLARIFICATION] markers remain
- [x] Requirements are testable and unambiguous
- [x] Success criteria are measurable
- [x] Success criteria are technology-agnostic (no implementation details)
- [x] All acceptance scenarios are defined
- [x] Edge cases are identified
- [x] Scope is clearly bounded
- [x] Dependencies and assumptions identified

## Feature Readiness

- [x] All functional requirements have clear acceptance criteria
- [x] User scenarios cover primary flows
- [x] Feature meets measurable outcomes defined in Success Criteria
- [x] No implementation details leak into specification

## Notes

- Revision 1 (2026-12-03): Addressed all 5 Judge/Adversarial Review blocking defects (`B1`–`B5`) and polish items:
  - `B1`: Fixed vacuous-truth bug in `FR-011` endgame condition `(c)` (now requires at least one side has a Queen AND total non-pawn material `<= 26`) and defined middlegame `(c)` purely from static board ranks.
  - `B2`: Defined delivered checkmate canonically (`eval_cp = null`, `eval_mate = 0`, `eval_win_prob_white = 100.0`/`0.0`, `#` readout), required cumulative move history from $B_0$ for Stockfish repetition accuracy, enumerated all 5 automatic terminal states, bounded `top_pvs` to 8 plies, and set `multipv = 1` on non-terminal $B_P$.
  - `B3`: Set default depth `14` and `8000` ms hang-protection safety timeout (`FR-002`, `SC-001`), clarifying `Threads = 1` bit-for-bit search reproducibility vs. `Threads = 2` throughput default (`NFR-002`).
  - `B4`: Explicitly defined `pv1_pv2_win_prob_gap` and `mover_had_forced_mate_before` (`FR-009`), tightened `missed_opportunity` (`FR-010`) and `base_sec > 0` / increment watermark in `FR-013`, handled 1-ply `null` per-side metrics and mate-to-`±1000` cp extremes in `FR-014`, and clarified 0-move neutral eval bar & signed `+M`/`-M`/`#` readouts in `FR-016`.
  - `B5`: Specified `AnalysisJob` cascading deletion and worker existence check on commit, synchronized `Game.analysis_status` on stale-lease recovery (`FR-006`), defined idempotent no-op vs. `force = true` re-analysis semantics (`FR-004`), expanded keyboard replay guards to open popovers and hidden mobile board views, and required preserving `selectedPly` on live analysis refresh (`FR-015`, `FR-017`).
- All 16 checklist items pass. Ready for Gate 1 Judge & User sign-off.
