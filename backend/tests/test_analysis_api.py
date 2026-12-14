"""API contract tests for /api/analysis/* and enriched /api/games/* endpoints (T012)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.api import ensure_default_local_user
from app.config import Settings
from app.engine.health import EngineHealthResult
from app.main import create_app
from app.models import AnalysisJob, Game, GamePly, LinkedAccount
from app.worker import AnalysisWorker
from tests.test_analysis_queue_and_worker import FakeEngineAnalyzer, _seed_account_and_games


def _make_client(
    valid_settings: Settings,
    session_factory: sessionmaker[Session],
    healthy_engine_probe: EngineHealthResult,
) -> TestClient:
    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
    )
    return TestClient(app)


def test_analysis_status_settings_single_enqueue_batch_and_enriched_games_api(
    valid_settings: Settings,
    session_factory: sessionmaker[Session],
    healthy_engine_probe: EngineHealthResult,
) -> None:
    with session_factory() as db:
        _, _, games = _seed_account_and_games(db, count=3)
        g1_id, g2_id = games[0].id, games[1].id

    with _make_client(valid_settings, session_factory, healthy_engine_probe) as client:
        # 1. Initial status
        res = client.get("/api/analysis/status")
        assert res.status_code == 200
        data = res.json()
        assert data == {
            "total_games": 3,
            "analyzed_games": 0,
            "queued_games": 0,
            "running_games": 0,
            "pending_games": 3,
            "failed_games": 0,
            "background_paused": False,
            "default_depth": valid_settings.stockfish_standard_depth,
            "min_depth": valid_settings.analysis_min_depth,
            "max_depth": valid_settings.analysis_max_depth,
            "default_depth_preset": "standard",
            "standard_depth": valid_settings.stockfish_standard_depth,
            "deep_depth": valid_settings.stockfish_deep_depth,
            "active_game_id": None,
            "coaching_level": "auto",
            "active_coaching_band": "club",
        }

        # 2. PATCH settings (partial updates preserve omitted fields)
        patch1 = client.patch("/api/analysis/settings", json={"background_paused": True})
        assert patch1.status_code == 200
        assert patch1.json()["background_paused"] is True
        assert patch1.json()["default_depth_preset"] == "standard"

        patch2 = client.patch("/api/analysis/settings", json={"default_depth_preset": "deep"})
        assert patch2.status_code == 200
        assert patch2.json()["background_paused"] is True
        assert patch2.json()["default_depth_preset"] == "deep"

        # Reset back to standard + unpaused
        patch3 = client.patch(
            "/api/analysis/settings",
            json={"background_paused": False, "default_depth_preset": "standard"},
        )
        assert patch3.status_code == 200
        assert patch3.json()["background_paused"] is False
        assert patch3.json()["default_depth_preset"] == "standard"

        # 3. Enqueue missing game -> 404
        assert client.post("/api/analysis/games/999999").status_code == 404

        # 4. Enqueue g1 with empty body -> uses default preset (standard) at high priority
        enq = client.post(f"/api/analysis/games/{g1_id}")
        assert enq.status_code == 200
        enq_body = enq.json()
        assert enq_body["game_id"] == g1_id
        assert enq_body["analysis_status"] == "queued"
        assert enq_body["priority"] == 10
        assert enq_body["depth_preset"] == "standard"
        assert enq_body["target_depth"] == valid_settings.stockfish_standard_depth
        assert enq_body["action"] == "enqueued"

        # Game detail while queued includes analysis_target_depth and null summary
        detail_queued = client.get(f"/api/games/{g1_id}")
        assert detail_queued.status_code == 200
        dq_json = detail_queued.json()
        assert dq_json["analysis_status"] == "queued"
        assert dq_json["analysis_target_depth"] == valid_settings.stockfish_standard_depth
        assert dq_json["analysis_summary"] is None
        assert dq_json["analysis_error"] is None

        # 5. Process g1 via worker
        worker = AnalysisWorker(
            session_factory=session_factory,
            settings=valid_settings,
            analyzer=FakeEngineAnalyzer(),
        )
        assert worker.process_once() is True

        # 6. Enriched GET /api/games list & detail after completion
        list_res = client.get("/api/games")
        assert list_res.status_code == 200
        items_by_id = {item["id"]: item for item in list_res.json()["items"]}
        assert items_by_id[g1_id]["analysis_status"] == "analyzed"
        assert items_by_id[g1_id]["player_accuracy"] is not None
        assert items_by_id[g1_id]["analysis_depth"] == valid_settings.stockfish_standard_depth
        assert items_by_id[g2_id]["player_accuracy"] is None
        assert items_by_id[g2_id]["analysis_depth"] is None

        detail_res = client.get(f"/api/games/{g1_id}")
        assert detail_res.status_code == 200
        d = detail_res.json()
        assert d["analysis_status"] == "analyzed"
        assert d["analysis_target_depth"] is None
        assert d["analysis_summary"] is not None
        assert d["analysis_summary"]["analysis_depth"] == valid_settings.stockfish_standard_depth
        assert d["analysis_summary"]["engine_name"] == "FakeStockfish 17.1"
        assert len(d["plies"]) == 4
        assert d["plies"][0]["eval_win_prob_white"] is not None
        assert d["plies"][0]["classification"] in {
            "best",
            "good",
            "inaccuracy",
            "mistake",
            "blunder",
            "missed_opportunity",
        }
        assert d["plies"][0]["phase"] in {"opening", "middlegame", "endgame"}
        assert isinstance(d["plies"][0]["top_pvs"], list) and len(d["plies"][0]["top_pvs"]) >= 1

        # 7. Requesting Analyze on already-analyzed game at same depth -> already_analyzed
        noop = client.post(f"/api/analysis/games/{g1_id}", json={"depth_preset": "standard"})
        assert noop.status_code == 200
        assert noop.json()["action"] == "already_analyzed"

        # 8. Requesting Deep upgrade on Standard-analyzed game -> enqueued at depth 20
        deep_up = client.post(f"/api/analysis/games/{g1_id}", json={"depth_preset": "deep"})
        assert deep_up.status_code == 200
        assert deep_up.json()["action"] == "enqueued"
        assert deep_up.json()["target_depth"] == valid_settings.stockfish_deep_depth

        # 9. Batch enqueue remaining pending games (g2, g3)
        batch = client.post("/api/analysis/batch", json={"scope": "latest_50"})
        assert batch.status_code == 200
        b = batch.json()
        assert b["enqueued_count"] == 2
        assert b["depth_preset"] == "standard"
        assert b["target_depth"] == valid_settings.stockfish_standard_depth
        assert b["status"]["queued_games"] == 3  # g1 (deep) + g2 + g3

        # 10. Promoting already-queued g2 -> action == "promoted"
        promo = client.post(f"/api/analysis/games/{g2_id}", json={"depth_preset": "deep"})
        assert promo.status_code == 200
        assert promo.json()["action"] == "promoted"
        assert promo.json()["priority"] == 10
        assert promo.json()["target_depth"] == valid_settings.stockfish_deep_depth


def test_failed_game_detail_exposes_analysis_error(
    valid_settings: Settings,
    session_factory: sessionmaker[Session],
    healthy_engine_probe: EngineHealthResult,
) -> None:
    with session_factory() as db:
        user = ensure_default_local_user(db)
        account = LinkedAccount(
            user_id=user.id,
            platform="chesscom",
            normalized_username="erruser",
            display_username="ErrUser",
        )
        db.add(account)
        db.flush()
        game = Game(
            user_id=user.id,
            linked_account_id=account.id,
            platform="chesscom",
            external_game_id="failed-1",
            external_url="https://www.chess.com/game/live/failed-1",
            played_at=datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC),
            time_class="rapid",
            time_control="600",
            rated=True,
            rules="chess",
            player_color="white",
            white_username="ErrUser",
            black_username="Opp",
            player_result="loss",
            termination="resigned",
            ply_count=1,
            pgn='[Event "Test"]\n\n1. e4 0-1',
            analysis_status="failed",
            plies=[
                GamePly(
                    ply_number=1,
                    side_to_move="white",
                    san="e4",
                    uci="e2e4",
                    fen="rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
                )
            ],
        )
        db.add(game)
        db.flush()
        db.add(
            AnalysisJob(
                user_id=user.id,
                game_id=game.id,
                priority=10,
                depth_preset="standard",
                target_depth=14,
                status="failed",
                attempts=3,
                max_attempts=3,
                finished_at=datetime(2026, 12, 1, 12, 1, 0, tzinfo=UTC) + timedelta(seconds=10),
                error_message="Engine process exited unexpectedly.",
            )
        )
        db.commit()
        game_id = game.id

    with _make_client(valid_settings, session_factory, healthy_engine_probe) as client:
        res = client.get(f"/api/games/{game_id}")
        assert res.status_code == 200
        body = res.json()
        assert body["analysis_status"] == "failed"
        assert body["analysis_error"] == "Engine process exited unexpectedly."
        assert body["analysis_target_depth"] is None


def test_configurable_depth_slider_validation_persistence_and_reanalysis(
    valid_settings: Settings,
    session_factory: sessionmaker[Session],
    healthy_engine_probe: EngineHealthResult,
) -> None:
    with session_factory() as db:
        _, _, games = _seed_account_and_games(db, count=2)
        g1_id, g2_id = games[0].id, games[1].id

    with _make_client(valid_settings, session_factory, healthy_engine_probe) as client:
        # 1. Validation rejects depths < 8 or > 26 with 422
        assert client.patch("/api/analysis/settings", json={"default_depth": 7}).status_code == 422
        assert client.patch("/api/analysis/settings", json={"default_depth": 27}).status_code == 422
        assert (
            client.post(f"/api/analysis/games/{g1_id}", json={"target_depth": 7}).status_code == 422
        )
        assert (
            client.post(f"/api/analysis/games/{g1_id}", json={"target_depth": 27}).status_code
            == 422
        )
        assert (
            client.post(
                "/api/analysis/batch", json={"scope": "latest_50", "target_depth": 5}
            ).status_code
            == 422
        )

        # 2. Persist custom slider depth (12) and verify default_depth takes precedence over preset
        p1 = client.patch(
            "/api/analysis/settings",
            json={"default_depth": 12, "default_depth_preset": "deep"},
        )
        assert p1.status_code == 200
        assert p1.json()["default_depth"] == 12
        assert p1.json()["default_depth_preset"] == "standard"

        # Enqueue g1 using persisted default_depth = 12
        e1 = client.post(f"/api/analysis/games/{g1_id}")
        assert e1.status_code == 200
        assert e1.json()["target_depth"] == 12
        assert e1.json()["depth_preset"] == "standard"

        analyzer = FakeEngineAnalyzer()
        worker = AnalysisWorker(
            session_factory=session_factory,
            settings=valid_settings,
            analyzer=analyzer,
        )
        assert worker.process_once() is True
        # Depth 12 (< 18) uses standard timeout (8.0s)
        assert analyzer.calls[-1]["depth"] == 12
        assert (
            analyzer.calls[-1]["timeout_sec"]
            == valid_settings.stockfish_standard_timeout_ms / 1000.0
        )

        # 3. Raise default_depth to 18 and verify re-analysis at deeper custom depth 18 & 22
        p2 = client.patch("/api/analysis/settings", json={"default_depth": 18})
        assert p2.status_code == 200
        assert p2.json()["default_depth"] == 18
        assert p2.json()["default_depth_preset"] == "deep"

        re18 = client.post(f"/api/analysis/games/{g1_id}", json={"target_depth": 18})
        assert re18.status_code == 200
        assert re18.json()["action"] == "enqueued"
        assert re18.json()["target_depth"] == 18
        assert re18.json()["depth_preset"] == "deep"

        assert worker.process_once() is True
        # Depth 18 (>= 18) uses deep hang-protection timeout (20.0s)
        assert analyzer.calls[-1]["depth"] == 18
        assert (
            analyzer.calls[-1]["timeout_sec"]
            == valid_settings.stockfish_deep_timeout_ms / 1000.0
        )

        detail = client.get(f"/api/games/{g1_id}").json()
        assert detail["analysis_summary"]["analysis_depth"] == 18

        # Same depth (18) without force -> idempotent no-op
        same = client.post(f"/api/analysis/games/{g1_id}", json={"target_depth": 18})
        assert same.status_code == 200
        assert same.json()["action"] == "already_analyzed"

        # Custom target_depth = 22 on g2 via batch
        batch = client.post(
            "/api/analysis/batch", json={"scope": "latest_50", "target_depth": 22}
        )
        assert batch.status_code == 200
        assert batch.json()["enqueued_count"] == 1
        assert batch.json()["target_depth"] == 22
        assert batch.json()["depth_preset"] == "deep"
        assert g2_id > 0
