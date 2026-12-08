# Research & Technical Decisions: Spec 006 — Recurring Strategic Leaks, Endgame Playbook & Tilt Analytics

**Feature**: `006-strategic-leaks-endgame-tilt` | **Date**: 2026-12-08 (Revised post-Adversarial Gate 1 Audit)

---

## 1. Deterministic Motif & Error-Nature Classification (Non-Circular 3-Step Pipeline, Zero Stockfish Re-Runs)

### Available Stored Signals & Live-vs-Backfill Bit-for-Bit Parity (`P1-1`)
Inspecting `backend/app/analysis/pipeline.py` and `backend/app/models.py` confirms that every analyzed game stores:
- Pre-move position `B_{k-1}`: `game.initial_fen` (or `chess.STARTING_FEN`) for `ply 1`, and `plies[k-2].fen` for `ply k >= 2`.
- Post-move position `B_k`: `plies[k-1].fen`.
- Pre-move engine evaluation & MultiPV lines: `plies[k-1].top_pvs` (`rank=1..3`, each containing `move_uci`, `move_san`, `san_line`, `eval_cp`, `eval_mate`, `eval_win_prob_white`) + `best_move_uci` / `best_move_san`.
- Post-move engine evaluation: `plies[k-1].eval_cp`, `eval_mate`, `eval_win_prob_white`, `win_prob_loss`, `cpl`, `phase`, `classification`, `is_critical`.
- **Immediate Opponent Punishment PV (`B_k`):** For any `ply k < N`, `plies[k].top_pvs[0]` is Stockfish's #1 opponent reply line immediately after `ply k`.
- **Strict Live-vs-Backfill Parity Rule (`P1-1`):** `pipeline.py` MUST feed the exact same persisted-ply structure into `classify_game_patterns_and_endgame()` as `backfill_patterns.py` — specifically, `pipeline.py` NEVER passes unpersisted `B_N.top_pvs` for `k == N`, so live analysis and migration backfill produce 100% identical classifications on every ply including the final move!
- **Defensive PV Parsing (`P1-1`):** Every `san_line` read from `top_pvs[0]["san_line"]` MUST check `isinstance(san_line, list)`, explicit bounds (`len(san_line) >= 1` / `>= 3`), and wrap `board.parse_san(...)` in `try/except ValueError`.

### Exact Non-Circular 3-Step Classification Pipeline (`P0-1`, `P0-2`, `P2-1`)

Let `PIECE_VALUES = {PAWN: 1, KNIGHT: 3, BISHOP: 3, ROOK: 5, QUEEN: 9}` and `cp_before = scoring.capped_side_cp(eval_cp_before, eval_mate_before, wp_white_before, player_color)`.
Before pushing player move `M` on `B_{k-1}`, compute:
- `v_player_captured`: `1` if `B_{k-1}.is_en_passant(M)`, else `PIECE_VALUES.get(B_{k-1}.piece_type_at(M.to_square), 0)` if `B_{k-1}.is_capture(M)`, else `0`.

#### Step 1: Compute `is_tactical_oversight` (Purely Tactical — Zero Motif Dependency)
Requires `win_prob_loss >= 8.0` OR `classification in ('mistake', 'blunder', 'missed_opportunity')`. True iff ANY of:
1. **Allowed mate in 1–2 (`P2-1` exact player-POV mate sign):**
   - Helper `opp_mate_in_1_or_2(eval_mate, player_color)`:
     - White player: `eval_mate is not None and -2 <= eval_mate <= -1` (explicitly excludes `0`).
     - Black player: `eval_mate is not None and 1 <= eval_mate <= 2` (explicitly excludes `0`).
   - Trigger iff `opp_mate_in_1_or_2(eval_mate_after, P)` and `not opp_mate_in_1_or_2(eval_mate_before, P)`.
