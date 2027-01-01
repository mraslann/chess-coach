"""Tests for GET /api/today/plan & POST /api/today/complete-step (Guided Daily Plan)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import chess
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.analytics.repertoire_tree import clear_repertoire_cache, record_repertoire_drill_completion
from app.api import ensure_default_local_user
from app.config import Settings
from app.db import Base
from app.engine.health import EngineHealthResult
from app.main import create_app
from app.models import (
    Game,
    GameAnalysisSummary,
    GamePly,
    LinkedAccount,
    TrainingAttempt,
    TrainingDrill,
)


def _make_today_env() -> tuple[TestClient, sessionmaker[Session], int, int]:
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
            normalized_username="todayplayer",
            display_username="TodayPlayer",
        )
        db.add(acct)
        db.commit()
        user_id = user.id
        acct_id = acct.id

    app = create_app(
        settings=Settings(auth_mode="local"),
        session_factory=sf,
        engine_health_fn=lambda: EngineHealthResult(ok=True, name="Stockfish", path="/sf"),
    )
    return TestClient(app), sf, user_id, acct_id


def _seed_analyzed_game_with_leak(
    db: Session,
    *,
    user_id: int,
    acct_id: int,
    ext_id: str,
    played_at: datetime,
    analyzed: bool = True,
    with_blunder: bool = True,
) -> Game:
    game = Game(
        user_id=user_id,
        linked_account_id=acct_id,
        platform="chesscom",
        external_game_id=ext_id,
        external_url=f"https://www.chess.com/game/live/{ext_id}",
        played_at=played_at,
        time_class="rapid",
        time_control="600",
        rated=True,
        rules="chess",
        player_color="white",
        white_username="TodayPlayer",
        white_rating=1510,
        black_username="OppPlayer",
        black_rating=1500,
        player_result="loss",
        termination="resigned",
        opening_name="Sicilian Defense: Bowdler Attack",
        eco_code="B30",
        ply_count=6,
        analysis_status="analyzed" if analyzed else "pending",
        pgn="1. e4 c5 2. Nf3 Nc6 3. Bc4 e6 *",
    )
    db.add(game)
    db.flush()

    if analyzed:
        db.add(
            GameAnalysisSummary(
                game_id=game.id,
                engine_name="Stockfish 17.1",
                analysis_depth=14,
                multipv_count=3,
                analyzed_at=played_at,
                player_accuracy=78.0,
                blunder_count=1 if with_blunder else 0,
                mistake_count=0,
                missed_opportunity_count=0,
                drills_harvested_version=1,
            )
        )

    board = chess.Board()
    for ply_idx, uci in enumerate(
        ["e2e4", "c7c5", "g1f3", "b8c6", "f1c4", "e7e6"], start=1
    ):
        mv = chess.Move.from_uci(uci)
        san = board.san(mv)
        side = "white" if board.turn == chess.WHITE else "black"
        board.push(mv)
        is_leak = analyzed and with_blunder and ply_idx == 5
        db.add(
            GamePly(
                game_id=game.id,
                ply_number=ply_idx,
                side_to_move=side,
                san=san,
                uci=uci,
                fen=board.fen(),
                phase="opening",
                eval_cp=-140 if is_leak else 20,
                win_prob_loss=16.0 if is_leak else 1.0,
                classification="blunder" if is_leak else "best",
                is_critical=is_leak,
                best_move_san="d4" if is_leak else san,
            )
        )
    return game


def test_today_plan_empty_and_unanalyzed_states() -> None:
    client, sf, user_id, acct_id = _make_today_env()

    # 1. Empty archive -> 0 games, empty steps
    empty = client.get("/api/today/plan")
    assert empty.status_code == 200, empty.text
    empty_data = empty.json()
    assert empty_data["total_games"] == 0
    assert empty_data["steps"] == []

    # 2. Synced games with 0 analyzed -> Step 1 analyze_games (pending),
    #    Step 2 mistake_drills (locked, NEVER vacuously completed!), Step 3 study_guide (pending)
    with sf() as db:
        _seed_analyzed_game_with_leak(
            db,
            user_id=user_id,
            acct_id=acct_id,
            ext_id="pending-1",
            played_at=datetime.now(UTC) - timedelta(hours=2),
            analyzed=False,
        )
        db.commit()

    unanalyzed = client.get("/api/today/plan")
    assert unanalyzed.status_code == 200, unanalyzed.text
    data = unanalyzed.json()
    assert data["total_games"] == 1
    assert data["analyzed_games"] == 0
    assert len(data["steps"]) == 3
    assert data["steps"][0]["step_key"] == "analyze_games"
    assert data["steps"][0]["status"] == "pending"
    assert data["steps"][1]["step_key"] == "mistake_drills"
    assert data["steps"][1]["status"] == "locked"
    assert data["steps"][2]["step_key"] == "study_guide"
    assert data["steps"][2]["status"] == "pending"
    assert data["completed_steps_count"] == 0


def test_today_plan_full_3_step_flow_and_reload_pinning() -> None:
    client, sf, user_id, acct_id = _make_today_env()
    now = datetime.now(UTC)

    with sf() as db:
        games = []
        for i in range(3):
            games.append(
                _seed_analyzed_game_with_leak(
                    db,
                    user_id=user_id,
                    acct_id=acct_id,
                    ext_id=f"analyzed-{i}",
                    played_at=now - timedelta(hours=5 - i),
                    analyzed=True,
                    with_blunder=True,
                )
            )
        newest_game = games[-1]

        # Seed 6 due drills
        drills: list[TrainingDrill] = []
        for i in range(6):
            d = TrainingDrill(
                user_id=user_id,
                linked_account_id=acct_id,
                game_id=newest_game.id,
                ply_number=1 + i * 2,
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
                game_played_at=newest_game.played_at,
                opponent_username="OppPlayer",
                status="new",
            )
            db.add(d)
            drills.append(d)
        db.commit()
        newest_game_id = newest_game.id
        drill_ids = [d.id for d in drills]

    # Initial plan: Step 1 = review newest game at ply 5, Step 2 = 0/5 drills, Step 3 = opening leak
    plan = client.get("/api/today/plan").json()
    assert plan["completed_steps_count"] == 0
    assert plan["all_completed"] is False
    s1, s2, s3 = plan["steps"]
    assert s1["step_key"] == "review_game"
    assert s1["status"] == "pending"
    assert s1["action"]["game_id"] == newest_game_id
    assert s1["action"]["ply_number"] == 5

    assert s2["step_key"] == "mistake_drills"
    assert s2["status"] == "pending"
    assert s2["progress_current"] == 0
    assert s2["progress_target"] == 5

    assert s3["step_key"] == "opening_leak"
    assert s3["status"] == "pending"
    assert s3["action"]["color"] == "white"

    # Complete Step 1 via POST /api/today/complete-step
    after_s1 = client.post(
        "/api/today/complete-step",
        json={"step_key": "review_game", "target_ref": str(newest_game_id)},
    )
    assert after_s1.status_code == 200, after_s1.text
    assert after_s1.json()["steps"][0]["status"] == "completed"
    assert after_s1.json()["completed_steps_count"] == 1

    # Complete 5 distinct drills today -> Step 2 auto-completes
    with sf() as db:
        for did in drill_ids[:5]:
            db.add(
                TrainingAttempt(
                    user_id=user_id,
                    linked_account_id=acct_id,
                    drill_id=did,
                    mode="drill",
                    primary_theme="hung_piece",
                    theme_tags="|hung_piece|",
                    verdict="solved",
                    hints_used=0,
                    attempted_at=now,
                )
            )
        db.commit()

    # Complete the sole opening leak -> Step 3 MUST stay pinned as completed on reload
    # (never flipping to an incomplete study guide!)
    with sf() as db:
        record_repertoire_drill_completion(
            db,
            user_id=user_id,
            color="white",
            mode="leaks",
            line_key="leaks:white:e2e4,c7c5,g1f3,b8c6|f1c4",
            opening_name="Sicilian Defense: Bowdler Attack",
            clean=True,
            now=now,
        )

    reloaded = client.get("/api/today/plan").json()
    assert reloaded["completed_steps_count"] == 3
    assert reloaded["all_completed"] is True
    assert [s["status"] for s in reloaded["steps"]] == ["completed", "completed", "completed"]
    assert reloaded["steps"][2]["step_key"] == "opening_leak"


def test_today_plan_caught_up_drills_and_cross_day_mastered_leak_skipped() -> None:
    client, sf, user_id, acct_id = _make_today_env()
    now = datetime.now(UTC)

    with sf() as db:
        for i in range(3):
            _seed_analyzed_game_with_leak(
                db,
                user_id=user_id,
                acct_id=acct_id,
                ext_id=f"clean-{i}",
                played_at=now - timedelta(days=2, hours=i),
                analyzed=True,
                with_blunder=True,
            )
        # Mark the sole leak as practiced 2 days ago (2 clean solves -> due in 4d > now)
        for offset_days in (3, 2):
            record_repertoire_drill_completion(
                db,
                user_id=user_id,
                color="white",
                mode="leaks",
                line_key="leaks:white:e2e4,c7c5,g1f3,b8c6|f1c4",
                opening_name="Sicilian Defense: Bowdler Attack",
                clean=True,
                now=now - timedelta(days=offset_days),
            )
        db.commit()

    plan = client.get("/api/today/plan").json()
    # 0 due drills + 3 analyzed games -> Step 2 is caught-up completed
    assert plan["steps"][1]["step_key"] == "mistake_drills"
    assert plan["steps"][1]["status"] == "completed"
    # Leak was practiced yesterday & not due yet -> Step 3 rotates cleanly to Study Guide!
    assert plan["steps"][2]["step_key"] == "study_guide"
    assert plan["steps"][2]["status"] == "pending"
