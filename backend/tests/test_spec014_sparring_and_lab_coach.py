"""Tests for Spec 014 free-play sparring mode and Analysis Lab coach threads."""

from __future__ import annotations

from pathlib import Path

import chess
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.engine.interactive_evaluator import InteractivePositionEvaluator
from app.engine.uci_analyzer import PositionEvaluation, PvLine
from app.main import create_app
from app.models import Base, LinkedAccount, User
from app.schemas import AskStudyCoachRequest, SparringStepRequest
from app.training.sparring import run_sparring_step


class _FakeAnalyzer:
    cached_engine_name = "FakeFish"

    def __init__(self, *, win_prob_white: float = 96.0, slip_after_move: bool = False) -> None:
        self._wp = win_prob_white
        self._slip = slip_after_move
        self._calls = 0

    def evaluate_position(
        self,
        board: chess.Board,
        *,
        depth: int,
        multipv: int,
        timeout_sec: float,
        game: object | None = None,
    ) -> PositionEvaluation:
        self._calls += 1
        legal = list(board.legal_moves)
        wp = self._wp
        if self._slip and self._calls % 2 == 0:
            wp = max(10.0, self._wp - 30.0)
        top_pvs = []
        for idx, mv in enumerate(legal[: max(1, multipv)], start=1):
            top_pvs.append(
                PvLine(
                    rank=idx,
                    move_uci=mv.uci(),
                    move_san=board.san(mv),
                    san_line=[board.san(mv)],
                    eval_cp=int((wp - 50.0) * 10),
                    eval_mate=None,
                    eval_win_prob_white=wp,
                )
            )
        return PositionEvaluation(
            eval_cp=int((wp - 50.0) * 10),
            eval_mate=None,
            eval_win_prob_white=wp,
            top_pvs=top_pvs,
            depth=depth,
            is_terminal=False,
        )

    def close(self) -> None:
        return None


@pytest.mark.asyncio
async def test_free_play_sparring_continues_past_four_and_eight_moves() -> None:
    settings = Settings(auth_mode="local")
    evaluator = InteractivePositionEvaluator(
        settings=settings,
        analyzer=_FakeAnalyzer(win_prob_white=97.0),
    )
    try:
        # 18 half-moves (9 full moves) of a Ruy Lopez — no repetition, well under 60-move horizon
        moves = [
            "e2e4", "e7e5", "g1f3", "b8c6",
            "f1b5", "a7a6", "b5a4", "g8f6",
            "e1g1", "f8e7", "f1e1", "b7b5",
            "a4b3", "d7d6", "c2c3", "e8g8",
            "h2h3", "h7h6",
        ]
        res = await run_sparring_step(
            starting_fen=chess.STARTING_FEN,
            player_color="white",
            start_wp_player=55.0,
            moves_uci=moves,
            player_move_uci="d2d4",
            difficulty="match_level",
            active_band="club",
            max_player_moves=60,
            prior_worst_slip_move=None,
            evaluator=evaluator,
            interactive_depth=10,
            mode="free_play",
        )
        assert res.status == "ongoing"
        assert res.player_moves_played == 10
        assert res.engine_move_uci is not None
        assert res.outcome_headline is None
    finally:
        evaluator.close()


@pytest.mark.asyncio
async def test_free_play_sparring_detects_slip_and_keeps_going() -> None:
    settings = Settings(auth_mode="local")
    evaluator = InteractivePositionEvaluator(
        settings=settings,
        analyzer=_FakeAnalyzer(win_prob_white=80.0, slip_after_move=True),
    )
    try:
        res = await run_sparring_step(
            starting_fen=chess.STARTING_FEN,
            player_color="white",
            start_wp_player=80.0,
            moves_uci=[],
            player_move_uci="h2h3",
            difficulty="full",
            active_band="club",
            max_player_moves=60,
            prior_worst_slip_move=None,
            evaluator=evaluator,
            interactive_depth=10,
            mode="free_play",
        )
        assert res.status == "ongoing"
        assert res.player_move_slipped is True
        assert res.better_move_san is not None
        assert res.worst_slip_move_number == 1
    finally:
        evaluator.close()


@pytest.mark.asyncio
async def test_free_play_sparring_terminates_on_checkmate() -> None:
    settings = Settings(auth_mode="local")
    evaluator = InteractivePositionEvaluator(
        settings=settings,
        analyzer=_FakeAnalyzer(win_prob_white=99.0),
    )
    try:
        # Mate in 1 for White: Qf7#
        fen = "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4"
        res = await run_sparring_step(
            starting_fen=fen,
            player_color="white",
            start_wp_player=99.0,
            moves_uci=[],
            player_move_uci="h5f7",
            difficulty="full",
            active_band="club",
            max_player_moves=60,
            prior_worst_slip_move=None,
            evaluator=evaluator,
            interactive_depth=10,
            mode="free_play",
        )
        assert res.status == "converted"
        assert res.is_terminal is True
        assert res.terminal_reason == "checkmate"
    finally:
        evaluator.close()


@pytest.mark.asyncio
async def test_drill_mode_sparring_preserves_early_conversion_behavior() -> None:
    settings = Settings(auth_mode="local")
    evaluator = InteractivePositionEvaluator(
        settings=settings,
        analyzer=_FakeAnalyzer(win_prob_white=97.0),
    )
    try:
        moves = ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "g8f6"]
        res = await run_sparring_step(
            starting_fen=chess.STARTING_FEN,
            player_color="white",
            start_wp_player=75.0,
            moves_uci=moves,
            player_move_uci="d2d3",
            difficulty="full",
            active_band="club",
            max_player_moves=8,
            prior_worst_slip_move=None,
            evaluator=evaluator,
            interactive_depth=10,
            mode="drill",
        )
        assert res.status == "converted"
        assert res.player_moves_played == 4
    finally:
        evaluator.close()


def test_sparring_request_schema_allows_free_play_horizon() -> None:
    req = SparringStepRequest(
        starting_fen=chess.STARTING_FEN,
        player_color="white",
        start_wp_player=50.0,
        moves_uci=["e2e4", "e7e5"] * 30,
        player_move_uci="g1f3",
        difficulty="match_level",
        mode="free_play",
        max_player_moves=60,
    )
    assert req.mode == "free_play"
    assert req.max_player_moves == 60


def test_study_coach_accepts_analysis_lab_guide_type(tmp_path: Path) -> None:
    req = AskStudyCoachRequest(
        guide_type="analysis_lab",
        guide_slug="workbench",
        guide_title="Analysis Lab",
        root_fen=chess.STARTING_FEN,
        moves_uci=["e2e4", "e7e5"],
        question="What is the best plan here?",
    )
    assert req.guide_type == "analysis_lab"

    db_path = tmp_path / "lab_coach.sqlite3"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    app = create_app(settings=Settings(auth_mode="local"), session_factory=sf)
    with TestClient(app) as client:
        with sf() as db:
            user = db.scalar(select(User).limit(1))
            assert user is not None
            db.add(
                LinkedAccount(
                    user_id=user.id,
                    platform="chesscom",
                    normalized_username="tester",
                    display_username="Tester",
                )
            )
            db.commit()
        res = client.get("/api/coach/study/threads?guide_type=analysis_lab&guide_slug=workbench")
        assert res.status_code == 200
        assert res.json() == {"threads": []}
