# ruff: noqa: E501
"""API & persistence tests for Spec 005 (/api/coach/*, zero-key, cascade unlink, concurrency)."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import chess
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.coaching.providers.base import LLMToolCall, LLMTurnResponse
from app.config import Settings
from app.db import Base
from app.engine.interactive_evaluator import InteractivePositionEvaluator
from app.engine.uci_analyzer import PositionEvaluation, PvLine
from app.main import create_app
from app.models import (
    CoachingMessage,
    CoachingThread,
    Game,
    GameAnalysisSummary,
    GameCoachingReview,
    GamePly,
    LinkedAccount,
    OverviewCoachBrief,
    User,
)


class _StubEngineAnalyzer:
    cached_engine_name = "Stockfish 17.1 (test)"

    def evaluate_position(
        self, board: chess.Board, *, depth: int, multipv: int, timeout_sec: float, game: object
    ) -> PositionEvaluation:
        pvs = []
        for idx, mv in enumerate(list(board.legal_moves)[:multipv], start=1):
            pvs.append(
                PvLine(
                    rank=idx,
                    move_uci=mv.uci(),
                    move_san=board.san(mv),
                    san_line=[board.san(mv)],
                    eval_cp=120 if idx == 1 else 40,
                    eval_mate=None,
                    eval_win_prob_white=62.0 if idx == 1 else 54.0,
                )
            )
        return PositionEvaluation(
            eval_cp=120,
            eval_mate=None,
            eval_win_prob_white=62.0,
            is_terminal=False,
            depth=depth,
            top_pvs=pvs,
        )

    def close(self) -> None:
        return None


class _MockCoachProvider:
    provider_label = "openai_compatible"
    model_name = "mock-coach-v1"

    def __init__(self, *, on_call_hook: Any | None = None) -> None:
        self.calls = 0
        self.on_call_hook = on_call_hook

    async def generate_turn(
        self, *, system_prompt: str, messages: list[Any], tools: list[Any], **kwargs: Any
    ) -> LLMTurnResponse:
        self.calls += 1
        if self.on_call_hook is not None:
            res = self.on_call_hook(self.calls)
            if asyncio.iscoroutine(res):
                await res

        has_tool_result = any(m.role == "tool" for m in messages)
        first_user = next((m.content or "" for m in messages if m.role == "user"), "")

        if "Game Coaching Review" in first_user:
            if not has_tool_result and tools:
                return LLMTurnResponse(
                    text="",
                    tool_calls=[
                        LLMToolCall(call_id="t1", name="get_game_context", arguments={"game_id": 1})
                    ],
                )
            return LLMTurnResponse(
                text=json.dumps(
                    {
                        "takeaway": "Solid opening and middlegame, followed by an endgame simplification error.",
                        "opening": {
                            "summary": "Clean development in the London System.",
                            "move_citations": [{"ply": 1}],
                            "variations": [],
                        },
                        "middlegame": {
                            "summary": "Good central control through move 2.",
                            "move_citations": [{"ply": 2}],
                            "variations": [],
                        },
                        "endgame": {
                            "summary": "Keep your rook active in the Rook endgame.",
                            "move_citations": [{"ply": 3}],
                            "variations": [],
                        },
                        "clock_management": {"summary": "Watch wasted thinks on routine moves."},
                        "critical_moments": [
                            {
                                "ply": 2,
                                "summary": "Key early decision.",
                                "variations": [
                                    {"anchor_ply": 2, "san_moves": ["Nf3", "Nc6"]},
                                    {
                                        "anchor_ply": 2,
                                        "san_moves": ["Qxe8"],
                                    },  # Deliberate illegal line -> MUST be stripped!
                                ],
                            },
                            {
                                "ply": 999,  # Out-of-range ply -> MUST be stripped!
                                "summary": "Invalid move",
                                "variations": [],
                            },
                        ],
                    }
                ),
                input_tokens=150,
                output_tokens=90,
            )

        if "Coach Brief" in first_user:
            if not has_tool_result and tools:
                return LLMTurnResponse(
                    text="",
                    tool_calls=[
                        LLMToolCall(
                            call_id="t_pat",
                            name="query_player_patterns",
                            arguments={
                                "time_class": "all",
                                "color": "both",
                                "rated": "rated_only",
                                "window": "last_30_games",
                            },
                        )
                    ],
                )
            return LLMTurnResponse(
                text=json.dumps(
                    {
                        "headline": "Endgame conversion is your #1 priority ahead of opening tweaks.",
                        "priorities": [
                            {
                                "rank": 1,
                                "title": "Endgame accuracy",
                                "category": "endgame",
                                "metric_badge": "Endgame phase focus",
                                "summary": "Prioritize Rook and Pawn endgame technique.",
                                "sample_size": 12,
                                "confidence": "low",
                                "drilldown_ref": {"phase_present": "endgame"},
                            }
                        ],
                        "repertoire": {
                            "double_down": [
                                {
                                    "family_key": "london-system",
                                    "color": "white",
                                    "rationale": "Strong results as White.",
                                }
                            ],
                            "revise_and_counter": [],
                            "hidden_gems": [],
                            "new_openings_to_try": [
                                {
                                    "family_key": "slav-defense",
                                    "color": "black",
                                    "rationale": "Solid low-theory experiment.",
                                }
                            ],
                        },
                    }
                ),
                input_tokens=200,
                output_tokens=120,
            )

        # Q&A (Game or Overview)
        return LLMTurnResponse(
            text=json.dumps(
                {
                    "answer": "Activate your pieces toward the center and keep king safety in mind.",
                    "move_citations": [{"ply": 1}],
                    "variations": [{"san_moves": ["Nc6"]}],
                    "book_lines": [
                        {
                            "opening_name": "London System",
                            "eco": "D02",
                            "orientation": "white",
                            "label": "London starter",
                            "san_moves": ["d4", "d5", "Bf4"],
                        }
                    ],
                }
            ),
            input_tokens=80,
            output_tokens=45,
        )


def _make_sqlite_session_factory():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fk(dbapi_conn: Any, _rec: Any) -> None:
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)


def _seed_sample_account_and_games(
    session_factory: sessionmaker, *, count: int = 12
) -> tuple[int, int, int]:
    """Seed user, linked account, 1 analyzed game (with moves), 1 unanalyzed game, and extra games."""
    with session_factory() as db:
        user = User(slug="local", display_name="Local Player")
        db.add(user)
        db.flush()
        acc = LinkedAccount(
            user_id=user.id,
            platform="chesscom",
            normalized_username="testplayer",
            display_username="TestPlayer",
        )
        db.add(acc)
        db.flush()

        b = chess.Board()
        m1 = b.parse_san("d4")
        u1 = m1.uci()
        b.push(m1)
        f1 = b.fen()
        m2 = b.parse_san("d5")
        u2 = m2.uci()
        b.push(m2)
        f2 = b.fen()
        m3 = b.parse_san("Bf4")
        u3 = m3.uci()
        b.push(m3)
        f3 = b.fen()

        now = datetime.now(UTC)
        analyzed_gid = 0
        unanalyzed_gid = 0

        for idx in range(count):
            is_analyzed = idx != 1  # Game #2 is unanalyzed
            g = Game(
                user_id=user.id,
                linked_account_id=acc.id,
                platform="chesscom",
                external_game_id=f"ext-{idx + 1}",
                external_url=f"https://www.chess.com/game/live/{idx + 1}",
                played_at=now - timedelta(hours=idx),
                time_class="rapid",
                time_control="600",
                rated=True,
                rules="chess",
                player_color="white",
                white_username="TestPlayer",
                white_rating=1520,
                black_username=f"Opp{idx}",
                black_rating=1510,
                player_result="win" if idx % 3 != 0 else "loss",
                termination="resigned",
                eco_code="D02",
                opening_name="London System",
                ply_count=3,
                pgn="1. d4 d5 2. Bf4 *",
                analysis_status="analyzed" if is_analyzed else "pending",
            )
            db.add(g)
            db.flush()
            if idx == 0:
                analyzed_gid = g.id
            elif idx == 1:
                unanalyzed_gid = g.id

            for ply_num, side, san, uci, fen, phase, ts in (
                (1, "white", "d4", u1, f1, "opening", None),
                (2, "black", "d5", u2, f2, "opening", None),
                (3, "white", "Bf4", u3, f3, "endgame", 14.0),
            ):
                db.add(
                    GamePly(
                        game_id=g.id,
                        ply_number=ply_num,
                        side_to_move=side,
                        san=san,
                        uci=uci,
                        fen=fen,
                        clock_remaining_sec=580.0,
                        time_spent_sec=ts,
                        eval_cp=40 if is_analyzed else None,
                        eval_win_prob_white=54.0 if is_analyzed else None,
                        win_prob_loss=1.0 if is_analyzed else None,
                        cpl=5 if is_analyzed else None,
                        best_move_san=san if is_analyzed else None,
                        best_move_uci=uci if is_analyzed else None,
                        top_pvs=[
                            {
                                "rank": 1,
                                "move_uci": uci,
                                "move_san": san,
                                "san_line": [san],
                                "eval_cp": 40,
                                "eval_win_prob_white": 54.0,
                            },
                            {
                                "rank": 2,
                                "move_uci": uci,
                                "move_san": san,
                                "san_line": [san],
                                "eval_cp": 20,
                                "eval_win_prob_white": 52.0,
                            },
                        ]
                        if is_analyzed
                        else None,
                        phase=phase if is_analyzed else None,
                        classification="best" if is_analyzed else None,
                        is_critical=(ply_num == 3) if is_analyzed else None,
                        is_time_trouble=False if is_analyzed else None,
                    )
                )

            if is_analyzed:
                db.add(
                    GameAnalysisSummary(
                        game_id=g.id,
                        engine_name="Stockfish 17.1",
                        analysis_depth=14,
                        multipv_count=3,
                        player_accuracy=84.5,
                        opponent_accuracy=80.0,
                        opening_accuracy=91.0,
                        middlegame_accuracy=85.0,
                        endgame_accuracy=72.0,
                        player_acpl=24.0,
                        best_count=2,
                        critical_moments_count=1,
                        peak_win_prob=88.0,
                        worst_win_prob=40.0,
                    )
                )

        db.commit()
        return acc.id, analyzed_gid, unanalyzed_gid


def test_zero_key_graceful_baseline_and_health():
    sf = _make_sqlite_session_factory()
    acc_id, analyzed_gid, _ = _seed_sample_account_and_games(sf, count=3)
    settings = Settings(
        llm_provider="disabled",
        gemini_api_key="",
        llm_base_url="",
        llm_api_key="",
        openai_api_key="",
    )
    ev = InteractivePositionEvaluator(settings=settings, analyzer=_StubEngineAnalyzer())
    app = create_app(settings=settings, session_factory=sf, interactive_evaluator=ev)

    with TestClient(app) as client:
        st = client.get("/api/coach/status")
        assert st.status_code == 200
        assert st.json()["configured"] is False
        assert st.json()["setup_hint"]

        h = client.get("/api/health")
        assert h.status_code in {200, 503}
        assert h.json()["ai_configured"] is False
        assert h.json()["ai_provider"] == "disabled"

        # Generating review returns clean 503 not_configured
        r = client.post(f"/api/coach/games/{analyzed_gid}/review", json={})
        assert r.status_code == 503
        assert r.json()["detail"]["code"] == "not_configured"


def test_game_review_qa_overview_brief_and_cascade_unlink():
    sf = _make_sqlite_session_factory()
    acc_id, analyzed_gid, unanalyzed_gid = _seed_sample_account_and_games(sf, count=12)
    settings = Settings(
        llm_provider="openai_compatible",
        llm_base_url="http://localhost:11434/v1",
        llm_model="mock-coach-v1",
        tablebase_enabled=False,
    )
    ev = InteractivePositionEvaluator(settings=settings, analyzer=_StubEngineAnalyzer())
    mock_prov = _MockCoachProvider()
    app = create_app(
        settings=settings,
        session_factory=sf,
        interactive_evaluator=ev,
        coach_provider_factory=lambda _s: mock_prov,
    )

    with TestClient(app) as client:
        # 1. Unanalyzed game review -> 400 validation_error
        r_un = client.post(f"/api/coach/games/{unanalyzed_gid}/review", json={})
        assert r_un.status_code == 400
        assert r_un.json()["detail"]["code"] == "validation_error"

        # 2. Analyzed game review -> verifies & strips deliberate illegal line + out-of-range ply
        r_ok = client.post(f"/api/coach/games/{analyzed_gid}/review", json={})
        assert r_ok.status_code == 200
        body = r_ok.json()
        assert body["audit"]["verification"]["lines_stripped"] == 1
        assert body["audit"]["verification"]["citations_stripped"] == 1
        assert len(body["review"]["critical_moments"]) == 1
        assert body["review"]["critical_moments"][0]["move_label"] == "1… d5"
        assert body["review"]["critical_moments"][0]["variations"][0]["san_moves"] == ["Nf3", "Nc6"]

        # Persisted read does zero extra LLM calls
        calls_before = mock_prov.calls
        r_get = client.get(f"/api/coach/games/{analyzed_gid}/review")
        assert r_get.status_code == 200
        assert r_get.json()["review"]["id"] == body["id"]
        assert mock_prov.calls == calls_before

        # 3. Game Q&A anchored inside a custom side variation (persists variation_moves_uci for reload!)
        # Also create an empty thread first to verify SQLAlchemy expire_on_commit=False returns fresh messages!
        r_new_thread = client.post(f"/api/coach/games/{analyzed_gid}/threads", json={})
        assert r_new_thread.status_code == 201
        created_thread_id = r_new_thread.json()["id"]

        r_ask = client.post(
            f"/api/coach/games/{analyzed_gid}/ask",
            json={
                "thread_id": created_thread_id,
                "question": "What if I play 2. Nf3 instead of Bf4?",
                "anchor_ply": 2,
                "variation_moves_uci": ["g1f3"],
            },
        )
        assert r_ask.status_code == 200
        ask_body = r_ask.json()
        assert ask_body["thread"]["id"] == created_thread_id
        assert len(ask_body["thread"]["messages"]) == 2
        assert ask_body["user_message"]["anchor_ply"] == 2
        assert ask_body["user_message"]["anchor_label"] == "Variation from 1… d5"
        assert ask_body["user_message"]["variation_moves_uci"] == ["g1f3"]
        assert ask_body["assistant_message"]["attachments"]["variations"][0][
            "anchor_variation_uci"
        ] == ["g1f3"]
        assert ask_body["assistant_message"]["attachments"]["variations"][0]["san_moves"] == ["Nc6"]

        # Q&A also works on unanalyzed game!
        r_ask_un = client.post(
            f"/api/coach/games/{unanalyzed_gid}/ask",
            json={
                "question": "Explain this opening position",
                "anchor_ply": 2,
                "variation_moves_uci": [],
            },
        )
        assert r_ask_un.status_code == 200

        # 4. Overview Coach Brief + slice isolation + follow-up Q&A
        r_brief = client.post(
            "/api/coach/overview/brief",
            json={
                "time_class": "all",
                "color": "both",
                "rated": "rated_only",
                "window": "last_30_games",
            },
        )
        assert r_brief.status_code == 200
        brief_body = r_brief.json()
        assert brief_body["brief"]["priorities"][0]["category"] == "endgame"
        assert brief_body["brief"]["priorities"][0]["drilldown"]["phase_present"] == "endgame"
        assert len(brief_body["brief"]["repertoire"]["double_down"]) >= 1
        assert len(brief_body["brief"]["repertoire"]["new_openings_to_try"]) >= 1

        # Different slice has no brief yet (strict slice scoping!)
        r_other = client.get(
            "/api/coach/overview/brief?time_class=blitz&color=both&rated=rated_only&window=last_30_games"
        )
        assert r_other.status_code == 200
        assert r_other.json()["brief"] is None

        # Follow-up Overview Q&A
        r_ov_ask = client.post(
            "/api/coach/overview/ask",
            json={
                "time_class": "all",
                "color": "both",
                "rated": "rated_only",
                "window": "last_30_games",
                "question": "Show me the London starter",
            },
        )
        assert r_ov_ask.status_code == 200
        assert len(r_ov_ask.json()["assistant_message"]["attachments"]["book_lines"]) == 1

        # 5. Unlinking the LinkedAccount MUST cascade-delete 100% of coaching rows (NFR-003)
        r_del = client.delete(f"/api/accounts/{acc_id}")
        assert r_del.status_code == 204

    with sf() as db:
        assert db.scalar(select(func.count(GameCoachingReview.id))) == 0
        assert db.scalar(select(func.count(OverviewCoachBrief.id))) == 0
        assert db.scalar(select(func.count(CoachingThread.id))) == 0
        assert db.scalar(select(func.count(CoachingMessage.id))) == 0


def test_concurrent_unlink_during_inflight_generation_aborts_cleanly_without_orphans():
    sf = _make_sqlite_session_factory()
    acc_id, analyzed_gid, _ = _seed_sample_account_and_games(sf, count=3)
    settings = Settings(
        llm_provider="openai_compatible",
        llm_base_url="http://localhost:11434/v1",
        llm_model="mock-coach-v1",
        tablebase_enabled=False,
    )
    ev = InteractivePositionEvaluator(settings=settings, analyzer=_StubEngineAnalyzer())

    def unlink_mid_call(call_num: int) -> None:
        if call_num == 2:
            with sf() as db:
                acc = db.scalar(select(LinkedAccount).where(LinkedAccount.id == acc_id))
                if acc is not None:
                    db.delete(acc)
                    db.commit()

    mock_prov = _MockCoachProvider(on_call_hook=unlink_mid_call)
    app = create_app(
        settings=settings,
        session_factory=sf,
        interactive_evaluator=ev,
        coach_provider_factory=lambda _s: mock_prov,
    )

    with TestClient(app) as client:
        resp = client.post(f"/api/coach/games/{analyzed_gid}/review", json={})
        assert resp.status_code == 409
        assert resp.json()["detail"]["code"] == "conflict"

    with sf() as db:
        assert db.scalar(select(func.count(GameCoachingReview.id))) == 0
        assert db.scalar(select(func.count(CoachingThread.id))) == 0
        assert db.scalar(select(func.count(CoachingMessage.id))) == 0


def test_commit_integrity_error_returns_409_conflict_without_orphans():
    from sqlalchemy.exc import IntegrityError

    sf = _make_sqlite_session_factory()
    _acc_id, analyzed_gid, _ = _seed_sample_account_and_games(sf, count=3)
    settings = Settings(
        llm_provider="openai_compatible",
        llm_base_url="http://localhost:11434/v1",
        llm_model="mock-coach-v1",
        tablebase_enabled=False,
    )
    ev = InteractivePositionEvaluator(settings=settings, analyzer=_StubEngineAnalyzer())
    mock_prov = _MockCoachProvider()

    def failing_commit_sf():
        session = sf()
        orig_commit = session.commit

        def _boom():
            raise IntegrityError("INSERT INTO game_coaching_reviews", {}, Exception("FK failed"))

        # Only fail commit when saving a coaching review (after pre-checks pass)
        def _conditional_commit():
            if any(isinstance(obj, GameCoachingReview) for obj in session.new):
                _boom()
            return orig_commit()

        session.commit = _conditional_commit  # type: ignore[method-assign]
        return session

    app = create_app(
        settings=settings,
        session_factory=failing_commit_sf,  # type: ignore[arg-type]
        interactive_evaluator=ev,
        coach_provider_factory=lambda _s: mock_prov,
    )
    with TestClient(app) as client:
        resp = client.post(f"/api/coach/games/{analyzed_gid}/review", json={})
        assert resp.status_code == 409
        assert resp.json()["detail"]["code"] == "conflict"

    with sf() as db:
        assert db.scalar(select(func.count(GameCoachingReview.id))) == 0


def test_overview_mid_loop_query_on_other_slice_does_not_overwrite_locked_drilldowns():
    from app.coaching.providers.base import LLMToolCall

    sf = _make_sqlite_session_factory()
    _seed_sample_account_and_games(sf, count=12)
    settings = Settings(
        llm_provider="openai_compatible",
        llm_base_url="http://localhost:11434/v1",
        llm_model="mock-coach-v1",
        tablebase_enabled=False,
    )
    ev = InteractivePositionEvaluator(settings=settings, analyzer=_StubEngineAnalyzer())

    class _CrossSliceProvider:
        provider_label = "openai_compatible"
        model_name = "mock-coach-v1"

        def __init__(self) -> None:
            self.round = 0

        async def generate_turn(self, *, system_prompt, messages, tools, **_kw):
            self.round += 1
            if self.round == 1:
                # Deliberately query an empty 'bullet' slice mid-loop while generating 'rapid' brief
                return LLMTurnResponse(
                    text="",
                    tool_calls=[
                        LLMToolCall(
                            call_id="c-bullet",
                            name="query_player_patterns",
                            arguments={
                                "time_class": "bullet",
                                "color": "both",
                                "rated": "rated_only",
                                "window": "last_30_games",
                            },
                        )
                    ],
                )
            return LLMTurnResponse(
                text=json.dumps(
                    {
                        "headline": "Grounded rapid brief.",
                        "priorities": [
                            {
                                "rank": 1,
                                "title": "Endgame technique",
                                "category": "endgame",
                                "metric_badge": "Endgame 75%",
                                "summary": "Focus on endgame technique across rapid games.",
                                "sample_size": 11,
                                "confidence": "low",
                                "drilldown_ref": {"phase_present": "endgame"},
                            }
                        ],
                        "repertoire": {
                            "double_down": [],
                            "revise_and_counter": [],
                            "hidden_gems": [],
                            "new_openings_to_try": [],
                        },
                    }
                ),
                tool_calls=[],
            )

    app = create_app(
        settings=settings,
        session_factory=sf,
        interactive_evaluator=ev,
        coach_provider_factory=lambda _s: _CrossSliceProvider(),
    )
    with TestClient(app) as client:
        resp = client.post(
            "/api/coach/overview/brief",
            json={
                "time_class": "rapid",
                "color": "both",
                "rated": "rated_only",
                "window": "last_30_games",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        # Rapid endgame drill-down MUST survive despite mid-loop empty bullet slice lookup
        dd = body["brief"]["priorities"][0]["drilldown"]
        assert dd is not None
        assert dd["expected_count"] == 11
        assert dd["time_class"] == "rapid"
