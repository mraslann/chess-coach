"""Golden Chess.com PubAPI fixtures covering every SC-005 deterministic case."""

from __future__ import annotations

from typing import Any

TEST_USERNAME = "aliceplayer"
TEST_DISPLAY_USERNAME = "AlicePlayer"


def make_profile_payload(
    username: str = TEST_DISPLAY_USERNAME,
    url: str | None = None,
) -> dict[str, Any]:
    return {
        "player_id": 424242,
        "username": username.lower(),
        "url": url or f"https://www.chess.com/member/{username}",
        "status": "premium",
    }


def make_rapid_win_with_clocks(
    *,
    uuid: str = "uuid-rapid-win-001",
    url: str = "https://www.chess.com/game/live/100001",
    end_time: int = 1764600000,  # 2025-12-01T14:40:00Z
    opponent: str = "BobRival",
) -> dict[str, Any]:
    pgn = (
        '[Event "Live Chess"]\n'
        '[Site "Chess.com"]\n'
        '[Date "2025.12.01"]\n'
        '[White "AlicePlayer"]\n'
        f'[Black "{opponent}"]\n'
        '[Result "1-0"]\n'
        '[ECO "C50"]\n'
        '[ECOUrl "https://www.chess.com/openings/Italian-Game-Giuoco-Piano-4.c3-Nf6"]\n'
        '[TimeControl "600"]\n'
        '[UTCDate "2025.12.01"]\n'
        '[UTCTime "14:30:00"]\n'
        '[EndDate "2025.12.01"]\n'
        '[EndTime "14:40:00"]\n\n'
        "1. e4 {[%clk 0:09:58.5]} 1... e5 {[%clk 0:09:57.0]} "
        "2. Nf3 {[%clk 0:09:53.5]} 2... Nc6 {[%clk 0:09:50.2]} "
        "3. Bc4 {[%clk 0:09:49.0]} 3... Bc5 {[%clk 0:09:45.2]} 1-0"
    )
    return {
        "uuid": uuid,
        "url": url,
        "pgn": pgn,
        "time_control": "600",
        "end_time": end_time,
        "rated": True,
        "time_class": "rapid",
        "rules": "chess",
        "eco": "https://www.chess.com/openings/Italian-Game-Giuoco-Piano-4.c3-Nf6",
        "white": {"username": "AlicePlayer", "rating": 1540, "result": "win"},
        "black": {"username": opponent, "rating": 1522, "result": "resigned"},
    }


def make_blitz_increment_loss(
    *,
    uuid: str = "uuid-blitz-inc-002",
    url: str = "https://www.chess.com/game/live/100002",
    end_time: int = 1764500000,
) -> dict[str, Any]:
    """Player is Black in a 180+2 blitz game and loses on timeout."""
    pgn = (
        '[Event "Live Chess"]\n'
        '[White "StrongOpponent"]\n'
        '[Black "AlicePlayer"]\n'
        '[Result "1-0"]\n'
        '[ECO "B90"]\n'
        '[ECOUrl "https://www.chess.com/openings/Sicilian-Defense-Najdorf-Variation-6.Bg5-e6"]\n'
        '[TimeControl "180+2"]\n\n'
        "1. e4 {[%clk 0:03:00.0]} 1... c5 {[%clk 0:02:59.0]} "
        "2. Nf3 {[%clk 0:02:58.5]} 2... d6 {[%clk 0:02:55.5]} 1-0"
    )
    return {
        "uuid": uuid,
        "url": url,
        "pgn": pgn,
        "time_control": "180+2",
        "end_time": end_time,
        "rated": True,
        "time_class": "blitz",
        "rules": "chess",
        "white": {"username": "StrongOpponent", "rating": 1680, "result": "win"},
        "black": {"username": "AlicePlayer", "rating": 1532, "result": "timeout"},
    }