2. **Net material-losing immediate capture (`P0-1`):**
   - For `k < N`: parse `opp_reply_1` from `plies[k].top_pvs[0]["san_line"][0]` on `B_k`. If `B_k.is_capture(opp_reply_1)`:
     - Compute `opp_see_gain` by walking captures/recaptures on `opp_reply_1.to_square` along `opp_pv` (falling back to static lowest-attacker recapture exchange on `opp_reply_1.to_square` when `opp_pv` truncates mid-exchange).
     - Compute **`net_opp_gain = opp_see_gain - v_player_captured`**.
     - Trigger iff `net_opp_gain >= 2` OR (captured piece is an undefended pawn with zero legal player recapture on `opp_reply_1.to_square` AND `v_player_captured == 0` AND `wp_loss >= 10.0`).
     - *Verification:* On `B×N` followed by `P×B`, `opp_see_gain = 3`, `v_player_captured = 3` → `net_opp_gain = 0` → NEVER falsely flagged as "hung a piece"!
   - For `k == N` (`P1-1` final-ply fallback on `B_N`):
     - Trigger iff (a) `opp_mate_in_1_or_2` above holds, OR (b) any legal opponent move on `B_N` delivers checkmate (`mate-in-1`), OR (c) any legal opponent capture on `B_N` achieves static exchange gain `opp_see_gain - v_player_captured >= 2` (or captures an undefended pawn with zero legal player recapture when `v_player_captured == 0` and `wp_loss >= 10.0`).
3. **Immediate 1-move check-fork (`k < N`, `len(opp_pv) >= 3`):**
   - Replay `opp_pv[0]`, `opp_pv[1]`, `opp_pv[2]` defensively on a copy of `B_k`; trigger iff `opp_pv[0]` gives check AND `opp_pv[2]` captures a player piece with value `>= 3`.
4. **Missed immediate 1-move tactical win (`classification == 'missed_opportunity'`):**
   - `best_move` on `B_{k-1}` delivers mate in 1–2 (`mover_mate_in_1_or_2(eval_mate_before, P)`), OR captures a `>= 3`-value opponent piece that has zero legal opponent recapture or satisfies `V_captured > V_mover`, OR (`len(best_pv) >= 3`) gives check on `best_pv[0]` and captures a `>= 3`-value opponent piece on `best_pv[2]`.

#### Step 2: Evaluate All 6 Strategic Motifs (`P0-2`, `P2-1`)
Common pre-guards for all 6 motifs:
- `ply.side_to_move == game.player_color`
- `ply.classification in ('inaccuracy', 'mistake', 'blunder', 'missed_opportunity')`
- `legal_moves_count > 1`
- `not B_prev.is_check()`
- Not garbage time (`wp_before > 10.0` and `wp_after < 92.0`)

| Motif Key | Core Board & Eval Rule | Sharp False-Positive Guards (`P0-2`, `P2-1`) |
|---|---|---|
| `gave_up_bishop_pair_open` | `not is_tactical_oversight`; `wp_loss >= 5.0`; player has `2` bishops on `B_prev`; plays `B×N`; opponent retains `>= 1` bishop on `B_after`; open/semi-open center (`<= 1` locked central pawn pairs on `c`–`f` AND (`>= 1` open/semi-open central file OR `<= 14` total pawns)) | Opponent must have a legal recapture on `M.to_square`; `best_move` is not also `B×N` on the same square |
| `weakened_castled_king` | `phase != 'endgame'`; `wp_loss >= 6.0`; opponent has attacking force (`>= 9` non-pawn points); player king castled/tucked on wing (`f/g/h` or `a/b/c`, back 2 ranks, castling right on that wing spent); non-capturing pawn push from player-relative rank `2` or `3` (`rank_idx in {1, 2}` White, `{6, 5}` Black) on that wing's 3 shield files | **Trapped corner rook guard (`P2-1`):** exclude if king is on `f1`/`f8` with friendly rook on `g1`/`h1` (`g8`/`h8`), or queenside king on `c1`/`c8` with friendly rook on `a1`/`b1` (`a8`/`b8`); `best_move` is NOT also a shield pawn push or king escape move on that wing (excludes necessary luft); if `is_tactical_oversight`, opponent's immediate reply target square or check MUST involve the king's castled wing |
| `traded_down_when_behind` | `not is_tactical_oversight`; `wp_loss >= 5.0`; already behind (`wp_before <= 35.0` or `cp_before <= -150`, and `wp_before > 10.0`); equal-value non-pawn trade (`V(mover) == V(captured)`, both in `{N, B, R, Q}`) | Opponent must have a legal recapture on `M.to_square`; `best_move` is NOT **any** equal-value non-pawn trade (`P0-2`) |
| `avoided_simplification_when_ahead` | `not is_tactical_oversight`; `wp_loss >= 7.0`; clearly ahead (`wp_before >= 75.0` or `cp_before >= 250`); `best_move` is an **equal-value non-pawn trade** (`V(best_mover) == V(best_captured)`) (`P0-2`); played move `M` does NOT capture a non-pawn piece | After pushing `best_move` on `B_prev`, opponent must have a legal recapture on `best_move.to_square` (excludes grabbing free pieces) |
| `bad_endgame_transition` | `not is_tactical_oversight`; `wp_loss >= 7.0`; pre-move `phase != 'endgame'`; `M` is an **equal-value non-pawn trade** (`V(mover) == V(captured)`) (`P0-2`) with legal opponent recapture; either `B_after` OR post-recapture board (`ply[k+1]` if recapturing on `M.to_square`, else lowest-value legal recapture) crosses `detect_phase(..., 'middlegame') == 'endgame'` | Exclude if `best_move` is ALSO an equal-value non-pawn trade that crosses into the endgame (`P0-2`) |
| `delayed_development_or_castling` | `not is_tactical_oversight`; `fullmove <= 12`; `wp_loss >= 5.0`; player uncastled (king on `e1`/`e8` with castling rights) OR `>= 2` minor pieces on home rank; `M` is a non-capturing move of Queen, flank pawn (`a/b/g/h`), or already-developed non-pawn piece | `best_move` MUST castle, develop a home-rank minor piece, or advance a starting-square central (`d`/`e`) pawn |

