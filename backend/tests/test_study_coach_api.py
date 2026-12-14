"""Tests for Spec 007 Study Coach Q&A, variation verification, truncation & tool profile (T038)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import chess
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.coaching.providers.base import LLMTurnResponse
from app.coaching.tools import ToolExecutionContext, tool_query_player_patterns
from app.config import Settings
from app.engine.health import EngineHealthResult
from app.engine.interactive_evaluator import InteractivePositionEvaluator
from app.engine.uci_analyzer import PositionEvaluation, PvLine
from app.main import create_app
from app.models import (
    DEFAULT_LOCAL_USER_NAME,
    DEFAULT_LOCAL_USER_SLUG,
    AnalysisSettings,
    CoachingMessage,
    CoachingThread,
    Game,
    LinkedAccount,
    User,
)


class _StubAnalyzer:
    cached_engine_name = "Stockfish 17.1 (test)"

    def evaluate_position(
        self,
        board: chess.Board,
        *,
        depth: int,
        multipv: int,
        timeout_sec: float,
        game: object,
    ) -> PositionEvaluation:
        pvs = []
        for idx, mv in enumerate(list(board.legal_moves)[:multipv], start=1):
            pvs.append(
                PvLine(
                    rank=idx,
                    move_uci=mv.uci(),
                    move_san=board.san(mv),
                    san_line=[board.san(mv)],
                    eval_cp=65 if idx == 1 else 20,
                    eval_mate=None,
                    eval_win_prob_white=57.0 if idx == 1 else 52.0,
                )
            )
        return PositionEvaluation(
            eval_cp=65,
            eval_mate=None,
            eval_win_prob_white=57.0,
            is_terminal=False,
            depth=depth,
            top_pvs=pvs,
        )

    def close(self) -> None:
        return None


class _StudyMockProvider:
    provider_label = "openai_compatible"
    model_name = "mock-study-coach"

    def __init__(
        self,
        response_payload: dict[str, Any],
        *,
        on_call: Any | None = None,
    ) -> None:
        self.response_payload = response_payload
        self.on_call = on_call
        self.last_system_prompt: str = ""
        self.last_user_prompt: str = ""

    async def generate_turn(
        self,
        *,
        system_prompt: str,
        messages: list[Any],
        tools: list[Any],
        **kwargs: Any,
    ) -> LLMTurnResponse:
        self.last_system_prompt = system_prompt
        self.last_user_prompt = next(
            (m.content or "" for m in messages if m.role == "user"), ""
        )
        if self.on_call is not None:
            self.on_call()
        return LLMTurnResponse(
            text=json.dumps(self.response_payload),
            tool_calls=[],
        )


def _seed_user_and_account(db: Session, *, rating: int = 750) -> tuple[User, LinkedAccount]:
    user = db.scalar(select(User).where(User.slug == DEFAULT_LOCAL_USER_SLUG))
    if user is None:
        user = User(slug=DEFAULT_LOCAL_USER_SLUG, display_name=DEFAULT_LOCAL_USER_NAME)
        db.add(user)
        db.flush()
    acc = LinkedAccount(
        user_id=user.id,
        platform="chesscom",
        normalized_username="studycoachuser",
        display_username="StudyCoachUser",
    )
    db.add(acc)
    db.flush()
    db.add(
        Game(
            user_id=user.id,
            linked_account_id=acc.id,
            platform="chesscom",
            external_game_id="sc-1",
            external_url="https://www.chess.com/game/live/sc-1",
            played_at=datetime(2026, 11, 12, 12, 0, tzinfo=UTC),
            time_class="rapid",
            time_control="600",
            rated=True,
            rules="chess",
            player_color="white",
            white_username="StudyCoachUser",
            white_rating=rating,
            black_username="Opp",
            black_rating=rating,
            player_result="win",
            termination="resigned",
            ply_count=20,
            pgn="",
            analysis_status="pending",
        )
    )
    db.commit()
    return user, acc


def test_study_coach_unlinked_404_and_zero_key_503(
    valid_settings: Settings,
    session_factory: sessionmaker[Session],
    healthy_engine_probe: EngineHealthResult,
) -> None:
    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
    )
    with TestClient(app) as client:
        # Unlinked account -> 404 on GET /api/coach/study/threads
        r = client.get("/api/coach/study/threads?guide_type=opening&guide_slug=italian-game")
        assert r.status_code == 404

        # Study guides still work 100% with zero LLM keys
        assert client.get("/api/study/guides").status_code == 200

        # Link an account, then verify POST /api/coach/study/ask returns 503 with zero LLM keys
        with session_factory() as db:
            _seed_user_and_account(db, rating=1500)
        ask_res = client.post(
            "/api/coach/study/ask",
            json={
                "question": "What if Black plays h6?",
                "guide_type": "opening",
                "guide_slug": "italian-game",
                "guide_title": "Italian Game",
                "root_fen": chess.STARTING_FEN,
                "moves_uci": ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "h7h6"],
            },
        )
        assert ask_res.status_code == 503


def test_study_coach_ask_verifies_variations_truncates_labels_and_calibrates_band(
    valid_settings: Settings,
    session_factory: sessionmaker[Session],
    healthy_engine_probe: EngineHealthResult,
) -> None:
    with session_factory() as db:
        _seed_user_and_account(db, rating=750)  # Beginner band (<900)

    provider = _StudyMockProvider(
        {
            "answer": (
                "After 3...h6, seize the center cleanly with d4 — you gain around 60 centipawns "
                "over 4 plies and keep your ACPL steady."
            ),
            "variations": [
                {"san_moves": ["d4", "exd4", "Nxd4"]},  # legal from e4 e5 Nf3 Nc6 Bc4 h6!
                {"san_moves": ["Qxh8#"]},  # illegal -> must be stripped!
            ],
        }
    )

    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
        interactive_evaluator=InteractivePositionEvaluator(
            settings=valid_settings, analyzer=_StubAnalyzer()  # type: ignore[arg-type]
        ),
        coach_provider_factory=lambda _s: provider,  # type: ignore[return-value]
    )

    long_title = "Very Long Interactive Study Guide Title That Exceeds Sixty Four Characters Easily"
    long_scenario = "Deeply Annotated Opponent Sideline Scenario Name That Also Exceeds Limits"

    with TestClient(app) as client:
        # Illegal move sequence -> 400
        bad = client.post(
            "/api/coach/study/ask",
            json={
                "question": "Explain?",
                "guide_type": "opening",
                "guide_slug": "italian-game",
                "guide_title": "Italian Game",
                "root_fen": chess.STARTING_FEN,
                "moves_uci": ["e2e5"],
            },
        )
        assert bad.status_code == 400

        # Valid custom exploration move sequence
        res = client.post(
            "/api/coach/study/ask",
            json={
                "question": "What if Black plays h6 here?",
                "guide_type": "opening",
                "guide_slug": "italian-game",
                "guide_title": long_title,
                "scenario_label": long_scenario,
                "root_fen": chess.STARTING_FEN,
                "moves_uci": ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "h7h6"],
            },
        )
        assert res.status_code == 200
        body = res.json()
        thread = body["thread"]
        assert thread["scope"] == "study"
        assert len(thread["title"]) <= 160

        user_msg = body["user_message"]
        assistant_msg = body["assistant_message"]
        # P0-4 strict VARCHAR(64) truncation
        assert user_msg["anchor_label"] is not None
        assert len(user_msg["anchor_label"]) <= 64
        assert assistant_msg["anchor_label"] is not None
        assert len(assistant_msg["anchor_label"]) <= 64

        # Prose sanitization removed centipawns / plies / ACPL
        content_lower = assistant_msg["content"].lower()
        assert "centipawn" not in content_lower
        assert "plies" not in content_lower
        assert "acpl" not in content_lower

        # Verified variations keep legal line (with anchor_fen!) and strip illegal line
        variations = assistant_msg["attachments"]["variations"]
        assert len(variations) == 1
        assert variations[0]["san_moves"] == ["d4", "exd4", "Nxd4"]
        assert variations[0]["anchor_fen"] == assistant_msg["anchor_fen"]
        assert assistant_msg["audit"]["verification"]["lines_verified"] == 1
        assert assistant_msg["audit"]["verification"]["lines_stripped"] == 1

        # Beginner band was injected into system prompt
        assert "Beginner (<900" in provider.last_system_prompt

        # GET /api/coach/study/threads returns persisted thread
        list_res = client.get(
            "/api/coach/study/threads?guide_type=opening&guide_slug=italian-game"
        )
        assert list_res.status_code == 200
        assert len(list_res.json()["threads"]) == 1
        assert list_res.json()["threads"][0]["scope"] == "study"

    # Double-check persisted DB lengths directly
    with session_factory() as db:
        t_row = db.scalar(select(CoachingThread).where(CoachingThread.scope == "study"))
        assert t_row is not None and len(t_row.title) <= 160
        m_rows = db.scalars(
            select(CoachingMessage).where(CoachingMessage.thread_id == t_row.id)
        ).all()
        assert len(m_rows) == 2
        for m in m_rows:
            assert m.anchor_label is not None and len(m.anchor_label) <= 64


def test_query_player_patterns_tool_exposes_coaching_profile(
    valid_settings: Settings,
    session_factory: sessionmaker[Session],
) -> None:
    """P2-4: query_player_patterns exposes coaching_profile (coaching_level/active_band/rating)."""
    with session_factory() as db:
        user, acc = _seed_user_and_account(db, rating=1150)
        db.add(AnalysisSettings(id=1, user_id=user.id, coaching_level="auto"))
        db.commit()
        user_id = user.id
        account_id = acc.id

    ctx = ToolExecutionContext(
        session_factory=session_factory,
        user_id=user_id,
        linked_account_id=account_id,
        interactive_evaluator=InteractivePositionEvaluator(
            settings=valid_settings, analyzer=_StubAnalyzer()  # type: ignore[arg-type]
        ),
        settings=valid_settings,
    )
    out = tool_query_player_patterns(ctx, {})
    assert out["coaching_profile"]["coaching_level"] == "auto"
    assert out["coaching_profile"]["active_band"] == "improver"
    assert out["coaching_profile"]["detected_rating"] == 1150
    assert "tactical_breakdown" in out["habits"]


def test_study_coach_unknown_cross_guide_thread_404_and_concurrent_unlink_409(
    valid_settings: Settings,
    session_factory: sessionmaker[Session],
    healthy_engine_probe: EngineHealthResult,
) -> None:
    """P1-3: unknown/cross-guide thread_id -> 404; unlink during LLM call -> 409 & 0 orphans."""
    with session_factory() as db:
        _seed_user_and_account(db, rating=1450)

    def _unlink_mid_call() -> None:
        with session_factory() as wdb:
            accs = wdb.scalars(select(LinkedAccount)).all()
            for a in accs:
                wdb.delete(a)
            wdb.commit()

    # 1. Cross-guide and nonexistent thread_id -> 404
    ok_provider = _StudyMockProvider({"answer": "Control the center.", "variations": []})
    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
        interactive_evaluator=InteractivePositionEvaluator(
            settings=valid_settings, analyzer=_StubAnalyzer()  # type: ignore[arg-type]
        ),
        coach_provider_factory=lambda _s: ok_provider,  # type: ignore[return-value]
    )
    with TestClient(app) as client:
        # Unknown thread_id -> 404
        r_unknown = client.post(
            "/api/coach/study/ask",
            json={
                "thread_id": 99999,
                "question": "Follow up?",
                "guide_type": "opening",
                "guide_slug": "italian-game",
                "guide_title": "Italian Game",
                "root_fen": chess.STARTING_FEN,
                "moves_uci": ["e2e4", "e7e5"],
            },
        )
        assert r_unknown.status_code == 404

        # Create a real thread on italian-game
        r_ok = client.post(
            "/api/coach/study/ask",
            json={
                "question": "Explain Italian plan?",
                "guide_type": "opening",
                "guide_slug": "italian-game",
                "guide_title": "Italian Game",
                "root_fen": chess.STARTING_FEN,
                "moves_uci": ["e2e4", "e7e5"],
            },
        )
        assert r_ok.status_code == 200
        italian_thread_id = r_ok.json()["thread"]["id"]

        # Reusing italian-game thread_id on a different guide (sicilian-defense) -> 404
        r_cross = client.post(
            "/api/coach/study/ask",
            json={
                "thread_id": italian_thread_id,
                "question": "Cross-guide attempt?",
                "guide_type": "opening",
                "guide_slug": "sicilian-defense",
                "guide_title": "Sicilian Defense",
                "root_fen": chess.STARTING_FEN,
                "moves_uci": ["e2e4", "c7c5"],
            },
        )
        assert r_cross.status_code == 404

    # 2. Concurrent unlink during LLM call -> 409 Conflict and 0 saved rows
    unlink_provider = _StudyMockProvider(
        {"answer": "Should never persist.", "variations": []},
        on_call=_unlink_mid_call,
    )
    app_unlink = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
        interactive_evaluator=InteractivePositionEvaluator(
            settings=valid_settings, analyzer=_StubAnalyzer()  # type: ignore[arg-type]
        ),
        coach_provider_factory=lambda _s: unlink_provider,  # type: ignore[return-value]
    )
    with TestClient(app_unlink) as client:
        r_conflict = client.post(
            "/api/coach/study/ask",
            json={
                "question": "What if Black plays h6?",
                "guide_type": "opening",
                "guide_slug": "italian-game",
                "guide_title": "Italian Game",
                "root_fen": chess.STARTING_FEN,
                "moves_uci": ["e2e4", "e7e5"],
            },
        )
        assert r_conflict.status_code == 409

    with session_factory() as db:
        assert db.scalars(select(CoachingThread)).all() == []
        assert db.scalars(select(CoachingMessage)).all() == []
