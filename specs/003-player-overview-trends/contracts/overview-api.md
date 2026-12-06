# API Contract: Player Overview & Evidence Drill-Down (Spec 003)

**Branch**: `003-player-overview-trends` | **Date**: 2026-12-06 | **Spec**: [spec.md](../spec.md)

---

## 1. `GET /api/overview`

Computes deterministic Archive-Wide trends, Engine-Backed trends, and ranked Key Signals for the local user's linked archive within a single immutable snapshot ceiling.

### Query Parameters

| Parameter | Type | Default | Allowed Values |
|---|---|---|---|
| `time_class` | `string` | `"all"` | `"all"`, `"rapid"`, `"blitz"`, `"bullet"`, `"daily"` |
| `color` | `string` | `"both"` | `"both"`, `"white"`, `"black"` |
| `rated` | `string` | `"rated_only"` | `"rated_only"`, `"all"` |
| `window` | `string` | `"last_30_games"` | `"last_30_games"`, `"last_50_games"`, `"last_30_days"`, `"last_90_days"` |
| `rating_time_class` | `string \| null` | `null` | `"rapid"`, `"blitz"`, `"bullet"`, `"daily"` (optional override when `time_class == "all"`) |

Invalid enum values return HTTP `422 Unprocessable Content`.

### Response `200 OK` (`OverviewResponse`)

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
    "computed_at": "2026-12-06T10:00:00Z",
    "window": "last_30_games",
    "snapshot_max_played_at": "2026-12-05T19:30:00Z",
    "snapshot_max_game_id": 5405,
    "recent_min_played_at": "2026-11-28T14:10:00Z",
    "recent_min_game_id": 5376,
    "cutoff_played_at": null,
    "overall_games": 500,
    "recent_games": 30,
    "baseline_games": 470,
    "overall_analyzed": 120,
    "recent_analyzed": 30,
    "baseline_analyzed": 90,
    "total_archive_games": 520,
    "unrated_games_in_slice": 20
  },
  "key_signals": [
    {
      "signal_id": "delta:endgame_accuracy",
      "category": "phase",
      "metric_key": "endgame_accuracy",
      "direction": "regression",
      "confidence": "moderate",
      "effect_ratio": 2.4,
      "unit": "pp",
      "headline": "Endgame accuracy dropped by 4.8 points",
      "detail": "Recent 71.2% (22 games) vs. prior 76.0% (64 games) in last 30 games.",
      "recent_value": 71.2,
      "baseline_value": 76.0,
      "delta": -4.8,
      "overall_value": 74.8,
      "comparison_value": null,
      "sample_recent": 22,
      "sample_baseline": 64,
      "sample_overall": 86,
      "sample_comparison": null,
      "sample_games": null,
      "drilldown": {
        "label": "22 recent games reaching an endgame",
        "expected_count": 22,
        "time_class": null,
        "color": null,
        "rated": true,
        "window_slice": "recent",
        "snapshot_max_played_at": "2026-12-05T19:30:00Z",
        "snapshot_max_game_id": 5405,
        "window_min_played_at": "2026-11-28T14:10:00Z",
        "window_min_game_id": 5376,
        "window_before_played_at": null,
        "window_before_game_id": null,
        "played_from": null,
        "played_before": null,
        "opening_family": null,
        "result": null,
        "termination_category": null,
        "analyzed_only": true,
        "has_player_moves": false,
        "phase_present": "endgame",
        "conversion_bucket": null,
        "defense_bucket": null,
        "time_trouble_only": false
      }
    }
  ],
  "archive": {
    "record": {
      "overall": { "wins": 260, "draws": 30, "losses": 210, "total": 500, "score_pct": 55.0 },
      "recent": { "wins": 18, "draws": 2, "losses": 10, "total": 30, "score_pct": 63.33 },
      "baseline": { "wins": 242, "draws": 28, "losses": 200, "total": 470, "score_pct": 54.47 },
      "score_comparison": {
        "overall": 55.0, "recent": 63.33, "baseline": 54.47, "delta": 8.86,
        "sample_overall": 500, "sample_recent": 30, "sample_baseline": 470,
        "min_sample_required": 10, "confidence": "moderate", "status": "ok"
      },
      "recent_drilldown": { "...": "GameDrilldownDescriptor" },
      "overall_drilldown": { "...": "GameDrilldownDescriptor" }
    },
    "color_breakdown": [
      {
        "color": "white",
        "overall": { "wins": 140, "draws": 15, "losses": 95, "total": 250, "score_pct": 59.0 },
        "recent": { "wins": 10, "draws": 1, "losses": 4, "total": 15, "score_pct": 70.0 },
        "baseline": { "wins": 130, "draws": 14, "losses": 91, "total": 235, "score_pct": 58.3 },
        "score_comparison": { "...": "MetricComparison" },
        "drilldown": { "...": "GameDrilldownDescriptor" }
      }
    ],
    "time_control_breakdown": [
      {
        "time_class": "rapid",
        "overall": { "wins": 180, "draws": 20, "losses": 120, "total": 320, "score_pct": 59.38 },
        "recent": { "wins": 12, "draws": 1, "losses": 7, "total": 20, "score_pct": 62.5 },
        "baseline": { "wins": 168, "draws": 19, "losses": 113, "total": 300, "score_pct": 59.17 },
        "score_comparison": { "...": "MetricComparison" },
        "drilldown": { "...": "GameDrilldownDescriptor" }
      }
    ],
    "rating_trajectory": {
      "active_time_class": "rapid",
      "available_pools": [
        { "time_class": "rapid", "rated_games_count": 320, "current_rating": 1542 },
        { "time_class": "blitz", "rated_games_count": 180, "current_rating": 1468 }
      ],
      "current_rating": 1542,
      "period_high": 1588,
      "period_low": 1390,
      "recent_net_change": 24,
      "total_rated_games": 320,
      "recent_rated_games": 20,
      "baseline_rated_games": 300,
      "recent_boundary_index": 82,
      "recent_boundary_played_at": "2026-11-28T14:10:00Z",
      "bucketed": true,
      "points": [
        {
          "played_at": "2025-02-01T12:00:00Z",
          "rating": 1410,
          "partition": "baseline",
          "game_id": 101,
          "bucket_games": 3,
          "min_rating": 1405,
          "max_rating": 1420
        }
      ]
    },
    "terminations": {
      "wins_total": { "overall": 260, "recent": 18, "baseline": 242 },
      "losses_total": { "overall": 210, "recent": 10, "baseline": 200 },
      "draws_total": { "overall": 30, "recent": 2, "baseline": 28 },
      "draw_rate": { "...": "MetricComparison" },
      "win_categories": [
        {
          "category": "checkmate",
          "label": "Checkmate",
          "count_overall": 90,
          "count_recent": 7,
          "count_baseline": 83,
          "share": { "...": "MetricComparison" },
          "drilldown": { "...": "GameDrilldownDescriptor" }
        }
      ],
      "loss_categories": [ "..." ],
      "draw_categories": [ "..." ]
    },
    "openings": {
      "white": [ "...OpeningFamilyPerformance[]" ],
      "black": [ "...OpeningFamilyPerformance[]" ]
    }
  },
  "engine": {
    "coverage": {
      "total_matching_games": 500,
      "analyzed_matching_games": 120,
      "recent_total_games": 30,
      "recent_analyzed_games": 30,
      "baseline_total_games": 470,
      "baseline_analyzed_games": 90,
      "eligible_player_move_games_overall": 120,
      "eligible_player_move_games_recent": 30,
      "eligible_player_move_games_baseline": 90,
      "has_sufficient_comparison_coverage": true
    },
    "overall_accuracy": { "...": "MetricComparison" },
    "overall_accuracy_drilldown": { "...": "GameDrilldownDescriptor" },
    "player_acpl": { "...": "MetricComparison" },
    "phases": {
      "opening": { "accuracy": { "...": "MetricComparison" }, "drilldown": { "...": "GameDrilldownDescriptor" } },
      "middlegame": { "accuracy": { "...": "MetricComparison" }, "drilldown": { "...": "GameDrilldownDescriptor" } },
      "endgame": { "accuracy": { "...": "MetricComparison" }, "drilldown": { "...": "GameDrilldownDescriptor" } }
    },
    "errors": {
      "total_player_moves_overall": 4200,
      "total_player_moves_recent": 1050,
      "total_player_moves_baseline": 3150,
      "blunders_per_game": { "...": "MetricComparison" },
      "blunders_per_100": { "...": "MetricComparison" },
      "mistakes_per_game": { "...": "MetricComparison" },
      "mistakes_per_100": { "...": "MetricComparison" },
      "inaccuracies_per_game": { "...": "MetricComparison" },
      "inaccuracies_per_100": { "...": "MetricComparison" },
      "missed_opportunities_per_game": { "...": "MetricComparison" },
      "missed_opportunities_per_100": { "...": "MetricComparison" },
      "blunders_mistakes_per_100": { "...": "MetricComparison" },
      "drilldown": { "...": "GameDrilldownDescriptor" }
    },
    "conversion": {
      "overall": { "winning_games": 50, "converted": 38, "unconverted": 12, "drawn": 5, "lost": 7, "rate_pct": 76.0 },
      "recent": { "winning_games": 14, "converted": 11, "unconverted": 3, "drawn": 1, "lost": 2, "rate_pct": 78.57 },
      "baseline": { "winning_games": 36, "converted": 27, "unconverted": 9, "drawn": 4, "lost": 5, "rate_pct": 75.0 },
      "comparison": { "...": "MetricComparison" },
      "converted_drilldown": { "...": "GameDrilldownDescriptor" },
      "unconverted_drilldown": { "...": "GameDrilldownDescriptor" },
      "all_drilldown": { "...": "GameDrilldownDescriptor" }
    },
    "defense": {
      "overall": { "worse_games": 40, "saved": 10, "won": 4, "drawn": 6, "lost": 30, "rate_pct": 25.0 },
      "recent": { "worse_games": 10, "saved": 3, "won": 1, "drawn": 2, "lost": 7, "rate_pct": 30.0 },
      "baseline": { "worse_games": 30, "saved": 7, "won": 3, "drawn": 4, "lost": 23, "rate_pct": 23.33 },
      "comparison": { "...": "MetricComparison" },
      "saved_drilldown": { "...": "GameDrilldownDescriptor" },
      "lost_drilldown": { "...": "GameDrilldownDescriptor" },
      "all_drilldown": { "...": "GameDrilldownDescriptor" }
    },
    "time_management": {
      "status": "ok",
      "not_applicable_reason": null,
      "overall": {
        "clocked_analyzed_games": 115,
        "games_with_time_trouble": 42,
        "time_trouble_game_rate_pct": 36.52,
        "tt_moves": 310,
        "tt_games": 42,
        "tt_blunder_rate_per_100": 8.06,
        "tt_error_rate_per_100": 18.71,
        "tt_accuracy": 71.4,
        "normal_moves": 3600,
        "normal_games": 115,
        "normal_blunder_rate_per_100": 3.22,
        "normal_error_rate_per_100": 9.81,
        "normal_accuracy": 81.9,
        "penalty_error_rate_delta": 8.9,
        "penalty_accuracy_delta": -10.5,
        "within_slice_confidence": "high",
        "within_slice_status": "ok"
      },
      "recent": { "...TimeManagementWindowMetrics" },
      "baseline": { "...TimeManagementWindowMetrics" },
      "game_rate_comparison": { "...": "MetricComparison" },
      "tt_error_rate_comparison": { "...": "MetricComparison" },
      "drilldown": { "...": "GameDrilldownDescriptor" }
    }
  }
}
```

---

## 2. Extended `GET /api/games` Drill-Down Contract (`FR-014`)

Preserves all existing Spec 001/002 query parameters (`time_class`, `color`, `result`, `date_from`, `date_to`, `played_from`, `played_to`, `search`, `page`, `page_size`) and adds exact Spec 003 evidence drill-down query parameters:

| Parameter | Type | SQL Semantics |
|---|---|---|
| `rated` | `bool \| null` | When provided, `Game.rated == rated` |
| `snapshot_max_played_at` | `datetime \| null` | Upper snapshot ceiling timestamp (UTC) |
| `snapshot_max_game_id` | `int \| null` | Combined with `snapshot_max_played_at`: `(played_at, id) <= (max_ts, max_id)` |
| `window_min_played_at` | `datetime \| null` | Count-window `recent` inclusive lower timestamp (UTC) |
| `window_min_game_id` | `int \| null` | Combined with `window_min_played_at`: `(played_at, id) >= (min_ts, min_id)` |
| `window_before_played_at` | `datetime \| null` | Count-window `baseline` strict exclusive upper timestamp (UTC) |
| `window_before_game_id` | `int \| null` | Combined with `window_before_played_at`: `(played_at, id) < (before_ts, before_id)` |
| `played_before` | `datetime \| null` | Calendar-window `baseline` strict exclusive upper timestamp: `Game.played_at < played_before` |
| `opening_family` | `string \| null` | Exact equality `Game.opening_family_key == opening_family` (never `ILIKE`) |
| `termination_category` | `enum \| null` | Canonical termination category mapping shared with `backend/app/analytics/terminations.py` |
| `analyzed_only` | `bool \| null` | When `true`: `Game.analysis_status == "analyzed"`, `Game.ply_count >= 1`, `JOIN game_analysis_summaries` |
| `has_player_moves` | `bool \| null` | When `true`: implies `analyzed_only` AND `GameAnalysisSummary.player_accuracy IS NOT NULL` |
| `phase_present` | `"opening" \| "middlegame" \| "endgame" \| null` | Implies `analyzed_only` AND `GameAnalysisSummary.<phase>_accuracy IS NOT NULL` |
| `conversion_bucket` | `"winning_all" \| "winning_converted" \| "winning_unconverted" \| null` | Implies `analyzed_only` AND `peak_win_prob >= 85.0` (plus `win` or `draw`/`loss`) |
| `defense_bucket` | `"worse_all" \| "worse_saved" \| "worse_lost" \| null` | Implies `analyzed_only` AND `worst_win_prob <= 20.0` (plus `win`/`draw` or `loss`) |
| `time_trouble_only` | `bool \| null` | When `true`: implies `analyzed_only` AND `Game.time_class != "daily"` AND `GameAnalysisSummary.time_trouble_moves_count > 0` |

### Parity Guarantee (`SC-003`)
Passing any `GameDrilldownDescriptor` emitted by `GET /api/overview` to `GET /api/games` MUST return `response.total == descriptor.expected_count` across every slice, tied timestamp, 1-ply opponent-only game, and concurrent post-snapshot import.
