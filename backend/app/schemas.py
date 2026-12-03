"""Pydantic v2 request/response schemas matching Specs 001 & 002 API contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DepthPreset = Literal["standard", "deep"]
MoveClassification = Literal[
    "best",
    "good",
    "inaccuracy",
    "mistake",
    "blunder",
    "missed_opportunity",
]
GamePhase = Literal["opening", "middlegame", "endgame"]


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
    player_accuracy: float | None = None
    analysis_depth: int | None = None


class GameListResponse(BaseModel):
    items: list[GameSummary]
    total: int
    page: int
    page_size: int
    total_pages: int


class TopPvLineRead(BaseModel):
    rank: int
    move_uci: str
    move_san: str
    san_line: list[str]
    eval_cp: int | None = None
    eval_mate: int | None = None
    eval_win_prob_white: float


class GameAnalysisSummaryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    engine_name: str
    analysis_depth: int
    multipv_count: int
    analyzed_at: datetime
    initial_eval_cp: int | None = None
    initial_eval_mate: int | None = None
    initial_eval_win_prob_white: float | None = None
    player_accuracy: float | None = None
    opponent_accuracy: float | None = None
    opening_accuracy: float | None = None
    middlegame_accuracy: float | None = None
    endgame_accuracy: float | None = None
    player_acpl: float | None = None
    best_count: int = 0
    good_count: int = 0
    inaccuracy_count: int = 0
    mistake_count: int = 0
    blunder_count: int = 0
    missed_opportunity_count: int = 0
    critical_moments_count: int = 0
    time_trouble_moves_count: int | None = None
    peak_win_prob: float | None = None
    worst_win_prob: float | None = None
    peak_advantage_cp: int | None = None
    worst_deficit_cp: int | None = None


class GamePlyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ply_number: int
    side_to_move: Literal["white", "black"]
    san: str
    uci: str
    fen: str
    clock_remaining_sec: float | None = None
    time_spent_sec: float | None = None
    eval_cp: int | None = None
    eval_mate: int | None = None
    eval_win_prob_white: float | None = None
    win_prob_loss: float | None = None
    cpl: int | None = None
    best_move_uci: str | None = None
    best_move_san: str | None = None
    top_pvs: list[TopPvLineRead] | None = None
    phase: GamePhase | None = None
    classification: MoveClassification | None = None
    is_critical: bool | None = None
    is_time_trouble: bool | None = None


class GameDetail(GameSummary):
    pgn: str
    plies: list[GamePlyRead]
    analysis_summary: GameAnalysisSummaryRead | None = None
    analysis_error: str | None = None
    analysis_target_depth: int | None = None


class AnalysisStatusResponse(BaseModel):
    total_games: int
    analyzed_games: int
    queued_games: int
    running_games: int
    pending_games: int
    failed_games: int
    background_paused: bool
    default_depth: int
    min_depth: int
    max_depth: int
    default_depth_preset: DepthPreset
    standard_depth: int
    deep_depth: int
    active_game_id: int | None = None


class AnalysisSettingsUpdateRequest(BaseModel):
    background_paused: bool | None = None
    default_depth: int | None = Field(default=None, ge=8, le=26)
    default_depth_preset: DepthPreset | None = None


class EnqueueGameAnalysisRequest(BaseModel):
    target_depth: int | None = Field(default=None, ge=8, le=26)
    depth_preset: DepthPreset | None = None
    force: bool = False


class EnqueueGameAnalysisResponse(BaseModel):
    game_id: int
    analysis_status: str
    job_id: int | None = None
    priority: int | None = None
    depth_preset: DepthPreset | None = None
    target_depth: int | None = None
    action: Literal["enqueued", "promoted", "already_analyzed", "already_running"]


class BatchEnqueueRequest(BaseModel):
    scope: Literal["latest_50", "all_remaining"]
    target_depth: int | None = Field(default=None, ge=8, le=26)
    depth_preset: DepthPreset | None = None


class BatchEnqueueResponse(BaseModel):
    enqueued_count: int
    already_queued_count: int
    depth_preset: DepthPreset
    target_depth: int
    status: AnalysisStatusResponse
