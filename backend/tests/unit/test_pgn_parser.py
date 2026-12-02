"""Deterministic SC-005 unit tests for PGN/FEN/clock/termination/ECO parsing (T015)."""

from __future__ import annotations

from datetime import UTC, datetime

import chess
import pytest

from app.ingestion.pgn_parser import (
    parse_chesscom_game,
    parse_clock_comment,
    parse_increment_seconds,
)
from tests.fixtures.chesscom_payloads import (
    TEST_USERNAME,
    make_blitz_increment_loss,
    make_bullet_clock_jitter_game,
    make_custom_initial_fen_game,
    make_daily_game_with_multiday_clocks,
    make_malformed_pgn_game,
    make_missing_pgn_game,
    make_rapid_win_with_clocks,
    make_unknown_termination_game,
    make_unmatched_username_game,
    make_unrated_clockless_game,
    make_variant_game,
    make_zero_move_game,
)


def test_parse_rapid_win_clocks_eco_and_loser_termination() -> None:
    raw = make_rapid_win_with_clocks()
    outcome = parse_chesscom_game(raw, normalized_username=TEST_USERNAME)

    assert outcome.status == "ok"
    game = outcome.game
    assert game is not None
    assert game.external_game_id == "uuid-rapid-win-001"
    assert game.player_color == "white"
    assert game.player_result == "win"
    assert game.termination == "resigned"  # derived from losing black side
    assert game.time_class == "rapid"
    assert game.time_control == "600"
    assert game.rated is True
    assert game.initial_fen is None
    assert game.eco_code == "C50"
    assert game.opening_name == "Italian Game Giuoco Piano"
    assert game.ply_count == 6
    assert len(game.plies) == 6

    # Ply 1 & 2 MUST have time_spent_sec = None
    assert game.plies[0].ply_number == 1
    assert game.plies[0].side_to_move == "white"
    assert game.plies[0].san == "e4"
    assert game.plies[0].uci == "e2e4"
    assert game.plies[0].clock_remaining_sec == 598.5
    assert game.plies[0].time_spent_sec is None

    assert game.plies[1].ply_number == 2
    assert game.plies[1].side_to_move == "black"
    assert game.plies[1].clock_remaining_sec == 597.0
    assert game.plies[1].time_spent_sec is None

    # Ply 3 (White): 598.5 + 0 - 593.5 = 5.0
    assert game.plies[2].clock_remaining_sec == 593.5
    assert game.plies[2].time_spent_sec == 5.0

    # Ply 4 (Black): 597.0 + 0 - 590.2 = 6.8
    assert game.plies[3].clock_remaining_sec == 590.2
    assert game.plies[3].time_spent_sec == 6.8

    # Ply 5 (White): 593.5 + 0 - 589.0 = 4.5
    assert game.plies[4].time_spent_sec == 4.5
    # Ply 6 (Black): 590.2 + 0 - 585.2 = 5.0
    assert game.plies[5].time_spent_sec == 5.0


def test_parse_blitz_increment_loss_as_black() -> None:
    raw = make_blitz_increment_loss()
    outcome = parse_chesscom_game(raw, normalized_username=TEST_USERNAME)

    assert outcome.status == "ok"
    game = outcome.game
    assert game is not None
    assert game.player_color == "black"
    assert game.player_result == "loss"
    assert game.termination == "timeout"
    assert game.eco_code == "B90"
    assert game.opening_name == "Sicilian Defense Najdorf Variation"

    # Increment is +2s:
    # Ply 1 (W): 180.0 -> None
    # Ply 2 (B): 179.0 -> None
    # Ply 3 (W): 180.0 + 2.0 - 178.5 = 3.5
    # Ply 4 (B): 179.0 + 2.0 - 175.5 = 5.5
    assert game.plies[0].time_spent_sec is None
    assert game.plies[1].time_spent_sec is None
    assert game.plies[2].time_spent_sec == 3.5
    assert game.plies[3].time_spent_sec == 5.5