def make_bullet_clock_jitter_game() -> dict[str, Any]:
    """Bullet game (60+0) triggering both [-1.0, 0) clamp to 0.0 and < -1.0 -> None."""
    pgn = (
        '[Event "Live Chess"]\n'
        '[White "AlicePlayer"]\n'
        '[Black "FastFoe"]\n'
        '[Result "1-0"]\n'
        '[ECO "C00"]\n'
        '[TimeControl "60"]\n\n'
        # Ply 1 (W): 59.0 -> None
        # Ply 2 (B): 58.0 -> None
        # Ply 3 (W): 59.5 -> raw_delta = 59.0 + 0 - 59.5 = -0.5 -> clamped to 0.0
        # Ply 4 (B): 60.5 -> raw_delta = 58.0 + 0 - 60.5 = -2.5 -> None (< -1.0)
        # Ply 5 (W): 57.5 -> raw_delta = 59.5 + 0 - 57.5 = 2.0
        "1. e4 {[%clk 0:00:59.0]} 1... e6 {[%clk 0:00:58.0]} "
        "2. d4 {[%clk 0:00:59.5]} 2... d5 {[%clk 0:01:00.5]} "
        "3. Nc3 {[%clk 0:00:57.5]} 1-0"
    )
    return {
        "uuid": "uuid-bullet-jitter-003",
        "url": "https://www.chess.com/game/live/100003",
        "pgn": pgn,
        "time_control": "60",
        "end_time": 1764400000,
        "rated": True,
        "time_class": "bullet",
        "rules": "chess",
        "white": {"username": "AlicePlayer", "rating": 1490, "result": "win"},
        "black": {"username": "FastFoe", "rating": 1485, "result": "checkmated"},
    }


def make_daily_game_with_multiday_clocks() -> dict[str, Any]:
    """Daily correspondence game with >24h clocks where time_spent_sec MUST always be None."""
    pgn = (
        '[Event "Daily Chess"]\n'
        '[White "AlicePlayer"]\n'
        '[Black "DailyFriend"]\n'
        '[Result "1/2-1/2"]\n'
        '[ECO "D02"]\n'
        '[Opening "Queen\'s Pawn Game"]\n'
        '[TimeControl "1/259200"]\n\n'
        "1. d4 {[%clk 71:59:59]} 1... d5 {[%clk 70:30:00]} "
        "2. Nf3 {[%clk 68:15:30]} 2... Nf6 {[%clk 65:00:00]} 1/2-1/2"
    )
    return {
        "uuid": "uuid-daily-004",
        "url": "https://www.chess.com/game/daily/200004",
        "pgn": pgn,
        "time_control": "1/259200",
        "end_time": 1764300000,
        "rated": True,
        "time_class": "daily",
        "rules": "chess",
        "white": {"username": "AlicePlayer", "rating": 1610, "result": "agreed"},
        "black": {"username": "DailyFriend", "rating": 1605, "result": "agreed"},
    }


def make_unrated_clockless_game() -> dict[str, Any]:
    """Unrated standard chess game with no [%clk] comments and no uuid (URL fallback)."""
    pgn = (
        '[Event "Casual Match"]\n'
        '[White "CoachBot"]\n'
        '[Black "AlicePlayer"]\n'
        '[Result "0-1"]\n'
        '[ECO "C20"]\n'
        '[EndDate "2025.11.20"]\n'
        '[EndTime "18:05:10"]\n\n'
        "1. e4 e5 2. Qh5 Nc6 3. Bc4 g6 0-1"
    )
    return {
        # Intentionally omit uuid and end_time to exercise URL & PGN EndDate/EndTime fallbacks
        "url": "https://www.chess.com/game/live/100005",
        "pgn": pgn,
        "time_control": "600",
        "rated": False,
        "time_class": "rapid",
        "rules": "chess",
        "white": {"username": "CoachBot", "rating": 1200, "result": "abandoned"},
        "black": {"username": "AlicePlayer", "rating": 1545, "result": "win"},
    }


def make_custom_initial_fen_game() -> dict[str, Any]:
    """Standard rules=='chess' thematic game starting from a custom FEN."""
    # Position after 1. e4 e5 2. f4 (Black to move)
    custom_fen = "rnbqkbnr/pppp1ppp/8/4p3/4PP2/8/PPPP2PP/RNBQKBNR b KQkq - 0 2"
    pgn = (
        '[Event "Thematic King\'s Gambit"]\n'
        '[White "AlicePlayer"]\n'
        '[Black "GambitFoe"]\n'
        '[Result "1-0"]\n'
        '[SetUp "1"]\n'
        f'[FEN "{custom_fen}"]\n'
        '[ECO "C33"]\n'
        '[TimeControl "300"]\n\n'
        "2... exf4 {[%clk 0:04:58]} 3. Nf3 {[%clk 0:04:55]} 1-0"
    )
    return {
        "uuid": "uuid-custom-fen-006",
        "url": "https://www.chess.com/game/live/100006",
        "pgn": pgn,
        "initial_setup": custom_fen,
        "time_control": "300",
        "end_time": 1764200000,
        "rated": True,
        "time_class": "blitz",
        "rules": "chess",
        "white": {"username": "AlicePlayer", "rating": 1550, "result": "win"},
        "black": {"username": "GambitFoe", "rating": 1540, "result": "resigned"},
    }


