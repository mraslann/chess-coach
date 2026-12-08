# API & Tool Contracts: Spec 006 — Strategic Leaks, Endgame Playbook & Tilt Analytics

**Feature**: `006-strategic-leaks-endgame-tilt` | **Date**: 2026-12-08 (Revised post-Adversarial Gate 1 Audit)

---

## 1. New Canonical Enum Literals (`backend/app/schemas.py` & `frontend/src/api/types.ts`)

```ts
export type ErrorNatureKey =
  | "one_move_tactical_oversight"
  | "quiet_positional_leak"
  | "deeper_calculation_error";

export type StrategicMotifKey =
  | "gave_up_bishop_pair_open"
  | "weakened_castled_king"
  | "traded_down_when_behind"
  | "avoided_simplification_when_ahead"
  | "bad_endgame_transition"
  | "delayed_development_or_castling";

export type ReachableEndgameType =
  | "Rook"
  | "Pawn"
  | "Minor-piece"
  | "Rook+Minor"
  | "Queen";

export type EndgameConversionBucket = "winning_unconverted";
export type TiltBucket = "after_2_plus_losses" | "non_tilt";
export type SessionBucket = "game_6_plus" | "games_1_to_3";
```

---

## 2. Dedicated Endpoint: `GET /api/overview/habits`

Accepts the exact same 4 analytical slice filters as `GET /api/overview`:
- `time_class`: `"all" | "rapid" | "blitz" | "bullet" | "daily"` (default `"all"`)
- `color`: `"both" | "white" | "black"` (default `"both"`)
- `rated`: `"rated_only" | "all"` (default `"rated_only"`)
- `window`: `"last_30_games" | "last_50_games" | "last_30_days" | "last_90_days"` (default `"last_30_games"`)

### Response Schema: `OverviewHabitsResponse`

