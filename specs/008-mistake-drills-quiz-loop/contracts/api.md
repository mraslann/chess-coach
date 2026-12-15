# API Contracts: Spec 008 — Mistake-Replay Drills, "Quiz Me" Study & Verified Improvement Loop

**Feature Branch**: `008-mistake-drills-quiz-loop`  
**Base Paths**: `/api/games/{game_id}/quiz*` (in `api/games.py` or `api/training.py`) and `/api/training/*` (new router `backend/app/api/training.py` mounted in `main.py`).

All endpoints operate strictly within the authenticated/local `User` scope (`Depends(get_local_user)`), return typed Pydantic response schemas, and honor zero-LLM-key operation.

---

## 1. Game "Quiz Me" Endpoints

### 1.1 `GET /api/games/{game_id}/quiz`

Returns the spoiler-safe chronological list of key mistakes for an analyzed game.

- **Path Params**: `game_id: int` (`>= 1`)
- **Responses**:
  - `200 OK` (`GameQuizResponse`):
    ```json
    {
      "game_id": 412,
      "player_color": "white",
      "opponent_username": "Opponent1500",
      "opening_name": "London System",
      "total_items": 4,
      "items": [
        {
          "index": 1,
          "ply_number": 27,
          "move_number": 14,
          "fen_before": "r2q1rk1/ppp2ppp/2n1bn2/3pp3/3P4/2PBPN2/PP1N1PPP/R1BQ1RK1 w - - 0 14",
          "side_to_move": "white",
          "last_move_uci": "e6e5",
          "last_move_san": "e5",
          "phase": "middlegame",
          "classification_hint": "mistake",
          "theme_key": "hung_piece",
          "theme_label": "Undefended piece",
          "theme_cue": "Run a quick Checks-Captures-Threats scan on your destination square and any piece your move stops defending.",
          "hint_origin_square": "d4"
        }
      ]
    }
    ```
    *Strict Zero-Spoiler Invariant*: `best_move_uci`, `best_move_san`, `best_line_san`, `played_uci`, `eval_cp_before`, and answer arrows are NEVER present in `GameQuizResponse`. (Note: `is_multi_move` and `history_uci_to_pre_move` are intentionally omitted — Game Quiz items are single-move fixes and the server reconstructs full move history directly from persisted `game_plies` when grading.)
  - `404 Not Found`: Game does not exist for this user.
  - `409 Conflict`: Game is not yet analyzed (`analysis_status != "analyzed"`).

### 1.2 `POST /api/games/{game_id}/quiz/grade`

Grades a user's candidate move (or explicit reveal) for a specific mistake ply in a game without mutating spaced-repetition tables.

- **Request Body (`GameQuizGradeRequest`)**:
  ```json
  {
    "ply_number": 27,
    "action": "attempt",
    "candidate_uci": "d4e5",
    "attempt_number": 1,
    "hints_used": 0
  }
  ```
  - `action`: `"attempt" | "accept_playable" | "reveal"` (`candidate_uci` required when `action` is `"attempt"` or `"accept_playable"`, omitted when `action == "reveal"`).
  - `attempt_number`: `int` (`>= 1`, `<= 10`, default `1`).
  - `hints_used`: `int` (`>= 0`, `<= 2`, default `0`).
- **Responses**:
  - `200 OK` (`MoveGradeResponse`):
    ```json
    {
      "verdict": "solved",
      "resolved": true,
      "is_exact_best": true,
      "repeated_game_blunder": false,
      "candidate_uci": "d4e5",
      "candidate_san": "dxe5",
      "loss_vs_best_wp": 0.0,
      "grading_source": "stored_multipv",
      "feedback_title": "Strong fix",
      "feedback_body": "White captures in the pawn battle to open lines for the pieces.",
      "nudge": null,
      "best_move_uci": "d4e5",
      "best_move_san": "dxe5",
      "played_game_uci": "c3c4",
      "played_game_san": "c4",
      "best_line_san": ["dxe5", "Nxe5", "Nxe5"],
      "visual_shapes": [
        { "from_square": "d4", "to_square": "e5", "tone": "good" },
        { "from_square": "c3", "to_square": "c4", "tone": "threat" }
      ],
      "sparring_start_fen": "r2q1rk1/ppp2ppp/2n1bn2/3pP3/8/2PBPN2/PP1N1PPP/R1BQ1RK1 b - - 0 14",
      "sparring_start_wp_player": 64.2
    }
    ```
    *Strict Zero-Spoiler Unresolved Guarantee*: Whenever `resolved == false` (BOTH 1st `missed` attempt AND unaccepted `playable` attempt), `best_move_uci`, `best_move_san`, `best_line_san`, `visual_shapes`, `sparring_start_fen`, and `sparring_start_wp_player` are ALL `null` / `[]`. Only `nudge`, `feedback_title`, `feedback_body`, `repeated_game_blunder`, and `candidate_san` are returned! Sending `action: "accept_playable"` (or solving / 2nd miss / `action: "reveal"`) sets `resolved: true` and reveals the best move, arrows, and sparring entry FEN.
  - `404 Not Found`: Game or ply not found.
  - `422 Unprocessable Content`: Illegal UCI move or invalid payload.
  - `503 Service Unavailable`: Local Stockfish unavailable/timed out on an off-PV move (retryable).

