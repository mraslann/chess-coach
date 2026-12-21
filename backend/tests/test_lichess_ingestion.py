"""Unit tests for Lichess public API adapter & deterministic NDJSON parser (Spec 012)."""

from __future__ import annotations

import json

import httpx
import pytest

from app.config import Settings
from app.ingestion.chesscom import InvalidUsernameError, PlayerNotFoundError, UpstreamServiceError
from app.ingestion.lichess import LichessAdapter, normalize_lichess_username
from app.ingestion.lichess_parser import parse_lichess_game


def _lichess_settings() -> Settings:
    return Settings(
        chesscom_user_agent="ChessCoach/0.1 (contact: test@chesscoach.local)",
        lichess_api_base_url="https://lichess.org",
        lichess_min_request_interval_sec=0.0,
        lichess_max_retries=1,
    )


def test_normalize_lichess_username_validation() -> None:
    assert normalize_lichess_username("DrNykterstein") == "drnykterstein"
    with pytest.raises(InvalidUsernameError):
        normalize_lichess_username("a")
    with pytest.raises(InvalidUsernameError):
        normalize_lichess_username("bad/user?x=1")


@pytest.mark.asyncio
async def test_lichess_adapter_validate_stream_and_block_cross_origin_redirect() -> None:
    ndjson_line = json.dumps(
        {
            "id": "abcd1234",
            "rated": True,
            "variant": "standard",
            "speed": "classical",
            "status": "resign",
            "winner": "white",
            "createdAt": 1734000000000,
            "lastMoveAt": 1734000300000,
            "clock": {"initial": 900, "increment": 10},
            "opening": {"eco": "C50", "name": "Italian Game"},
            "players": {
                "white": {"user": {"name": "AliceLichess", "id": "alicelichess"}, "rating": 1820},
                "black": {"user": {"name": "BobOpp", "id": "bobopp"}, "rating": 1795},
            },
            "pgn": (
                '[Event "Rated Classical game"]\n'
                '[White "AliceLichess"]\n[Black "BobOpp"]\n[Result "1-0"]\n\n'
                "1. e4 {[%clk 0:15:00]} 1... e5 {[%clk 0:15:00]} "
                "2. Nf3 {[%clk 0:14:55]} 2... Nc6 {[%clk 0:14:52]} 1-0\n"
            ),
        }
    )

    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        if request.url.path == "/api/user/alicelichess":
            return httpx.Response(
                200,
                json={"id": "alicelichess", "username": "AliceLichess", "url": "https://lichess.org/@/AliceLichess"},
            )
        if request.url.path == "/api/user/missingplayer":
            return httpx.Response(404)
        if request.url.path == "/api/user/redirectevil":
            return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest"})
        if request.url.path == "/api/games/user/alicelichess":
            return httpx.Response(200, text=ndjson_line + "\n")
        return httpx.Response(404)

    adapter = LichessAdapter(_lichess_settings(), transport=httpx.MockTransport(handler))
    async with adapter:
        profile = await adapter.validate_player("AliceLichess")
        assert profile.platform == "lichess"
        assert profile.display_username == "AliceLichess"
        assert profile.profile_url == "https://lichess.org/@/AliceLichess"

        with pytest.raises(PlayerNotFoundError):
            await adapter.validate_player("missingplayer")

        with pytest.raises(UpstreamServiceError, match="unsafe or excessive redirect"):
            await adapter.validate_player("redirectevil")

        raw_games = await adapter.fetch_games_ndjson(
            "alicelichess", since_ms=1733999000000, max_games=50
        )
        assert len(raw_games) == 1
        assert "since=1733999000000" in seen_urls[-1]
        assert "max=50" in seen_urls[-1]

    outcome = parse_lichess_game(raw_games[0], normalized_username="alicelichess")
    assert outcome.status == "ok" and outcome.game is not None
    g = outcome.game
    assert g.platform == "lichess"
    assert g.time_class == "rapid"  # classical maps cleanly to rapid
    assert g.time_control == "900+10"
    assert g.player_color == "white"
    assert g.player_result == "win"
    assert g.external_url == "https://lichess.org/abcd1234"
    assert g.ply_count == 4
    assert g.plies[0].clock_remaining_sec == 900.0


def test_parse_lichess_skips_variants_and_aborted_games() -> None:
    chess960 = {"id": "v1", "variant": "chess960", "status": "mate"}
    assert parse_lichess_game(chess960, normalized_username="alice").status == "skipped_variant"

    aborted = {"id": "a1", "variant": "standard", "status": "aborted"}
    assert parse_lichess_game(aborted, normalized_username="alice").status == "skipped_variant"
