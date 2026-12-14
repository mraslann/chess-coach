# API & Interface Contracts: Interactive Phase Study Guides & Rating-Adaptive Coaching (Spec 007)

**Feature**: `007-interactive-study-guides` | **Date**: 2026-12-10

All endpoints are user-scoped via `get_local_user` (matching existing `/api/*` routers), require zero LLM keys except `/api/coach/study/*`, and strictly omit `ply`/`plies`/`cp`/`ACPL` from user-facing prose fields.

---

## 1. Study Hub & Rating Profile Endpoints (`/api/study/*`)

New router: `backend/app/api/study.py` mounted in `backend/app/main.py` with `prefix="/api/study"`.

### 1.1 `GET /api/study/profile`

Returns the player's deterministic auto-detected rating band, primary pool metadata, and persisted manual coaching-level preference. Works even with 0 synced games or 0 linked accounts.

**Response `200 OK`**:
```json
{
  "coaching_level": "auto",
  "active_band": "club",
  "detected_band": "club",
  "detected_rating": 1512,
  "rating_source": "live_pool",
  "source_time_class": "rapid",
  "sample_games": 10,
  "is_override": false,
  "band_label": "Club (1400–1799)",
  "band_summary": "Sharpen recurring strategic habits, 5-factor position evaluation, pawn breaks, and practical endgame technique."
}
```

Unrated fallback example:
```json
{
  "coaching_level": "auto",
  "active_band": "improver",
  "detected_band": "improver",
  "detected_rating": null,
  "rating_source": "unrated_default",
  "source_time_class": null,
  "sample_games": 0,
  "is_override": false,
  "band_label": "Improver (900–1399)",
  "band_summary": "Build pre-move blunder checks, core tactical patterns, opening plans, and fundamental endgames."
}
```

### 1.2 `GET /api/study/guides`

Returns the full Study Hub catalog personalized to the player's active coaching band and analyzed archive (zero `game_plies` scans; `< 300ms` budget at `5,000+` games).

**Query Parameters**:
- `category` (optional): `all | openings | tactics_checkmates | middlegame | endgame` (default `all`). Note: frontend URL `phase=tactics` maps strictly to API `category=tactics_checkmates`.

**Multi-Motif Drill-Down Parity Rule**:
- For guides linked to multiple motifs/error-natures (e.g., `trade-discipline`, `back-rank-mate`, `checks-captures-threats`, `pins-skewers-removing-defender`), the backend selects the **single linked scalar filter** with the highest distinct analyzed game count (`rated = null`, `analyzed_only = true`; tie-break `tactical_motif -> strategic_motif -> endgame_type -> error_nature`, then declaration order), sets `matching_games_count == drilldown.expected_count`, and labels `drilldown.label` honestly with that exact pattern (e.g., `"4 games: Traded down while behind"`). Thus `GET /api/games` with that descriptor always returns `total === matching_games_count`.

**Response `200 OK`**:
```json
{
  "profile": { "...": "CoachingLevelProfileRead (same as /api/study/profile)" },
  "analyzed_games": 142,
  "recommended": [
    {
      "guide_type": "tactics_checkmates",
      "slug": "back-rank-mate",
      "title": "Back-Rank Mate (Attack & Luft)",
      "subtitle": "Spot back-rank strikes and build safe luft before heavy pieces invade.",
      "category": "tactics_checkmates",
      "recommendation_reason": "Appeared in 6 of your games",
      "matching_games_count": 6,
      "drilldown": { "label": "6 games: Back-rank weakness", "expected_count": 6, "tactical_motif": "back_rank_weakness", "analyzed_only": true }
    }
  ],
  "tactics_checkmates": [
    {
      "slug": "checks-captures-threats",
      "category": "tactics_checkmates",
      "title": "Checks, Captures, Threats (Pre-Move Blunder Check)",
      "subtitle": "A fast 3-step pre-move scan that cuts out 1-move tactical oversights.",
      "recommended_bands": ["beginner", "improver"],
      "is_band_match": true,
      "scenario_count": 3,
      "matching_games_count": 19,
      "recommendation_reason": "Appeared in 19 of your games",
      "drilldown": { "...": "GameDrilldownDescriptor | null" }
    }
  ],
  "middlegame": [ "...6 Middlegame guide summary items..." ],
  "endgame": [ "...6 Endgame guide summary items (Basic Checkmates + 5 practical endgame families)..." ],
  "played_openings": [
    {
      "family_key": "london-system",
      "display_name": "London System",
      "eco": "D02",
      "color": "white",
      "is_curated": true,
      "total_games": 48,
      "score_pct": 56.3,
      "response_count": 4,
      "drilldown": { "label": "48 London System games as White", "expected_count": 48, "opening_family": "london-system", "color": "white" }
    }
  ],
  "curated_openings": [
    {
      "family_key": "london-system",
      "name": "London System",
      "eco": "D02",
      "initiator": "white",
      "recommended_side": "white",
      "style_tags": ["solid", "low_theory", "positional", "endgame_friendly"],
      "description": "Reliable dark-square bishop system with low theory and clean middlegame plans.",
      "response_count": 4,
      "played_games_white": 48,
      "played_games_black": 12
    }
  ]
}
```

