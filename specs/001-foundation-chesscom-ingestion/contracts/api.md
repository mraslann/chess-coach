# API Contracts: Spec 001 — Project Foundation & Chess.com Ingestion

**Date**: 2026-12-02 | **Base Prefix**: `/api` | **Format**: JSON (UTF-8)

All endpoints operate under the auto-provisioned local user scope (`user_id`) in v1. Error responses use consistent FastAPI JSON structure `{ "detail": "<human-readable message>" }` (with optional `"code"` field where UI branching helps).

---

## 1. System Health

### `GET /api/health`
Verifies application service, PostgreSQL connectivity, bundled Stockfish UCI readiness, and `User-Agent` configuration status.

**Response `200 OK`** (infrastructure healthy; returns `503 Service Unavailable` if DB or Stockfish fails):
```json
{
  "status": "ok",
  "database": {
    "ok": true
  },
  "engine": {
    "ok": true,
    "name": "Stockfish 16",
    "path": "/usr/games/stockfish"
  },
  "chesscom_user_agent": {
    "configured": false,
    "warning": "Configure CHESSCOM_USER_AGENT with your real contact info in .env before connecting or syncing Chess.com."
  },
  "ai_configured": false
}
```
- When `CHESSCOM_USER_AGENT` contains valid non-placeholder contact info, `chesscom_user_agent.configured` is `true` and `warning` is `null`.
- Infrastructure `status` remains `"ok"` even when `chesscom_user_agent.configured` is `false` or `ai_configured` is `false` (`FR-004`, `FR-005`, `B6`).

---

## 2. Linked Accounts & Sync Operations

### `GET /api/accounts`
Returns linked accounts for the local user (0 or 1 active in Spec 001 UI; array preserves Spec 007 multi-account readiness), each with its latest `SyncRun` summary and total imported games count.

**Response `200 OK`**:
```json
{
  "accounts": [
    {
      "id": 1,
      "platform": "chesscom",
      "normalized_username": "hikaru",
      "display_username": "Hikaru",
      "platform_profile_url": "https://www.chess.com/member/Hikaru",
      "last_synced_at": "2026-12-02T14:20:00Z",
      "games_count": 412,
      "active_sync": false,
      "latest_sync_run": {
        "id": 3,
        "mode": "incremental",
        "status": "completed",
        "started_at": "2026-12-02T14:19:55Z",
        "finished_at": "2026-12-02T14:19:58Z",
        "archives_total": 2,
        "archives_processed": 0,
        "archives_unchanged": 2,
        "games_imported": 0,
        "games_skipped_duplicate": 0,
        "games_skipped_variant": 0,
        "games_failed": 0,
        "error_message": null
      }
    }
  ]
}
```

### `POST /api/accounts/chesscom`
Validates a Chess.com username via Chess.com PubAPI, links the account to the local user, and automatically starts an initial newest-to-oldest background sync.

**Request**:
```json
{
  "username": "MagnusCarlsen"
}
```
**Responses**:
- `201 Created`: Returns the newly linked account + queued/running initial `SyncRun`.
- `400 Bad Request`: Empty/invalid username, or `CHESSCOM_USER_AGENT` unconfigured/placeholder (`"Configure CHESSCOM_USER_AGENT..."`), or an account is already linked in v1 single-account mode (`"Unlink the current account before connecting another."`).
- `404 Not Found`: Chess.com username does not exist on Chess.com.
- `502 Bad Gateway` / `503 Service Unavailable`: Upstream Chess.com unreachable or rate-limited during validation.

### `POST /api/accounts/{account_id}/sync`
Triggers a manual background sync for the linked account.

**Request** (optional body; defaults to `{"mode": "incremental"}`):
```json
{
  "mode": "incremental"
}
```
Allowed `mode`: `"incremental"` (default, skips already-synced closed months older than previous UTC month) or `"full"` (re-validates all historical archives via conditional headers).

