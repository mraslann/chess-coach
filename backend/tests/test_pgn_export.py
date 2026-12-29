"""Tests for annotated PGN export helper and REST endpoint (Spec 014)."""

from __future__ import annotations

import io
from datetime import UTC, datetime
from pathlib import Path

import chess
import chess.pgn
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.analytics.pgn_exporter import build_export_filename, export_annotated_pgn
from app.config import Settings
from app.main import create_app
from app.models import Base, Game, GamePly, LinkedAccount, User


def _make_app(tmp_path: Path) -> tuple[TestClient, sessionmaker]:
    db_path = tmp_path / "pgn_export.sqlite3"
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
    app = create_app(settings=settings, session_factory=sf)
    return TestClient(app), sf


def _seed_game(
    sf: sessionmaker,
    *,
    user_id: int,
    linked_account_id: int,
    external_id: str,
    white: str = "HeroPlayer",
    black: str = "Rival99",
    initial_fen: str | None = None,
    moves_san: list[str] | None = None,
    annotations: dict[int, dict] | None = None,
) -> int:
    board = chess.Board(initial_fen) if initial_fen else chess.Board()
    sans = moves_san or ["e4", "e5", "Nf3", "Nc6", "Bc4", "Nd4"]
    with sf() as db:
        game = Game(
            user_id=user_id,
            linked_account_id=linked_account_id,
            platform="chesscom",
            external_game_id=external_id,
            external_url=f"https://www.chess.com/game/live/{external_id}",
            played_at=datetime(2026, 12, 20, 14, 30, tzinfo=UTC),
            time_class="rapid",
            time_control="600",
            rated=True,
            rules="chess",
            initial_fen=initial_fen,
            player_color="white",
            white_username=white,
            white_rating=1510,
            black_username=black,
            black_rating=1495,
            player_result="win",
            termination="checkmate",
            eco_code="C50",
            opening_name="Italian Game",
            ply_count=len(sans),
            pgn="1. e4 e5 *",
            analysis_status="completed" if annotations else "pending",
        )
        db.add(game)
        db.flush()

        for idx, san in enumerate(sans, start=1):
            side = "white" if board.turn == chess.WHITE else "black"
            mv = board.parse_san(san)
            uci = mv.uci()
            board.push(mv)
            ann = (annotations or {}).get(idx, {})
            db.add(
                GamePly(
                    game_id=game.id,
                    ply_number=idx,
                    side_to_move=side,
                    san=san,
                    uci=uci,
                    fen=board.fen(),
                    eval_cp=ann.get("eval_cp"),
                    eval_mate=ann.get("eval_mate"),
                    classification=ann.get("classification"),
                    best_move_san=ann.get("best_move_san"),
                )
            )
        db.commit()
        return game.id


def test_export_annotated_pgn_includes_evals_nags_and_best_move(tmp_path: Path) -> None:
    client, sf = _make_app(tmp_path)
    with client:
        with sf() as db:
            user = db.scalar(select(User).limit(1))
            assert user is not None
            acc = LinkedAccount(
                user_id=user.id,
                platform="chesscom",
                normalized_username="heroplayer",
                display_username="HeroPlayer",
            )
            db.add(acc)
            db.commit()
            user_id, acc_id = user.id, acc.id

        game_id = _seed_game(
            sf,
            user_id=user_id,
            linked_account_id=acc_id,
            external_id="g-annotated",
            annotations={
                1: {"eval_cp": 25, "classification": "best"},
                4: {
                    "eval_cp": 65,
                    "classification": "inaccuracy",
                    "best_move_san": "Nf6",
                },
                5: {
                    "eval_cp": -180,
                    "classification": "mistake",
                    "best_move_san": "d4",
                },
                6: {
                    "eval_mate": 3,
                    "classification": "blunder",
                    "best_move_san": "Bc5",
                },
            },
        )

        res = client.get(f"/api/games/{game_id}/export-pgn")
        assert res.status_code == 200
        assert res.headers["content-type"].startswith("application/x-chess-pgn")
        expected_name = 'filename="HeroPlayer-vs-Rival99-2026-12-20.pgn"'
        assert expected_name in res.headers["content-disposition"]

        pgn_text = res.text
        assert '[Annotator "Chess Study Room (Stockfish)"]' in pgn_text
        assert "[%eval 0.25]" in pgn_text
        assert "[%eval #3]" in pgn_text
        assert "Best was Nf6." in pgn_text
        assert "Best was d4." in pgn_text
        assert "Best was Bc5." in pgn_text

        parsed = chess.pgn.read_game(io.StringIO(pgn_text))
        assert parsed is not None
        assert parsed.headers["White"] == "HeroPlayer"
        assert parsed.headers["Result"] == "1-0"
        nodes = list(parsed.mainline())
        assert len(nodes) == 6
        assert chess.pgn.NAG_DUBIOUS_MOVE in nodes[3].nags
        assert chess.pgn.NAG_MISTAKE in nodes[4].nags
        assert chess.pgn.NAG_BLUNDER in nodes[5].nags


