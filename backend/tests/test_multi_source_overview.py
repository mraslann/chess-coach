"""Tests for multi-source Overview, Habits & single-platform Rating Trajectory separation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.main import create_app
from app.models import Base, Game, LinkedAccount, User


def _seed_multi_source_games(sf: sessionmaker) -> None:
    base_time = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    with sf() as db:
        user = db.scalar(select(User).limit(1))
        assert user is not None

        cc_acc = LinkedAccount(
            user_id=user.id,
            platform="chesscom",
            normalized_username="alicecc",
            display_username="AliceCC",
        )
        li_acc = LinkedAccount(
            user_id=user.id,
            platform="lichess",
            normalized_username="aliceli",
            display_username="AliceLi",
        )
        pgn_acc = LinkedAccount(
            user_id=user.id,
            platform="pgn",
            normalized_username="manual-pgn",
            display_username="Uploaded PGNs",
        )
        db.add_all([cc_acc, li_acc, pgn_acc])
        db.flush()

        # 5 rated Chess.com blitz games (~1400 rating)
        for i in range(5):
            db.add(
                Game(
                    user_id=user.id,
                    linked_account_id=cc_acc.id,
                    platform="chesscom",
                    external_game_id=f"cc-{i}",
                    external_url=f"https://www.chess.com/game/live/{i}",
                    played_at=base_time + timedelta(hours=i),
                    time_class="blitz",
                    time_control="180",
                    rated=True,
                    rules="chess",
                    player_color="white",
                    white_username="AliceCC",
                    white_rating=1400 + i * 5,
                    black_username=f"CCOpp{i}",
                    black_rating=1395,
                    player_result="win" if i % 2 == 0 else "loss",
                    termination="win" if i % 2 == 0 else "resigned",
                    opening_family_key="italian-game",
                    opening_name="Italian Game",
                    eco_code="C50",
                    pgn="1. e4 e5 1-0",
                    ply_count=2,
                    analysis_status="pending",
                )
            )

        # 3 rated Lichess blitz games (~1950 rating — completely different rating scale!)
        for i in range(3):
            db.add(
                Game(
                    user_id=user.id,
                    linked_account_id=li_acc.id,
                    platform="lichess",
                    external_game_id=f"li-{i}",
                    external_url=f"https://lichess.org/game000{i}",
                    played_at=base_time + timedelta(hours=10 + i),
                    time_class="blitz",
                    time_control="180+2",
                    rated=True,
                    rules="chess",
                    player_color="black",
                    white_username=f"LiOpp{i}",
                    white_rating=1940,
                    black_username="AliceLi",
                    black_rating=1950 + i * 10,
                    player_result="win",
                    termination="win",
                    opening_family_key="sicilian-defense",
                    opening_name="Sicilian Defense",
                    eco_code="B20",
                    pgn="1. e4 c5 0-1",
                    ply_count=2,
                    analysis_status="pending",
                )
            )

        # 2 unrated uploaded PGN rapid games
        for i in range(2):
            db.add(
                Game(
                    user_id=user.id,
                    linked_account_id=pgn_acc.id,
                    platform="pgn",
                    external_game_id=f"pgn:deadbeef{i}",
                    external_url="",
                    played_at=base_time + timedelta(hours=20 + i),
                    time_class="rapid",
                    time_control="900+10",
                    rated=False,
                    rules="chess",
                    player_color="white",
                    white_username="AliceCC",
                    white_rating=None,
                    black_username=f"OTBOpp{i}",
                    black_rating=None,
                    player_result="draw",
                    termination="agreed",
                    opening_family_key="queens-gambit",
                    opening_name="Queen's Gambit",
                    eco_code="D06",
                    pgn="1. d4 d5 1/2-1/2",
                    ply_count=2,
                    analysis_status="pending",
                )
            )
        db.commit()


def test_overview_and_habits_source_filter_and_single_platform_rating_chart(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "multi_overview.sqlite3"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    app = create_app(
        settings=Settings(auth_mode="local"),
        session_factory=sf,
    )

    with TestClient(app) as client:
        _seed_multi_source_games(sf)

        # 1. Overview with platform=all: combines games (8 rated) AND keeps rating chart
        #    strictly on the dominant rated platform (chesscom, 5 vs 3) so 1400 & 1950 NEVER mix!
        ov_all = client.get("/api/overview?platform=all&rated=rated_only").json()
        assert ov_all["available_platforms"] == ["chesscom", "lichess", "pgn"]
        assert ov_all["filters"]["platform"] == "all"
        assert ov_all["partition"]["overall_games"] == 8
        traj_all = ov_all["archive"]["rating_trajectory"]
        assert traj_all["rating_platform"] == "chesscom"
        assert traj_all["total_rated_games"] == 5
        assert all(1400 <= pt["rating"] <= 1450 for pt in traj_all["points"])

        # 2. Overview filtered to platform=lichess: plots only Lichess (~1950) & propagates
        #    platform="lichess" onto drilldowns!
        ov_li = client.get("/api/overview?platform=lichess&rated=rated_only").json()
        assert ov_li["available_platforms"] == ["chesscom", "lichess", "pgn"]
        assert ov_li["filters"]["platform"] == "lichess"
        assert ov_li["partition"]["overall_games"] == 3
        assert ov_li["archive"]["record"]["overall_drilldown"]["platform"] == "lichess"
        traj_li = ov_li["archive"]["rating_trajectory"]
        assert traj_li["rating_platform"] == "lichess"
        assert traj_li["total_rated_games"] == 3
        assert all(1950 <= pt["rating"] <= 1980 for pt in traj_li["points"])

        # 3. Overview filtered to platform=pgn&rated=all: includes the 2 unrated OTB games
        ov_pgn = client.get("/api/overview?platform=pgn&rated=all").json()
        assert ov_pgn["partition"]["overall_games"] == 2
        assert ov_pgn["archive"]["rating_trajectory"]["rating_platform"] is None

        # 4. Habits filtered to platform=lichess matches Lichess count & propagates platform
        hab_li = client.get("/api/overview/habits?platform=lichess&rated=rated_only").json()
        assert hab_li["filters"]["platform"] == "lichess"
        assert hab_li["partition"]["overall_games"] == 3
