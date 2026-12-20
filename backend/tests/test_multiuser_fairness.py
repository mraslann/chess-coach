"""Tests for multi-user fairness: round-robin worker, queue cap, sync caps & interactive limit."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.analysis.queue import (
    QueueCapExceededError,
    claim_next_analysis_job,
    enqueue_batch_analysis,
    enqueue_game_analysis,
)
from app.auth.passwords import hash_password
from app.config import Settings
from app.db import Base
from app.engine.health import EngineHealthResult
from app.ingestion.base import ArchiveFetchResult, ArchiveInfo, PlayerProfile
from app.ingestion.sync_service import SyncManager
from app.main import create_app
from app.models import AnalysisJob, Game, LinkedAccount, User
from app.notifications.email import ConsoleEmailSender

_SECRET = "k9P2mX7vQ4wR8tL1nB6cF3jH5dG0sZ2yA9uE4iO7pW1q"
_ORIGIN = {"Origin": "http://testserver"}


def _seed_two_users_with_games(sf: sessionmaker, count_each: int = 4) -> tuple[int, int]:
    with sf() as db:
        u1 = User(
            slug="u-a",
            display_name="Member A",
            email="a@example.com",
            password_hash=hash_password("password123"),
            role="member",
        )
        u2 = User(
            slug="u-b",
            display_name="Member B",
            email="b@example.com",
            password_hash=hash_password("password123"),
            role="member",
        )
        db.add_all([u1, u2])
        db.flush()

        for user in (u1, u2):
            acct = LinkedAccount(
                user_id=user.id,
                platform="chesscom",
                normalized_username=f"player_{user.slug}",
                display_username=f"Player_{user.slug}",
            )
            db.add(acct)
            db.flush()
            for idx in range(count_each):
                db.add(
                    Game(
                        user_id=user.id,
                        linked_account_id=acct.id,
                        platform="chesscom",
                        external_game_id=f"{user.slug}-g-{idx}",
                        external_url=f"https://www.chess.com/game/live/{user.id}{idx}",
                        played_at=datetime(2026, 12, 1, tzinfo=UTC) + timedelta(minutes=idx),
                        time_class="blitz",
                        time_control="180",
                        rated=True,
                        rules="chess",
                        player_color="white",
                        white_username=f"Player_{user.slug}",
                        black_username="Opp",
                        player_result="win",
                        termination="resigned",
                        ply_count=2,
                        pgn="1. e4 e5 1-0",
                        analysis_status="pending",
                    )
                )
        db.commit()
        return u1.id, u2.id


def test_round_robin_worker_fairness_and_member_queue_cap() -> None:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    u1_id, u2_id = _seed_two_users_with_games(sf, count_each=4)

    settings = Settings(
        auth_mode="multiuser",
        auth_session_secret=_SECRET,
        member_max_queued_jobs=2,
    )

    t0 = datetime(2026, 12, 20, 12, 0, 0, tzinfo=UTC)
    with sf() as db:
        # Member A queues batch -> capped at 2 active jobs (not all 4!)
        b1 = enqueue_batch_analysis(
            db, u1_id, settings=settings, scope="all_remaining", now_fn=lambda: t0
        )
        assert b1.enqueued_count == 2

        # Trying to enqueue a 3rd game directly for Member A raises QueueCapExceededError
        extra_game = db.scalar(
            select(Game).where(Game.user_id == u1_id, Game.analysis_status == "pending")
        )
        assert extra_game is not None
        with pytest.raises(QueueCapExceededError):
            enqueue_game_analysis(db, u1_id, extra_game.id, settings=settings, now_fn=lambda: t0)

        # Member B queues 2 jobs after Member A
        b2 = enqueue_batch_analysis(
            db,
            u2_id,
            settings=settings,
            scope="all_remaining",
            now_fn=lambda: t0 + timedelta(seconds=5),
        )
        assert b2.enqueued_count == 2

        # Claiming jobs alternates fairly between u1 and u2 instead of draining u1 first!
        claimed_users: list[int] = []
        for step in range(4):
            snap = claim_next_analysis_job(
                db, now_fn=lambda s=step: t0 + timedelta(seconds=10 + s * 5)
            )
            assert snap is not None
            claimed_users.append(snap.user_id)
            job = db.get(AnalysisJob, snap.job_id)
            assert job is not None
            job.status = "completed"
            db.commit()

        assert claimed_users == [u1_id, u2_id, u1_id, u2_id]


@pytest.mark.asyncio
async def test_member_sync_respects_archive_and_game_caps_while_admin_is_uncapped(
    tmp_path,
) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'sync_caps.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    with sf() as db:
        member = User(slug="u-m", display_name="M", email="m@example.com", role="member")
        admin = User(slug="u-a", display_name="A", email="a@example.com", role="admin")
        db.add_all([member, admin])
        db.flush()
        m_acct = LinkedAccount(
            user_id=member.id,
            platform="chesscom",
            normalized_username="alice",
            display_username="Alice",
        )
        a_acct = LinkedAccount(
            user_id=admin.id,
            platform="chesscom",
            normalized_username="alice",
            display_username="Alice",
        )
        db.add_all([m_acct, a_acct])
        db.commit()
        m_uid, m_aid = member.id, m_acct.id
        a_uid, a_aid = admin.id, a_acct.id

    def _raw_game(idx: int) -> dict:
        return {
            "uuid": f"gid-{idx}",
            "url": f"https://www.chess.com/game/live/{idx}",
            "rules": "chess",
            "time_class": "blitz",
            "time_control": "180",
            "rated": True,
            "end_time": 1734000000 + idx,
            "white": {"username": "Alice", "rating": 1500, "result": "win"},
            "black": {"username": "Bob", "rating": 1490, "result": "resigned"},
            "pgn": (
                '[Event "Live Chess"]\n[White "Alice"]\n[Black "Bob"]\n'
                '[Result "1-0"]\n\n1. e4 e5 1-0\n'
            ),
        }

    class _MultiArchiveAdapter:
        platform = "chesscom"

        async def __aenter__(self) -> _MultiArchiveAdapter:
            return self

        async def __aexit__(self, *args) -> None:
            return None

        async def validate_player(self, username: str) -> PlayerProfile:
            raise NotImplementedError

        async def list_archives(self, normalized_username: str) -> list[ArchiveInfo]:
            return [
                ArchiveInfo(
                    archive_url=f"https://api.chess.com/pub/player/alice/games/2026/{m:02d}",
                    year=2026,
                    month=m,
                )
                for m in (12, 11, 10)
            ]

        async def fetch_archive(self, archive_url: str, **kwargs) -> ArchiveFetchResult:
            month = int(archive_url[-2:])
            return ArchiveFetchResult(
                archive_url=archive_url,
                not_modified=False,
                raw_games=[_raw_game(month * 100 + i) for i in range(4)],
                etag=None,
                last_modified=None,
            )

    settings = Settings(
        auth_mode="multiuser",
        auth_session_secret=_SECRET,
        member_max_sync_archives=2,
        member_max_sync_games=50,
    )
    mgr = SyncManager(
        session_factory=sf,
        adapter_factory=lambda: _MultiArchiveAdapter(),
        settings=settings,
    )

    with sf() as db:
        m_run, _ = mgr.start_sync(db, user_id=m_uid, linked_account_id=m_aid, mode="full")
        m_run_id = m_run.id
        a_run, _ = mgr.start_sync(db, user_id=a_uid, linked_account_id=a_aid, mode="full")
        a_run_id = a_run.id
    await mgr.wait_for_account(m_aid)
    await mgr.wait_for_account(a_aid)

    with sf() as db:
        m_games = db.scalars(select(Game).where(Game.user_id == m_uid)).all()
        a_games = db.scalars(select(Game).where(Game.user_id == a_uid)).all()
        # Member capped at 2 archives (2 * 4 = 8 games); admin synced all 3 archives (12 games)!
        assert len(m_games) == 8
        assert len(a_games) == 12
        assert m_run_id != a_run_id


def test_interactive_stockfish_rate_limit_for_members() -> None:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with sf() as db:
        db.add(
            User(
                slug="u-rate",
                display_name="Rate Member",
                email="rate@example.com",
                password_hash=hash_password("password123"),
                role="member",
            )
        )
        db.commit()

    settings = Settings(
        auth_mode="multiuser",
        auth_session_secret=_SECRET,
        auth_cookie_secure=False,
        interactive_rate_limit_per_min=5,
    )
    app = create_app(
        settings=settings,
        session_factory=sf,
        engine_health_fn=lambda: EngineHealthResult(ok=True, name="Stockfish", path="/sf"),
        email_sender=ConsoleEmailSender(),
    )
    with TestClient(app) as client:
        assert (
            client.post(
                "/api/auth/login",
                json={"email": "rate@example.com", "password": "password123"},
                headers=_ORIGIN,
            ).status_code
            == 200
        )
        # Terminal position needs zero Stockfish subprocess work and still exercises rate limiter
        mate_fen = "rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3"
        for _ in range(5):
            ok = client.post(
                "/api/analysis/evaluate-position",
                json={"root_fen": mate_fen, "moves_uci": []},
                headers=_ORIGIN,
            )
            assert ok.status_code == 200

        blocked = client.post(
            "/api/analysis/evaluate-position",
            json={"root_fen": mate_fen, "moves_uci": []},
            headers=_ORIGIN,
        )
        assert blocked.status_code == 429
        assert blocked.json()["detail"]["code"] == "interactive_rate_limited"
