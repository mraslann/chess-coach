"""Tests for Personal Opening Repertoire Tree & Recurring Deviation Finder (Spec 013)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import chess
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.main import create_app
from app.models import Base, Game, GamePly, LinkedAccount, User


def _add_game_with_moves(
    db,
    *,
    user_id: int,
    account_id: int,
    platform: str,
    ext_id: str,
    played_at: datetime,
    player_color: str,
    player_result: str,
    moves_uci: list[str],
    opening_name: str = "Test Opening",
    eco_code: str = "C50",
    ply_evals: dict[int, tuple[int, float, str, str | None]] | None = None,
) -> int:
    """Create a Game + legal GamePly rows.

    `ply_evals[ply_number] = (eval_cp_white, win_prob_loss, classification, best_move_san)`
    """
    board = chess.Board()
    game = Game(
        user_id=user_id,
        linked_account_id=account_id,
        platform=platform,
        external_game_id=ext_id,
        external_url="",
        played_at=played_at,
        time_class="blitz",
        time_control="180+2",
        rated=True,
        rules="chess",
        initial_fen=None,
        player_color=player_color,
        white_username="Hero" if player_color == "white" else f"Opp{ext_id}",
        white_rating=1550,
        black_username=f"Opp{ext_id}" if player_color == "white" else "Hero",
        black_rating=1540,
        player_result=player_result,
        termination="win" if player_result == "win" else "resigned",
        eco_code=eco_code,
        opening_name=opening_name,
        opening_family_key="italian-game",
        pgn=" ".join(moves_uci),
        ply_count=len(moves_uci),
        analysis_status="analyzed" if ply_evals else "pending",
    )
    db.add(game)
    db.flush()

    for idx, uci in enumerate(moves_uci, start=1):
        side = "white" if board.turn == chess.WHITE else "black"
        move = chess.Move.from_uci(uci)
        san = board.san(move)
        board.push(move)
        ev = (ply_evals or {}).get(idx)
        db.add(
            GamePly(
                game_id=game.id,
                ply_number=idx,
                side_to_move=side,
                san=san,
                uci=uci,
                fen=board.fen(),
                eval_cp=ev[0] if ev else None,
                win_prob_loss=ev[1] if ev else None,
                classification=ev[2] if ev else None,
                best_move_san=ev[3] if ev else None,
            )
        )
    return game.id


def test_repertoire_tree_transpositions_leaks_and_filters(tmp_path: Path) -> None:
    db_path = tmp_path / "repertoire_tree.sqlite3"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    app = create_app(settings=Settings(auth_mode="local"), session_factory=sf)

    with TestClient(app) as client:
        now = datetime.now(UTC)
        with sf() as db:
            user = db.scalar(select(User).limit(1))
            assert user is not None
            cc_acc = LinkedAccount(
                user_id=user.id,
                platform="chesscom",
                normalized_username="hero",
                display_username="Hero",
            )
            li_acc = LinkedAccount(
                user_id=user.id,
                platform="lichess",
                normalized_username="heroli",
                display_username="HeroLi",
            )
            db.add_all([cc_acc, li_acc])
            db.flush()

            # 3 games as White that reach the EXACT same position via TWO different move orders
            # (transposition: 1. d4 Nf6 2. c4 e6 vs 1. c4 e6 2. d4 Nf6), then White plays
            # recurring mistake 3. g4?! (g2g4) losing ~14% win prob with Stockfish preferring Nc3!
            for idx, order in enumerate(
                [
                    ["d2d4", "g8f6", "c2c4", "e7e6", "g2g4"],
                    ["c2c4", "e7e6", "d2d4", "g8f6", "g2g4"],
                    ["d2d4", "g8f6", "c2c4", "e7e6", "g2g4"],
                ]
            ):
                _add_game_with_moves(
                    db,
                    user_id=user.id,
                    account_id=cc_acc.id,
                    platform="chesscom",
                    ext_id=f"tr-{idx}",
                    played_at=now - timedelta(days=idx + 1),
                    player_color="white",
                    player_result="loss" if idx < 2 else "draw",
                    moves_uci=order,
                    opening_name="Queen's Pawn Transposition",
                    eco_code="E00",
                    ply_evals={5: (-180, 14.5, "blunder", "Nc3")},
                )

            # 1 healthy Lichess game from the same transposed position playing 3. Nc3 (b1c3)
            _add_game_with_moves(
                db,
                user_id=user.id,
                account_id=li_acc.id,
                platform="lichess",
                ext_id="li-good",
                played_at=now - timedelta(days=1),
                player_color="white",
                player_result="win",
                moves_uci=["c2c4", "e7e6", "d2d4", "g8f6", "b1c3"],
                opening_name="Queen's Pawn Transposition",
                eco_code="E00",
                ply_evals={5: (45, 0.5, "best", "Nc3")},
            )
            db.commit()

        # 1. Query the transposed position via 1. d4 Nf6 2. c4 e6 -> must merge ALL 4 games!
        resp = client.get(
            "/api/overview/repertoire-tree",
            params={"color": "white", "moves_uci": "d2d4,g8f6,c2c4,e7e6"},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["total_matching_games"] == 4
        assert data["position"]["games_reaching_position"] == 4
        assert data["position"]["is_player_turn"] is True
        assert [s["san"] for s in data["position"]["move_history"]] == ["d4", "Nf6", "c4", "e6"]

        # Moves at this position: g4 (3 games, flagged as leak!) and Nc3 (1 game, clean)
        by_san = {m["san"]: m for m in data["moves"]}
        assert by_san["g4"]["games"] == 3
        assert by_san["g4"]["is_leak"] is True
        assert by_san["g4"]["best_move_san"] == "Nc3"
        assert by_san["g4"]["avg_win_prob_loss"] == 14.5
        assert by_san["Nc3"]["games"] == 1
        assert by_san["Nc3"]["is_leak"] is False
        assert by_san["Nc3"]["score_pct"] == 100.0

        # Recurring leaks automatically surfaced with exact path & recommended alternative
        assert len(data["recurring_leaks"]) == 1
        leak = data["recurring_leaks"][0]
        assert leak["played_san"] == "g4"
        assert leak["recommended_san"] == "Nc3"
        assert leak["games"] == 3
        assert len(leak["path_uci"]) == 4

        # Sample games include ply_at_position == 4 for direct jump
        assert len(data["sample_games"]) == 4
        assert all(sg["ply_at_position"] == 4 for sg in data["sample_games"])

        # 2. Platform filter isolates Lichess cleanly
        li_resp = client.get(
            "/api/overview/repertoire-tree",
            params={
                "color": "white",
                "moves_uci": "d2d4,g8f6,c2c4,e7e6",
                "platform": "lichess",
            },
        )
        assert li_resp.status_code == 200
        assert li_resp.json()["position"]["games_reaching_position"] == 1
        assert [m["san"] for m in li_resp.json()["moves"]] == ["Nc3"]

        # 3. Illegal UCI path returns 422 cleanly
        bad = client.get(
            "/api/overview/repertoire-tree",
            params={"color": "white", "moves_uci": "e2e5"},
        )
        assert bad.status_code == 422