### 1.3 `GET /api/study/guides/{slug}`

Returns the complete interactive guide payload for any of the 18 curated non-opening guides (`tactics_checkmates`, `middlegame`, `endgame`), enriched with the player's active rating-band focus and optional `"Review N games: <exact pattern>"` archive drill-down (following the exact single-filter highest-count parity rule from §1.2 so `matching_games_count === drilldown.expected_count` and `rated = null`, `analyzed_only = true`).

**Path Parameters**:
- `slug`: string (`^[a-z0-9-]{3,64}$`). Returns `404` if not in the 18-guide catalog.

**Response `200 OK`**:
```json
{
  "slug": "endgame-rook",
  "category": "endgame",
  "title": "Rook Endgames",
  "subtitle": "Master active rooks, Lucena bridges, Philidor defense, and cutting off the king.",
  "active_band": "club",
  "recommended_bands": ["improver", "club", "advanced"],
  "goal": "Keep your rook active behind passed pawns and cut off the enemy king before pushing.",
  "checklist": [
    "Activate your rook — never glue it passively in front of a pawn when counterplay exists.",
    "Place rooks behind passed pawns (yours and your opponent's).",
    "Cut off the defending king along a file or rank before marching your king up.",
    "Build a bridge on the 4th rank when your king stands in front of a 7th-rank passed pawn."
  ],
  "pawn_structure": "Connected passed pawns and rook-file vs. central passed pawns change drawing margins sharply.",
  "pitfall": "Defending passively from the side or trading rooks into a lost king-and-pawn race without counting the square.",
  "level_focus": {
    "beginner": "Bring your king toward the center and keep your rook behind your passed pawn.",
    "improver": "Learn the basic king-cut-off and rook-behind-the-pawn habits before memorizing exact bridges.",
    "club": "Master both the Lucena bridge to convert extra pawns and the Philidor 3rd-rank setup to hold half-points.",
    "advanced": "Combine active side-checks, shoulder-checking the enemy king, and timely transitions to winning pawn endings."
  },
  "active_level_focus": "Master both the Lucena bridge to convert extra pawns and the Philidor 3rd-rank setup to hold half-points.",
  "matching_games_count": 24,
  "drilldown": {
    "label": "24 Rook endgames",
    "expected_count": 24,
    "analyzed_only": true,
    "endgame_type": "Rook"
  },
  "scenarios": [
    {
      "id": "lucena-bridge",
      "label": "Lucena Bridge",
      "kind": "technique",
      "fen": "1K1k4/1P6/8/8/8/8/r7/4R3 w - - 0 1",
      "orientation": "white",
      "san_moves": ["Re4", "Kd7", "Kb7", "Rb2+", "Ka6", "Ra2+", "Kb6", "Rb2+", "Ka5", "Ra2+", "Ra4"],
      "uci_moves": ["e1e4", "d8d7", "b8b7", "a2b2", "b7a6", "b2a2", "a6b6", "a2b2", "b6a5", "b2a2", "e4a4"],
      "explanation": "Lift the rook to the 4th rank first so it can shield the king from vertical checks when stepping out.",
      "key_idea": "4th-rank rook lift creates the bridge that ends checks."
    }
  ]
}
```
*(Note: All real FENs and SAN lines in `study_guides.json` will be verified 100% legal by `python-chess` during implementation.)*

### 1.4 `GET /api/study/openings/{family_key}`

Returns the complete interactive multi-response Opening Study Guide for ANY opening family key. NEVER returns 404 for a valid opening family slug (`^[a-z0-9-]{1,96}$`); returns `422` only on malformed characters.

**Path Parameters**:
- `family_key`: canonical opening family slug (e.g., `london-system`, `sicilian-defense`, `birds-opening`, `unclassified`).

**Query Parameters**:
- `color` (optional): `white | black` — hints preferred default board orientation and selects the player's matching side stats when opening from `Overview → Openings` or `Games`.