**Responses**:
- `202 Accepted`: Starts a new background `SyncRun` (returns `SyncRun` payload) OR, if a sync is already `queued`/`running` for this account, returns `200 OK` with the existing active `SyncRun` and `already_running: true` (single-flight protection, `FR-015`).
- `400 Bad Request`: `CHESSCOM_USER_AGENT` unconfigured/placeholder.
- `404 Not Found`: Linked account not found.

### `GET /api/accounts/{account_id}/sync-runs/latest`
Returns the latest `SyncRun` for live progress polling (`status`, archive counts, game counts, error/warning message).

**Response `200 OK`**: `SyncRun` object (or `null` if never synced).

### `DELETE /api/accounts/{account_id}`
Unlinks the connected account and cascades deletion of its `archive_sync_states`, `sync_runs`, `games`, and `game_plies`.

**Responses**:
- `204 No Content`: Cleanly removed.
- `404 Not Found`: Account not found.
- `409 Conflict`: Rejected when a `SyncRun` for this account is currently `queued` or `running` (`"Cannot unlink account while a sync is in progress. Wait for the sync to finish and try again."` — `B6`, `FR-018`).

---

## 3. Game Library & Programmatic Game Detail

### `GET /api/games`
Returns a paginated, reverse-chronological (`played_at DESC, id DESC`) list of canonical games scoped to the local user.

**Query Parameters**:
- `time_class`: optional enum (`bullet` | `blitz` | `rapid` | `daily`)
- `color`: optional enum (`white` | `black`)
- `result`: optional enum (`win` | `loss` | `draw`)
- `date_from`: optional ISO date (`YYYY-MM-DD`, inclusive `00:00:00Z`)
- `date_to`: optional ISO date (`YYYY-MM-DD`, inclusive `23:59:59.999999Z`)
- `search`: optional string (case-insensitive substring match across `opening_name`, `eco_code`, opponent username)
- `page`: optional int >= 1 (default `1`)
- `page_size`: optional int `1..100` (default `25`)

**Validation**:
- Returns `422 Unprocessable Entity` if `date_from > date_to` (`"Start date must be on or before end date."` — `S2`, `FR-023`).

**Response `200 OK`**:
```json
{
  "items": [
    {
      "id": 101,
      "platform": "chesscom",
      "external_game_id": "a1b2c3d4-...",
      "external_url": "https://www.chess.com/game/live/123456789",
      "played_at": "2026-12-01T19:42:10Z",
      "time_class": "rapid",
      "time_control": "600+5",
      "rated": true,
      "rules": "chess",
      "initial_fen": null,
      "player_color": "white",
      "white_username": "PlayerOne",
      "white_rating": 1524,
      "black_username": "OpponentTwo",
      "black_rating": 1510,
      "opponent_username": "OpponentTwo",
      "opponent_rating": 1510,
      "player_rating": 1524,
      "player_result": "win",
      "termination": "resigned",
      "eco_code": "C50",
      "opening_name": "Italian Game",
      "ply_count": 64,
      "move_count": 32,
      "analysis_status": "pending"
    }
  ],
  "total": 412,
  "page": 1,
  "page_size": 25,
  "total_pages": 17
}
```

### `GET /api/games/{game_id}`
Read-only single-game detail contract returning canonical metadata, raw PGN, and ordered parsed `plies` (`FR-010`, ready for programmatic verification and Spec 004 consumption — no throwaway detail UI in Spec 001).

**Response `200 OK`**:
```json
{
  "id": 101,
  "...all game fields...",
  "pgn": "[Event \"Live Chess\"]\n...",
  "plies": [
    {
      "ply_number": 1,
      "side_to_move": "white",
      "san": "e4",
      "uci": "e2e4",
      "fen": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
      "clock_remaining_sec": 600.0,
      "time_spent_sec": null
    }
  ]
}
```
- `404 Not Found` if `game_id` does not exist for the local user.
