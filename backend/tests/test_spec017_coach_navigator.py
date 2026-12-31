"""Tests for Spec 017 Trend-Driven Coach Navigator & Verified Navigation Actions."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import chess
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.analytics.repertoire_tree import clear_repertoire_cache
from app.api import ensure_default_local_user
from app.coaching.study_catalog import get_study_guide_catalog
from app.coaching.verifier import verify_navigation_action, verify_qa_attachments
from app.config import Settings
from app.db import Base
from app.engine.health import EngineHealthResult
from app.main import create_app
from app.models import Game, GamePly, LinkedAccount, TrainingDrill


def _seed_navigator_env() -> tuple[TestClient, sessionmaker[Session], int]:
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
            normalized_username="navplayer",
            display_username="NavPlayer",
        )
        db.add(acct)
        db.flush()

        base_dt = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)
        first_game_id = 0

        # 3 analyzed games with a recurring White opening leak: 1. e4 c5 2. Nf3 Nc6 3. Bc4?
        for i in range(3):
            game = Game(
                user_id=user.id,
                linked_account_id=acct.id,
                platform="chesscom",
                external_game_id=f"nav-game-{i}",
                external_url=f"https://www.chess.com/game/live/{i}",
                played_at=base_dt + timedelta(hours=i),
                time_class="rapid",
                time_control="600",
                rated=True,
                rules="chess",
                player_color="white",
                white_username="NavPlayer",
                black_username=f"Opp{i}",
                player_result="loss",
                termination="resigned",
                opening_name="Sicilian Defense: Bowdler Attack",
                eco_code="B30",
                ply_count=6,
                analysis_status="analyzed",
                pgn="1. e4 c5 2. Nf3 Nc6 3. Bc4 e6 *",
            )
            db.add(game)
            db.flush()
            if i == 0:
                first_game_id = game.id

            board = chess.Board()
            for ply_idx, uci in enumerate(
                ["e2e4", "c7c5", "g1f3", "b8c6", "f1c4", "e7e6"], start=1
            ):
                mv = chess.Move.from_uci(uci)
                san = board.san(mv)
                side = "white" if board.turn == chess.WHITE else "black"
                board.push(mv)
                is_leak = ply_idx == 5
                db.add(
                    GamePly(
                        game_id=game.id,
                        ply_number=ply_idx,
                        side_to_move=side,
                        san=san,
                        uci=uci,
                        fen=board.fen(),
                        phase="opening",
                        eval_cp=-130 if is_leak else 20,
                        win_prob_loss=15.0 if is_leak else 1.0,
                        classification="blunder" if is_leak else "best",
                        best_move_san="d4" if is_leak else san,
                    )
                )

        # Add 2 due spaced-repetition drills on hanging pieces
        for idx in range(2):
            db.add(
                TrainingDrill(
                    user_id=user.id,
                    linked_account_id=acct.id,
                    game_id=first_game_id,
                    ply_number=3 + idx * 2,
                    fen_before=chess.STARTING_FEN,
                    side_to_move="white",
                    played_uci="e2e4",
                    played_san="e4",
                    best_move_uci="d2d4",
                    best_move_san="d4",
                    best_line_san=["d4"],
                    win_prob_white_before=55.0,
                    win_prob_loss=18.0,
                    phase="middlegame",
                    classification="blunder",
                    category="tactics",
                    primary_theme="hung_piece",
                    secondary_themes=[],
                    theme_tags="|hung_piece|",
                    game_played_at=base_dt,
                    opponent_username="Opp0",
                    status="new",
                )
            )

        db.commit()
        user_id = user.id

    app = create_app(
        settings=Settings(auth_mode="local"),
        session_factory=sf,
        engine_health_fn=lambda: EngineHealthResult(ok=True, name="Stockfish", path="/sf"),
    )
    return TestClient(app), sf, user_id


def test_coach_next_steps_endpoint_returns_train_and_repertoire_destinations() -> None:
    client, _sf, _uid = _seed_navigator_env()

    res = client.get("/api/overview/next-steps")
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["summary_line"]
    steps = data["steps"]
    assert len(steps) >= 2

    kinds = [s["action"]["kind"] for s in steps]
    assert "train_theme" in kinds
    assert "repertoire_tree" in kinds

    train_step = next(s for s in steps if s["action"]["kind"] == "train_theme")
    assert train_step["action"]["theme_key"] == "hung_piece"

    rep_step = next(s for s in steps if s["action"]["kind"] == "repertoire_tree")
    assert rep_step["action"]["color"] == "white"
    assert rep_step["action"]["moves_uci"] == ["e2e4", "c7c5", "g1f3", "b8c6"]


def test_verifier_allows_valid_navigation_actions_and_strips_hallucinations() -> None:
    real_slug = get_study_guide_catalog().guides[0].slug

    # Valid study guide accepted
    ok_study = verify_navigation_action(
        raw_item={"kind": "study_guide", "study_slug": real_slug, "label": "Study this"}
    )
    assert ok_study is not None
    assert ok_study.kind == "study_guide"
    assert ok_study.study_slug == real_slug

    # Hallucinated study slug stripped
    bad_study = verify_navigation_action(
        raw_item={"kind": "study_guide", "study_slug": "nonexistent-made-up-guide"}
    )
    assert bad_study is None

    # Hallucinated overview section stripped
    bad_sec = verify_navigation_action(
        raw_item={"kind": "overview_section", "overview_section": "secret_admin_tab"}
    )
    assert bad_sec is None

    # QA attachments verifies valid routes & deduplicates/caps cleanly
    attachments, _counter = verify_qa_attachments(
        raw_attachments={
            "navigation_actions": [
                {"kind": "train_theme", "theme_key": "fork", "label": "Drill Forks"},
                {"kind": "study_guide", "study_slug": "fake-slug"},
                {
                    "kind": "repertoire_tree",
                    "color": "black",
                    "moves_uci": ["e2e4", "c7c5", "illegal"],
                    "label": "Open Sicilian Tree",
                },
                {"kind": "analyze", "label": "Open Analyze"},
            ]
        },
        initial_fen=None,
        game_plies=[],
        default_anchor_ply=0,
        default_variation_uci=[],
        allowed_drilldowns=[],
    )
    assert len(attachments.navigation_actions) == 3
    assert [a.kind for a in attachments.navigation_actions] == [
        "train_theme",
        "repertoire_tree",
        "analyze",
    ]
    # Illegal trailing move stripped safely
    assert attachments.navigation_actions[1].moves_uci == ["e2e4", "c7c5"]


def test_coach_next_steps_weights_drill_theme_to_recent_games() -> None:
    """Today's focus picks the top drill theme from recent 50 games over older archive volume."""
    from app.analytics.coach_navigator import _top_due_drill_theme
    from app.models import GameAnalysisSummary

    _client, sf, user_id = _seed_navigator_env()
    with sf() as db:
        acct = db.query(LinkedAccount).filter(LinkedAccount.user_id == user_id).one()
        now = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)

        # Seed 55 older analyzed games (with 30 old 'hung_piece' drills)
        for i in range(55):
            g = Game(
                user_id=user_id,
                linked_account_id=acct.id,
                platform="chesscom",
                external_game_id=f"old-g-{i}",
                external_url=f"https://www.chess.com/game/live/old-{i}",
                played_at=now - timedelta(days=120 - i),
                time_class="rapid",
                time_control="600",
                rated=True,
                rules="chess",
                player_color="white",
                white_username="NavPlayer",
                black_username=f"OldOpp{i}",
                player_result="loss",
                termination="resigned",
                ply_count=6,
                analysis_status="analyzed",
                pgn="1. e4 e5 *",
            )
            db.add(g)
            db.flush()
            db.add(
                GameAnalysisSummary(
                    game_id=g.id,
                    engine_name="Stockfish 17.1",
                    analysis_depth=14,
                    multipv_count=3,
                    analyzed_at=g.played_at,
                )
            )
            if i < 20:
                db.add(
                    TrainingDrill(
                        user_id=user_id,
                        linked_account_id=acct.id,
                        game_id=g.id,
                        ply_number=3,
                        fen_before=chess.STARTING_FEN,
                        side_to_move="white",
                        played_uci="e2e4",
                        played_san="e4",
                        best_move_uci="d2d4",
                        best_move_san="d4",
                        best_line_san=["d4"],
                        win_prob_white_before=55.0,
                        win_prob_loss=20.0,
                        phase="middlegame",
                        classification="blunder",
                        category="tactics",
                        primary_theme="hung_piece",
                        secondary_themes=[],
                        theme_tags="|hung_piece|",
                        game_played_at=g.played_at,
                        opponent_username=f"OldOpp{i}",
                        status="new",
                    )
                )

        # Seed 50 brand-new analyzed games where the recent theme is 'fork_or_double_attack'
        for i in range(50):
            g = Game(
                user_id=user_id,
                linked_account_id=acct.id,
                platform="chesscom",
                external_game_id=f"new-g-{i}",
                external_url=f"https://www.chess.com/game/live/new-{i}",
                played_at=now - timedelta(hours=50 - i),
                time_class="rapid",
                time_control="600",
                rated=True,
                rules="chess",
                player_color="white",
                white_username="NavPlayer",
                black_username=f"NewOpp{i}",
                player_result="loss",
                termination="resigned",
                ply_count=6,
                analysis_status="analyzed",
                pgn="1. e4 e5 *",
            )
            db.add(g)
            db.flush()
            db.add(
                GameAnalysisSummary(
                    game_id=g.id,
                    engine_name="Stockfish 17.1",
                    analysis_depth=14,
                    multipv_count=3,
                    analyzed_at=g.played_at,
                )
            )
            if i < 4:
                db.add(
                    TrainingDrill(
                        user_id=user_id,
                        linked_account_id=acct.id,
                        game_id=g.id,
                        ply_number=3,
                        fen_before=chess.STARTING_FEN,
                        side_to_move="white",
                        played_uci="e2e4",
                        played_san="e4",
                        best_move_uci="d2d4",
                        best_move_san="d4",
                        best_line_san=["d4"],
                        win_prob_white_before=55.0,
                        win_prob_loss=20.0,
                        phase="middlegame",
                        classification="blunder",
                        category="tactics",
                        primary_theme="fork_or_double_attack",
                        secondary_themes=[],
                        theme_tags="|fork_or_double_attack|",
                        game_played_at=g.played_at,
                        opponent_username=f"NewOpp{i}",
                        status="new",
                    )
                )
        db.commit()

        top = _top_due_drill_theme(db, user_id)
        assert top is not None
        assert top[0] == "fork_or_double_attack"