**Response `200 OK` (Curated opening — `is_curated: true`)**:
```json
{
  "family_key": "london-system",
  "name": "London System",
  "eco": "D02",
  "is_curated": true,
  "fallback_note": null,
  "initiator": "white",
  "recommended_side": "white",
  "default_orientation": "white",
  "active_band": "club",
  "style_tags": ["solid", "low_theory", "positional", "endgame_friendly"],
  "description": "Reliable dark-square bishop system with low theory and clean middlegame plans.",
  "goal": "Establish a rock-solid d4-e3-c3 pyramid with an active dark-squared bishop outside the pawn chain, then fight for the e5 outpost or a central break.",
  "pawn_structure": "d4-e3-c3 pyramid (sometimes h3 to keep the f4 bishop safe); key breaks are e4 or c4 depending on Black's setup.",
  "piece_squares": "Bf4 (retreating to g3/h2), Nf3 and Nbd2 supporting e5, Bd3 eyeing h7, castle kingside, rook to e1 or c1.",
  "pitfall": "Playing on autopilot without watching for Black's early ...c5 and ...Qb6 targeting b2 and d4.",
  "level_focus": {
    "beginner": "Get Bf4 out before e3, develop both knights, and castle safely before attacking.",
    "improver": "Watch for ...c5 and ...Qb6 hitting b2; meet ...Qb6 calmly with Qb3 or Rb1 instead of panicking.",
    "club": "Adjust your move order against ...c5, ...Bd6, and King's Indian setups, aiming for a timely e4 or c4 break.",
    "advanced": "Fight for concrete initiative against early ...c5/...Qb6 and ...Bf5 structures via precise h3/Bd3/Ne5 timing."
  },
  "active_level_focus": "Adjust your move order against ...c5, ...Bd6, and King's Indian setups, aiming for a timely e4 or c4 break.",
  "starter_line_san": ["d4", "d5", "Bf4", "Nf6", "e3", "e6", "Nf3", "c5", "c3"],
  "responses": [
    {
      "id": "classical-e6-c5",
      "label": "Black plays ...e6 & ...c5",
      "opponent_move_hint": "Classical central challenge with ...d5, ...e6, and ...c5",
      "san_moves": ["d4", "d5", "Bf4", "Nf6", "e3", "e6", "Nf3", "c5", "c3", "Nc6", "Nbd2", "Bd6", "Bg3"],
      "uci_moves": ["d2d4", "d7d5", "c1f4", "g8f6", "e2e3", "e7e6", "g1f3", "c7c5", "c2c3", "b8c6", "b1d2", "f8d6", "f4g3"],
      "plan": "Meet ...Bd6 with Bg3 so ...Bxg3 hxg3 opens the h-file for your rook while keeping control of e5.",
      "key_break": "Plant Ne5 and prepare c4 or e4 once castled."
    }
  ],
  "counter_lines": [
    {
      "for_side": "black",
      "label": "Active ...c5 counter vs. London",
      "eco": "D02",
      "san_moves": ["d4", "d5", "Bf4", "c5", "e3", "Nc6", "c3", "Nf6", "Nd2", "Qb6"],
      "uci_moves": ["d2d4", "d7d5", "c1f4", "c7c5", "e2e3", "b8c6", "c2c3", "g8f6", "b1d2", "d8b6"],
      "idea": "Challenge White's center immediately with ...c5 and target b2 with ...Qb6 before White consolidates."
    }
  ],
  "player_stats": {
    "as_white": {
      "total_games": 48,
      "wins": 25,
      "draws": 4,
      "losses": 19,
      "score_pct": 56.3,
      "drilldown": { "label": "48 London System games as White", "expected_count": 48, "opening_family": "london-system", "color": "white" }
    },
    "as_black": null
  }
}
```

**Response `200 OK` (Non-catalog graceful fallback — `is_curated: false`)**:
- `is_curated: false`
- `fallback_note`: `"This opening family does not have a curated multi-response guide yet. Explore a representative line from your games on the board below or ask the coach for tailored plans."`
- `responses`: `0..2` representative lines compiled via `python-chess` from the player's most recent games in `family_key` (first `<= 10` half-moves), OR `[]` (board opens at standard starting position ready for free-move exploration + `"Ask coach about this opening"`).

---

## 2. Extended Existing Endpoints

### 2.1 `PATCH /api/analysis/settings` & `GET /api/analysis/status`

- **`AnalysisSettingsUpdateRequest`** (all fields optional):
  ```json
  {
    "background_paused": false,
    "default_depth": 14,
    "coaching_level": "beginner"
  }
  ```
  - `coaching_level`: optional `Literal["auto", "beginner", "improver", "club", "advanced"]` (HTTP `422` on invalid values).