```json
{
  "filters": {
    "time_class": "all",
    "color": "both",
    "rated": "rated_only",
    "window": "last_30_games",
    "rating_time_class": null
  },
  "partition": {
    "computed_at": "2026-12-08T10:00:00Z",
    "window": "last_30_games",
    "snapshot_max_played_at": "2026-12-08T09:50:00Z",
    "snapshot_max_game_id": 5441,
    "recent_min_played_at": "2026-12-01T14:00:00Z",
    "recent_min_game_id": 5412,
    "cutoff_played_at": null,
    "overall_games": 5441,
    "recent_games": 30,
    "baseline_games": 5411,
    "overall_analyzed": 180,
    "recent_analyzed": 30,
    "baseline_analyzed": 150,
    "total_archive_games": 5441,
    "unrated_games_in_slice": 0
  },
  "tactical_vs_positional": {
    "analyzed_games": 180,
    "total_classified_errors": 1120,
    "items": [
      {
        "key": "one_move_tactical_oversight",
        "label": "One-move tactical oversights",
        "description": "Missed immediate opponent checks, captures, or winning threats.",
        "count_overall": 392,
        "distinct_games": 134,
        "share_pct": 35.0,
        "share_comparison": { "overall": 35.0, "recent": 31.2, "baseline": 35.8, "delta": -4.6, "sample_overall": 180, "sample_recent": 30, "sample_baseline": 150, "min_sample_required": 10, "confidence": "moderate", "status": "ok" },
        "per_game": { "overall": 2.18, "recent": 1.9, "baseline": 2.23, "delta": -0.33, "sample_overall": 180, "sample_recent": 30, "sample_baseline": 150, "min_sample_required": 10, "confidence": "moderate", "status": "ok" },
        "drilldown": { "label": "134 games with one-move tactical oversights", "expected_count": 134, "error_nature": "one_move_tactical_oversight", "analyzed_only": true }
      }
    ]
  },
  "strategic_leaks": {
    "analyzed_games": 180,
    "min_recurring_games": 3,
    "below_threshold_count": 2,
    "items": [
      {
        "motif_key": "gave_up_bishop_pair_open",
        "title": "Gave up bishop pair in open positions",
        "description": "Traded a bishop for a knight on an open or semi-open board while the opponent kept a bishop.",
        "coaching_cue": "Keep both bishops in open structures unless the trade wins concrete material or permanently damages opponent pawns.",
        "distinct_games": 14,
        "occurrences": 16,
        "recent_games": 4,
        "baseline_games": 10,
        "avg_win_prob_loss": 8.4,
        "confidence": "high",
        "drilldown": { "label": "14 games giving up bishop pair in open positions", "expected_count": 14, "strategic_motif": "gave_up_bishop_pair_open", "analyzed_only": true }
      }
    ]
  },
  "endgame_playbook": {
    "analyzed_games": 180,
    "total_endgame_games": 96,
    "items": [
      {
        "endgame_type": "Rook",
        "label": "Rook endgames",
        "games_reached": 34,
        "wins": 15,
        "draws": 6,
        "losses": 13,
        "score_pct": 52.9,
        "accuracy": { "overall": 74.2, "recent": 71.0, "baseline": 75.4, "delta": -4.4, "sample_overall": 34, "sample_recent": 8, "sample_baseline": 26, "min_sample_required": 10, "confidence": "insufficient", "status": "insufficient_data" },
        "winning_games": 12,
        "winning_converted": 7,
        "winning_unconverted": 5,
        "winning_conversion_pct": 58.3,
        "winning_conversion_status": "ok",
        "worse_games": 11,
        "worse_saved": 3,
        "worse_lost": 8,
        "defensive_save_pct": 27.3,
        "defensive_save_status": "ok",
        "golden_rules": [
          "Keep your rook active — a passive rook defending pawns almost always loses to an active enemy rook.",
          "Put rooks behind passed pawns, both yours and your opponent's.",
          "Cut off the enemy king along a file or rank before pushing your own passed pawn.",
          "Activate your king immediately once queens leave the board."
        ],
        "typical_pitfalls": [
          "Defending a pawn passively from in front instead of counter-attacking from behind.",
          "Trading into a lost king-and-pawn endgame without calculating the square of the pawn."
        ],
        "drilldown": { "label": "34 Rook endgames", "expected_count": 34, "endgame_type": "Rook", "analyzed_only": true },
        "unconverted_drilldown": { "label": "5 unconverted winning Rook endgames", "expected_count": 5, "endgame_type": "Rook", "endgame_conversion_bucket": "winning_unconverted", "analyzed_only": true }
      }
    ]
  },
  "tilt_and_fatigue": {
    "status": "ok",
    "not_applicable_reason": null,
    "session_gap_minutes": 30,
    "daily_games_excluded": 12,
    "total_live_games": 5429,
    "total_sessions": 1180,
    "longest_session_games": 19,
    "tilt": {
      "label": "After 2+ consecutive losses",
      "comparison_label": "Non-tilt games",
      "min_sample_required": 10,
      "target": { "games": 412, "wins": 168, "draws": 22, "losses": 222, "score_pct": 43.4, "rating_net_change": -218, "rated_delta_games": 410, "analyzed_games": 18, "avg_accuracy": 74.8 },
      "baseline": { "games": 5017, "wins": 2540, "draws": 265, "losses": 2212, "score_pct": 53.3, "rating_net_change": 486, "rated_delta_games": 5001, "analyzed_games": 162, "avg_accuracy": 79.6 },
      "score_delta_pct": -9.9,
      "score_confidence": "high",
      "score_status": "ok",
      "accuracy_delta_pct": -4.8,
      "accuracy_confidence": "low",
      "accuracy_status": "ok",
      "drilldown": { "label": "412 games after 2+ consecutive losses", "expected_count": 412, "tilt_bucket": "after_2_plus_losses" },
      "comparison_drilldown": { "label": "5,017 non-tilt live games", "expected_count": 5017, "tilt_bucket": "non_tilt" }
    },
    "session_fatigue": {
      "label": "Game 6+ in a session",
      "comparison_label": "Games 1–3 in a session",
      "min_sample_required": 10,
      "target": { "games": 680, "wins": 310, "draws": 34, "losses": 336, "score_pct": 48.1, "rating_net_change": -96, "rated_delta_games": 678, "analyzed_games": 22, "avg_accuracy": 76.1 },
      "baseline": { "games": 3890, "wins": 2030, "draws": 210, "losses": 1650, "score_pct": 54.9, "rating_net_change": 380, "rated_delta_games": 3875, "analyzed_games": 124, "avg_accuracy": 80.2 },
      "score_delta_pct": -6.8,
      "score_confidence": "high",
      "score_status": "ok",
      "accuracy_delta_pct": -4.1,
      "accuracy_confidence": "moderate",
      "accuracy_status": "ok",
      "drilldown": { "label": "680 games at game 6+ in a session", "expected_count": 680, "session_bucket": "game_6_plus" },
      "comparison_drilldown": { "label": "3,890 early-session games (games 1–3)", "expected_count": 3890, "session_bucket": "games_1_to_3" }
    }
  }
}
```

