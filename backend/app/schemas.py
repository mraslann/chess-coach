"""Pydantic v2 request/response schemas matching specs/001/contracts/api.md."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class DatabaseHealth(BaseModel):
    ok: bool
    error: str | None = None


class EngineHealth(BaseModel):
    ok: bool
    name: str | None = None
    path: str | None = None
    error: str | None = None


class ChessComUserAgentHealth(BaseModel):
    configured: bool
    warning: str | None = None


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    database: DatabaseHealth
    engine: EngineHealth
    chesscom_user_agent: ChessComUserAgentHealth
    ai_configured: bool


class SyncRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    mode: Literal["incremental", "full"]
    status: Literal["queued", "running", "completed", "partial", "failed"]
    started_at: datetime
    finished_at: datetime | None = None
    archives_total: int
    archives_processed: int
    archives_unchanged: int
    games_imported: int
    games_skipped_duplicate: int
    games_skipped_variant: int
    games_failed: int
    error_message: str | None = None


class SyncTriggerResponse(SyncRunRead):
    already_running: bool = False


class LinkedAccountRead(BaseModel):
    id: int
    platform: str
    normalized_username: str
    display_username: str
    platform_profile_url: str | None = None
    last_synced_at: datetime | None = None
    games_count: int
    active_sync: bool
    latest_sync_run: SyncRunRead | None = None


class LinkedAccountListResponse(BaseModel):
    accounts: list[LinkedAccountRead]


class ConnectChessComRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=128)


class SyncTriggerRequest(BaseModel):
    mode: Literal["incremental", "full"] = "incremental"


class GameSummary(BaseModel):
    id: int
    platform: str
    external_game_id: str
    external_url: str
    played_at: datetime
    time_class: str
    time_control: str
    rated: bool
    rules: str
    initial_fen: str | None = None
    player_color: Literal["white", "black"]
    white_username: str
    white_rating: int | None = None
    black_username: str
    black_rating: int | None = None
    opponent_username: str
    opponent_rating: int | None = None
    player_rating: int | None = None
    player_result: Literal["win", "loss", "draw"]
    termination: str
    eco_code: str | None = None
    opening_name: str | None = None
    ply_count: int
    move_count: int
    analysis_status: str


class GameListResponse(BaseModel):
    items: list[GameSummary]
    total: int
    page: int
    page_size: int
    total_pages: int


class GamePlyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ply_number: int
    side_to_move: Literal["white", "black"]
    san: str
    uci: str
    fen: str
    clock_remaining_sec: float | None = None
    time_spent_sec: float | None = None


class GameDetail(GameSummary):
    pgn: str
    plies: list[GamePlyRead]