- **`AnalysisStatusResponse`** adds:
  - `coaching_level`: `"auto" | "beginner" | "improver" | "club" | "advanced"`
  - `active_coaching_band`: `"beginner" | "improver" | "club" | "advanced"`
  - *Performance note*: Inside `get_analysis_status()`, when `prefs.coaching_level != "auto"`, short-circuit rating detection directly (`active_coaching_band = prefs.coaching_level`) to avoid redundant rating queries during `1.8s` background analysis polling.

### 2.2 `GET /api/overview/habits`

Extends `OverviewHabitsResponse` (100% additive — zero breaking changes):
- Adds **`tactical_breakdown`**:
  ```json
  {
    "analyzed_games": 142,
    "total_tactical_oversights": 98,
    "items": [
      {
        "motif_key": "missed_or_allowed_mate",
        "title": "Missed or allowed checkmate in 1–2",
        "description": "Allowed an immediate forced checkmate in 1–2 moves or missed a forced mate in 1–2.",
        "coaching_cue": "Before every move, check all opponent checks on your king and scan for forcing checks of your own.",
        "distinct_games": 5,
        "occurrences": 6,
        "recent_games": 2,
        "baseline_games": 3,
        "avg_win_prob_loss": 46.2,
        "total_win_prob_loss": 277.2,
        "study_guide_slug": "queen-helper-ladder-mates",
        "drilldown": {
          "label": "5 games: Missed or allowed checkmate in 1–2",
          "expected_count": 5,
          "analyzed_only": true,
          "tactical_motif": "missed_or_allowed_mate"
        }
      }
    ]
  }
  ```
- Adds **`study_guide_slug: str`** onto every `StrategicLeakItemRead` and every `EndgamePlaybookItemRead` (e.g., `gave_up_bishop_pair_open -> "bishop-pair-open-positions"`, `Rook -> "endgame-rook"`).

### 2.3 `GET /api/games`

- Adds optional query parameter **`tactical_motif`**: `Literal["missed_or_allowed_mate", "back_rank_weakness", "hung_piece", "fork_or_double_attack"] | None = None`.
  - Sets `require_analyzed = True` and filters via indexed `EXISTS (SELECT 1 FROM game_error_patterns WHERE game_id = games.id AND pattern_kind = 'tactical_motif' AND pattern_key = :tactical_motif)` — guaranteeing 100% count parity with `GET /api/overview/habits` and zero unbounded `IN (...)`.
- Adds **`opening_family_key: str`** onto `GameSummary` (and inherited `GameDetail`).
- `GameDetail.error_patterns` now also returns `pattern_kind = 'tactical_motif'` rows so `deepLinkTarget.ts` lands on the exact offending move ply when drilling down from a tactical pattern!

---

## 3. Study Coach Q&A Endpoints (`/api/coach/study/*`)

Added to existing `backend/app/api/coach.py` (reusing `CoachService`, 5 read-only tools, rating-band prompt calibration, concurrent-unlink guards, and zero-key error handling).

**Shared Schema Updates**:
- `CoachingThreadRead.scope` MUST be widened to `Literal["game", "overview", "study"]` (both backend `schemas.py` and frontend `types.ts`).
- `VerifiedVariationAttachment` adds optional `anchor_fen: str | None = None` (both backend `schemas.py` and frontend `types.ts`).

### 3.1 `GET /api/coach/study/threads`

Lists persisted `scope = 'study'` coaching threads for a specific study guide.

**Query Parameters**:
- `guide_type`: `Literal["opening", "tactics_checkmates", "middlegame", "endgame"]` (required)
- `guide_slug`: `str` (`^[a-z0-9-]{1,96}$`, required)

**Response `200 OK`**: `CoachingThreadListResponse` (`{ "threads": CoachingThreadRead[] }`).

**Error Responses**:
- `404`: No linked account found.
- `422`: Invalid `guide_type` or malformed `guide_slug`.

### 3.2 `POST /api/coach/study/ask`

Answers a player's question about any exact board position inside a Study Guide (curated step OR custom free-move exploration line), grounded in `evaluate_position`, `analyze_candidate_line`, and `lookup_opening_or_tablebase`, calibrated to the player's active rating band.