def test_parse_bullet_clock_jitter_clamping_rules() -> None:
    raw = make_bullet_clock_jitter_game()
    outcome = parse_chesscom_game(raw, normalized_username=TEST_USERNAME)

    assert outcome.status == "ok"
    game = outcome.game
    assert game is not None
    assert game.player_result == "win"
    assert game.termination == "checkmated"

    # Ply 1 & 2: None
    assert game.plies[0].time_spent_sec is None
    assert game.plies[1].time_spent_sec is None
    # Ply 3: raw_delta = 59.0 - 59.5 = -0.5 -> clamped to 0.0
    assert game.plies[2].time_spent_sec == 0.0
    # Ply 4: raw_delta = 58.0 - 60.5 = -2.5 (< -1.0) -> None
    assert game.plies[3].time_spent_sec is None
    # Ply 5: raw_delta = 59.5 - 57.5 = 2.0
    assert game.plies[4].time_spent_sec == 2.0


def test_parse_daily_multiday_clocks_time_spent_always_none() -> None:
    raw = make_daily_game_with_multiday_clocks()
    outcome = parse_chesscom_game(raw, normalized_username=TEST_USERNAME)

    assert outcome.status == "ok"
    game = outcome.game
    assert game is not None
    assert game.time_class == "daily"
    assert game.player_result == "draw"
    assert game.termination == "agreed"
    assert game.opening_name == "Queen's Pawn Game"

    assert game.plies[0].clock_remaining_sec == 71 * 3600 + 59 * 60 + 59
    assert game.plies[1].clock_remaining_sec == 70 * 3600 + 30 * 60
    assert all(ply.time_spent_sec is None for ply in game.plies)


def test_parse_unrated_clockless_url_and_enddate_fallbacks() -> None:
    raw = make_unrated_clockless_game()
    outcome = parse_chesscom_game(raw, normalized_username=TEST_USERNAME)

    assert outcome.status == "ok"
    game = outcome.game
    assert game is not None
    assert game.external_game_id == "https://www.chess.com/game/live/100005"
    assert game.rated is False
    assert game.player_color == "black"
    assert game.player_result == "win"
    assert game.termination == "abandoned"
    assert game.played_at == datetime(2025, 11, 20, 18, 5, 10, tzinfo=UTC)
    assert all(ply.clock_remaining_sec is None for ply in game.plies)
    assert all(ply.time_spent_sec is None for ply in game.plies)


def test_parse_custom_initial_fen_and_standard_fen_normalization() -> None:
    raw = make_custom_initial_fen_game()
    outcome = parse_chesscom_game(raw, normalized_username=TEST_USERNAME)

    assert outcome.status == "ok"
    game = outcome.game
    assert game is not None
    assert game.initial_fen == "rnbqkbnr/pppp1ppp/8/4p3/4PP2/8/PPPP2PP/RNBQKBNR b KQkq - 0 2"
    assert game.ply_count == 2
    assert game.plies[0].side_to_move == "black"
    assert game.plies[0].san == "exf4"
    assert game.plies[0].uci == "e5f4"
    assert game.plies[1].side_to_move == "white"
    assert game.plies[1].san == "Nf3"

    # Standard starting FEN in initial_setup MUST normalize to None
    std_game = make_rapid_win_with_clocks()
    std_game["initial_setup"] = chess.STARTING_FEN
    std_outcome = parse_chesscom_game(std_game, normalized_username=TEST_USERNAME)
    assert std_outcome.status == "ok"
    assert std_outcome.game is not None
    assert std_outcome.game.initial_fen is None


@pytest.mark.parametrize("variant", ["chess960", "bughouse", "crazyhouse", "kingofthehill"])
def test_non_standard_variants_skipped_cleanly(variant: str) -> None:
    outcome = parse_chesscom_game(
        make_variant_game(rules=variant),
        normalized_username=TEST_USERNAME,
    )
    assert outcome.status == "skipped_variant"
    assert outcome.game is None


