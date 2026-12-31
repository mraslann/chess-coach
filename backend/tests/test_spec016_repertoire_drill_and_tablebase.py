"""Unit & API tests for Spec 016 Active Repertoire Trainer & 7-Piece Syzygy Tablebase."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import chess
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.analytics.repertoire_tree import build_repertoire_drill, clear_repertoire_cache
from app.api import ensure_default_local_user
from app.config import Settings
from app.db import Base
from app.engine.health import EngineHealthResult
from app.engine.tablebase import (
    InvalidTablebaseFenError,
    clear_tablebase_cache,
    lookup_tablebase,
)
from app.main import create_app
from app.models import Game, GamePly, LinkedAccount


def _seed_repertoire_db() -> tuple[TestClient, sessionmaker[Session], int]:
    clear_repertoire_cache()
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    with sf() as db:
        user = ensure_default_local_user(db)
        acct = LinkedAccount(
            user_id=user.id,
            platform="chesscom",
            normalized_username="drillplayer",
            display_username="DrillPlayer",
        )
        db.add(acct)
        db.flush()

        base_dt = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)

        def add_game(
            idx: int,
            uci_moves: list[str],
            *,
            result: str = "win",
            opening: str = "Sicilian Defense",
            eco: str = "B20",
            leak_ply: int | None = None,
            leak_best_san: str | None = None,
        ) -> None:
            game = Game(
                user_id=user.id,
                linked_account_id=acct.id,
                platform="chesscom",
                external_game_id=f"rep-drill-{idx}",
                external_url=f"https://www.chess.com/game/live/{idx}",
                played_at=base_dt + timedelta(hours=idx),
                time_class="rapid",
                time_control="600",
                rated=True,
                rules="chess",
                player_color="white",
                white_username="DrillPlayer",
                black_username=f"Opp{idx}",
                player_result=result,
                termination="checkmated",
                opening_name=opening,
                eco_code=eco,
                ply_count=len(uci_moves),
                analysis_status="analyzed",
                pgn="1. e4 c5 *",
            )
            db.add(game)
            db.flush()

            board = chess.Board()
            for ply_idx, uci in enumerate(uci_moves, start=1):
                mv = chess.Move.from_uci(uci)
                san = board.san(mv)
                is_player_move = (ply_idx % 2) == 1
                is_leak = leak_ply == ply_idx
                board.push(mv)
                db.add(
                    GamePly(
                        game_id=game.id,
                        ply_number=ply_idx,
                        side_to_move="white" if is_player_move else "black",
                        san=san,
                        uci=uci,
                        fen=board.fen(),
                        phase="opening",
                        eval_cp=-120 if is_leak else 25,
                        win_prob_loss=14.5 if is_leak else 1.2,
                        classification="blunder" if is_leak else "best",
                        best_move_san=leak_best_san if is_leak else san,
                    )
                )

        # 3 games with a recurring leak at ply 5: 1. e4 c5 2. Nf3 Nc6 3. Bc4? (engine prefers d4)
        for i in range(3):
            add_game(
                i + 1,
                ["e2e4", "c7c5", "g1f3", "b8c6", "f1c4", "e7e6"],
                result="loss",
                opening="Sicilian Defense: Bowdler Attack",
                eco="B30",
                leak_ply=5,
                leak_best_san="d4",
            )

        # 2 healthy games where opponent plays 2...d6 and player plays 3. d4
        for i in range(2):
            add_game(
                i + 10,
                ["e2e4", "c7c5", "g1f3", "d7d6", "d2d4", "c5d4", "f3d4"],
                result="win",
                opening="Sicilian Defense: Open",
                eco="B50",
            )

        db.commit()
        user_id = user.id

    app = create_app(
        settings=Settings(auth_mode="local"),
        session_factory=sf,
        engine_health_fn=lambda: EngineHealthResult(ok=True, name="Stockfish", path="/sf"),
    )
    return TestClient(app), sf, user_id


def test_tablebase_eligibility_inversion_and_lru_cache() -> None:
    clear_tablebase_cache()

    # > 7 pieces: ineligible, zero HTTP calls
    called = 0

    def _fail_transport(_req: httpx.Request) -> httpx.Response:
        nonlocal called
        called += 1
        return httpx.Response(500)

    res_start = asyncio.run(
        lookup_tablebase(
            chess.STARTING_FEN,
            transport=httpx.MockTransport(_fail_transport),
        )
    )
    assert res_start.eligible is False
    assert res_start.available is False
    assert res_start.reason == "too_many_pieces"
    assert called == 0

    # Invalid FEN raises InvalidTablebaseFenError
    with pytest.raises(InvalidTablebaseFenError):
        asyncio.run(lookup_tablebase("not-a-valid-fen"))

    # Valid 4-piece endgame: K+P vs K+R (mocked Lichess payload)
    # Remember Lichess move category is from OPPONENT's POV after the move!
    endgame_fen = "8/4P3/4K3/8/8/8/8/4k3 w - - 0 1"
    hits = 0

    def _ok_transport(req: httpx.Request) -> httpx.Response:
        nonlocal hits
        hits += 1
        assert str(req.url).startswith("https://tablebase.lichess.ovh/standard")
        return httpx.Response(
            200,
            json={
                "category": "win",
                "dtz": 1,
                "dtm": 11,
                "checkmate": False,
                "stalemate": False,
                "insufficient_material": False,
                "moves": [
                    {
                        "uci": "e7e8q",
                        "san": "e8=Q",
                        "category": "loss",
                        "dtz": -10,
                        "dtm": -10,
                        "zeroing": True,
                        "checkmate": False,
                        "stalemate": False,
                        "insufficient_material": False,
                    },
                    {
                        "uci": "e6f6",
                        "san": "Kf6",
                        "category": "draw",
                        "dtz": 0,
                        "dtm": None,
                        "zeroing": False,
                        "checkmate": False,
                        "stalemate": False,
                        "insufficient_material": False,
                    },
                ],
            },
        )

    transport = httpx.MockTransport(_ok_transport)
    first = asyncio.run(lookup_tablebase(endgame_fen, transport=transport))
    second = asyncio.run(lookup_tablebase(endgame_fen, transport=transport))

    assert hits == 1  # LRU cache served the 2nd lookup
    assert first.eligible is True
    assert first.available is True
    assert first.piece_count == 3
    assert first.category == "win"
    assert first.dtz == 1
    assert first.dtm == 11
    assert [m.san for m in first.moves] == ["e8=Q", "Kf6"]
    assert first.moves[0].category == "win"  # inverted from opponent 'loss'
    assert first.moves[1].category == "draw"
    assert second.category == "win"


def test_tablebase_api_endpoint_validation_and_ineligibility() -> None:
    clear_tablebase_cache()
    client, _sf, _uid = _seed_repertoire_db()

    bad = client.get("/api/analysis/tablebase", params={"fen": "invalid fen string"})
    assert bad.status_code == 422

    too_many = client.get("/api/analysis/tablebase", params={"fen": chess.STARTING_FEN})
    assert too_many.status_code == 200
    body = too_many.json()
    assert body["eligible"] is False
    assert body["piece_count"] == 32
    assert body["reason"] == "too_many_pieces"


def test_repertoire_drill_line_and_leaks_modes() -> None:
    client, sf, user_id = _seed_repertoire_db()

    with sf() as db:
        leaks_res = build_repertoire_drill(db, user_id=user_id, color="white", mode="leaks")
        assert len(leaks_res.lines) == 1
        leak_line = leaks_res.lines[0]
        assert leak_line.is_leak_drill is True
        assert leak_line.setup_moves_uci == ["e2e4", "c7c5", "g1f3"]
        assert len(leak_line.steps) == 2
        assert leak_line.steps[0].actor == "opponent"
        assert leak_line.steps[0].move_uci == "b8c6"
        assert leak_line.steps[1].actor == "player"
        assert leak_line.steps[1].move_uci == "d2d4"
        assert leak_line.steps[1].avoid_uci == "f1c4"
        assert leak_line.steps[1].avoid_san == "Bc4"

    # API test for line mode starting after 1. e4 c5 2. Nf3
    api_res = client.get(
        "/api/overview/repertoire-drill",
        params={"color": "white", "moves_uci": "e2e4,c7c5,g1f3", "mode": "line"},
    )
    assert api_res.status_code == 200, api_res.text
    data = api_res.json()
    assert data["color"] == "white"
    assert data["mode"] == "line"
    assert len(data["lines"]) == 2
    # Leak-fixing branch (vs. Nc6 -> d4 avoiding Bc4) should be prioritized first
    assert data["lines"][0]["is_leak_drill"] is True
    assert data["lines"][0]["steps"][0]["move_san"] == "Nc6"
    assert data["lines"][0]["steps"][1]["move_san"] == "d4"
    # Healthy branch (vs. d6 -> d4 -> Nxd4)
    assert data["lines"][1]["steps"][0]["move_san"] == "d6"
    assert data["lines"][1]["steps"][1]["move_san"] == "d4"

    # Invalid move path -> 422
    bad_path = client.get(
        "/api/overview/repertoire-drill",
        params={"color": "white", "moves_uci": "e2e5"},
    )
    assert bad_path.status_code == 422


def test_repertoire_drill_completion_persists_and_rotates_completed_lines() -> None:
    client, _sf, _uid = _seed_repertoire_db()

    initial = client.get(
        "/api/overview/repertoire-drill",
        params={"color": "white", "moves_uci": "e2e4,c7c5,g1f3", "mode": "line"},
    )
    assert initial.status_code == 200, initial.text
    first_data = initial.json()
    assert first_data["saved_summary"]["practiced_lines"] == 0
    assert len(first_data["lines"]) == 2
    first_line = first_data["lines"][0]
    second_line = first_data["lines"][1]
    assert first_line["line_key"]
    assert first_line["progress_status"] == "new"

    # Complete the first line cleanly -> persisted as 'learning' with due_at in future
    c1 = client.post(
        "/api/overview/repertoire-drill/complete",
        json={
            "color": "white",
            "mode": "line",
            "line_key": first_line["line_key"],
            "opening_name": first_line["opening_name"],
            "clean": True,
        },
    )
    assert c1.status_code == 200, c1.text
    c1_body = c1.json()
    assert c1_body["status"] == "learning"
    assert c1_body["attempts_count"] == 1
    assert c1_body["clean_completions_count"] == 1
    assert c1_body["saved_summary"]["practiced_lines"] == 1
    assert c1_body["saved_summary"]["mastered_lines"] == 0

    # Re-fetching the drill now surfaces the fresh unpracticed line FIRST
    reloaded = client.get(
        "/api/overview/repertoire-drill",
        params={"color": "white", "moves_uci": "e2e4,c7c5,g1f3", "mode": "line"},
    )
    assert reloaded.status_code == 200
    reloaded_data = reloaded.json()
    assert reloaded_data["saved_summary"]["practiced_lines"] == 1
    assert reloaded_data["lines"][0]["line_key"] == second_line["line_key"]
    assert reloaded_data["lines"][1]["line_key"] == first_line["line_key"]
    assert reloaded_data["lines"][1]["progress_status"] == "learning"
    assert reloaded_data["lines"][1]["clean_completions_count"] == 1

    # Two more clean completions graduate the line to 'mastered' (3-solve mastery)
    c2 = client.post(
        "/api/overview/repertoire-drill/complete",
        json={
            "color": "white",
            "mode": "line",
            "line_key": first_line["line_key"],
            "clean": True,
        },
    )
    assert c2.status_code == 200 and c2.json()["status"] == "review"
    c3 = client.post(
        "/api/overview/repertoire-drill/complete",
        json={
            "color": "white",
            "mode": "line",
            "line_key": first_line["line_key"],
            "clean": True,
        },
    )
    assert c3.status_code == 200
    assert c3.json()["status"] == "mastered"
    assert c3.json()["saved_summary"]["mastered_lines"] == 1