### Ordering, Rounding & Denominator Guarantees (`P2-2`)
- `tactical_vs_positional.items`: Fixed 3-item order (`one_move_tactical_oversight`, `quiet_positional_leak`, `deeper_calculation_error`); `share_pct` uses **largest-remainder rounding to `0.1%`** so the 3 displayed shares ALWAYS sum to `100.0%` (when `total_classified_errors > 0`, else `null`).
- `tactical_vs_positional.items[].per_game` and `tilt_and_fatigue.*.analyzed_games` strictly use games with `player_accuracy is not None` (`has_player_moves`) as denominators.
- `endgame_playbook.items[].accuracy.sample_*` strictly uses games with `endgame_accuracy is not None` as denominators.
- `strategic_leaks.items`: ONLY motifs with `distinct_games >= 3`, sorted deterministically by `(-distinct_games, -avg_win_prob_loss, motif_key)`.
- `endgame_playbook.items`: All 5 reachable categories (`Rook`, `Pawn`, `Minor-piece`, `Rook+Minor`, `Queen`), sorted by `(-games_reached, fixed_type_order)`; `winning_conversion_status` / `defensive_save_status` is `"ok"` iff qualifying count `>= 8`, else `"insufficient_data"`.
- `tilt_and_fatigue`: Uses true inter-game break `max(0, g[i].started_at - g[i-1].played_at) <= 1800s` (fallback `g[i].played_at - g[i-1].played_at`); returns `status: "not_applicable"` when `filters.time_class == "daily"` or `total_live_games == 0`; `score_status = "ok"` iff `target.games >= 10 and baseline.games >= 10`; `accuracy_status = "ok"` iff `target.analyzed_games >= 10 and baseline.analyzed_games >= 10`.

---

## 3. Extended `GameDrilldownDescriptor`, `GET /api/games`, & `GET /api/games/{game_id}`

### New Optional Fields on `GameDrilldownDescriptor` (All Default `null`)
- `error_nature: ErrorNatureKey | None = None`
- `strategic_motif: StrategicMotifKey | None = None`
- `endgame_type: ReachableEndgameType | None = None`
- `endgame_conversion_bucket: EndgameConversionBucket | None = None`
- `tilt_bucket: TiltBucket | None = None`
- `session_bucket: SessionBucket | None = None`

### New Optional Query Parameters on `GET /api/games` (`P0-4`)
| Query Param | Filter Semantics (100% Parity, Zero Unbounded `IN (...)`) |
|---|---|
| `error_nature` | `Game.analysis_status == 'analyzed'`, `Game.ply_count >= 1`, `EXISTS (SELECT 1 FROM game_error_patterns WHERE game_id = games.id AND pattern_kind = 'error_nature' AND pattern_key = :error_nature)` |
| `strategic_motif` | `Game.analysis_status == 'analyzed'`, `Game.ply_count >= 1`, `EXISTS (SELECT 1 FROM game_error_patterns WHERE game_id = games.id AND pattern_kind = 'strategic_motif' AND pattern_key = :strategic_motif)` |
| `endgame_type` | `Game.analysis_status == 'analyzed'`, `Game.ply_count >= 1`, `GameAnalysisSummary.endgame_entry_type == :endgame_type` |
| `endgame_conversion_bucket` | When `'winning_unconverted'`: `Game.analysis_status == 'analyzed'`, `Game.ply_count >= 1`, `GameAnalysisSummary.endgame_peak_wp >= 85.0`, `Game.player_result.in_(('draw', 'loss'))` |
| `tilt_bucket` / `session_bucket` | Enforces `Game.time_class != 'daily'`; runs shared `compute_live_session_metadata(...)` to build matching ID `set`; queries ordered `Game.id` matching all other SQL filters (`ORDER BY played_at DESC, id DESC`); intersects in Python preserving order (`O(N)`), sets `total = len(matched_ids)`, slices `page_ids = matched_ids[offset:offset + page_size]` (`<= 100` IDs), and hydrates ONLY those `<= 100` rows via `Game.id.in_(page_ids)`. |