---

## 2. Personal Spaced-Repetition Drills (`/api/training/*`)

### 2.1 `GET /api/training/queue`

Harvests unharvested recent/theme-matching analyzed games (zero Stockfish, bounded batch) and returns the prioritized drill queue plus summary counters and available theme filter pills.

- **Query Params**:
  - `category`: `"all" | "tactics" | "strategic" | "endgames" | "openings"` (default `"all"`)
  - `theme`: `str | None` (optional canonical theme key, pattern `^[a-zA-Z0-9_:-]{2,96}$`)
  - `include_upcoming`: `bool` (default `false`; when `true`, returns upcoming non-due cards for `"Practice ahead"`)
  - `limit`: `int` (default `20`, `1 <= limit <= 50`)
- **Responses**:
  - `200 OK` (`TrainingQueueResponse`):
    ```json
    {
      "analyzed_games_count": 142,
      "active_band": "club",
      "active_band_label": "Club (1400–1799)",
      "summary": {
        "due_count": 52,
        "review_due_count": 14,
        "new_count": 38,
        "learning_count": 6,
        "review_count": 8,
        "mastered_count": 11,
        "practiced_today_count": 4,
        "clean_solve_rate_pct": 78.4
      },
      "active_filter": {
        "category": "all",
        "theme": null,
        "theme_label": null
      },
      "available_themes": [
        {
          "theme_key": "hung_piece",
          "label": "Undefended piece",
          "category": "tactics",
          "due_count": 5,
          "total_count": 12
        }
      ],
      "items": [
        {
          "id": 91,
          "game_id": 412,
          "ply_number": 27,
          "move_number": 14,
          "fen_before": "...",
          "side_to_move": "white",
          "last_move_uci": "e6e5",
          "last_move_san": "e5",
          "phase": "middlegame",
          "category": "tactics",
          "primary_theme": "hung_piece",
          "theme_label": "Undefended piece",
          "theme_cue": "Run a quick Checks-Captures-Threats scan on your destination square and any piece your move stops defending.",
          "hint_origin_square": "d4",
          "study_guide_slug": "checks-captures-threats",
          "is_multi_move": true,
          "expected_steps": 2,
          "status": "learning",
          "due_at": "2026-12-15T08:00:00Z",
          "interval_days": 1,
          "repetitions": 1,
          "attempts_count": 2,
          "opponent_username": "Opponent1500",
          "game_played_at": "2026-12-12T19:14:00Z",
          "opening_name": "London System",
          "priority_reason": "Due for review"
        }
      ]
    }
    ```
    *Zero-Spoiler & Count Semantics*:
    - `TrainingDrillCardRead` NEVER includes `best_move_uci`, `best_move_san`, `best_line_uci`, `best_line_san`, `played_uci`, or `top_pvs_json`.
    - `due_count` strictly equals ALL currently actionable drills (`status == 'new'` OR `(status IN ('learning', 'review', 'mastered') AND due_at <= now)`), matching the queue served by `GET /api/training/queue`; `review_due_count` counts strictly due spaced-repetition reviews (`status != 'new' AND due_at <= now`). The caught-up empty state gates strictly on `due_count == 0`.
    - `Game.opening_name` is joined in the same SQL query (zero N+1 queries). Category filters are inclusive of `theme_tags` (`category=endgames` matches `category == 'endgames' OR theme_tags LIKE '%|endgame:%' ESCAPE '\\'`).

