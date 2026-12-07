# Specification Quality Checklist: Provider-Agnostic AI Coach & Model Evaluation Harness

**Purpose**: Validate specification completeness and quality before proceeding to planning
**Created**: 2026-12-07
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

- Validation pass 1 identified implementation-flavored wording (`server-side`/`client-facing` labels, snake_case pseudo-identifiers such as `analysis_status == "analyzed"`, `time_spent_sec`, `opening_family_key`, `game_id`, `slice_key`, `user_id`, `missed_opportunity`, `confidence != insufficient`, `loopback`, and `p50/p95`), plus opportunities to make deterministic thresholds completely unambiguous (all 5 mutually exclusive think-quality classifications in `FR-006`, mutually exclusive `Double Down` vs. `Hidden Gems` boundary and `played`/`faced`/`mutual` rules in `FR-007`, archive-only Overview slice handling in `FR-013`, minimum `3` scenarios per category across all `7` categories within the `25–30` scenario evaluation suite in `FR-015`, and explicit verification criteria for all `4` automated hard gates). All were rewritten and tightened in `spec.md`.
- Validation pass 2 verified all 16 checklist items pass cleanly with zero `[NEEDS CLARIFICATION]` markers, complete alignment with Constitution Principles I–VII, `docs/BRAND.md`, `ADR-001`–`ADR-011`, and Specs 001–004 contracts, and strict adherence to Warm Study Room craft and post-game compliance.
- Validation pass 3 incorporated all 6 Gate 1 Judge blocking revisions and all 5 non-blocking refinements:
  1. `FR-007` / `FR-013`: Excluded `Unclassified Opening` from all 4 modes; enforced strictly disjoint top-down precedence (`Revise & Counter` → `Double Down` → `Hidden Gems` [`3..9` games]), explicit `played`/`faced`/`mutual` tags, single-color filtering, and archive-only fallback for `New Openings to Try`.
  2. `FR-006`: Added time-control `rushed cap` + `fast floor` bounds for `Rushed critical mistake`, excluded missing Move-1/anomaly think times from averages (`not applicable`, never `"Normal"`), computed `1 legal move` from pre-move board `B_{k-1}` with `sharpness gap = unavailable` (never `0.0`) when `multipv < 2`, and defined clean unanalyzed game behavior for Tool 3.
  3. `FR-004` / `FR-006`: Defined exact Spec 002/003 endgame reach parity (`>= 1` endgame move), pre-move `B_{k-1}` entry endgame classification, monotonic final endgame classification on `B_N` (immune to post-promotion material `> 26` reversion), and bare `K vs K` → `Pawn`.
  4. `FR-009` / `FR-010` / `FR-011`: Separated exact half-move position index (`0..N`) for validation/jumps from human-readable move labels (`Start`, `24. Nf3`, `24… Qxd5`) preserving zero `"plies"` copy.
  5. `FR-015` / `SC-002`: Evaluated Hard Gate 1 on **raw candidate model output prior to `FR-009` pre-delivery stripping**, added exact Gate 2 tolerances (`±0` counts, `<= 0.5` pp percentages, `<= 0.5s` clocks), and made Gate 3 strictly White/Black symmetric (`|eval| >= 150 cp` or advantaged side `>= 65%` win probability or tablebase win/loss).
  6. `NFR-003` / `Key Entities` / `FR-011` / `FR-013` / `FR-014`: Scoped all persisted coaching entities to both user and active linked account for 100% cascade unlink cleanup, required concurrent-unlink existence checks before persisting completed turns, required in-flight UI request isolation across game/filter switches, pinned the canonical Overview slice key to the 4 analytical filters (excluding chart-only rating pool), and persisted generation-time snapshot drill-down descriptors.
  7. Refinements included: prompt-injection/untrusted-data isolation (`FR-001`, `FR-003`), persisted variation-anchored Q&A replay after reload (`FR-011`), recommended-side preview board orientation with `Flip` (`FR-014`), tablist `ArrowLeft`/`ArrowRight` isolation (`FR-017`), and mobile `375px` smooth scroll-into-view on Coach move/variation taps (`FR-012`).
- All 16 checklist items remain verified passing and ready for Gate 1 re-review before `/speckit-plan`.