### Extensions on `GET /api/games/{game_id}` (`GameDetail`)
1. `analysis_summary` (`GameAnalysisSummaryRead`) gains optional nullable fields:
   - `endgame_entry_type`, `endgame_final_type`, `endgame_entry_ply`, `endgame_peak_wp`, `endgame_worst_wp`
   - `tactical_oversight_count`, `positional_leak_count`, `calculation_error_count`
2. `GameDetail` gains:
   - `error_patterns: list[GameErrorPatternRead]` (default `[]`) with `{ ply_number, pattern_kind, pattern_key, phase, win_prob_loss }`.
3. `frontend/src/workbench/deepLinkTarget.ts` rules (`P1-3`):
   - **Rule 0a (`strategic_motif`):** Highest `win_prob_loss` player ply matching `strategic_motif` (earliest tie-break).
   - **Rule 0b (`error_nature`):** Highest `win_prob_loss` player ply matching `error_nature` (earliest tie-break).
   - **Rule 0c (`endgame_type`):** For `endgame_conversion_bucket === "winning_unconverted"`, include pre-move entry board `B_{k-1}` player WP (`plies[firstEndgameIdx - 1]` or `analysis_summary.initial_eval_win_prob_white` if `firstEndgameIdx === 0`) as an initial `>= 85%` candidate before scanning `firstEndgameIdx..N` for the earliest linked-player slip below `85%` (`win_prob_loss >= 10`), falling back to worst endgame player error ply, falling back to `endgame_entry_ply`. For general `endgame_type`, jump to worst endgame player error ply (`>= 5.0`), falling back to `endgame_entry_ply`.
   - **Rule 7 (`has_player_moves || analyzed_only || tilt_bucket || session_bucket`):** Analyzed tilt/session games jump to first critical moment / largest swing; unanalyzed games fall back cleanly to final position.

---

## 4. AI Coach Tool & Verifier Contracts (`backend/app/coaching/`, `P1-2`, `P2-3`)

### `query_player_patterns` (`tools.py`) Enrichment
- On locked Overview snapshots, uses `ctx.locked_habits` (computed in `CoachService` using the **same `snap_now = utc_now()`** as `snapshot_overview`).
- On non-locked ad-hoc slices (`P2-3`), queries both `get_player_overview(..., computed_at=now)` and `get_player_habits(..., computed_at=now)` inside the short DB session so `habits` is ALWAYS returned accurately!
- Returns compact verified `"habits"` object (`tactical_vs_positional`, `recurring_strategic_leaks` `n >= 3` only, `below_threshold_strategic_motifs_suppressed`, `endgame_by_type` + `golden_rules`, `tilt_and_fatigue`).

### `get_game_context` (`tools.py`) Enrichment
- Adds `"error_patterns"` (`tactical_oversights`, `quiet_positional_leaks`, `deeper_calculation_errors`, `strategic_leaks` with human move labels & coaching cues) and `"endgame_playbook"` (for reached endgames) when `is_analyzed == True`.

### `verifier.py` (`match_verified_drilldown`) Whitelist Extension (`P1-2`)
- **Dict-form matching:**
  - `strategic_motif`: case-insensitive match `(desc.strategic_motif or "").lower() == strategic_motif.lower()`
  - `error_nature`: case-insensitive match `(desc.error_nature or "").lower() == error_nature.lower()`
  - `endgame_type`: **strict non-colliding pair match** `(desc.endgame_type or "").lower() == endgame_type.lower()` AND `(desc.endgame_conversion_bucket or "").lower() == (endgame_conv_bucket or "").lower()` (so `Rook` general `None` NEVER collides with `Rook` `winning_unconverted`, and `"Minor-piece"` / `"Rook+Minor"` match regardless of casing!)
  - `tilt_bucket`: case-insensitive match `(desc.tilt_bucket or "").lower() == tilt_bucket.lower()`
  - `session_bucket`: case-insensitive match `(desc.session_bucket or "").lower() == session_bucket.lower()`
- **String-form matching (`raw_drilldown: str`):** Match case-insensitively against `desc.label`, `desc.opening_family`, `desc.strategic_motif`, `desc.error_nature`, `desc.endgame_type` (only when `desc.endgame_conversion_bucket is None` so bare `"Rook"` doesn't accidentally hit unconverted!), `desc.tilt_bucket`, and `desc.session_bucket`.
- Any unmatched reference continues to be deterministically stripped (`drilldowns_stripped += 1`).