#### Step 3: Assign Mutually Exclusive `error_nature` (`P0-1`, `P0-2`)
1. If `is_tactical_oversight` → `one_move_tactical_oversight`
2. Else if `len(triggered_motifs) > 0` OR (`wp_loss < 20.0` AND `classification != 'missed_opportunity'` AND `eval_mate_after is None` AND `net_opp_gain < 1` AND no checking material win in `opp_pv[0..2]`) → `quiet_positional_leak`
3. Else → `deeper_calculation_error`

---

## 2. Endgame Category Reconciliation with `backend/app/coaching/endgame.py`

Reuse `backend/app/coaching/endgame.py` **verbatim** as the single canonical endgame classifier across Specs 005 and 006:
- Reachable endgame categories (5): `Rook`, `Pawn`, `Minor-piece`, `Rook+Minor`, `Queen`.
- Non-endgame sentinel: `Non-endgame`.
- Grouped by **`endgame_entry_type`** (pre-move `B_{k-1}` of first endgame ply) so every endgame game counts in exactly one row; `endgame_final_type` (monotonic on `B_N`), `endgame_entry_ply`, `endgame_peak_wp`, and `endgame_worst_wp` (evaluated across `B_{k-1}` at entry and plies `k..N`) are persisted on `game_analysis_summaries`.

---

## 3. True Inter-Game Session Grouping & Tilt Math (`games.started_at`, `P0-3`)

### Why `games.started_at` Is Needed
`Game.played_at` stores Chess.com's `end_time`. For Bullet/Blitz games, completion-to-completion delta approximates the inter-game break closely, but for 15+10 or 30+0 Rapid games lasting `32–45 min`, two games played with a `1 min` break would have `played_at[i] - played_at[i-1] > 30 min` and be falsely split into separate sessions!

### Clean `started_at` Parsing & Fast Header-Prefix Backfill
- Chess.com PGN headers include `[UTCDate "YYYY.MM.DD"]`, `[StartTime "HH:MM:SS"]`, `[EndDate "YYYY.MM.DD"]`, and `[EndTime "HH:MM:SS"]` (all within the first ~500 bytes of `games.pgn`).
- Pure helper `extract_pgn_started_at(pgn_text: str, played_at: datetime) -> datetime | None`:
  - Regex-scans ONLY the first `1024` characters of `pgn_text` (no full `python-chess` movetext parse!).
  - Reads `UTCDate` (fallback `Date` / `EndDate`) and `StartTime` (fallback `UTCTime`).
  - Handles UTC midnight rollover cleanly: builds candidate `dt` on `UTCDate`; if `dt > played_at`, checks `dt - 1 day`. Accepts iff `0 <= (played_at - dt) <= 86400s` (24h sanity bound for live games), else `None`.
