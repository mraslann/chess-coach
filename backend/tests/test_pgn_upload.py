"""Tests for manual/OTB PGN upload & single-game deletion (Spec 012)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.ingestion.base import ArchiveFetchResult, ArchiveInfo, PlayerProfile
from app.main import create_app
from app.models import Base, Game, LinkedAccount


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


def _make_app(tmp_path: Path) -> tuple[TestClient, sessionmaker]:
    db_path = tmp_path / "pgn_upload.sqlite3"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    settings = Settings(
        auth_mode="local",
        chesscom_user_agent="ChessCoach/0.1 (contact: test@chesscoach.local)",
    )
    app = create_app(
        settings=settings,
        session_factory=sf,
        adapter_factory=_StubChessComAdapter,
    )
    return TestClient(app), sf


SAMPLE_TWO_GAME_PGN = """
[Event "Club Rapid"]
[Site "Cairo"]
[Date "2026.12.10"]
[White "Raslaan"]
[Black "ClubOpponent"]
[Result "1-0"]
[WhiteElo "1520"]
[BlackElo "1495"]
[TimeControl "900+10"]
[ECO "C50"]
[Opening "Italian Game"]

1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. c3 Nf6 1-0

[Event "OTB Casual"]
[Date "2026.12.11"]
[White "OpponentTwo"]
[Black "Raslaan"]
[Result "0-1"]
[TimeControl "600+0"]

1. d4 d5 2. c4 e6 3. Nc3 Nf6 0-1
"""

OTB_HEADERLESS_PGN = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 1-0"

VARIANT_PGN = """
[Event "Chess960"]
[Variant "Chess960"]
[White "Raslaan"]
[Black "Opp"]
[Result "1-0"]

1. e4 e5 1-0
"""


def test_pgn_upload_requires_connected_account_first(tmp_path: Path) -> None:
    client, _ = _make_app(tmp_path)
    with client:
        resp = client.post(
            "/api/games/import-pgn",
            json={"pgn": OTB_HEADERLESS_PGN, "player_side_mode": "white"},
        )
        assert resp.status_code == 400
        assert "Connect a Chess.com or Lichess account" in resp.json()["detail"]


def test_pgn_upload_multi_game_dedup_otb_limits_and_delete(tmp_path: Path) -> None:
    client, sf = _make_app(tmp_path)
    with client:
        # Connect Chess.com first
        connect_resp = client.post("/api/accounts/chesscom", json={"username": "Raslaan"})
        assert connect_resp.status_code == 201

        # Import 2 games with auto-detected player color matching connected username
        imp = client.post(
            "/api/games/import-pgn",
            json={"pgn": SAMPLE_TWO_GAME_PGN, "player_side_mode": "auto"},
        )
        assert imp.status_code == 200, imp.text
        data = imp.json()
        assert data["imported_count"] == 2
        assert data["duplicate_count"] == 0
        assert data["error_count"] == 0
        assert len(data["imported_game_ids"]) == 2

        # Hidden internal PGN bucket is NOT exposed in GET /api/accounts
        accounts = client.get("/api/accounts").json()["accounts"]
        assert [a["platform"] for a in accounts] == ["chesscom"]

        # Re-uploading exact same PGN deduplicates cleanly
        dup = client.post(
            "/api/games/import-pgn",
            json={"pgn": SAMPLE_TWO_GAME_PGN, "player_side_mode": "auto"},
        )
        assert dup.status_code == 200
        assert dup.json()["imported_count"] == 0
        assert dup.json()["duplicate_count"] == 2

        # Minimal headerless OTB PGN works with explicit side selection
        otb = client.post(
            "/api/games/import-pgn",
            json={
                "pgn": OTB_HEADERLESS_PGN,
                "player_side_mode": "white",
                "default_time_class": "rapid",
            },
        )
        assert otb.status_code == 200
        assert otb.json()["imported_count"] == 1
        otb_id = otb.json()["imported_game_ids"][0]

        # Variant is skipped cleanly
        var = client.post(
            "/api/games/import-pgn",
            json={"pgn": VARIANT_PGN, "player_side_mode": "white"},
        )
        assert var.status_code == 200
        assert var.json()["imported_count"] == 0
        assert var.json()["skipped_variant_count"] == 1

        # Oversized payload (> 512 KB) rejected cleanly
        huge = client.post(
            "/api/games/import-pgn",
            json={"pgn": "1. e4 e5 " * 70_000, "player_side_mode": "white"},
        )
        assert huge.status_code == 422

        # Verify uploaded games show up under platform=pgn and have empty external_url
        pgn_games = client.get("/api/games?platform=pgn").json()
        assert pgn_games["total"] == 3
        assert all(item["platform"] == "pgn" for item in pgn_games["items"])
        assert all(item["external_url"] == "" for item in pgn_games["items"])

        # Seed a Chess.com synced game and verify DELETE rejects it with 400
        with sf() as db:
            cc_acc = db.scalar(
                select(LinkedAccount).where(LinkedAccount.platform == "chesscom")
            )
            assert cc_acc is not None
            synced_game = Game(
                user_id=cc_acc.user_id,
                linked_account_id=cc_acc.id,
                platform="chesscom",
                external_game_id="cc-sync-1",
                external_url="https://www.chess.com/game/live/1",
                played_at=datetime(2026, 12, 12, tzinfo=UTC),
                time_class="rapid",
                time_control="600",
                rated=True,
                rules="chess",
                player_color="white",
                white_username="Raslaan",
                black_username="Opp",
                player_result="win",
                termination="win",
                opening_family_key="unclassified",
                pgn="1. e4 e5 1-0",
                ply_count=2,
                analysis_status="pending",
            )
            db.add(synced_game)
            db.commit()
            synced_id = synced_game.id

        del_synced = client.delete(f"/api/games/{synced_id}")
        assert del_synced.status_code == 400

        # Deleting a manual PGN game succeeds (204)
        del_pgn = client.delete(f"/api/games/{otb_id}")
        assert del_pgn.status_code == 204
        assert client.get(f"/api/games/{otb_id}").status_code == 404
        assert client.get("/api/games?platform=pgn").json()["total"] == 2
