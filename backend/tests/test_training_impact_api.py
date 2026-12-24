"""End-to-end API, Verified Improvement Loop, Coach enrichment & CASCADE tests (Spec 008)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.coaching.tools import ToolExecutionContext, tool_query_player_patterns
from app.config import Settings
from app.main import create_app
from app.models import (
    Game,
    GameAnalysisSummary,
    GameErrorPattern,
    LinkedAccount,
    TrainingAttempt,
    TrainingDrill,
    User,
)
from app.training.harvester import harvest_drills_for_game
from tests.test_training_harvester_scheduler import _seed_analyzed_game


def _setup_client(
    valid_settings: Settings,
    session_factory: sessionmaker[Session],
) -> tuple[TestClient, User, LinkedAccount]:
    app = create_app(settings=valid_settings, session_factory=session_factory)
    client = TestClient(app)
    with session_factory() as db:
        user = db.scalar(select(User).where(User.slug == "local"))
        if user is None:
            user = User(slug="local", display_name="Local Player")
            db.add(user)
            db.flush()
        acct = LinkedAccount(
            user_id=user.id,
            platform="chess.com",
            normalized_username="tester",
            display_username="Tester",
        )
        db.add(acct)
        db.commit()
        db.refresh(user)
        db.refresh(acct)
    return client, user, acct


def test_training_queue_attempt_dismiss_and_quiz_endpoints(
    valid_settings: Settings,
    session_factory: sessionmaker[Session],
) -> None:
    client, user, acct = _setup_client(valid_settings, session_factory)
    t_game = datetime(2026, 12, 10, 14, 0, tzinfo=UTC)

    with session_factory() as db:
        g = _seed_analyzed_game(
            db,
            user_id=user.id,
            account_id=acct.id,
            ext_id="api_g1",
            played_at=t_game,
            moves_san=["e4", "e5", "Qh5", "Nc6"],
            blunder_ply=3,
            best_move_san="Nf3",
            phase="endgame",
            endgame_type="Rook",
            patterns=[(3, "tactical_motif", "hung_piece")],
        )
        db.commit()
        game_id = g.id

    with client:
        # 1. Quiz endpoint returns spoiler-safe prompt
        q_resp = client.get(f"/api/games/{game_id}/quiz")
        assert q_resp.status_code == 200
        q_data = q_resp.json()
        assert q_data["total_items"] == 1
        assert q_data["items"][0]["ply_number"] == 3
        assert "best_move_uci" not in q_data["items"][0]

        # 2. Repeating original blunder on 1st attempt -> non-spoiler nudge, zero answer leaked
        g_miss = client.post(
            f"/api/games/{game_id}/quiz/grade",
            json={
                "ply_number": 3,
                "action": "attempt",
                "candidate_uci": "d1h5",
                "attempt_number": 1,
            },
        )
        assert g_miss.status_code == 200
        miss_body = g_miss.json()
        assert miss_body["verdict"] == "missed"
        assert miss_body["resolved"] is False
        assert miss_body["repeated_game_blunder"] is True
        assert miss_body["best_move_uci"] is None
        assert miss_body["visual_shapes"] == []

        # 3. Playing best move -> solved via fast-path with visual arrows
        g_ok = client.post(
            f"/api/games/{game_id}/quiz/grade",
            json={
                "ply_number": 3,
                "action": "attempt",
                "candidate_uci": "g1f3",
                "attempt_number": 2,
            },
        )
        assert g_ok.status_code == 200
        ok_body = g_ok.json()
        assert ok_body["verdict"] == "solved"
        assert ok_body["resolved"] is True
        assert ok_body["best_move_uci"] == "g1f3"
        assert len(ok_body["visual_shapes"]) >= 1

        # 4. GET /api/training/queue harvests on demand & matches inclusive category=endgames (P1-4)
        q_endgames = client.get("/api/training/queue?category=endgames")
        assert q_endgames.status_code == 200
        eg_body = q_endgames.json()
        assert eg_body["summary"]["due_count"] == 1
        assert eg_body["summary"]["review_due_count"] == 0
        assert len(eg_body["items"]) == 1
        drill_id = eg_body["items"][0]["id"]
        assert eg_body["items"][0]["opening_name"] == "London System"
        assert "best_move_uci" not in eg_body["items"][0]

        # 5. Theme filter with underscore (hung_piece) matches literally via ESCAPE '\\' (P0-1)
        q_theme = client.get("/api/training/queue?theme=hung_piece")
        assert q_theme.status_code == 200
        assert len(q_theme.json()["items"]) == 1

        # 6. Submit clean solve -> updates SM-2 & logs TrainingAttempt with snapshotted theme_tags
        att_resp = client.post(
            f"/api/training/drills/{drill_id}/attempt",
            json={
                "action": "attempt",
                "candidate_uci": "g1f3",
                "step_index": 0,
                "attempt_number": 1,
            },
        )
        assert att_resp.status_code == 200
        att_body = att_resp.json()
        assert att_body["verdict"] == "solved"
        assert att_body["resolved"] is True
        assert att_body["schedule"]["interval_days"] == 1
        assert att_body["schedule"]["status"] == "learning"

        # 7. Queue is now caught up (`due_count == 0`, empty items)
        q_after = client.get("/api/training/queue")
        assert q_after.status_code == 200
        assert q_after.json()["summary"]["due_count"] == 0
        assert q_after.json()["items"] == []

        # 8. Dismiss endpoint suspends drill
        dis = client.post(f"/api/training/drills/{drill_id}/dismiss")
        assert dis.status_code == 200
        assert dis.json() == {"drill_id": drill_id, "status": "suspended"}


def test_verified_improvement_honesty_multi_theme_and_coach_tool(
    valid_settings: Settings,
    session_factory: sessionmaker[Session],
) -> None:
    client, user, acct = _setup_client(valid_settings, session_factory)
    first_drill_at = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)

    with session_factory() as db:
        # Seed 20 pre-drill games (10 with hung_piece = 50.0% rate; 12 Rook endgames @ 70% acc)
        for i in range(20):
            played_at = first_drill_at - timedelta(days=20 - i)
            is_hung = i < 10
            is_rook = i < 12
            g = Game(
                user_id=user.id,
                linked_account_id=acct.id,
                platform="chess.com",
                external_game_id=f"pre_{i}",
                external_url=f"https://www.chess.com/game/live/pre_{i}",
                played_at=played_at,
                time_class="rapid",
                time_control="600",
                rated=True,
                rules="chess",
                player_color="white",
                white_username="Tester",
                white_rating=1500,
                black_username="Opp",
                black_rating=1500,
                player_result="loss" if is_hung else "win",
                termination="resigned",
                opening_name="London System",
                ply_count=30,
                pgn="1. d4 d5",
                analysis_status="analyzed",
            )
            db.add(g)
            db.flush()
            db.add(
                GameAnalysisSummary(
                    game_id=g.id,
                    engine_name="Stockfish 17.1",
                    analysis_depth=14,
                    multipv_count=3,
                    analyzed_at=played_at,
                    player_accuracy=75.0,
                    endgame_entry_type="Rook" if is_rook else "Non-endgame",
                    endgame_final_type="Rook" if is_rook else "Non-endgame",
                    endgame_accuracy=70.0 if is_rook else None,
                    patterns_version=3,
                    drills_harvested_version=1,
                )
            )
            if is_hung:
                db.add(
                    GameErrorPattern(
                        user_id=user.id,
                        linked_account_id=acct.id,
                        game_id=g.id,
                        ply_number=15,
                        pattern_kind="tactical_motif",
                        pattern_key="hung_piece",
                        phase="middlegame",
                        win_prob_loss=25.0,
                        classification="blunder",
                    )
                )

        # Seed 16 post-drill games (2 hung_piece = 12.5% -> -37.5% drop; 4 Rook -> collecting!)
        for i in range(16):
            played_at = first_drill_at + timedelta(days=i + 1)
            is_hung = i < 2
            is_rook = i < 4
            g = Game(
                user_id=user.id,
                linked_account_id=acct.id,
                platform="chess.com",
                external_game_id=f"post_{i}",
                external_url=f"https://www.chess.com/game/live/post_{i}",
                played_at=played_at,
                time_class="rapid",
                time_control="600",
                rated=True,
                rules="chess",
                player_color="white",
                white_username="Tester",
                white_rating=1520,
                black_username="Opp",
                black_rating=1505,
                player_result="win",
                termination="resigned",
                opening_name="London System",
                ply_count=30,
                pgn="1. d4 d5",
                analysis_status="analyzed",
            )
            db.add(g)
            db.flush()
            db.add(
                GameAnalysisSummary(
                    game_id=g.id,
                    engine_name="Stockfish 17.1",
                    analysis_depth=14,
                    multipv_count=3,
                    analyzed_at=played_at,
                    player_accuracy=82.0,
                    endgame_entry_type="Rook" if is_rook else "Non-endgame",
                    endgame_final_type="Rook" if is_rook else "Non-endgame",
                    endgame_accuracy=86.0 if is_rook else None,
                    patterns_version=3,
                    drills_harvested_version=1,
                )
            )
            if is_hung:
                db.add(
                    GameErrorPattern(
                        user_id=user.id,
                        linked_account_id=acct.id,
                        game_id=g.id,
                        ply_number=15,
                        pattern_kind="tactical_motif",
                        pattern_key="hung_piece",
                        phase="middlegame",
                        win_prob_loss=25.0,
                        classification="blunder",
                    )
                )

        # Multi-theme drill (primary hung_piece + secondary endgame:Rook) + 1 solved attempt
        anchor_game = db.scalar(select(Game).where(Game.external_game_id == "pre_0"))
        assert anchor_game is not None
        drill = TrainingDrill(
            user_id=user.id,
            linked_account_id=acct.id,
            game_id=anchor_game.id,
            ply_number=15,
            fen_before="6k1/5ppp/8/8/8/8/5PPP/4R1K1 w - - 0 25",
            side_to_move="white",
            played_uci="h2h3",
            played_san="h3",
            best_move_uci="e1e8",
            best_move_san="Re8#",
            win_prob_white_before=100.0,
            win_prob_loss=50.0,
            classification="blunder",
            phase="endgame",
            category="tactics",
            primary_theme="hung_piece",
            secondary_themes=["endgame:Rook"],
            theme_tags="|hung_piece|endgame:Rook|",
            game_played_at=anchor_game.played_at,
            opponent_username="Opp",
            status="review",
            due_at=first_drill_at + timedelta(days=3),
            interval_days=3,
            ease_factor=2.6,
            repetitions=2,
            attempts_count=1,
            clean_solves_count=1,
        )
        db.add(drill)
        db.flush()
        for att_idx in range(20):
            db.add(
                TrainingAttempt(
                    user_id=user.id,
                    linked_account_id=acct.id,
                    drill_id=drill.id,
                    mode="drill",
                    primary_theme="hung_piece",
                    theme_tags="|hung_piece|endgame:Rook|",
                    candidate_uci="e1e8",
                    verdict="solved",
                    hints_used=0,
                    win_prob_loss_vs_best=0.0,
                    attempted_at=first_drill_at + timedelta(minutes=att_idx),
                )
            )
        db.commit()

    with client:
        imp_resp = client.get("/api/training/impact")
        assert imp_resp.status_code == 200
        imp = imp_resp.json()
        by_key = {t["theme_key"]: t for t in imp["themes"]}

        # P0-1: BOTH hung_piece AND endgame:Rook credited from multi-theme attempt!
        assert "hung_piece" in by_key
        assert "endgame:Rook" in by_key

        hp = by_key["hung_piece"]
        assert hp["status"] == "ok"
        assert hp["verdict"] == "improving"
        assert hp["verdict_label"] == "Verified improvement"
        assert hp["confidence"] == "moderate"
        assert hp["n_before"] == 20
        assert hp["n_after"] == 16
        assert hp["before_value"] == 50.0
        assert hp["after_value"] == 12.5
        assert hp["delta"] == -37.5
        assert hp["drilldown"]["tactical_motif"] == "hung_piece"

        rk = by_key["endgame:Rook"]
        assert rk["status"] == "collecting"
        assert rk["verdict"] == "collecting"
        assert rk["confidence"] == "insufficient"
        assert rk["n_before"] == 12
        assert rk["n_after"] == 4
        assert rk["after_value"] is None
        assert rk["delta"] is None
        assert "4/10" in rk["status_note"]
        assert rk["drilldown"]["endgame_type"] == "Rook"

        # Coach query_player_patterns exposes identical training block
        ctx = ToolExecutionContext(
            session_factory=session_factory,
            settings=valid_settings,
            user_id=user.id,
            linked_account_id=acct.id,
            interactive_evaluator=client.app.state.interactive_evaluator,  # type: ignore[attr-defined]
        )
        patterns_out = tool_query_player_patterns(ctx, {})
        assert "training" in patterns_out
        assert len(patterns_out["training"]["active_themes"]) == 2

        # Unlinking account cascades and deletes 100% of training_drills & training_attempts
        del_resp = client.delete(f"/api/accounts/{acct.id}")
        assert del_resp.status_code == 204

    with session_factory() as db:
        assert db.scalars(select(TrainingDrill)).all() == []
        assert db.scalars(select(TrainingAttempt)).all() == []


def test_two_move_drill_step0_and_step1_contract(
    valid_settings: Settings,
    session_factory: sessionmaker[Session],
) -> None:
    client, user, acct = _setup_client(valid_settings, session_factory)
    mate2_fen = "3r2k1/5ppp/8/8/8/8/4RPPP/4R1K1 w - - 0 25"

    with session_factory() as db:
        g = _seed_analyzed_game(
            db,
            user_id=user.id,
            account_id=acct.id,
            ext_id="m2_api",
            played_at=datetime(2026, 12, 10, tzinfo=UTC),
            initial_fen=mate2_fen,
            moves_san=["h3", "Kf8"],
            blunder_ply=1,
            best_move_san="Re8+",
            best_line_san=["Re8+", "Rxe8", "Rxe8#"],
            wp_before_white=100.0,
            wp_after_white=50.0,
            eval_mate_before=2,
            patterns=[(1, "tactical_motif", "missed_or_allowed_mate")],
        )
        harvest_drills_for_game(db, g)
        db.commit()
        drill = db.scalar(select(TrainingDrill).where(TrainingDrill.game_id == g.id))
        assert drill is not None
        drill_id = drill.id

    with client:
        # Step 0: play Re8+ (e2e8) -> needs_next_step=True, auto_opponent_reply_uci='d8e8',
        # next_step_hint_origin_square='e1', zero answer spoilers, SM-2 not yet finalized!
        s0 = client.post(
            f"/api/training/drills/{drill_id}/attempt",
            json={
                "action": "attempt",
                "candidate_uci": "e2e8",
                "step_index": 0,
                "attempt_number": 1,
            },
        )
        assert s0.status_code == 200
        b0 = s0.json()
        assert b0["resolved"] is False
        assert b0["needs_next_step"] is True
        assert b0["auto_opponent_reply_uci"] == "d8e8"
        assert b0["next_step_hint_origin_square"] == "e1"
        assert b0["schedule"] is None
        assert b0["best_move_uci"] is None

        # Step 1: play Rxe8# (e1e8) -> checkmate fast-path resolves & advances SM-2!
        s1 = client.post(
            f"/api/training/drills/{drill_id}/attempt",
            json={
                "action": "attempt",
                "candidate_uci": "e1e8",
                "step_index": 1,
                "attempt_number": 1,
            },
        )
        assert s1.status_code == 200
        b1 = s1.json()
        assert b1["resolved"] is True
        assert b1["verdict"] == "solved"
        assert b1["grading_source"] == "checkmate"
        assert b1["best_move_uci"] == "e1e8"
        assert b1["repeated_game_blunder"] is False
        assert b1["schedule"]["interval_days"] == 1
        assert b1["schedule"]["repetitions"] == 1