### 2.2 `POST /api/training/drills/{drill_id}/attempt`

Grades a player's move (single-move OR step 1/step 2 of a 2-move forced tactical drill), or processes an explicit `accept_playable` or `reveal` action, updates SM-2 state, and logs an immutable `TrainingAttempt` row upon resolution.

- **Request Body (`DrillAttemptRequest`)**:
  ```json
  {
    "action": "attempt",
    "candidate_uci": "d4e5",
    "step_index": 0,
    "attempt_number": 1,
    "hints_used": 0
  }
  ```
  - `action`: `"attempt" | "accept_playable" | "reveal"`
  - `step_index`: `0` (first move) or `1` (second move of a 2-move forced tactical drill)
  - `candidate_uci`: required for `"attempt"` and `"accept_playable"`, `null` for `"reveal"`
  - `attempt_number`: `1..10`
  - `hints_used`: `0..2`
- **Responses**:
  - `200 OK` (`DrillAttemptResponse`):
    Extends `MoveGradeResponse` with multi-move progression & updated SM-2 schedule:
    ```json
    {
      "drill_id": 91,
      "verdict": "solved",
      "resolved": true,
      "needs_next_step": false,
      "auto_opponent_reply_uci": null,
      "auto_opponent_reply_san": null,
      "next_step_fen": null,
      "next_step_hint_origin_square": null,
      "is_exact_best": true,
      "repeated_game_blunder": false,
      "candidate_uci": "d4e5",
      "candidate_san": "dxe5",
      "loss_vs_best_wp": 0.0,
      "grading_source": "stored_multipv",
      "feedback_title": "Solved · Next review in 3 days",
      "feedback_body": "White captures in the pawn battle to open lines for the pieces.",
      "nudge": null,
      "best_move_uci": "d4e5",
      "best_move_san": "dxe5",
      "played_game_uci": "c3c4",
      "played_game_san": "c4",
      "best_line_san": ["dxe5", "Nxe5", "Nxe5"],
      "visual_shapes": [
        { "from_square": "d4", "to_square": "e5", "tone": "good" },
        { "from_square": "c3", "to_square": "c4", "tone": "threat" }
      ],
      "sparring_start_fen": "r2q1rk1/ppp2ppp/2n1bn2/3pP3/8/2PBPN2/PP1N1PPP/R1BQ1RK1 b - - 0 14",
      "sparring_start_wp_player": 64.2,
      "schedule": {
        "status": "review",
        "interval_days": 3,
        "repetitions": 2,
        "due_at": "2026-12-18T08:30:00Z",
        "requeue_in_session": false
      },
      "game_context": {
        "game_id": 412,
        "ply_number": 27,
        "move_number": 14,
        "opponent_username": "Opponent1500",
        "game_played_at": "2026-12-12T19:14:00Z",
        "opening_name": "London System"
      }
    }
    ```
    *2-Move Forced Sequence Contract (`step_index == 0` & `step_index == 1`)*:
    - On `step_index == 0`: When `is_multi_move == true` and `candidate_uci == best_line_uci[0]`, the response returns `resolved: false`, `needs_next_step: true`, `auto_opponent_reply_uci: best_line_uci[1]`, `auto_opponent_reply_san`, `next_step_fen` (board after `m1 + opp1`), and `next_step_hint_origin_square: best_line_uci[2][:2]`, WITHOUT finalizing SM-2 until `step_index == 1` resolves.
    - On `step_index == 1`: The active board is strictly `next_step_fen` (NEVER `fen_before`); NEVER use `drill.top_pvs_json` for fast-path (fast-path matches ONLY `candidate_uci == best_line_uci[2]` or immediate checkmate on `next_step_fen`, else live `InteractivePositionEvaluator`); decrement pre-move mate guards by 1 full move (`eval_mate_before == ±2` → mate-in-1 guard on `next_step_fen`); `best_move_uci`, `best_move_san`, `best_line_san`, `visual_shapes`, `action="reveal"`, and `sparring_start_fen` target `best_line_uci[2]` on `next_step_fen` (never move-1 `played_uci`/`refutation_uci` arrows); and `repeated_game_blunder` is always `false`.
    - *Zero-Spoiler Unresolved Rule*: Whenever `resolved == false` (1st `missed`, unaccepted `playable`, or `needs_next_step == true`), `best_move_uci`, `best_move_san`, `best_line_san`, `visual_shapes`, `sparring_start_fen`, and `sparring_start_wp_player` MUST ALL be `null` / `[]`. Sending `action: "accept_playable"` accepts a `playable` move (`interval_days = 1`, `status = "learning"`) and resolves cleanly.
  - `404 Not Found`: Drill not found for this user.
  - `422 Unprocessable Content`: Illegal UCI move or invalid step.
  - `503 Service Unavailable`: Local Stockfish unavailable on an off-PV move (SM-2 untouched).

