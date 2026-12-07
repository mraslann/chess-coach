# API Contracts: Spec 005 — Provider-Agnostic AI Coach

All endpoints live under `/api/coach` (plus safe non-secret coaching availability metadata on `GET /api/health`). Provider API keys and credentials are NEVER accepted from or returned to the browser.

---

## 1. Coaching Availability & Status

### `GET /api/coach/status`
Returns safe non-secret configuration status (`200 OK`):
```json
{
  "configured": true,
  "provider_label": "gemini",
  "model_name": "gemini-2.5-flash",
  "setup_hint": null
}
```
When disabled or no key is configured:
```json
{
  "configured": false,
  "provider_label": "disabled",
  "model_name": null,
  "setup_hint": "Set GEMINI_API_KEY (or LLM_BASE_URL + LLM_API_KEY + LLM_MODEL for OpenAI-compatible providers) in your environment and restart the backend to enable AI coaching."
}
```
`GET /api/health` also includes `ai_configured: bool` and `ai_provider: str | None` / `ai_model: str | None` (preserving existing fields 100% backwards-compatibly).

---

## 2. Game-by-Game AI Coaching Review

### `GET /api/coach/games/{game_id}/review`
Fetches persisted `GameCoachingReview` for the game if present (`200 OK`), or `{ "review": null, "is_stale": false, "analysis_ready": true/false, "game_analysis_status": "..." }` without triggering any LLM call.

### `POST /api/coach/games/{game_id}/review`
Request body: `{ "force_refresh": false }`
- Requires `game.analysis_status == "analyzed"` and `game.ply_count >= 1` (`400 Bad Request` with clear message if unanalyzed/0-move).
- Requires AI provider configured (`503 Service Unavailable` with typed error `code: "not_configured"` if unconfigured).
- Returns cached review unless `force_refresh: true` or no review exists.
- Runs single bounded tool-calling loop + pre-delivery verification gate + concurrent-unlink existence check before persisting.
- Returns `200 OK` with `GameCoachingReviewResponse`:
  - `id`, `game_id`, `provider_label`, `model_name`, `created_at`, `updated_at`, `is_stale`, `analysis_depth_snapshot`
  - `review`: `{ takeaway, opening, middlegame, endgame, clock_management, critical_moments }`
    - Every move citation carries `{ ply: int, label: str }` (validated `0..N`, e.g., `24. Nf3` or `24… Qxd5`).
    - Every variation carries `{ label: str, anchor_ply: int, anchor_variation_uci: string[], san_moves: string[] }` (100% legality-verified from anchor!).
  - `audit`: `ToolCallAuditRecord`

---

## 3. Game Interactive Move & Variation Q&A

### `GET /api/coach/games/{game_id}/threads`
Lists persisted `CoachingThread` records (newest updated first) with their ordered `CoachingMessage` items for the game (`200 OK`). Zero LLM calls.

### `POST /api/coach/games/{game_id}/threads`
Creates an explicit empty fresh thread (`New thread`) for the game (`201 Created`).

### `POST /api/coach/games/{game_id}/ask`
Request body:
```json
{
  "thread_id": 12,
  "question": "Why is 32. Rd6 better than trading rooks?",
  "anchor_ply": 62,
  "variation_moves_uci": ["d3d6", "g8g7"]
}
```
- Works on BOTH analyzed and unanalyzed games (`anchor_ply` validated `0..N`, `variation_moves_uci` validated legal from `anchor_ply`).
- If `thread_id` is omitted, creates a new thread or appends to the latest thread when specified.
- Runs bounded single tool-calling loop anchored to the exact displayed position (`anchor_ply` + `variation_moves_uci`), verifies all clickable `SAN` variations and move citations, verifies linked account + game still exist before persisting, and returns `200 OK` with `{ thread, user_message, assistant_message }`.

---

## 4. Overview Trend-Level & 4-Mode Repertoire Coach Brief

Canonical filter query/body fields (strictly 4 dimensions, excluding chart-only `rating_time_class`):
- `time_class`: `"all" | "rapid" | "blitz" | "bullet" | "daily"`
- `color`: `"both" | "white" | "black"`
- `rated`: `"rated_only" | "all"`
- `window`: `"last_30_games" | "last_50_games" | "last_30_days" | "last_90_days"`

### `GET /api/coach/overview/brief`
Query params: `time_class`, `color`, `rated`, `window`.
Returns `{ "brief": OverviewCoachBriefRead | null, "is_stale": bool, "slice_games": int, "slice_analyzed": int, "threads": CoachingThreadRead[] }` without triggering any LLM call.

### `POST /api/coach/overview/brief`
Request body: `{ time_class, color, rated, window, force_refresh: false }`
- Returns `400 Bad Request` if `slice_games == 0`.
- Runs bounded tool-calling loop with `query_player_patterns` + `lookup_opening_or_tablebase`, verifies all book lines (`SAN` from standard start) and generation-time snapshot drill-down descriptors, checks linked account still exists before persisting, and returns `200 OK` with `OverviewCoachBriefResponse`.

### `POST /api/coach/overview/ask`
Request body: `{ time_class, color, rated, window, thread_id: int | null, question: string }`
- Slice-scoped follow-up Q&A persisted to `CoachingThread(scope="overview", slice_key=...)`, returning `{ thread, user_message, assistant_message }` with verified book lines and snapshot drill-down links.

---

## 5. Structured Error Contract
Provider and validation errors return clear JSON payloads:
```json
{
  "detail": {
    "code": "rate_limit",
    "message": "The AI provider rate limit was reached. Wait a moment and try again.",
    "retryable": true
  }
}
```
HTTP status mapping:
- `400` — validation error (unanalyzed game for review, empty slice, illegal `variation_moves_uci`, empty question)
- `404` — game/thread/account not found (including concurrent unlink)
- `409` — concurrent generation already in progress or account unlinked mid-request
- `429` — provider rate limit / quota exceeded (`code: "rate_limit"`, `retryable: true`)
- `502` / `504` — upstream provider error / timeout (`retryable: true`)
- `503` — AI coaching not configured (`code: "not_configured"`, `retryable: false`)