**Request Body (`AskStudyCoachRequest`) & Validation Bounds**:
- `guide_type`: `Literal["opening", "tactics_checkmates", "middlegame", "endgame"]` (required)
- `guide_slug`: `str` matching `^[a-z0-9-]{1,96}$` (required)
- `guide_title`: `str` (`min_length=1`, `max_length=160`, required)
- `scenario_label`: `str | None = None` (`max_length=160`)
- `root_fen`: `str | None = None` (`max_length=128`, defaults to standard start FEN)
- `moves_uci`: `list[str]` (`max_length=200`, default `[]`)
- `question`: `str` (`min_length=1`, `max_length=2000`, required)
- `thread_id`: `int | None = None`

```json
{
  "guide_type": "opening",
  "guide_slug": "london-system",
  "guide_title": "London System",
  "scenario_label": "Black plays ...e6 & ...c5",
  "root_fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
  "moves_uci": ["d2d4", "d7d5", "c1f4", "c7c5", "e2e3", "b8c6", "c2c3", "d8b6"],
  "question": "What if I play Qc2 instead of Qb3 here?",
  "thread_id": null
}
```

**LLM Output Contract & Persistence Safety Rules**:
- Study Q&A prompt (`build_study_qa_prompt(active_band)`) instructs the LLM to return ONLY strict JSON:
  ```json
  {
    "answer": "Concise plain-language coaching explanation.",
    "variations": [
      {"san_moves": ["Qc2", "Nf6", "Nd2"]}
    ]
  }
  ```
- Assistant `answer` prose MUST pass through `_sanitize_coach_prose()` before persistence.
- `root_fen` + `moves_uci` MUST validate via `build_validated_board()` before invoking the LLM; invalid FEN or illegal move returns `400 Bad Request`.
- `guide_title`, `scenario_label`, and `question` are strictly passed as untrusted user data (never concatenated into system rules).
- `CoachingMessage.anchor_label` MUST be truncated to `<= 64` characters (`VARCHAR(64)`) and `CoachingThread.title` MUST be truncated to `<= 160` characters (`VARCHAR(160)`) before persistence.
- `thread_id` (if provided) MUST belong to `(user_id, linked_account_id, scope='study', slice_key='study:{guide_type}:{guide_slug}')` or return `404`.
- No DB session is held across LLM network calls; account existence is re-checked before persisting (`409` on concurrent unlink).
- Returned `variations` in assistant `attachments` are verified strictly against the exact displayed board (`verify_san_line_from_board`), with `anchor_ply = 0`, `anchor_variation_uci = moves_uci`, `anchor_fen = displayed_fen`, and canonical legal `san_moves`. On the frontend, `playVariationOnStudyBoard(anchorFen, variation)` extends the active scenario when `currentRootFen + variation.anchor_variation_uci` reaches `anchorFen`, or snaps `<InteractiveStudyBoard />` cleanly to `anchorFen` and steps through `variation.san_moves` with a 1-click `"Back to guide"` reset returning to the active scenario.

**Response `200 OK`**: `AskCoachResponse` (identical shape to `ask_game_coach` / `ask_overview_coach`).

**Error Responses**:
- `400`: Invalid FEN, illegal `moves_uci`, or empty question.
- `404`: No linked account or unknown `thread_id`.
- `409`: Concurrent in-flight request or account unlinked mid-request.
- `503`: LLM provider not configured (`code: "provider_not_configured"`).

---

## 4. Frontend URL & Navigation Contract (`frontend/src/utils/navigation.ts`)

- `WorkspaceTab = "overview" | "games" | "study"`
- `StudyPhaseTab = "all" | "openings" | "tactics" | "middlegame" | "endgame"`
- **URL ↔ API Category Mapping**:
  - `phase=all` ↔ `category=all`
  - `phase=openings` ↔ `category=openings`
  - `phase=tactics` ↔ `category=tactics_checkmates`
  - `phase=middlegame` ↔ `category=middlegame`
  - `phase=endgame` ↔ `category=endgame`
- URL format for Study tab:
  - Hub: `/?tab=study` or `/?tab=study&phase=endgame`
  - Specific guide: `/?tab=study&phase=openings&guide=london-system` or `/?tab=study&phase=endgame&guide=endgame-rook`
  - Omitted `phase` resolution (`/?tab=study&guide=<slug>`): `StudyView` first checks if `<slug>` matches one of the 18 curated phase guides in the loaded hub payload (resolving its exact category/phase tab and fetching `GET /api/study/guides/{slug}`); otherwise resolves it as an opening family (`phase=openings`, fetching `GET /api/study/openings/{slug}`).
- Invalid `phase` defaults cleanly to `"all"`; unknown non-opening `guide` with an explicit non-opening `phase` shows a calm inline not-found state with 1-click return to the Study hub.
