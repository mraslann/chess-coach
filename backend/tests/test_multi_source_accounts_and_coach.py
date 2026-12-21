"""Tests for multi-platform accounts (Chess.com + Lichess), sync, unlink & Coach scoping."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.coaching.tools import ToolExecutionContext, tool_get_game_context
from app.config import Settings
from app.engine.interactive_evaluator import InteractivePositionEvaluator
from app.ingestion.base import ArchiveFetchResult, ArchiveInfo, PlayerProfile
from app.ingestion.lichess import LichessAdapter
from app.main import create_app
from app.models import Base, Game


class _StubChessComAdapter:
    async def __aenter__(self) -> _StubChessComAdapter:
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        return None

    async def validate_player(self, username: str) -> PlayerProfile:
        low = username.strip().lower()
        return PlayerProfile(
            platform="chesscom",
            normalized_username=low,
            display_username=username.strip(),
            profile_url=f"https://www.chess.com/member/{low}",
        )

    async def list_archives(self, normalized_username: str) -> list[ArchiveInfo]:
        return []

    async def fetch_archive(
        self,
        archive_url: str,
        *,
        etag: str | None = None,
        last_modified: str | None = None,
    ) -> ArchiveFetchResult:
        return ArchiveFetchResult(
            archive_url=archive_url,
            not_modified=True,
            etag=etag,
            last_modified=last_modified,
            raw_games=[],
        )


def _wait_for_sync_idle(
    client: TestClient, account_id: int, timeout: float = 5.0
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        accounts = client.get("/api/accounts").json()["accounts"]
        match = next((a for a in accounts if a["id"] == account_id), None)
        if match is not None and not match["active_sync"] and match["latest_sync_run"] is not None:
            return match
        time.sleep(0.05)
    raise AssertionError("Timed out waiting for sync run to finish")


def test_chesscom_and_lichess_side_by_side_sync_and_coach_access(tmp_path: Path) -> None:
    db_path = tmp_path / "multi_source.sqlite3"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    lichess_game_json = json.dumps(
        {
            "id": "lich0001",
            "rated": True,
            "variant": "standard",
            "speed": "blitz",
            "status": "mate",
            "winner": "white",
            "createdAt": 1734000000000,
            "lastMoveAt": 1734000240000,
            "clock": {"initial": 300, "increment": 3},
            "opening": {"eco": "C50", "name": "Italian Game"},
            "players": {
                "white": {"user": {"name": "AliceLichess", "id": "alicelichess"}, "rating": 1910},
                "black": {"user": {"name": "OppOne", "id": "oppone"}, "rating": 1890},
            },
            "pgn": (
                '[White "AliceLichess"]\n[Black "OppOne"]\n[Result "1-0"]\n\n'
                "1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7# 1-0\n"
            ),
        }
    )

    seen_since_params: list[str | None] = []

    def lichess_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/user/alicelichess":
            return httpx.Response(
                200,
                json={
                    "id": "alicelichess",
                    "username": "AliceLichess",
                    "url": "https://lichess.org/@/AliceLichess",
                },
            )
        if request.url.path == "/api/games/user/alicelichess":
            seen_since_params.append(request.url.params.get("since"))
            if request.url.params.get("since"):
                return httpx.Response(200, text="")
            return httpx.Response(200, text=lichess_game_json + "\n")
        return httpx.Response(404)

    settings = Settings(
        auth_mode="local",
        chesscom_user_agent="ChessCoach/0.1 (contact: test@chesscoach.local)",
        lichess_api_base_url="https://lichess.org",
        lichess_min_request_interval_sec=0.0,
        lichess_max_retries=1,
    )
    app = create_app(
        settings=settings,
        session_factory=sf,
        adapter_factory=_StubChessComAdapter,
        lichess_adapter_factory=lambda: LichessAdapter(
            settings, transport=httpx.MockTransport(lichess_handler)
        ),
    )

    with TestClient(app) as client:
        # 1. Connect Chess.com first (so Chess.com is the primary account by ID)
        cc_resp = client.post("/api/accounts/chesscom", json={"username": "AliceCC"})
        assert cc_resp.status_code == 201
        cc_id = cc_resp.json()["id"]

        # 2. Connect Lichess alongside Chess.com
        li_resp = client.post("/api/accounts/lichess", json={"username": "AliceLichess"})
        assert li_resp.status_code == 201
        li_id = li_resp.json()["id"]

        # Duplicate platform link is rejected cleanly (400 or 409)
        dup_li = client.post("/api/accounts/lichess", json={"username": "OtherLichess"})
        assert dup_li.status_code in (400, 409)

        # Both accounts appear in GET /api/accounts
        accounts = client.get("/api/accounts").json()["accounts"]
        assert {a["platform"] for a in accounts} == {"chesscom", "lichess"}

        # 3. Wait for initial Lichess sync triggered on connect -> imports game
        li_after_1 = _wait_for_sync_idle(client, li_id)
        assert li_after_1["games_count"] == 1
        assert li_after_1["latest_sync_run"]["games_imported"] == 1
        assert seen_since_params[0] is None

        # 4. Trigger second incremental Lichess sync -> passes `since` watermark
        sync2 = client.post(f"/api/accounts/{li_id}/sync", json={"mode": "incremental"})
        assert sync2.status_code in (200, 202)
        _wait_for_sync_idle(client, li_id)
        assert seen_since_params[-1] is not None
        assert int(seen_since_params[-1]) > 1734000000000

        # 5. Import a PGN game too
        pgn_resp = client.post(
            "/api/games/import-pgn",
            json={"pgn": "1. e4 e5 2. Nf3 Nc6 1-0", "player_side_mode": "white"},
        )
        assert pgn_resp.status_code == 200
        pgn_game_id = pgn_resp.json()["imported_game_ids"][0]

        with sf() as db:
            li_game = db.scalar(select(Game).where(Game.platform == "lichess"))
            assert li_game is not None
            li_game_id = li_game.id
            user_id = li_game.user_id

        # 6. Coach endpoints & tool_get_game_context work on Lichess & PGN games
        #    even while Chess.com is the lowest-ID (primary) account!
        for gid in (li_game_id, pgn_game_id):
            rev_state = client.get(f"/api/coach/games/{gid}/review")
            assert rev_state.status_code == 200, rev_state.text
            th_create = client.post(f"/api/coach/games/{gid}/threads", json={"title": "Check"})
            assert th_create.status_code == 201, th_create.text
            th_list = client.get(f"/api/coach/games/{gid}/threads")
            assert th_list.status_code == 200
            assert len(th_list.json()["threads"]) == 1

            tool_ctx = ToolExecutionContext(
                session_factory=sf,
                user_id=user_id,
                linked_account_id=cc_id,  # intentionally the Chess.com account!
                settings=settings,
                interactive_evaluator=InteractivePositionEvaluator(settings=settings),
                active_game_id=gid,
            )
            tool_out = tool_get_game_context(tool_ctx, {"game_id": gid})
            assert tool_out["ok"] is True
            assert tool_out["game_id"] == gid

        # 7. Unlinking Chess.com leaves Lichess & uploaded PGN games completely intact
        unlink = client.delete(f"/api/accounts/{cc_id}")
        assert unlink.status_code == 204
        remaining_accounts = client.get("/api/accounts").json()["accounts"]
        assert [a["platform"] for a in remaining_accounts] == ["lichess"]
        assert client.get("/api/games?platform=lichess").json()["total"] == 1
        assert client.get("/api/games?platform=pgn").json()["total"] == 1
