# API Contracts: Spec 002 — Deterministic Stockfish Analysis Pipeline

All endpoints are scoped to the auto-provisioned local user (`user_id`), require zero LLM API keys, and maintain 100% backwards compatibility with Spec 001 responses.

---

## 1. `GET /api/analysis/status`

Returns overall analysis coverage counts, active worker/pause settings, and configured local depth presets.

**Response `200 OK` (`AnalysisStatusResponse`)**:
```json
{
  "total_games": 142,
  "analyzed_games": 20,
  "queued_games": 3,
  "running_games": 1,
  "pending_games": 118,
  "failed_games": 0,
  "background_paused": false,
  "default_depth": 14,
  "min_depth": 10,
  "max_depth": 24,
  "default_depth_preset": "standard",
  "standard_depth": 14,
  "deep_depth": 20,
  "active_game_id": 88
}
```

---

## 2. `PATCH /api/analysis/settings`

Persists user-scoped background pause preference and/or default local analysis depth (`8–26`; UI slider `10–24`).

**Request (`AnalysisSettingsUpdateRequest`)**:
```json
{
  "background_paused": true,
  "default_depth": 18
}
```
(Both fields optional; legacy `default_depth_preset` is also accepted as a fallback when `default_depth` is omitted.)

**Response `200 OK`**: Returns updated `AnalysisStatusResponse`.

---

## 3. `POST /api/analysis/games/{game_id}`

Enqueues or promotes a single game at high priority (`priority = 10`).

**Request (`EnqueueGameAnalysisRequest`, optional JSON body)**:
```json
{
  "target_depth": 20,
  "force": false
}
```
- `target_depth`: `int | null` (`8..26`, defaults to user's persisted `default_depth`; legacy `depth_preset` accepted if `target_depth` omitted).
- `force`: `bool` (default `false`). When a game is already `analyzed`:
  - If requested `target_depth != existing.analysis_depth`: automatically enqueues high-priority re-analysis (`action = "enqueued"`).
  - Else if `force == true`: enqueues high-priority forced re-analysis (`action = "enqueued"`).
  - Else: idempotent no-op (`action = "already_analyzed"`).
- If game already has a `queued` job: promotes `priority` to `10` (and upgrades `target_depth`/`depth_preset` if deeper), returning `action = "promoted"`.
- If game is already `running`: returns `action = "already_running"`.

**Response `200 OK` (`EnqueueGameAnalysisResponse`)**:
```json
{
  "game_id": 88,
  "analysis_status": "queued",
  "job_id": 41,
  "priority": 10,
  "depth_preset": "deep",
  "target_depth": 20,
  "action": "enqueued"
}
```

**Errors**:
- `404 Not Found` if `game_id` does not exist for the current user.

---

## 4. `POST /api/analysis/batch`

Opt-in background batch enqueue for unanalyzed (`pending` or `failed`) games, newest-first at normal priority (`priority = 0`).

**Request (`BatchEnqueueRequest`)**:
```json
{
  "scope": "latest_50",
  "depth_preset": null
}
```
- `scope`: `"latest_50" | "all_remaining"`
- `depth_preset`: `"standard" | "deep" | null` (defaults to user's persisted `default_depth_preset`).

**Response `200 OK` (`BatchEnqueueResponse`)**:
```json
{
  "enqueued_count": 30,
  "already_queued_count": 0,
  "depth_preset": "standard",
  "target_depth": 14,
  "status": {
    "total_games": 142,
    "analyzed_games": 20,
    "queued_games": 30,
    "running_games": 0,
    "pending_games": 92,
    "failed_games": 0,
    "background_paused": false,
    "default_depth_preset": "standard",
    "standard_depth": 14,
    "deep_depth": 20,
    "active_game_id": null
  }
}
```

---

## 5. Enriched `GET /api/games` & `GET /api/games/{game_id}`

### `GameSummary` additions (in `GET /api/games` items and `GameDetail`):
- `player_accuracy: float | null`
- `analysis_depth: int | None`

### `GameDetail` additions (`GET /api/games/{game_id}`):
- `analysis_summary: GameAnalysisSummaryRead | null`
- `analysis_error: str | null` (populated when `analysis_status == "failed"`)
- `analysis_target_depth: int | null` (populated when `analysis_status in ("queued", "running")`)
- `plies: list[GamePlyRead]` enriched with:
  ```json
  {
    "ply_number": 14,
    "side_to_move": "black",
    "san": "Bg4",
    "uci": "c8g4",
    "fen": "...",
    "clock_remaining_sec": 542.3,
    "time_spent_sec": 12.1,
    "eval_cp": 235,
    "eval_mate": null,
    "eval_win_prob_white": 70.4,
    "win_prob_loss": 16.2,
    "cpl": 184,
    "best_move_uci": "e7e6",
    "best_move_san": "e6",
    "top_pvs": [
      {
        "rank": 1,
        "move_uci": "e7e6",
        "move_san": "e6",
        "san_line": ["e6", "O-O", "Be7", "Re1", "O-O"],
        "eval_cp": 32,
        "eval_mate": null,
        "eval_win_prob_white": 52.9
      }
    ],
    "phase": "opening",
    "classification": "mistake",
    "is_critical": true,
    "is_time_trouble": false
  }
  ```