def test_export_annotated_pgn_unanalyzed_and_raw_mode(tmp_path: Path) -> None:
    client, sf = _make_app(tmp_path)
    with client:
        with sf() as db:
            user = db.scalar(select(User).limit(1))
            assert user is not None
            acc = LinkedAccount(
                user_id=user.id,
                platform="chesscom",
                normalized_username="heroplayer",
                display_username="HeroPlayer",
            )
            db.add(acc)
            db.commit()
            user_id, acc_id = user.id, acc.id

        game_id = _seed_game(
            sf,
            user_id=user_id,
            linked_account_id=acc_id,
            external_id="g-raw",
            annotations={1: {"eval_cp": 30, "classification": "blunder", "best_move_san": "d4"}},
        )

        res = client.get(f"/api/games/{game_id}/export-pgn?include_annotations=false")
        assert res.status_code == 200
        assert "[%eval" not in res.text
        assert "Annotator" not in res.text
        assert "Best was" not in res.text
        parsed = chess.pgn.read_game(io.StringIO(res.text))
        assert parsed is not None
        assert len(list(parsed.mainline())) == 6


def test_export_annotated_pgn_custom_starting_fen(tmp_path: Path) -> None:
    custom_fen = "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"
    client, sf = _make_app(tmp_path)
    with client:
        with sf() as db:
            user = db.scalar(select(User).limit(1))
            assert user is not None
            acc = LinkedAccount(
                user_id=user.id,
                platform="pgn",
                normalized_username="manual-pgn",
                display_username="Manual PGN",
            )
            db.add(acc)
            db.commit()
            user_id, acc_id = user.id, acc.id

        game_id = _seed_game(
            sf,
            user_id=user_id,
            linked_account_id=acc_id,
            external_id="g-fen",
            initial_fen=custom_fen,
            moves_san=["e4", "Ke7"],
        )

        with sf() as db:
            game = db.get(Game, game_id)
            assert game is not None
            _ = game.plies
            rendered = export_annotated_pgn(game)

        assert '[SetUp "1"]' in rendered
        assert f'[FEN "{custom_fen}"]' in rendered
        parsed = chess.pgn.read_game(io.StringIO(rendered))
        assert parsed is not None
        assert parsed.board().fen() == custom_fen
        assert [n.san() for n in parsed.mainline()] == ["e4", "Ke7"]


def test_build_export_filename_sanitizes_unsafe_chars() -> None:
    game = Game(
        user_id=1,
        linked_account_id=1,
        platform="pgn",
        external_game_id="x",
        external_url="",
        played_at=datetime(2026, 12, 22, 10, 0, tzinfo=UTC),
        time_class="rapid",
        time_control="600",
        rated=True,
        rules="chess",
        player_color="white",
        white_username='Evil"\r\nX-Inject: 1',
        black_username="Player / ♛ Name",
        player_result="win",
        termination="checkmate",
        ply_count=0,
        pgn="*",
    )
    filename = build_export_filename(game)
    assert "\r" not in filename
    assert "\n" not in filename
    assert '"' not in filename
    assert "/" not in filename
    assert filename.endswith("-2026-12-22.pgn")


def test_export_pgn_endpoint_ownership_404(tmp_path: Path) -> None:
    client, sf = _make_app(tmp_path)
    with client:
        with sf() as db:
            other = User(
                slug="other-user",
                email="other@example.com",
                display_name="Other",
                role="member",
                is_active=True,
            )
            db.add(other)
            db.flush()
            acc = LinkedAccount(
                user_id=other.id,
                platform="chesscom",
                normalized_username="other",
                display_username="Other",
            )
            db.add(acc)
            db.commit()
            other_id, acc_id = other.id, acc.id

        other_game_id = _seed_game(
            sf,
            user_id=other_id,
            linked_account_id=acc_id,
            external_id="g-other",
        )

        res = client.get(f"/api/games/{other_game_id}/export-pgn")
        assert res.status_code == 404
