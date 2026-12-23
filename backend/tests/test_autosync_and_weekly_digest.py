"""Tests for Alembic 0010, Smart Auto-Sync, User Preferences & Weekly Digest (Spec 013)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import sessionmaker

from alembic import command
from app.auth.passwords import hash_password
from app.config import Settings, get_settings
from app.ingestion.base import ArchiveFetchResult, ArchiveInfo, PlayerProfile
from app.ingestion.lichess import LichessAdapter
from app.main import create_app
from app.models import (
    Base,
    Game,
    GameAnalysisSummary,
    GameErrorPattern,
    LinkedAccount,
    TrainingDrill,
    User,
    utc_now,
)
from app.notifications.email import ConsoleEmailSender
from app.worker import AnalysisWorker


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


def test_alembic_0010_upgrade_and_downgrade_preserves_users(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "mig0010.sqlite3"
    db_url = f"sqlite:///{db_path}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()

    alembic_cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(alembic_cfg, "0009_invite_only_multiuser")
    command.upgrade(alembic_cfg, "head")

    eng = create_engine(db_url)
    insp = inspect(eng)
    user_cols = {c["name"] for c in insp.get_columns("users")}
    assert {
        "auto_sync_enabled",
        "weekly_digest_enabled",
        "weekly_digest_day",
        "weekly_digest_last_sent_at",
    }.issubset(user_cols)
    ply_indexes = {idx["name"] for idx in insp.get_indexes("game_plies")}
    assert "ix_game_plies_ply_number_game_id" in ply_indexes

    command.downgrade(alembic_cfg, "0009_invite_only_multiuser")
    insp2 = inspect(eng)
    assert "weekly_digest_enabled" not in {c["name"] for c in insp2.get_columns("users")}
    get_settings.cache_clear()


def test_auto_sync_cooldown_preferences_and_ua_guard(tmp_path: Path) -> None:
    db_path = tmp_path / "autosync.sqlite3"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def lichess_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/api/games/user/"):
            return httpx.Response(200, text="")
        return httpx.Response(404)

    settings = Settings(
        auth_mode="local",
        chesscom_user_agent="ChessCoach/0.1 (contact: you@example.com)",  # placeholder
        auto_sync_min_interval_hours=6.0,
        lichess_min_request_interval_sec=0.0,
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
        now = utc_now()
        with sf() as db:
            user = db.scalar(select(User).limit(1))
            assert user is not None
            # Chess.com account is stale, but UA is unconfigured -> should skip cleanly
            cc_acc = LinkedAccount(
                user_id=user.id,
                platform="chesscom",
                normalized_username="alicecc",
                display_username="AliceCC",
                last_synced_at=now - timedelta(hours=12),
            )
            # Lichess account is stale (> 6h) -> should trigger!
            li_acc = LinkedAccount(
                user_id=user.id,
                platform="lichess",
                normalized_username="aliceli",
                display_username="AliceLi",
                last_synced_at=now - timedelta(hours=10),
            )
            db.add_all([cc_acc, li_acc])
            db.commit()
            cc_id, li_id = cc_acc.id, li_acc.id

        res1 = client.post("/api/accounts/auto-sync")
        assert res1.status_code == 200
        body1 = res1.json()
        assert body1["auto_sync_enabled"] is True
        assert body1["triggered_account_ids"] == [li_id]
        assert any(
            s["account_id"] == cc_id and s["reason"] == "user_agent_not_configured"
            for s in body1["skipped"]
        )

        # Mark Lichess as recently synced -> auto-sync skips it
        with sf() as db:
            li_row = db.get(LinkedAccount, li_id)
            assert li_row is not None
            li_row.last_synced_at = utc_now()
            db.commit()

        res2 = client.post("/api/accounts/auto-sync")
        assert res2.status_code == 200
        assert res2.json()["triggered_account_ids"] == []
        assert any(
            s["account_id"] == li_id and s["reason"] in ("recently_synced", "already_syncing")
            for s in res2.json()["skipped"]
        )

        # Disable auto-sync in user preferences -> returns disabled immediately
        pref = client.patch("/api/account/preferences", json={"auto_sync_enabled": False})
        assert pref.status_code == 200
        assert pref.json()["auto_sync_enabled"] is False
        res3 = client.post("/api/accounts/auto-sync")
        assert res3.json() == {
            "auto_sync_enabled": False,
            "triggered_account_ids": [],
            "skipped": [],
        }


def test_weekly_digest_metrics_test_email_and_worker_idempotency(tmp_path: Path) -> None:
    db_path = tmp_path / "weekly_digest.sqlite3"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    email_sender = ConsoleEmailSender()
    settings = Settings(
        auth_mode="multiuser",
        auth_session_secret="9f4e2a7c1d8b3e6051a9c4f2b8d7e0134a6b9c2d5e8f1034",
        auth_cookie_secure=False,
        cors_origins="http://testserver",
        app_public_url="https://coach.example.test",
    )
    app = create_app(
        settings=settings,
        session_factory=sf,
        email_sender=email_sender,
    )

    now = datetime(2026, 12, 21, 10, 0, tzinfo=UTC)  # Monday (weekday == 0)
    pw_hash = hash_password("Password1234!")
    with sf() as db:
        user = User(
            slug="alice",
            display_name="Alice",
            email="alice@example.test",
            password_hash=pw_hash,
            role="admin",
            is_active=True,
            weekly_digest_enabled=False,
            weekly_digest_day=0,
        )
        db.add(user)
        db.flush()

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
        db.add_all([cc_acc, li_acc])
        db.flush()

        # Baseline rated games (>7 days ago) on Chess.com (1400) & Lichess (1850)
        g_prior_cc = Game(
            user_id=user.id,
            linked_account_id=cc_acc.id,
            platform="chesscom",
            external_game_id="cc-prior",
            external_url="",
            played_at=now - timedelta(days=9),
            time_class="blitz",
            time_control="180",
            rated=True,
            rules="chess",
            player_color="white",
            white_username="AliceCC",
            white_rating=1400,
            black_username="Opp0",
            black_rating=1400,
            player_result="loss",
            termination="resigned",
            opening_family_key="italian-game",
            pgn="1. e4 e5 0-1",
            ply_count=2,
            analysis_status="analyzed",
        )
        g_prior_li = Game(
            user_id=user.id,
            linked_account_id=li_acc.id,
            platform="lichess",
            external_game_id="li-prior",
            external_url="",
            played_at=now - timedelta(days=8),
            time_class="blitz",
            time_control="180+2",
            rated=True,
            rules="chess",
            player_color="black",
            white_username="LiOpp0",
            white_rating=1850,
            black_username="AliceLi",
            black_rating=1850,
            player_result="win",
            termination="win",
            opening_family_key="sicilian-defense",
            pgn="1. e4 c5 0-1",
            ply_count=2,
            analysis_status="analyzed",
        )
        db.add_all([g_prior_cc, g_prior_li])
        db.flush()
        db.add(
            GameAnalysisSummary(
                game_id=g_prior_cc.id,
                engine_name="Stockfish",
                analysis_depth=14,
                multipv_count=3,
                player_accuracy=72.0,
                blunder_count=2,
            )
        )

        # This week's games: +25 on Chess.com, -10 on Lichess, higher accuracy (84.0%)
        g_cur_cc = Game(
            user_id=user.id,
            linked_account_id=cc_acc.id,
            platform="chesscom",
            external_game_id="cc-cur",
            external_url="",
            played_at=now - timedelta(days=2),
            time_class="blitz",
            time_control="180",
            rated=True,
            rules="chess",
            player_color="white",
            white_username="AliceCC",
            white_rating=1425,
            black_username="Opp1",
            black_rating=1420,
            player_result="win",
            termination="win",
            opening_family_key="italian-game",
            opening_name="Italian Game",
            pgn="1. e4 e5 1-0",
            ply_count=2,
            analysis_status="analyzed",
        )
        g_cur_li = Game(
            user_id=user.id,
            linked_account_id=li_acc.id,
            platform="lichess",
            external_game_id="li-cur",
            external_url="",
            played_at=now - timedelta(days=1),
            time_class="blitz",
            time_control="180+2",
            rated=True,
            rules="chess",
            player_color="black",
            white_username="LiOpp1",
            white_rating=1855,
            black_username="AliceLi",
            black_rating=1840,
            player_result="loss",
            termination="resigned",
            opening_family_key="sicilian-defense",
            opening_name="Sicilian Defense",
            pgn="1. e4 c5 1-0",
            ply_count=2,
            analysis_status="analyzed",
        )
        db.add_all([g_cur_cc, g_cur_li])
        db.flush()
        db.add(
            GameAnalysisSummary(
                game_id=g_cur_cc.id,
                engine_name="Stockfish",
                analysis_depth=14,
                multipv_count=3,
                player_accuracy=84.0,
                blunder_count=0,
            )
        )
        # Seed recurring tactical motif across 2 games this week to exercise _motif_label
        db.add(
            GameErrorPattern(
                user_id=user.id,
                linked_account_id=cc_acc.id,
                game_id=g_cur_cc.id,
                ply_number=1,
                pattern_kind="tactical_motif",
                pattern_key="hung_piece",
                phase="middlegame",
                win_prob_loss=18.0,
                classification="blunder",
            )
        )
        db.add(
            GameErrorPattern(
                user_id=user.id,
                linked_account_id=li_acc.id,
                game_id=g_cur_li.id,
                ply_number=2,
                pattern_kind="tactical_motif",
                pattern_key="hung_piece",
                phase="middlegame",
                win_prob_loss=14.0,
                classification="blunder",
            )
        )
        db.add(
            TrainingDrill(
                user_id=user.id,
                linked_account_id=cc_acc.id,
                game_id=g_cur_cc.id,
                ply_number=1,
                side_to_move="white",
                fen_before="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
                played_uci="e2e4",
                played_san="e4",
                best_move_uci="d2d4",
                best_move_san="d4",
                win_prob_white_before=52.0,
                win_prob_loss=18.0,
                classification="blunder",
                phase="middlegame",
                category="tactics",
                primary_theme="hung_piece",
                secondary_themes=[],
                theme_tags="hung_piece",
                game_played_at=now - timedelta(days=2),
                opponent_username="Opp1",
                status="new",
                due_at=now - timedelta(hours=1),
                created_at=now - timedelta(days=1),
                updated_at=now - timedelta(days=1),
            )
        )
        db.commit()

    with TestClient(app, headers={"Origin": "http://testserver"}) as client:
        login = client.post(
            "/api/auth/login",
            json={"email": "alice@example.test", "password": "Password1234!"},
        )
        assert login.status_code == 200

        # 1. Opt-in preferences default to weekly_digest_enabled == False
        prefs = client.get("/api/account/preferences").json()
        assert prefs["weekly_digest_enabled"] is False
        assert prefs["email_digest_available"] is True

        # Enable weekly digest for Mondays (0)
        upd = client.patch(
            "/api/account/preferences",
            json={"weekly_digest_enabled": True, "weekly_digest_day": 0},
        )
        assert upd.status_code == 200
        assert upd.json()["weekly_digest_enabled"] is True

        # 2. Send immediate test digest email
        test_send = client.post("/api/account/weekly-digest/send-test")
        assert test_send.status_code == 200
        assert test_send.json()["sent"] is True
        assert len(email_sender.sent_messages) == 1
        assert email_sender.sent_messages[0].to == "alice@example.test"

    # 3. Worker sends due weekly digest on Monday (weekday=0) and is strictly idempotent
    worker = AnalysisWorker(
        session_factory=sf,
        settings=settings,
        email_sender=email_sender,
        now_fn=lambda: now,
    )
    assert worker.process_due_weekly_digests() == 1
    assert len(email_sender.sent_messages) == 2
    assert "Chess.com Blitz: 1425 (+25)" in email_sender.sent_messages[-1].text_body
    assert "Lichess Blitz: 1840 (-10)" in email_sender.sent_messages[-1].text_body

    # Running again immediately (or 3 days later) must NOT duplicate-send!
    assert worker.process_due_weekly_digests() == 0
    assert len(email_sender.sent_messages) == 2


def test_notable_game_prefers_substantive_game_over_three_move_win(tmp_path: Path) -> None:
    from app.analytics.weekly_digest import build_weekly_digest

    db_path = tmp_path / "notable.sqlite3"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    now = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    with sf() as db:
        user = User(slug="local", display_name="Local Player")
        db.add(user)
        db.flush()
        acc = LinkedAccount(
            user_id=user.id,
            platform="chesscom",
            normalized_username="hero",
            display_username="Hero",
        )
        db.add(acc)
        db.flush()

        # Trivial 3-move win with 99.5% accuracy (must NOT win notable game!)
        short_win = Game(
            user_id=user.id,
            linked_account_id=acc.id,
            platform="chesscom",
            external_game_id="short-1",
            external_url="",
            played_at=now - timedelta(days=1),
            time_class="rapid",
            time_control="600",
            rated=True,
            rules="chess",
            player_color="white",
            white_username="Hero",
            white_rating=1500,
            black_username="Quitter",
            black_rating=1500,
            player_result="win",
            termination="abandoned",
            opening_family_key="italian-game",
            pgn="1. e4 e5 2. Nf3 Nc6 3. Bc4 1-0",
            ply_count=5,
            analysis_status="analyzed",
        )
        # Real 34-move win against stronger opponent with 85.2% accuracy
        real_win = Game(
            user_id=user.id,
            linked_account_id=acc.id,
            platform="chesscom",
            external_game_id="real-1",
            external_url="",
            played_at=now - timedelta(days=2),
            time_class="rapid",
            time_control="600",
            rated=True,
            rules="chess",
            player_color="white",
            white_username="Hero",
            white_rating=1500,
            black_username="StrongOpp",
            black_rating=1565,
            player_result="win",
            termination="checkmated",
            opening_family_key="italian-game",
            opening_name="Italian Game",
            pgn="1. e4 e5 1-0",
            ply_count=68,
            analysis_status="analyzed",
        )
        db.add_all([short_win, real_win])
        db.flush()
        db.add_all(
            [
                GameAnalysisSummary(
                    game_id=short_win.id,
                    engine_name="Stockfish",
                    analysis_depth=14,
                    multipv_count=3,
                    player_accuracy=99.5,
                    blunder_count=0,
                ),
                GameAnalysisSummary(
                    game_id=real_win.id,
                    engine_name="Stockfish",
                    analysis_depth=14,
                    multipv_count=3,
                    player_accuracy=85.2,
                    blunder_count=0,
                ),
            ]
        )
        db.commit()

        digest = build_weekly_digest(db, user_id=user.id, now=now)
        assert digest.notable_game is not None
        assert digest.notable_game.game_id == real_win.id
        assert digest.notable_game.move_count == 34