def make_variant_game(rules: str = "chess960", uuid: str = "uuid-variant-007") -> dict[str, Any]:
    return {
        "uuid": uuid,
        "url": f"https://www.chess.com/game/live/{uuid}",
        "pgn": '[Event "Chess960"]\n[Result "1-0"]\n\n1. e4 e5 1-0',
        "time_control": "180",
        "end_time": 1764100000,
        "rated": True,
        "time_class": "blitz",
        "rules": rules,
        "white": {"username": "AlicePlayer", "rating": 1400, "result": "win"},
        "black": {"username": "VariantFoe", "rating": 1400, "result": "resigned"},
    }


def make_unknown_termination_game() -> dict[str, Any]:
    """Future/unknown Chess.com result codes safely falling back to PGN Result + 'unknown'."""
    pgn = (
        '[Event "Live Chess"]\n'
        '[White "AlicePlayer"]\n'
        '[Black "FutureOpponent"]\n'
        '[Result "1-0"]\n'
        '[UTCDate "2025.11.15"]\n'
        '[UTCTime "12:00:00"]\n\n'
        "1. e4 e5 1-0"
    )
    return {
        "uuid": "uuid-unknown-term-008",
        "url": "https://www.chess.com/game/live/100008",
        "pgn": pgn,
        "time_control": "600",
        "rated": True,
        "time_class": "rapid",
        "rules": "chess",
        "white": {"username": "AlicePlayer", "rating": 1540, "result": "future_win_flag"},
        "black": {"username": "FutureOpponent", "rating": 1530, "result": "future_forfeit_flag"},
    }


def make_zero_move_game() -> dict[str, Any]:
    pgn = (
        '[Event "Live Chess"]\n'
        '[White "AlicePlayer"]\n'
        '[Black "NoMoveFoe"]\n'
        '[Result "1/2-1/2"]\n\n'
        "1/2-1/2"
    )
    return {
        "uuid": "uuid-zero-move-009",
        "url": "https://www.chess.com/game/live/100009",
        "pgn": pgn,
        "time_control": "300",
        "end_time": 1764050000,
        "rated": False,
        "time_class": "blitz",
        "rules": "chess",
        "white": {"username": "AlicePlayer", "rating": 1540, "result": "agreed"},
        "black": {"username": "NoMoveFoe", "rating": 1540, "result": "agreed"},
    }


def make_unmatched_username_game() -> dict[str, Any]:
    return {
        "uuid": "uuid-unmatched-010",
        "url": "https://www.chess.com/game/live/100010",
        "pgn": '[Event "Live Chess"]\n[Result "1-0"]\n\n1. e4 e5 1-0',
        "time_control": "600",
        "end_time": 1764000000,
        "rated": True,
        "time_class": "rapid",
        "rules": "chess",
        "white": {"username": "SomeoneElseA", "rating": 1500, "result": "win"},
        "black": {"username": "SomeoneElseB", "rating": 1500, "result": "resigned"},
    }


def make_malformed_pgn_game(uuid: str = "uuid-malformed-011") -> dict[str, Any]:
    return {
        "uuid": uuid,
        "url": f"https://www.chess.com/game/live/{uuid}",
        "pgn": '[Event "Live Chess"]\n[Result "1-0"]\n\n1. Zz9 illegalmove !!!',
        "time_control": "600",
        "end_time": 1763950000,
        "rated": True,
        "time_class": "rapid",
        "rules": "chess",
        "white": {"username": "AlicePlayer", "rating": 1540, "result": "win"},
        "black": {"username": "BadPgnFoe", "rating": 1510, "result": "resigned"},
    }


def make_missing_pgn_game(uuid: str = "uuid-missing-pgn-012") -> dict[str, Any]:
    return {
        "uuid": uuid,
        "url": f"https://www.chess.com/game/live/{uuid}",
        "time_control": "600",
        "end_time": 1763900000,
        "rated": True,
        "time_class": "rapid",
        "rules": "chess",
        "white": {"username": "AlicePlayer", "rating": 1540, "result": "win"},
        "black": {"username": "NoPgnFoe", "rating": 1510, "result": "resigned"},
    }