@pytest.mark.parametrize(
    "draw_code",
    ["agreed", "stalemate", "repetition", "insufficient", "50move", "timevsinsufficient"],
)
def test_all_draw_terminations_mapped(draw_code: str) -> None:
    raw = make_daily_game_with_multiday_clocks()
    raw["white"]["result"] = draw_code
    raw["black"]["result"] = draw_code
    outcome = parse_chesscom_game(raw, normalized_username=TEST_USERNAME)
    assert outcome.status == "ok"
    assert outcome.game is not None
    assert outcome.game.player_result == "draw"
    assert outcome.game.termination == draw_code


def test_unknown_future_result_codes_fallback_safely() -> None:
    raw = make_unknown_termination_game()
    outcome = parse_chesscom_game(raw, normalized_username=TEST_USERNAME)

    assert outcome.status == "ok"
    game = outcome.game
    assert game is not None
    assert game.player_result == "win"
    assert game.termination == "unknown"
    assert game.played_at == datetime(2025, 11, 15, 12, 0, 0, tzinfo=UTC)


def test_zero_move_game_stores_zero_plies() -> None:
    outcome = parse_chesscom_game(make_zero_move_game(), normalized_username=TEST_USERNAME)
    assert outcome.status == "ok"
    assert outcome.game is not None
    assert outcome.game.ply_count == 0
    assert outcome.game.plies == []


def test_unmatched_username_malformed_and_missing_pgn_isolated() -> None:
    unmatched = parse_chesscom_game(
        make_unmatched_username_game(),
        normalized_username=TEST_USERNAME,
    )
    assert unmatched.status == "failed"

    malformed = parse_chesscom_game(
        make_malformed_pgn_game(),
        normalized_username=TEST_USERNAME,
    )
    assert malformed.status == "failed"

    missing = parse_chesscom_game(
        make_missing_pgn_game(),
        normalized_username=TEST_USERNAME,
    )
    assert missing.status == "failed"


def test_helper_parsers() -> None:
    assert parse_increment_seconds("180+2") == 2.0
    assert parse_increment_seconds("600") == 0.0
    assert parse_increment_seconds("1/86400") == 0.0
    assert parse_clock_comment("[%clk 0:02:58.4]") == 178.4
    assert parse_clock_comment("[%clk 71:59:59]") == 259199.0
    assert parse_clock_comment("no clock here") is None


def test_ieee754_exact_minus_one_second_clock_boundary() -> None:
    """10.1 - 11.1 has IEEE 754 drift (-1.0000000000000009) and must clamp to 0.0; -1.1 -> None."""
    pgn = (
        '[Event "Live Chess"]\n'
        '[White "AlicePlayer"]\n'
        '[Black "FloatFoe"]\n'
        '[Result "1-0"]\n'
        '[TimeControl "60"]\n\n'
        # Ply 1 (W): 10.1 -> None
        # Ply 2 (B): 10.1 -> None
        # Ply 3 (W): 11.1 -> 10.1 - 11.1 = -1.0 exactly -> 0.0
        # Ply 4 (B): 11.2 -> 10.1 - 11.2 = -1.1 (< -1.0) -> None
        "1. e4 {[%clk 0:00:10.1]} 1... e5 {[%clk 0:00:10.1]} "
        "2. Nf3 {[%clk 0:00:11.1]} 2... Nc6 {[%clk 0:00:11.2]} 1-0"
    )
    raw = {
        "uuid": "uuid-ieee754-boundary",
        "url": "https://www.chess.com/game/live/200101",
        "pgn": pgn,
        "time_control": "60",
        "end_time": 1764400100,
        "rated": True,
        "time_class": "bullet",
        "rules": "chess",
        "white": {"username": "AlicePlayer", "rating": 1500, "result": "win"},
        "black": {"username": "FloatFoe", "rating": 1500, "result": "resigned"},
    }
    outcome = parse_chesscom_game(raw, normalized_username=TEST_USERNAME)
    assert outcome.status == "ok"
    assert outcome.game is not None
    assert outcome.game.plies[0].time_spent_sec is None
    assert outcome.game.plies[1].time_spent_sec is None
    assert outcome.game.plies[2].time_spent_sec == 0.0
    assert outcome.game.plies[3].time_spent_sec is None