- Stored on `games.started_at` (`UTCDateTime`, nullable) in migration `0005`, populated on all newly ingested games in `pgn_parser.py`, and backfilled for all existing live games in migration `0005` in `< 0.5s` for 5,441 rows!

### Exact Session Gap Rule (`backend/app/analytics/sessions.py`)
- Chronological stream per `(user_id, linked_account_id)` over `Game.time_class != 'daily'` (bounded `<= snapshot_max`), ordered `(played_at ASC, id ASC)`:
  - If `g[i].started_at is not None`: `gap_sec = max(0.0, (g[i].started_at - g[i-1].played_at).total_seconds())`.
  - Else: `gap_sec = (g[i].played_at - g[i-1].played_at).total_seconds()`.
  - Same session iff `gap_sec <= 1800.0` (`30 minutes`).
- Computed **before** applying slice filters (`time_class`, `color`, `rated`, `window`) so filtering by color never hides interleaved opponent-color losses.
- `prior_session_loss_streak` resets to `0` on `win`, `draw`, or new session boundary (`gap_sec > 1800.0`).
- `pool_rating_delta` is computed strictly per rated `time_class` pool.

---

## 4. Scale-Safe Queries & Core-Table Backfill (`P0-4`, `P1-4`)

- **No unbounded `IN (...)` anywhere (`P0-4`):**
  - `habits_service.py` queries `game_error_patterns` strictly via `JOIN games ON game_error_patterns.game_id = games.id` with the exact indexed slice filters (including snapshot bounds) — never `game_id.in_(analyzed_slice_ids)`.
  - `GET /api/games` with `tilt_bucket` or `session_bucket` fetches ordered matching `Game.id` values from SQL (applying all other SQL filters), intersects in Python against the session-meta ID `set` (`O(N)`), slices `page_ids = matched_ids[offset:offset + page_size]` (`<= 100` IDs), and hydrates only those `<= 100` rows with `Game.id.in_(page_ids)`.
- **Migration `0005` Core-Table Isolation & 2-Step `top_pvs` Fetch (`P1-4`):**
  - Backfill operates strictly through SQLAlchemy Core `sa.table(...)` definitions on `conn: sa.Connection` (zero live ORM model imports inside migration `0005`).
  - Step 1 fetches scalar ply columns (`game_id, ply_number, side_to_move, uci, fen, eval_cp, eval_mate, eval_win_prob_white, win_prob_loss, best_move_uci, phase, classification`) for a 200-game batch to compute endgame metadata and identify error plies `k` and successor plies `k + 1`.
  - Step 2 fetches `top_pvs` JSON strictly for those `(game_id, ply_number)` error & successor pairs (~15–20% of plies), cutting memory and JSON deserialization cost by ~80%!

---

## 5. UX Placement, Rounding & Coach Snapshot Consistency (`P2-2`, `P2-3`)

- **Dedicated 5th Overview Tab (`Habits`)** + **Dedicated `GET /api/overview/habits`**: Keeps `Summary`, `Openings`, `Performance`, and `GET /api/overview` uncluttered and backward-compatible.
- **Largest-Remainder Rounding (`P2-2`)**: `tactical_vs_positional` `share_pct` uses largest-remainder rounding to `0.1%` so the 3 displayed shares always sum to `100.0%`. Denominators strictly use `player_accuracy is not None` for `per_game` / tilt-fatigue `analyzed_games`, and `endgame_accuracy is not None` for `endgame_playbook.accuracy.sample_*`.
- **Shared Timestamp & Live Refresh (`P2-3`)**: `CoachService` passes one `snap_now = utc_now()` to both `get_player_overview` and `get_player_habits`; `tool_query_player_patterns` includes `habits` on both locked and non-locked slices; `OverviewView.tsx` includes `overall_games`, `overall_analyzed`, and `snapshot_max_game_id` in the Habits fetch dependencies so background sync/analysis updates refresh Habits automatically.
