"""Shared pytest fixtures for isolated DB, settings, and FastAPI TestClient."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.db import Base, create_db_engine
from app.engine.health import EngineHealthResult


@pytest.fixture
def valid_settings(tmp_path: Path) -> Settings:
    db_file = tmp_path / "test.db"
    return Settings(
        database_url=f"sqlite:///{db_file}",
        chesscom_user_agent="ChessCoach/0.1 (contact: tester@chesscoach.dev)",
        chesscom_api_base_url="https://api.chess.com",
        chesscom_min_request_interval_sec=0.0,
        chesscom_max_retries=2,
        stockfish_path="/usr/games/stockfish",
    )


@pytest.fixture
def placeholder_settings(tmp_path: Path) -> Settings:
    db_file = tmp_path / "placeholder.db"
    return Settings(
        database_url=f"sqlite:///{db_file}",
        chesscom_user_agent="ChessCoach/0.1 (contact: you@example.com)",
        chesscom_api_base_url="https://api.chess.com",
        chesscom_min_request_interval_sec=0.0,
        chesscom_max_retries=1,
        stockfish_path="/usr/games/stockfish",
    )


@pytest.fixture
def db_engine(tmp_path: Path) -> Generator[Engine, None, None]:
    db_file = tmp_path / "chesscoach_test.db"
    engine = create_db_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(bind=engine)
    try:
        yield engine
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture
def session_factory(db_engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(
        bind=db_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )


@pytest.fixture
def db_session(session_factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    with session_factory() as session:
        yield session


@pytest.fixture
def healthy_engine_probe() -> EngineHealthResult:
    return EngineHealthResult(ok=True, name="Stockfish 16", path="/usr/games/stockfish")