def test_custom_initial_setup_without_pgn_fen_header() -> None:
    custom_fen = "rnbqkbnr/pppp1ppp/8/4p3/4PP2/8/PPPP2PP/RNBQKBNR b KQkq - 0 2"
    pgn = (
        '[Event "Thematic No FEN Header"]\n'
        '[White "AlicePlayer"]\n'
        '[Black "GambitFoe"]\n'
        '[Result "1-0"]\n\n'
        "2... exf4 3. Nf3 1-0"
    )
    raw = {
        "uuid": "uuid-initial-setup-only",
        "url": "https://www.chess.com/game/live/200102",
        "pgn": pgn,
        "initial_setup": custom_fen,
        "time_control": "300",
        "end_time": 1764400200,
        "rated": True,
        "time_class": "blitz",
        "rules": "chess",
        "white": {"username": "AlicePlayer", "rating": 1550, "result": "win"},
        "black": {"username": "GambitFoe", "rating": 1540, "result": "resigned"},
    }
    outcome = parse_chesscom_game(raw, normalized_username=TEST_USERNAME)
    assert outcome.status == "ok"
    assert outcome.game is not None
    assert outcome.game.initial_fen == custom_fen
    assert [p.san for p in outcome.game.plies] == ["exf4", "Nf3"]
    assert outcome.game.plies[0].side_to_move == "black"
    assert outcome.game.plies[1].side_to_move == "white"


def test_pgn_column_length_truncation_for_eco_opening_and_time_control() -> None:
    long_eco = "C50-EXTENDED-CUSTOM-ECO-CODE"
    long_opening = "Sicilian Defense " + ("Najdorf Variation " * 20)
    long_tc = "600+" + ("1" * 80)
    pgn = (
        '[Event "Long Headers"]\n'
        '[White "AlicePlayer"]\n'
        '[Black "HeaderFoe"]\n'
        '[Result "1-0"]\n'
        f'[ECO "{long_eco}"]\n'
        f'[Opening "{long_opening}"]\n\n'
        "1. e4 c5 1-0"
    )
    raw = {
        "uuid": "uuid-long-headers",
        "url": "https://www.chess.com/game/live/200103",
        "pgn": pgn,
        "time_control": long_tc,
        "end_time": 1764400300,
        "rated": True,
        "time_class": "rapid",
        "rules": "chess",
        "white": {"username": "AlicePlayer", "rating": 1500, "result": "win"},
        "black": {"username": "HeaderFoe", "rating": 1500, "result": "resigned"},
    }
    outcome = parse_chesscom_game(raw, normalized_username=TEST_USERNAME)
    assert outcome.status == "ok"
    assert outcome.game is not None
    assert outcome.game.eco_code is not None and len(outcome.game.eco_code) == 16
    assert outcome.game.opening_name is not None and len(outcome.game.opening_name) == 255
    assert len(outcome.game.time_control) == 64


def test_bare_ellipsis_black_movetext_accepted() -> None:
    pgn = (
        '[Event "Bare Ellipsis"]\n'
        '[White "AlicePlayer"]\n'
        '[Black "EllipsisFoe"]\n'
        '[Result "1-0"]\n\n'
        "1. e4 ...e5 2. Nf3 ... Nc6 1-0"
    )
    raw = {
        "uuid": "uuid-bare-ellipsis",
        "url": "https://www.chess.com/game/live/200104",
        "pgn": pgn,
        "time_control": "300",
        "end_time": 1764400400,
        "rated": True,
        "time_class": "blitz",
        "rules": "chess",
        "white": {"username": "AlicePlayer", "rating": 1500, "result": "win"},
        "black": {"username": "EllipsisFoe", "rating": 1500, "result": "resigned"},
    }
    outcome = parse_chesscom_game(raw, normalized_username=TEST_USERNAME)
    assert outcome.status == "ok"
    assert outcome.game is not None
    assert [p.san for p in outcome.game.plies] == ["e4", "e5", "Nf3", "Nc6"]
