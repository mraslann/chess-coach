"""Integration tests for REST API contracts: health, accounts, unlink, games (T022, T025)."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.api import ensure_default_local_user
from app.config import Settings
from app.engine.health import EngineHealthResult
from app.ingestion.chesscom import ChessComAdapter
from app.ingestion.sync_service import SyncManager
from app.main import create_app
from app.models import ArchiveSyncState, Game, GamePly, LinkedAccount, SyncRun
from tests.fixtures.chesscom_payloads import (
    TEST_DISPLAY_USERNAME,
    TEST_USERNAME,
    make_blitz_increment_loss,
    make_daily_game_with_multiday_clocks,
    make_profile_payload,
    make_rapid_win_with_clocks,
)


async def _noop_sleep(_seconds: float) -> None:
    return None


def _build_test_app(
    *,
    settings: Settings,
    session_factory: sessionmaker[Session],
    transport: httpx.AsyncBaseTransport | None = None,
    engine_health: EngineHealthResult | None = None,
):
    adapter_factory = lambda: ChessComAdapter(  # noqa: E731
        settings, transport=transport, sleep_fn=_noop_sleep
    )
    sync_manager = SyncManager(
        session_factory=session_factory,
        adapter_factory=adapter_factory,
    )
    probe = engine_health or EngineHealthResult(
        ok=True, name="Stockfish 16", path="/usr/games/stockfish"
    )
    return create_app(
        settings=settings,
        session_factory=session_factory,
        adapter_factory=adapter_factory,
        sync_manager=sync_manager,
        engine_health_fn=lambda: probe,
    )


def test_health_endpoint_placeholder_warning_valid_ua_and_engine_failure(
    session_factory: sessionmaker[Session],
    placeholder_settings: Settings,
    valid_settings: Settings,
) -> None:
    # 1) Placeholder User-Agent + zero AI keys -> still 200 OK with non-fatal warning
    app_placeholder = _build_test_app(
        settings=placeholder_settings,
        session_factory=session_factory,
    )
    with TestClient(app_placeholder) as client:
        resp = client.get("/api/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["database"]["ok"] is True
        assert body["engine"]["ok"] is True
        assert body["engine"]["name"] == "Stockfish 16"
        assert body["chesscom_user_agent"]["configured"] is False
        assert "CHESSCOM_USER_AGENT" in body["chesscom_user_agent"]["warning"]
        assert body["ai_configured"] is False

    # 2) Valid User-Agent -> warning is null
    app_valid = _build_test_app(
        settings=valid_settings,
        session_factory=session_factory,
    )
    with TestClient(app_valid) as client:
        resp = client.get("/api/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["chesscom_user_agent"]["configured"] is True
        assert body["chesscom_user_agent"]["warning"] is None

    # 3) Engine failure -> 503 Service Unavailable
    app_degraded = _build_test_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health=EngineHealthResult(
            ok=False, name=None, path="/usr/games/stockfish", error="Binary missing"
        ),
    )
    with TestClient(app_degraded) as client:
        resp = client.get("/api/health")
        assert resp.status_code == 503
        body = resp.json()
        assert body["status"] == "degraded"
        assert body["engine"]["ok"] is False


def test_placeholder_user_agent_blocks_connect_and_sync(
    session_factory: sessionmaker[Session],
    placeholder_settings: Settings,
) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    app = _build_test_app(
        settings=placeholder_settings,
        session_factory=session_factory,
        transport=httpx.MockTransport(handler),
    )

    with TestClient(app) as client:
        resp = client.post("/api/accounts/chesscom", json={"username": "AlicePlayer"})
        assert resp.status_code == 400
        assert "CHESSCOM_USER_AGENT" in resp.json()["detail"]
        assert called is False

        # Seed a linked account directly and verify POST /sync is also blocked with 400
        with session_factory() as db:
            user = ensure_default_local_user(db)
            account = LinkedAccount(
                user_id=user.id,
                platform="chesscom",
                normalized_username=TEST_USERNAME,
                display_username=TEST_DISPLAY_USERNAME,
            )
            db.add(account)
            db.commit()
            account_id = account.id

        resp_sync = client.post(f"/api/accounts/{account_id}/sync")
        assert resp_sync.status_code == 400
        assert "CHESSCOM_USER_AGENT" in resp_sync.json()["detail"]
        assert called is False


def test_connect_404_username_and_valid_connect_sync_and_unlink_guards(
    session_factory: sessionmaker[Session],
    valid_settings: Settings,
) -> None:
    base = "https://api.chess.com/pub/player/aliceplayer/games"
    archive_dec = f"{base}/2025/12"

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/pub/player/nonexistentuser"):
            return httpx.Response(404, json={"code": 0, "message": "User not found"})
        if url.endswith("/pub/player/aliceplayer"):
            return httpx.Response(200, json=make_profile_payload())
        if url.endswith("/pub/player/aliceplayer/games/archives"):
            return httpx.Response(200, json={"archives": [archive_dec]})
        if url == archive_dec:
            return httpx.Response(
                200,
                headers={"ETag": '"etag-dec"'},
                json={
                    "games": [
                        make_rapid_win_with_clocks(),
                        make_blitz_increment_loss(),
                    ]
                },
            )
        return httpx.Response(404)

    app = _build_test_app(
        settings=valid_settings,
        session_factory=session_factory,
        transport=httpx.MockTransport(handler),
    )

    with TestClient(app) as client:
        # 404 username does not create any account
        resp_404 = client.post("/api/accounts/chesscom", json={"username": "NonExistentUser"})
        assert resp_404.status_code == 404
        assert client.get("/api/accounts").json() == {"accounts": []}

        # Valid connect creates account and runs initial sync
        resp_create = client.post("/api/accounts/chesscom", json={"username": "  AlicePlayer  "})
        assert resp_create.status_code == 201
        created = resp_create.json()
        account_id = created["id"]
        assert created["normalized_username"] == TEST_USERNAME
        assert created["display_username"] == TEST_DISPLAY_USERNAME
        assert created["latest_sync_run"] is not None

        # Poll until background sync completes (TestClient runs event loop per request)
        latest = None
        for _ in range(30):
            latest_resp = client.get(f"/api/accounts/{account_id}/sync-runs/latest")
            assert latest_resp.status_code == 200
            latest = latest_resp.json()
            if latest["status"] in ("completed", "partial", "failed"):
                break
            time.sleep(0.02)
        assert latest is not None
        assert latest["status"] == "completed"
        assert latest["games_imported"] == 2

        # Second account connect rejected in v1 single-account mode
        resp_dup_acc = client.post("/api/accounts/chesscom", json={"username": "AlicePlayer"})
        assert resp_dup_acc.status_code == 400

        # Active sync blocks DELETE with 409 Conflict
        with session_factory() as db:
            user = ensure_default_local_user(db)
            active_run = SyncRun(
                user_id=user.id,
                linked_account_id=account_id,
                mode="incremental",
                status="running",
            )
            db.add(active_run)
            db.commit()
            active_run_id = active_run.id

        # Also verify single-flight POST /sync returns 200 with already_running=True
        resp_sync_dup = client.post(f"/api/accounts/{account_id}/sync")
        assert resp_sync_dup.status_code == 200
        assert resp_sync_dup.json()["already_running"] is True
        assert resp_sync_dup.json()["id"] == active_run_id

        resp_conflict = client.delete(f"/api/accounts/{account_id}")
        assert resp_conflict.status_code == 409
        assert "in progress" in resp_conflict.json()["detail"].lower()

        # Mark run completed -> DELETE succeeds with 204 and cascades all child rows
        with session_factory() as db:
            run_row = db.get(SyncRun, active_run_id)
            assert run_row is not None
            run_row.status = "completed"
            db.commit()

        resp_del = client.delete(f"/api/accounts/{account_id}")
        assert resp_del.status_code == 204

        with session_factory() as db:
            assert db.scalar(select(func.count(LinkedAccount.id))) == 0
            assert db.scalar(select(func.count(ArchiveSyncState.id))) == 0
            assert db.scalar(select(func.count(SyncRun.id))) == 0
            assert db.scalar(select(func.count(Game.id))) == 0
            assert db.scalar(select(func.count(GamePly.id))) == 0


def test_lifespan_reconciles_stale_running_sync_on_startup(
    session_factory: sessionmaker[Session],
    valid_settings: Settings,
) -> None:
    with session_factory() as db:
        user = ensure_default_local_user(db)
        account = LinkedAccount(
            user_id=user.id,
            platform="chesscom",
            normalized_username=TEST_USERNAME,
            display_username=TEST_DISPLAY_USERNAME,
        )
        db.add(account)
        db.commit()
        db.refresh(account)
        stale = SyncRun(
            user_id=user.id,
            linked_account_id=account.id,
            mode="incremental",
            status="running",
            archives_processed=1,
        )
        db.add(stale)
        db.commit()
        stale_id = stale.id
        account_id = account.id

    app = _build_test_app(settings=valid_settings, session_factory=session_factory)
    with TestClient(app) as client:
        latest = client.get(f"/api/accounts/{account_id}/sync-runs/latest").json()
        assert latest["id"] == stale_id
        assert latest["status"] == "partial"
        assert latest["finished_at"] is not None


def test_games_filters_search_date_validation_detail_and_1000_game_performance(
    session_factory: sessionmaker[Session],
    valid_settings: Settings,
) -> None:
    # Seed rich games + 1,000 games for SC-006 performance verification
    with session_factory() as db:
        user = ensure_default_local_user(db)
        account = LinkedAccount(
            user_id=user.id,
            platform="chesscom",
            normalized_username=TEST_USERNAME,
            display_username=TEST_DISPLAY_USERNAME,
        )
        db.add(account)
        db.commit()
        db.refresh(account)

        # 3 handcrafted games with distinct metadata + plies on first one
        g1 = Game(
            user_id=user.id,
            linked_account_id=account.id,
            platform="chesscom",
            external_game_id="hand-1",
            external_url="https://www.chess.com/game/live/1",
            played_at=datetime(2025, 12, 1, 23, 59, 59, tzinfo=UTC),
            time_class="rapid",
            time_control="600",
            rated=True,
            rules="chess",
            initial_fen=None,
            player_color="white",
            white_username="AlicePlayer",
            white_rating=1540,
            black_username="MagnusRival",
            black_rating=1530,
            player_result="win",
            termination="resigned",
            eco_code="C50",
            opening_name="Italian Game",
            ply_count=3,
            pgn=make_rapid_win_with_clocks()["pgn"],
            analysis_status="pending",
        )
        g2 = Game(
            user_id=user.id,
            linked_account_id=account.id,
            platform="chesscom",
            external_game_id="hand-2",
            external_url="https://www.chess.com/game/live/2",
            played_at=datetime(2025, 11, 15, 0, 0, 0, tzinfo=UTC),
            time_class="blitz",
            time_control="180+2",
            rated=True,
            rules="chess",
            initial_fen=None,
            player_color="black",
            white_username="HikaruFoe",
            white_rating=1680,
            black_username="AlicePlayer",
            black_rating=1532,
            player_result="loss",
            termination="timeout",
            eco_code="B90",
            opening_name="Sicilian Defense Najdorf Variation",
            ply_count=4,
            pgn=make_blitz_increment_loss()["pgn"],
            analysis_status="pending",
        )
        g3 = Game(
            user_id=user.id,
            linked_account_id=account.id,
            platform="chesscom",
            external_game_id="hand-3",
            external_url="https://www.chess.com/game/daily/3",
            played_at=datetime(2025, 10, 10, 12, 0, 0, tzinfo=UTC),
            time_class="daily",
            time_control="1/259200",
            rated=False,
            rules="chess",
            initial_fen=None,
            player_color="white",
            white_username="AlicePlayer",
            white_rating=1600,
            black_username="DailyBuddy",
            black_rating=1590,
            player_result="draw",
            termination="agreed",
            eco_code="D02",
            opening_name="Queen's Pawn Game",
            ply_count=4,
            pgn=make_daily_game_with_multiday_clocks()["pgn"],
            analysis_status="pending",
        )
        db.add_all([g1, g2, g3])
        db.flush()

        # Insert plies out-of-order to verify GET /api/games/{id} orders ascending
        db.add_all(
            [
                GamePly(
                    game_id=g1.id,
                    ply_number=2,
                    side_to_move="black",
                    san="e5",
                    uci="e7e5",
                    fen="rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
                    clock_remaining_sec=597.0,
                    time_spent_sec=None,
                ),
                GamePly(
                    game_id=g1.id,
                    ply_number=1,
                    side_to_move="white",
                    san="e4",
                    uci="e2e4",
                    fen="rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
                    clock_remaining_sec=598.5,
                    time_spent_sec=None,
                ),
                GamePly(
                    game_id=g1.id,
                    ply_number=3,
                    side_to_move="white",
                    san="Nf3",
                    uci="g1f3",
                    fen="rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2",
                    clock_remaining_sec=593.5,
                    time_spent_sec=5.0,
                ),
            ]
        )

        # Add 1,000 bulk historical games from 2024 to test SC-006 pagination & filter latency
        base_ts = datetime(2024, 1, 1, 0, 0, 0, tzinfo=UTC)
        bulk_games = [
            Game(
                user_id=user.id,
                linked_account_id=account.id,
                platform="chesscom",
                external_game_id=f"bulk-{i}",
                external_url=f"https://www.chess.com/game/live/9000{i}",
                played_at=base_ts + timedelta(hours=i),
                time_class=("bullet", "blitz", "rapid", "daily")[i % 4],
                time_control="180",
                rated=True,
                rules="chess",
                initial_fen=None,
                player_color="white" if i % 2 == 0 else "black",
                white_username="AlicePlayer" if i % 2 == 0 else f"BulkOpp{i}",
                white_rating=1500,
                black_username=f"BulkOpp{i}" if i % 2 == 0 else "AlicePlayer",
                black_rating=1500,
                player_result=("win", "loss", "draw")[i % 3],
                termination="resigned" if i % 3 != 2 else "agreed",
                eco_code="C20",
                opening_name="King's Pawn Opening",
                ply_count=20,
                pgn='[Event "Bulk"]\n[Result "1-0"]\n\n1. e4 e5 1-0',
                analysis_status="pending",
            )
            for i in range(1000)
        ]
        db.add_all(bulk_games)
        db.commit()
        g1_id = g1.id

    app = _build_test_app(settings=valid_settings, session_factory=session_factory)
    with TestClient(app) as client:
        # 422 when date_from > date_to
        resp_bad_date = client.get("/api/games?date_from=2025-12-02&date_to=2025-12-01")
        assert resp_bad_date.status_code == 422
        assert "Start date must be on or before end date." in resp_bad_date.json()["detail"]

        # Default listing: reverse-chronological, page_size=25, total=1003, total_pages=41
        t0 = time.perf_counter()
        resp_list = client.get("/api/games")
        elapsed = time.perf_counter() - t0
        assert resp_list.status_code == 200
        assert elapsed < 1.0  # SC-006
        data = resp_list.json()
        assert data["total"] == 1003
        assert data["page"] == 1
        assert data["page_size"] == 25
        assert data["total_pages"] == 41
        assert [item["external_game_id"] for item in data["items"][:3]] == [
            "hand-1",
            "hand-2",
            "hand-3",
        ]
        # Computed fields verified
        assert data["items"][0]["opponent_username"] == "MagnusRival"
        assert data["items"][0]["player_rating"] == 1540
        assert data["items"][0]["move_count"] == 2  # (3 + 1) // 2

        # Combined filters + inclusive UTC calendar dates
        resp_filtered = client.get(
            "/api/games?time_class=blitz&color=black&result=loss"
            "&date_from=2025-11-15&date_to=2025-11-15&search=najdorf"
        )
        assert resp_filtered.status_code == 200
        f_data = resp_filtered.json()
        assert f_data["total"] == 1
        assert f_data["items"][0]["external_game_id"] == "hand-2"

        # Search by ECO code (case-insensitive)
        assert client.get("/api/games?search=b90").json()["total"] == 1

        # Search by opponent username works and does NOT match player's own username
        assert client.get("/api/games?search=magnusrival").json()["total"] == 1
        assert client.get("/api/games?search=aliceplayer").json()["total"] == 0

        # Inclusive upper bound 2025-12-01 includes 23:59:59Z
        assert (
            client.get("/api/games?date_from=2025-12-01&date_to=2025-12-01").json()["total"] == 1
        )

        # Single-game detail with ordered plies
        resp_detail = client.get(f"/api/games/{g1_id}")
        assert resp_detail.status_code == 200
        detail = resp_detail.json()
        assert detail["id"] == g1_id
        assert detail["pgn"].startswith('[Event "Live Chess"]')
        assert [p["ply_number"] for p in detail["plies"]] == [1, 2, 3]
        assert detail["plies"][0]["san"] == "e4"
        assert detail["plies"][2]["time_spent_sec"] == 5.0

        # Missing game -> 404
        assert client.get("/api/games/999999").status_code == 404


def test_games_search_escapes_literal_underscore_and_percent_wildcards(
    session_factory: sessionmaker[Session],
    valid_settings: Settings,
) -> None:
    with session_factory() as db:
        user = ensure_default_local_user(db)
        account = LinkedAccount(
            user_id=user.id,
            platform="chesscom",
            normalized_username=TEST_USERNAME,
            display_username=TEST_DISPLAY_USERNAME,
        )
        db.add(account)
        db.commit()
        db.refresh(account)

        base_dt = datetime(2025, 12, 1, 12, 0, 0, tzinfo=UTC)
        db.add_all(
            [
                Game(
                    user_id=user.id,
                    linked_account_id=account.id,
                    platform="chesscom",
                    external_game_id="wild-1",
                    external_url="https://www.chess.com/game/live/301",
                    played_at=base_dt,
                    time_class="rapid",
                    time_control="600",
                    rated=True,
                    rules="chess",
                    player_color="white",
                    white_username="AlicePlayer",
                    black_username="pro_player_1",
                    player_result="win",
                    termination="resigned",
                    eco_code="C50",
                    opening_name="100% Winning Gambit",
                    ply_count=2,
                    pgn='[Event "Live"]\n[Result "1-0"]\n\n1. e4 e5 1-0',
                ),
                Game(
                    user_id=user.id,
                    linked_account_id=account.id,
                    platform="chesscom",
                    external_game_id="wild-2",
                    external_url="https://www.chess.com/game/live/302",
                    played_at=base_dt + timedelta(minutes=1),
                    time_class="rapid",
                    time_control="600",
                    rated=True,
                    rules="chess",
                    player_color="white",
                    white_username="AlicePlayer",
                    black_username="proXplayerX1",
                    player_result="loss",
                    termination="resigned",
                    eco_code="C50",
                    opening_name="100X Winning Gambit",
                    ply_count=2,
                    pgn='[Event "Live"]\n[Result "0-1"]\n\n1. e4 e5 0-1',
                ),
            ]
        )
        db.commit()

    app = _build_test_app(settings=valid_settings, session_factory=session_factory)
    with TestClient(app) as client:
        # Literal '_' matches only pro_player_1, NOT proXplayerX1
        resp_under = client.get("/api/games", params={"search": "pro_player"})
        assert resp_under.status_code == 200
        assert [g["external_game_id"] for g in resp_under.json()["items"]] == ["wild-1"]

        # Literal '%' matches only '100% Winning Gambit', NOT '100X Winning Gambit'
        resp_pct = client.get("/api/games", params={"search": "100%"})
        assert resp_pct.status_code == 200
        assert [g["external_game_id"] for g in resp_pct.json()["items"]] == ["wild-1"]

        # Bare '%' must NOT act as wildcard matching all games
        resp_bare_pct = client.get("/api/games", params={"search": "%"})
        assert resp_bare_pct.status_code == 200
        assert [g["external_game_id"] for g in resp_bare_pct.json()["items"]] == ["wild-1"]


def test_connect_returns_502_on_non_json_upstream_response(
    session_factory: sessionmaker[Session],
    valid_settings: Settings,
) -> None:
    def html_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>Not JSON</html>")

    app = _build_test_app(
        settings=valid_settings,
        session_factory=session_factory,
        transport=httpx.MockTransport(html_handler),
    )
    with TestClient(app) as client:
        resp = client.post("/api/accounts/chesscom", json={"username": "AlicePlayer"})
        assert resp.status_code == 502
        assert "Invalid JSON" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_reads_stay_responsive_and_concurrent_sync_triggers_single_flight(
    session_factory: sessionmaker[Session],
    valid_settings: Settings,
) -> None:
    with session_factory() as db:
        user = ensure_default_local_user(db)
        account = LinkedAccount(
            user_id=user.id,
            platform="chesscom",
            normalized_username=TEST_USERNAME,
            display_username=TEST_DISPLAY_USERNAME,
        )
        db.add(account)
        db.commit()
        account_id = account.id

    base = "https://api.chess.com/pub/player/aliceplayer/games"
    archive_dec = f"{base}/2025/12"
    archive_fetch_started = asyncio.Event()
    allow_archive_finish = asyncio.Event()

    async def slow_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/games/archives"):
            return httpx.Response(200, json={"archives": [archive_dec]})
        if url == archive_dec:
            archive_fetch_started.set()
            await allow_archive_finish.wait()
            return httpx.Response(
                200,
                headers={"ETag": '"etag-dec-live"'},
                json={"games": [make_rapid_win_with_clocks()]},
            )
        return httpx.Response(404)

    app = _build_test_app(
        settings=valid_settings,
        session_factory=session_factory,
        transport=httpx.MockTransport(slow_handler),
    )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Fire 3 concurrent POST /sync requests -> exactly one 202, two 200 already_running=True
        r1, r2, r3 = await asyncio.gather(
            client.post(f"/api/accounts/{account_id}/sync"),
            client.post(f"/api/accounts/{account_id}/sync"),
            client.post(f"/api/accounts/{account_id}/sync"),
        )
        responses = [r1, r2, r3]
        statuses = sorted(r.status_code for r in responses)
        assert statuses == [200, 200, 202]
        run_ids = {r.json()["id"] for r in responses}
        assert len(run_ids) == 1
        already_flags = sorted(r.json()["already_running"] for r in responses)
        assert already_flags == [False, True, True]

        # Wait until sync is actively awaiting upstream HTTP archive fetch
        await asyncio.wait_for(archive_fetch_started.wait(), timeout=2.0)

        # Read endpoints MUST stay responsive while sync is mid-flight (B1)
        health_resp, latest_resp = await asyncio.wait_for(
            asyncio.gather(
                client.get("/api/health"),
                client.get(f"/api/accounts/{account_id}/sync-runs/latest"),
            ),
            timeout=2.0,
        )
        assert health_resp.status_code == 200
        assert health_resp.json()["status"] == "ok"
        assert latest_resp.status_code == 200
        assert latest_resp.json()["status"] == "running"

        # Release archive fetch and wait for completion
        allow_archive_finish.set()
        await app.state.sync_manager.wait_for_account(account_id)

        final_resp = await client.get(f"/api/accounts/{account_id}/sync-runs/latest")
        assert final_resp.status_code == 200
        assert final_resp.json()["status"] == "completed"
        assert final_resp.json()["games_imported"] == 1

    with session_factory() as db:
        assert db.scalar(select(func.count(SyncRun.id))) == 1


def test_games_local_timezone_played_from_to_filter(
    session_factory: sessionmaker[Session],
    valid_settings: Settings,
) -> None:
    """Browser local calendar dates converted to UTC bounds filter accurately across daylines."""
    with session_factory() as db:
        user = ensure_default_local_user(db)
        account = LinkedAccount(
            user_id=user.id,
            platform="chesscom",
            normalized_username="aliceplayer",
            display_username="AlicePlayer",
            platform_profile_url="https://www.chess.com/member/AlicePlayer",
        )
        db.add(account)
        db.flush()

        # Played at 2025-12-01 23:00 UTC = 2025-12-02 01:00 in UTC+2 (Cairo)
        db.add(
            Game(
                user_id=user.id,
                linked_account_id=account.id,
                platform="chesscom",
                external_game_id="tz-late-utc",
                external_url="https://www.chess.com/game/live/7771",
                played_at=datetime(2025, 12, 1, 23, 0, 0, tzinfo=UTC),
                time_class="rapid",
                time_control="600",
                rated=True,
                rules="chess",
                initial_fen=None,
                player_color="white",
                white_username="AlicePlayer",
                white_rating=1500,
                black_username="OppLate",
                black_rating=1500,
                player_result="win",
                termination="resigned",
                eco_code="C50",
                opening_name="Italian Game",
                ply_count=20,
                pgn='[Event "TZ"]\n[Result "1-0"]\n\n1. e4 e5 1-0',
                analysis_status="pending",
            )
        )
        db.commit()

    app = _build_test_app(settings=valid_settings, session_factory=session_factory)
    with TestClient(app) as client:
        # Local Dec 2 in UTC+2 spans 2025-12-01T22:00:00Z .. 2025-12-02T21:59:59.999Z
        resp = client.get(
            "/api/games",
            params={
                "played_from": "2025-12-01T22:00:00.000Z",
                "played_to": "2025-12-02T21:59:59.999Z",
            },
        )
        assert resp.status_code == 200
        assert resp.json()["total"] == 1
        assert resp.json()["items"][0]["external_game_id"] == "tz-late-utc"

        # Invalid played_from > played_to returns 422
        bad = client.get(
            "/api/games",
            params={
                "played_from": "2025-12-03T00:00:00.000Z",
                "played_to": "2025-12-01T23:59:59.999Z",
            },
        )
        assert bad.status_code == 422
        assert "Start date must be on or before end date." in bad.json()["detail"]
