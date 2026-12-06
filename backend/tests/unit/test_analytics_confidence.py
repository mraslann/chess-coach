"""Unit tests for FR-012 game-count & move-count deterministic confidence bands."""

from __future__ import annotations

from app.analytics.confidence import (
    build_metric_comparison,
    evaluate_game_delta_confidence,
    evaluate_persistent_game_confidence,
    evaluate_tt_delta_confidence,
    evaluate_within_slice_tt_confidence,
)


def test_general_game_delta_confidence_boundaries() -> None:
    assert evaluate_game_delta_confidence(9, 100, "general") == "insufficient"
    assert evaluate_game_delta_confidence(100, 9, "general") == "insufficient"
    assert evaluate_game_delta_confidence(10, 10, "general") == "low"
    assert evaluate_game_delta_confidence(19, 80, "general") == "low"
    assert evaluate_game_delta_confidence(20, 80, "general") == "moderate"
    assert evaluate_game_delta_confidence(49, 100, "general") == "moderate"
    assert evaluate_game_delta_confidence(50, 50, "general") == "high"


def test_conversion_defense_confidence_boundaries() -> None:
    assert evaluate_game_delta_confidence(7, 25, "conversion_defense") == "insufficient"
    assert evaluate_game_delta_confidence(8, 25, "conversion_defense") == "low"
    assert evaluate_game_delta_confidence(19, 25, "conversion_defense") == "low"
    assert evaluate_game_delta_confidence(20, 49, "conversion_defense") == "moderate"
    assert evaluate_game_delta_confidence(50, 60, "conversion_defense") == "high"


def test_opening_family_delta_confidence_boundaries() -> None:
    assert evaluate_game_delta_confidence(5, 20, "opening") == "insufficient"
    assert evaluate_game_delta_confidence(6, 20, "opening") == "low"
    assert evaluate_game_delta_confidence(14, 20, "opening") == "low"
    assert evaluate_game_delta_confidence(15, 29, "opening") == "moderate"
    assert evaluate_game_delta_confidence(30, 30, "opening") == "high"


def test_persistent_pattern_game_confidence_boundaries() -> None:
    assert evaluate_persistent_game_confidence(11, "chronic_conversion") == "insufficient"
    assert evaluate_persistent_game_confidence(12, "chronic_conversion") == "low"
    assert evaluate_persistent_game_confidence(20, "chronic_conversion") == "moderate"
    assert evaluate_persistent_game_confidence(50, "chronic_conversion") == "high"

    assert evaluate_persistent_game_confidence(9, "chronic_opening") == "insufficient"
    assert evaluate_persistent_game_confidence(10, "chronic_opening") == "low"
    assert evaluate_persistent_game_confidence(19, "chronic_opening") == "low"
    assert evaluate_persistent_game_confidence(20, "chronic_opening") == "moderate"
    assert evaluate_persistent_game_confidence(50, "chronic_opening") == "high"


def test_move_count_within_slice_and_delta_tt_confidence() -> None:
    # Requires BOTH tt_moves >= 30 across >= 5 games AND normal_moves >= 30 across >= 5 games
    assert (
        evaluate_within_slice_tt_confidence(
            tt_moves=29, tt_games=6, normal_moves=200, normal_games=20
        )
        == "insufficient"
    )
    assert (
        evaluate_within_slice_tt_confidence(
            tt_moves=40, tt_games=4, normal_moves=200, normal_games=20
        )
        == "insufficient"
    )
    assert (
        evaluate_within_slice_tt_confidence(
            tt_moves=40, tt_games=5, normal_moves=29, normal_games=5
        )
        == "insufficient"
    )
    assert (
        evaluate_within_slice_tt_confidence(
            tt_moves=40, tt_games=5, normal_moves=200, normal_games=4
        )
        == "insufficient"
    )
    assert (
        evaluate_within_slice_tt_confidence(
            tt_moves=30, tt_games=5, normal_moves=200, normal_games=10
        )
        == "low"
    )
    assert (
        evaluate_within_slice_tt_confidence(
            tt_moves=50, tt_games=8, normal_moves=149, normal_games=10
        )
        == "moderate"
    )
    assert (
        evaluate_within_slice_tt_confidence(
            tt_moves=150, tt_games=15, normal_moves=500, normal_games=30
        )
        == "high"
    )

    # Recent vs Baseline TT delta requires >= 20 moves & >= 5 games in BOTH halves
    assert (
        evaluate_tt_delta_confidence(
            tt_moves_recent=19, tt_games_recent=5, tt_moves_baseline=80, tt_games_baseline=10
        )
        == "insufficient"
    )
    assert (
        evaluate_tt_delta_confidence(
            tt_moves_recent=25, tt_games_recent=4, tt_moves_baseline=80, tt_games_baseline=10
        )
        == "insufficient"
    )
    assert (
        evaluate_tt_delta_confidence(
            tt_moves_recent=20, tt_games_recent=5, tt_moves_baseline=80, tt_games_baseline=10
        )
        == "low"
    )
    assert (
        evaluate_tt_delta_confidence(
            tt_moves_recent=60, tt_games_recent=10, tt_moves_baseline=100, tt_games_baseline=20
        )
        == "moderate"
    )
    assert (
        evaluate_tt_delta_confidence(
            tt_moves_recent=160, tt_games_recent=15, tt_moves_baseline=200, tt_games_baseline=25
        )
        == "high"
    )


def test_build_metric_comparison_statuses() -> None:
    low_n = build_metric_comparison(
        overall=80.0,
        recent=85.0,
        baseline=75.0,
        sample_overall=15,
        sample_recent=5,
        sample_baseline=10,
        kind="general",
    )
    assert low_n["confidence"] == "insufficient"
    assert low_n["status"] == "insufficient_data"

    na = build_metric_comparison(
        overall=None,
        recent=None,
        baseline=None,
        sample_overall=0,
        sample_recent=0,
        sample_baseline=0,
        not_applicable=True,
    )
    assert na["status"] == "not_applicable"
    assert na["confidence"] == "insufficient"