### 2.3 `POST /api/training/drills/{drill_id}/dismiss`

Marks a drill `status = "suspended"` so it does not reappear in due queues.

- **Responses**: `200 OK` (`{"drill_id": 91, "status": "suspended"}`), `404 Not Found`.

---

## 3. "Play It Out vs. Engine" Sparring Endpoint

### 3.1 `POST /api/training/sparring/step`

Stateless, bounded interactive sparring step against local Stockfish (`match_level` or `full`).

- **Request Body (`SparringStepRequest`)**:
  ```json
  {
    "drill_id": 91,
    "starting_fen": "r2q1rk1/ppp2ppp/2n1bn2/3pP3/8/2PBPN2/PP1N1PPP/R1BQ1RK1 b - - 0 14",
    "player_color": "white",
    "start_wp_player": 64.2,
    "moves_uci": ["f6d7"],
    "player_move_uci": "d1c2",
    "difficulty": "match_level",
    "max_player_moves": 8,
    "prior_worst_slip_move": null
  }
  ```
  - Note: If it is the engine's turn on `starting_fen` (right after the player's drill fix!), the client may send `player_move_uci: null` on the opening kickoff call (`moves_uci: []`) so the engine plays its first reply immediately!
  - `difficulty`: `"match_level" | "full"` (default `"match_level"`).
  - `max_player_moves`: `int` (`4 <= x <= 10`, default `8`).
  - `drill_id`: `int | None` (if provided and the session finishes, persists a `TrainingAttempt(mode='sparring')` row!).
- **Responses**:
  - `200 OK` (`SparringStepResponse`):
    ```json
    {
      "status": "ongoing",
      "difficulty": "match_level",
      "calibrated_band": "club",
      "player_moves_played": 1,
      "max_player_moves": 8,
      "player_move_san": "Qc2",
      "player_move_loss_wp": 1.4,
      "player_move_slipped": false,
      "better_move_san": null,
      "engine_move_uci": "h7h6",
      "engine_move_san": "h6",
      "moves_uci_after": ["f6d7", "d1c2", "h7h6"],
      "fen_after": "...",
      "eval_cp_white": 145,
      "eval_mate_white": null,
      "win_prob_player": 63.1,
      "is_terminal": false,
      "terminal_reason": null,
      "outcome_headline": null,
      "outcome_summary": null,
      "worst_slip_move_number": null
    }
    ```
  - `422 Unprocessable Content`: Invalid FEN, illegal move, or turn mismatch.
  - `503 Service Unavailable`: Local Stockfish unavailable/timed out.
- **Engine Call Budget & Disconnect Safety**:
  - When `player_move_uci` is supplied, at most 1 pre-move baseline search (`depth=min(10, interactive_depth), multipv=1`, skipped when `player_move_uci is None`) + 1 post-move eval/reply search (`BAND_DEPTH, multipv=5` for `match_level` or `depth=min(14, interactive_depth), multipv=1` for `full`; zero calls on terminal positions).
  - Both calls pass `is_disconnected=request.is_disconnected`; a `None` return aborts cleanly without persisting a `TrainingAttempt` or raising an error.

---

## 4. Verified Improvement Loop Endpoint

### 4.1 `GET /api/training/impact`

Returns per-theme practice progress paired with strictly sample-guarded Before vs. After real Chess.com game outcomes.

