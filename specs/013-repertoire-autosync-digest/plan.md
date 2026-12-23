# Spec 013 Implementation Plan — Personal Opening Repertoire Tree, Smart Auto-Sync & Weekly Coaching Digest

## Step 1: Alembic Migration `0010` + User Preferences & Config
- Add `backend/alembic/versions/0010_repertoire_autosync_digest.py` (revises `0009_invite_only_multiuser`):
  - `users.auto_sync_enabled` (`BOOLEAN NOT NULL DEFAULT true`)
  - `users.weekly_digest_enabled` (`BOOLEAN NOT NULL DEFAULT false`)
  - `users.weekly_digest_day` (`INTEGER NOT NULL DEFAULT 0`, check `0..6`)
  - `users.weekly_digest_last_sent_at` (`TIMESTAMPTZ NULL`)
  - Index `ix_game_plies_ply_number_game_id` on `game_plies (ply_number, game_id)`
- Update `backend/app/models.py`, `backend/app/config.py` (`auto_sync_min_interval_hours = 6.0`, `weekly_digest_check_interval_sec = 900.0`), and `backend/app/schemas.py`.
- Add `GET /api/account/preferences`, `PATCH /api/account/preferences`, and `POST /api/account/weekly-digest/send-test` (rate-limited `3/hour`) in `backend/app/api/account_settings.py`.

## Step 2: Personal Opening Repertoire Tree & Recurring Deviation Finder Backend
- Create `backend/app/analytics/repertoire_tree.py`:
  - Transposition-aware 4-field normalized FEN matching (`ply_number <= 24`).
  - Validates `moves_uci` via `python-chess`, queries user's filtered opening plies in one indexed SQL query, aggregates per-move stats (`games`, `share_pct`, `wins/draws/losses`, `score_pct`, `analyzed_games`, `avg_eval_cp_player`, `avg_win_prob_loss`, `mistake_rate_pct`, `best_move_san`, `is_leak`).
  - Automatically scans the user's opening tree (`ply <= 20`, player's turn, `games >= 3`) for top 5 recurring opening leaks (`avg_win_prob_loss >= 8.0` or `mistake_rate_pct >= 50.0`), returning exact `path_uci` / `path_san` so clicking jumps straight to the position.
  - Returns up to 8 recent sample games reaching the current position (`ply_at_position` included for direct jump in Games tab).
- Wire `GET /api/overview/repertoire-tree` in `backend/app/api/overview.py`.

## Step 3: Smart Auto-Sync & Weekly Coaching Digest Backend
- Add `POST /api/accounts/auto-sync` in `backend/app/api/accounts.py` (respects `user.auto_sync_enabled`, active syncs, 6h cooldown, and `CHESSCOM_USER_AGENT` for Chess.com while still syncing Lichess).
- Create `backend/app/analytics/weekly_digest.py`:
  - Deterministic rolling 7-day vs. prior 7-day progress summary: games played, W/D/L, per-platform rating deltas (Chess.com vs. Lichess separated), engine accuracy & delta, best opening, top focus / recurring leak, due drills & mastered drills this week, and notable game.
  - Clean plain-text + dark-editorial HTML email renderer (`render_weekly_digest_email`).
- Wire `GET /api/overview/weekly-digest` in `backend/app/api/overview.py`.

## Step 4: Background Worker Weekly Digest Scheduler & Backend Tests
- Extend `backend/app/worker.py` with a non-blocking periodic weekly-digest dispatch pass (every 15 minutes when idle) for opted-in active users with email whose digest is due (`weekly_digest_last_sent_at` null or `> 6.5` days ago, matching UTC weekday or past due by `>= 7` days).
- Write backend tests:
  - `backend/tests/test_repertoire_tree.py`
  - `backend/tests/test_autosync_and_weekly_digest.py`
  - Migration `0010` round-trip test.

## Step 5: Frontend UI (Editorial Warm Study Room)
- Update `frontend/src/api/types.ts` and `frontend/src/api/client.ts`.
- Create `frontend/src/components/overview/RepertoireTreeView.tsx` (interactive `ChessBoard` + move table + recurring leaks strip + sample games + "Ask Coach").
- Update `frontend/src/components/overview/OpeningsSection.tsx` with clean `Families | Repertoire Tree` subtabs + "Explore in tree" links.
- Create `frontend/src/components/overview/WeeklyDigestModal.tsx` and add quiet **Weekly Brief** trigger in `OverviewView.tsx`.
- Update `frontend/src/components/AccountSettingsModal.tsx` with Auto-Sync toggle, opt-in Weekly Digest email toggle, weekday selector, and **"Send test digest now"** button.
- Wire once-per-session `triggerAutoSync()` and direct game-at-ply / train navigation in `frontend/src/App.tsx` (plus Auto-Sync toggle accessible in Account popover when in `local`/`password` mode too).

## Step 6: Frontend Tests & Full Verification
- Write `frontend/src/__tests__/spec013RepertoireAndDigest.test.tsx`.
- Run `ruff check --no-cache .`, full `pytest -q`, `npx tsc --noEmit`, `npx vitest run`, `npm run build`, and `docker compose config -q`.
