# Phase 0 Research & Architectural Decisions: Spec 007

**Feature**: `007-interactive-study-guides` | **Date**: 2026-12-10

---

## R-01: Deterministic Rating-Band Detection & Manual Level Persistence

- **Decision**:
  - Derive the player's automatic rating band deterministically in a pure service module (`backend/app/coaching/rating_profile.py`) using four non-overlapping bands:
    - `beginner` (`< 900`), `improver` (`900–1399`), `club` (`1400–1799`), `advanced` (`>= 1800`).
  - Query up to the 30 most recent rated live games (`time_class IN ('rapid', 'blitz', 'bullet')`, `rated = True`, player rating `IS NOT NULL`), select the primary live pool by highest game count with tie-break `rapid -> blitz -> bullet` (matching `partitioning.py`'s `TIME_CLASS_TIE_ORDER`), and compute the **rounded integer median** of up to the 10 most recent rated games in that pool (`rating_source = "live_pool"`).
  - If 0 rated live games exist, fall back to up to the 10 most recent rated `daily` games (`rating_source = "daily_fallback"`). If 0 rated games exist at all, default to `detected_band = "improver"`, `detected_rating = None`, `rating_source = "unrated_default"`.
  - Persist the user's preference as `coaching_level VARCHAR(16) NOT NULL DEFAULT 'auto'` (`'auto' | 'beginner' | 'improver' | 'club' | 'advanced'`) on existing user-scoped `analysis_settings` (reusing existing `PATCH /api/analysis/settings` + exposing it on `AnalysisStatusResponse` and `GET /api/study/profile`).
- **Rationale**:
  - Using the median of up to 10 recent games in the primary live pool prevents a single provisional spike, tilt drop, or secondary bullet pool outlier from flipping coaching bands, while staying responsive as the player improves.
  - Storing `coaching_level` on existing `analysis_settings` avoids creating a redundant 1-column preferences table (Constitution Principle IV — Simplicity First) and ensures the Account popover and Study tab stay synchronized via existing settings APIs.
  - Keeping `GameCoachingReview.is_stale` and `OverviewCoachBrief.is_stale` tied strictly to engine analysis / archive snapshots avoids unnecessary LLM regeneration churn when a user briefly tests another band; new generations and manual `Refresh` immediately use the active band.
- **Alternatives considered**:
  - *Latest single game rating*: Rejected — noisy when a player plays 1 casual bullet game or tilts 40 points in a session.
  - *Separate `user_coaching_preferences` table*: Rejected — unnecessary table proliferation when `analysis_settings` is already 1:1 with `users.id` and auto-provisioned on read/write.
  - *Cross-pool weighted average*: Rejected — Chess.com Rapid, Blitz, and Bullet pools have different rating distributions (e.g., 1500 Rapid vs. 1150 Bullet); picking the player's primary pool is far more accurate.

---

## R-02: Rating-Adaptive AI Coach Prompts & Backward Compatibility

- **Decision**:
  - Refactor `backend/app/coaching/prompts.py` into pure builder functions accepting `band: CoachingBand`:
    - `build_base_coach_rules(band)`
    - `build_game_review_prompt(band)`
    - `build_game_qa_prompt(band)`
    - `build_overview_brief_prompt(band)`
    - `build_overview_qa_prompt(band)`
    - `build_study_qa_prompt(band)`
  - Keep module-level constants `BASE_COACH_RULES`, `GAME_REVIEW_SYSTEM_PROMPT`, `GAME_QA_SYSTEM_PROMPT`, `OVERVIEW_BRIEF_SYSTEM_PROMPT`, and `OVERVIEW_QA_SYSTEM_PROMPT` bound to `"club"` (`1400–1799`) so the Spec 005 29-scenario evaluation harness (`backend/app/coaching/evals/runner.py`) and all existing tests remain 100% backward-compatible with zero breakage.
  - Inside `CoachService`, resolve `active_band` in the initial short read-only DB session (before releasing the DB connection and calling the LLM) and pass the band-calibrated system prompt into `run_coaching_loop()`.
- **Rationale**:
  - Zero DB connections are ever held across LLM turns (preserving Spec 005 NFR-003).
  - Each band gets concrete, actionable priorities (Beginner: checkmate-in-1/2 awareness, undefended pieces, basic trades, opening development/castling; Improver: Checks-Captures-Threats, forks/pins/skewers, core opening plans, basic endgames; Club: strategic leaks, pawn structure, 5-factor evaluation, Lucena/Philidor; Advanced: concrete calculation, prophylaxis, subtle imbalances, move-order precision) while keeping every non-negotiable truth/polarity/IP rule unchanged.
- **Alternatives considered**:
  - *Injecting rating band only in the user turn prompt*: Rejected — system prompt role framing (`"calibrated for a ~1500 Elo Chess.com improver"`) would contradict a beginner/advanced user-turn note.

---

## R-03: Zero-Stockfish Tactical & Checkmate Motif Classifier (`PATTERNS_VERSION = 3`)

- **Decision**:
  - Extend `backend/app/analysis/patterns.py` (`PATTERNS_VERSION = 3`) to emit `pattern_kind = 'tactical_motif'` rows strictly on linked-player error plies where Step 1 (`is_tactical_oversight`) is `True`.
  - Four strictly guarded, 100% deterministic `python-chess` motifs:
    1. `missed_or_allowed_mate`: allowed forced mate in 1–2 (`_opp_mate_in_1_or_2(eval_mate_after)` and not `_opp_mate_in_1_or_2(eval_mate_before)`), OR `final_ply_mate_in_1` on `k == N` (when not already facing mate in 1–2 before), OR missed forced mate in 1–2 on `missed_opportunity` (`_mover_mate_in_1_or_2(eval_mate_before)` and not `_mover_mate_in_1_or_2(eval_mate_after)`). Excludes `eval_mate == 0`.
    2. `back_rank_weakness`: player's king is on its home rank (`0` for White, `7` for Black) on `board_after`, EVERY adjacent square on the escape rank (`1` for White, `6` for Black; `file in {k_file-1, k_file, k_file+1} ∩ 0..7`) is occupied by a friendly piece/pawn OR attacked by an opponent piece on `board_after`, AND `opp_reply_1` is a Rook or Queen move landing on the home rank giving check, AND either `missed_or_allowed_mate` fired OR `opp_pv_san` confirms a winning back-rank capture/deflection (`net_opp_gain >= 2`, or `len(opp_pv_san) >= 3` where player blocks/captures on `home_rank` and opponent recaptures on `home_rank` for checkmate or net gain `>= 2`).
    3. `hung_piece`: opponent's immediate capture wins material (`net_opp_gain >= 2`, OR undefended pawn loss `opp_undefended_pawn_loss and v_player_captured == 0 and win_prob_loss >= 10.0`), OR on `missed_opportunity`, `best_move` captures a `>= 3`-point opponent piece that is undefended or higher-value with `_see_gain_for_capture(board_prev, best_move, best_pv_san[1:]) >= 2`. Strictly reuses Spec 006's `net_opp_gain = opp_see_gain - v_player_captured` so normal equal trades (`net_opp_gain == 0`) NEVER fire.
    4. `fork_or_double_attack`: allowed check-fork (`opp_check_fork == True`), OR missed check-fork on `missed_opportunity` (`_pv_has_check_fork(board_prev, best_pv_san)`), OR allowed/missed non-capture double attack where `pv[0]` is a non-capture move whose destination square simultaneously attacks `>= 2` distinct enemy high-value targets (non-pawn pieces worth `>= 3` or the King) on the post-move board AND `pv[2]` captures one of those attacked target squares with SEE gain `>= 2`.
  - Allow a single ply to carry both `missed_or_allowed_mate` and `back_rank_weakness` when a back-rank mate is allowed (since both are factually true and link to complementary guides), while keeping `hung_piece` clean (requires an actual capture `opp_see_gain > 0`).
  - Run the upgrade via existing Core-table-isolated `backfill_game_patterns_and_endgames(conn, target_version=3)` inside reversible Alembic migration `0007_study_guides_tactics.py` (revision ID length = `25 <= 32` chars for Postgres 16 `alembic_version.version_num VARCHAR(32)`).
- **Rationale**:
  - Zero Stockfish re-runs; bit-for-bit identical output between live analysis and backfill (including `k == N` final-ply fallback).
  - Geometric + PV confirmation on `fork_or_double_attack` and boxed-in escape-rank check on `back_rank_weakness` prevent noisy false positives that erode player trust.
- **Alternatives considered**:
  - *Mutually exclusive 1-motif-per-ply tagging*: Rejected — a back-rank mate blunder is legitimately both a checkmate oversight and a back-rank weakness; tagging both lets a player see accurate counts in both diagnostics and reach either guide.
  - *Requiring `>= 3` games recurrence gate on tactical breakdown*: Rejected — unlike subtle positional leaks, missing or allowing checkmate in 1–2 even once or twice is concrete, high-impact feedback for beginners and improvers. We surface any observed tactical motif (`>= 1` game) with exact `N games` and only call `>= 3` games a recurring pattern.

---

## R-04: Study Coach Q&A Endpoint — Dedicated `POST /api/coach/study/ask` vs. Extending `overview/ask`

- **Decision**:
  - Add dedicated lightweight endpoints **`POST /api/coach/study/ask`** and **`GET /api/coach/study/threads`** on existing `backend/app/api/coach.py`, backed by `scope = 'study'` on `coaching_threads` (using `slice_key = "study:{guide_type}:{guide_slug}"`, `game_id = NULL`) and existing `anchor_fen`, `anchor_label`, and `variation_moves_uci` columns on `coaching_messages`.
  - Validate `root_fen` + `moves_uci` strictly with `build_validated_board()` before invoking the LLM (returning HTTP 400 on illegal FEN or moves).
  - Use a dedicated `build_study_qa_prompt(active_band)` instructing the LLM to ground claims in `evaluate_position`, `analyze_candidate_line`, and `lookup_opening_or_tablebase` for the exact `displayed_fen`.
  - Verify model-returned `variations` against the exact `displayed_fen` using `verify_san_line_from_board()` (returning verified clickable `study_variations` that `InteractiveStudyBoard` can play right on the study chessboard!).
- **Rationale**:
  - Extending `overview/ask` would either pollute the player's Overview filter-slice threads with unrelated study-board questions OR fail to verify FEN-anchored candidate continuations (since `ask_overview_coach` runs with `OVERVIEW_QA_SYSTEM_PROMPT` and `initial_fen=None`).
  - `CoachingMessage` ALREADY has `anchor_label`, `anchor_fen`, and `variation_moves_uci` columns! Updating `ck_coaching_threads_scope` and `ck_coaching_threads_scope_target` in migration `0007_study_guides_tactics` gives clean thread isolation per Study Guide, full reload persistence, verified board-playable continuations, and clean `ON DELETE CASCADE` on account unlink.
  - On migration `0007` downgrade, `DELETE FROM coaching_threads WHERE scope = 'study'` runs BEFORE restoring the 2-value check constraint so downgrade is 100% lossless and safe on Postgres 16 and SQLite.
- **Alternatives considered**:
  - *Stateless (non-persisted) Study Q&A*: Rejected — if a player asks 2–3 follow-ups about a Sicilian line or Lucena bridge, having multi-turn conversation history persisted per guide in `FloatingCoachDrawer` matches the exact UX of `Game` and `Overview` Q&A.
  - *Stuffing study context into `POST /api/coach/overview/ask`*: Rejected — mixes Overview stats threads with arbitrary study FEN positions and prevents FEN-anchored variation verification.

---

## R-05: Bundled Offline Catalogs (`cc0_openings.json` + `study_guides.json`) & Non-Catalog Opening Fallback

- **Decision**:
  - Enrich all 34 entries in `backend/app/coaching/data/cc0_openings.json` in place (preserving 100% of existing Spec 005 fields) with `goal`, `pawn_structure`, `piece_squares`, `level_focus` (4 bands), and `responses` (`3–4` realistic opponent replies per opening, each with `id`, `label`, `opponent_move_hint`, `san_moves`, `plan`, `key_break`).
  - Add `backend/app/coaching/data/study_guides.json` containing **18 curated offline guides**:
    - 6 Checkmates & Tactics (`tactics_checkmates`)
    - 6 Middlegame Plans & Position Evaluation (`middlegame`)
    - 6 Endgames (`endgame`: 1 Basic Checkmates guide + 5 practical endgame family guides `endgame-rook`, `endgame-pawn`, `endgame-minor-piece`, `endgame-rook-minor`, `endgame-queen` mapped 1:1 to `Habits → Endgame Playbook`)
  - Validate 100% of FENs and SAN move sequences in both JSON files at load time via `python-chess` inside `@lru_cache(maxsize=1)` loaders (`opening_book.py` and new `study_catalog.py`), guaranteeing `< 5ms` lookup and zero runtime illegal moves.
  - For `GET /api/study/openings/{family_key}` when `family_key` is NOT one of the 34 curated entries: synthesize a clean, honest non-curated guide (`is_curated = False`) using `openings.py` display naming, `catalog.initiator_for_family(family_key)`, level-band opening fundamentals, and up to 2 playable representative lines (first 8–10 half-moves verified legal by `python-chess`) pulled from the player's own recent games in that family (when present), plus a 1-click `"Ask coach about this opening"` handoff.
- **Rationale**:
  - Keeping all 34 opening guides and 18 phase guides bundled offline guarantees 100% zero-key functionality (Constitution Principle III), deterministic legality (Principle I), and instant response times.
  - Synthesizing a real playable fallback from the player's own archive games guarantees zero 404s or dead buttons on any played opening row.
- **Alternatives considered**:
  - *Generating opening guides via LLM on demand*: Rejected — violates Constitution Principle III (Zero-Key Graceful Baseline) and risks unverified move orders.
  - *Showing "Guide coming soon" for non-catalog openings*: Rejected — violates `docs/BRAND.md` ("zero placeholder chrome") and leaves players in rare openings with a dead control.

---

## R-06: Frontend Board Reuse, Navigation Restraint & Contextual Modal Pattern

- **Decision**:
  - Build one reusable, isolated `<InteractiveStudyBoard />` component wrapping the existing `<ChessBoard />` adapter (`ADR-006`), `PromotionPicker`, and `getBoardLegalityState()` (`frontend/src/workbench/chessRules.ts`).
  - Use `<InteractiveStudyBoard />` inside BOTH:
    1. Dedicated **Study** workspace tab (`StudyView.tsx`), accessed via a quiet 3rd Top Studio Bar tab **`Overview | Games | Study`** synced with History API `?tab=study&phase=...&guide=...`.
    2. Contextual **Study Guide Modal** (`StudyGuideModal.tsx`), opened directly from `Overview → Openings` (`Guide`), `Overview → Habits` (`Study guide` / `Study`), `Overview → Coach` (`Study guide`), and `Games` (`Opening guide` beside the opening title in `BoardStage.tsx`) without losing the user's current view or scroll/move state.
  - Keep `Overview` at its clean 5 sub-tabs (`Summary | Openings | Performance | Habits | Coach`).
  - Expose `opening_family_key` on `GameSummary` (`backend/app/schemas.py` + `backend/app/api/games.py`) so `BoardStage.tsx` knows the exact canonical `family_key` without guessing or duplicating Python slugification in TypeScript.
- **Rationale**:
  - Single interactive board component eliminates duplicate chessground/Stockfish logic across Openings, Tactics, Middlegame, Endgame, and modals.
  - Adding `Study` as the 3rd primary tab keeps mobile `375px` Overview sub-tabs uncluttered while giving Study a calm, board-first home.
- **Alternatives considered**:
  - *Adding a 6th sub-tab to Overview*: Rejected — crowds mobile `375px` navigation and buries Study inside analytics rather than making it a first-class study room.
  - *Keeping read-only `OpeningBookPreviewModal` separate*: Rejected — upgrading contextual opening previews to the interactive multi-response + Stockfish-backed modal gives players one consistent, far richer experience everywhere.