- **Responses**:
  - `200 OK` (`TrainingImpactResponse`):
    ```json
    {
      "min_games_required": 10,
      "analyzed_games_total": 142,
      "practiced_themes_count": 3,
      "mastered_drills_total": 11,
      "themes": [
        {
          "theme_key": "hung_piece",
          "label": "Undefended piece",
          "category": "tactics",
          "metric_kind": "motif_game_rate_pct",
          "higher_is_better": false,
          "drills_total": 12,
          "drills_practiced": 8,
          "drills_mastered": 4,
          "attempts_total": 19,
          "clean_solve_rate_pct": 78.9,
          "first_practiced_at": "2026-12-01T14:20:00Z",
          "n_before": 48,
          "n_after": 16,
          "before_value": 20.8,
          "after_value": 12.5,
          "delta": -8.3,
          "status": "ok",
          "confidence": "moderate",
          "verdict": "improving",
          "verdict_label": "Verified improvement",
          "status_note": "Dropped from 20.8% (n=48) to 12.5% (n=16) since Dec 1.",
          "study_guide_slug": "checks-captures-threats",
          "drilldown": {
            "label": "16 games: Left a piece undefended",
            "expected_count": 16,
            "analyzed_only": true,
            "tactical_motif": "hung_piece"
          }
        },
        {
          "theme_key": "endgame:Rook",
          "label": "Rook endgames",
          "category": "endgames",
          "metric_kind": "phase_accuracy_pct",
          "higher_is_better": true,
          "drills_total": 7,
          "drills_practiced": 4,
          "drills_mastered": 1,
          "attempts_total": 7,
          "clean_solve_rate_pct": 71.4,
          "first_practiced_at": "2026-12-11T10:00:00Z",
          "n_before": 19,
          "n_after": 3,
          "before_value": 74.2,
          "after_value": null,
          "delta": null,
          "status": "collecting",
          "confidence": "insufficient",
          "verdict": "collecting",
          "verdict_label": "Collecting live games",
          "status_note": "Collecting live games (3/10 analyzed Rook endgames since Dec 11).",
          "study_guide_slug": "endgame-rook",
          "drilldown": {
            "label": "22 Rook endgames",
            "expected_count": 22,
            "analyzed_only": true,
            "endgame_type": "Rook"
          }
        }
      ],
      "suggested_themes": [
        {
          "theme_key": "back_rank_weakness",
          "label": "Back-rank weakness",
          "category": "tactics",
          "recent_games_affected": 4,
          "recent_window_games": 50,
          "drills_available": 4,
          "study_guide_slug": "back-rank-mate"
        }
      ]
    }
    ```
    *Field & Honesty Rules (`ThemeImpactItemRead`)*:
    - `verdict`: `"collecting" | "insufficient_baseline" | "improving" | "steady" | "needs_work"`.
    - Meaningful-change deadband: `±2.0` percentage points (favorable change `>= 2.0` → `"improving"`; unfavorable change `>= 2.0` → `"needs_work"`; within `(-2.0, +2.0)` → `"steady"` / `"Holding steady"`).
    - Within `verdict == "improving"`: `n_eff = min(n_before, n_after)` in `10..14` (`confidence = "low"`) → `"Early improvement"`; `n_eff >= 15` (`confidence in ("moderate", "high")`) → `"Verified improvement"`.
    - `drilldown`: `GameDrilldownDescriptor | null` (exact single-filter descriptor for `"Review games"`, `null` only if unmapped).
    - `error_nature` themes (`one_move_tactical_oversight`, `deeper_calculation_error`, `quiet_positional_leak`) use `metric_kind = "motif_game_rate_pct"` over `game_error_patterns` (`pattern_kind = 'error_nature'`).
    - Multi-theme attribution: EVERY canonical theme in `training_drills.theme_tags` and `training_attempts.theme_tags` is credited. The `100`-game `Before` cap applies strictly AFTER filtering to each theme's eligible denominator games.

---

## 5. Coach Tool Contract Extension (`query_player_patterns`)

Extend `tool_query_player_patterns` (`backend/app/coaching/tools.py`) by adding a compact `"training"` top-level object:

```json
"training": {
  "due_drills_count": 52,
  "review_due_count": 14,
  "practiced_drills_count": 18,
  "mastered_drills_count": 11,
  "recent_attempts_7d": 23,
  "active_themes": [
    {
      "theme_key": "hung_piece",
      "label": "Undefended piece",
      "drills_practiced": 8,
      "drills_mastered": 4,
      "clean_solve_rate_pct": 78.9,
      "n_before": 48,
      "n_after": 16,
      "before_value": 20.8,
      "after_value": 12.5,
      "delta": -8.3,
      "status": "ok",
      "confidence": "moderate",
      "verdict": "improving",
      "verdict_label": "Verified improvement"
    }
  ]
}
```
