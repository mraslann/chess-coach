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


TerminalReason = Literal[
    "checkmate",
    "stalemate",
    "insufficient_material",
    "fivefold_repetition",
    "seventyfive_moves",
]


class EvaluatePositionRequest(BaseModel):
    root_fen: str | None = None
    moves_uci: list[str] = Field(default_factory=list, max_length=600)
    depth: int = Field(default=14, ge=8, le=20)
    multipv: int = Field(default=3, ge=1, le=5)


class EvaluatePositionResponse(BaseModel):
    fen: str
    side_to_move: Literal["white", "black"]
    eval_cp: int | None = None
    eval_mate: int | None = None
    eval_win_prob_white: float
    is_terminal: bool = False
    terminal_reason: TerminalReason | None = None
    engine_name: str
    depth: int
    top_pvs: list[TopPvLineRead] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Spec 003: Player Overview & Overall vs. Recent Trends schemas
# ---------------------------------------------------------------------------

TimeClassFilter = Literal["all", "rapid", "blitz", "bullet", "daily"]
SpecificTimeClass = Literal["rapid", "blitz", "bullet", "daily"]
ColorFilter = Literal["both", "white", "black"]
RatedScope = Literal["rated_only", "all"]
WindowType = Literal["last_30_games", "last_50_games", "last_30_days", "last_90_days"]
WindowSlice = Literal["overall", "recent", "baseline"]
ConfidenceLevel = Literal["insufficient", "low", "moderate", "high"]
EligibleConfidence = Literal["low", "moderate", "high"]
MetricStatus = Literal["ok", "insufficient_data", "not_applicable"]
TerminationCategoryLiteral = Literal[
    "checkmate",
    "resignation",
    "timeout",
    "abandonment",
    "agreement",
    "stalemate",
    "repetition",
    "insufficient_material",
    "fifty_move",
    "other",
]
ConversionBucket = Literal["winning_all", "winning_converted", "winning_unconverted"]
DefenseBucket = Literal["worse_all", "worse_saved", "worse_lost"]
SignalDirection = Literal["improvement", "regression", "persistent_pattern"]
SignalCategory = Literal[
    "results",
    "accuracy",
    "phase",
    "errors",
    "conversion",
    "defense",
    "time_management",
    "termination",
    "opening",
]
SignalUnit = Literal["pp", "%", "cp", "per_100_moves", "per_game"]


class OverviewFilterSlice(BaseModel):
    time_class: TimeClassFilter = "all"
    color: ColorFilter = "both"
    rated: RatedScope = "rated_only"
    window: WindowType = "last_30_games"
    rating_time_class: SpecificTimeClass | None = None


class WindowPartitionSummary(BaseModel):
    computed_at: datetime
    window: WindowType
    snapshot_max_played_at: datetime | None = None
    snapshot_max_game_id: int | None = None
    recent_min_played_at: datetime | None = None
    recent_min_game_id: int | None = None
    cutoff_played_at: datetime | None = None
    overall_games: int
    recent_games: int
    baseline_games: int
    overall_analyzed: int
    recent_analyzed: int
    baseline_analyzed: int
    total_archive_games: int
    unrated_games_in_slice: int


class MetricComparison(BaseModel):
    overall: float | None = None
    recent: float | None = None
    baseline: float | None = None
    delta: float | None = None
    sample_overall: int
    sample_recent: int
    sample_baseline: int
    min_sample_required: int
    confidence: ConfidenceLevel
    status: MetricStatus


class GameDrilldownDescriptor(BaseModel):
    label: str
    expected_count: int
    time_class: SpecificTimeClass | None = None
    color: Literal["white", "black"] | None = None
    rated: bool | None = None
    window_slice: WindowSlice = "overall"
    snapshot_max_played_at: datetime | None = None
    snapshot_max_game_id: int | None = None
    window_min_played_at: datetime | None = None
    window_min_game_id: int | None = None
    window_before_played_at: datetime | None = None
    window_before_game_id: int | None = None
    played_from: datetime | None = None
    played_before: datetime | None = None
    opening_family: str | None = None
    result: Literal["win", "loss", "draw"] | None = None
    termination_category: TerminationCategoryLiteral | None = None
    analyzed_only: bool = False
    has_player_moves: bool = False
    phase_present: GamePhase | None = None
    conversion_bucket: ConversionBucket | None = None
    defense_bucket: DefenseBucket | None = None
    time_trouble_only: bool = False


class RecordSplit(BaseModel):
    wins: int
    draws: int
    losses: int
    total: int
    score_pct: float | None = None


class ArchiveRecordSummary(BaseModel):
    overall: RecordSplit
    recent: RecordSplit
    baseline: RecordSplit
    score_comparison: MetricComparison
    recent_drilldown: GameDrilldownDescriptor
    overall_drilldown: GameDrilldownDescriptor


class ColorBreakdownItem(BaseModel):
    color: Literal["white", "black"]
    overall: RecordSplit
    recent: RecordSplit
    baseline: RecordSplit
    score_comparison: MetricComparison
    drilldown: GameDrilldownDescriptor


class TimeControlBreakdownItem(BaseModel):
    time_class: SpecificTimeClass
    overall: RecordSplit
    recent: RecordSplit
    baseline: RecordSplit
    score_comparison: MetricComparison
    drilldown: GameDrilldownDescriptor


class RatingPoolOption(BaseModel):
    time_class: SpecificTimeClass
    rated_games_count: int
    current_rating: int


class RatingPointRead(BaseModel):
    played_at: datetime
    rating: int
    partition: Literal["baseline", "recent"]
    game_id: int
    bucket_games: int = 1
    min_rating: int
    max_rating: int


class RatingTrajectoryRead(BaseModel):
    active_time_class: SpecificTimeClass | None = None
    available_pools: list[RatingPoolOption]
    current_rating: int | None = None
    period_high: int | None = None
    period_low: int | None = None
    recent_net_change: int | None = None
    total_rated_games: int
    recent_rated_games: int
    baseline_rated_games: int
    recent_boundary_index: int | None = None
    recent_boundary_played_at: datetime | None = None
    bucketed: bool = False
    points: list[RatingPointRead]


class PartitionCounts(BaseModel):
    overall: int
    recent: int
    baseline: int


class TerminationCategoryItem(BaseModel):
    category: TerminationCategoryLiteral
    label: str
    count_overall: int
    count_recent: int
    count_baseline: int
    share: MetricComparison
    drilldown: GameDrilldownDescriptor


class TerminationProfileRead(BaseModel):
    wins_total: PartitionCounts
    losses_total: PartitionCounts
    draws_total: PartitionCounts
    draw_rate: MetricComparison
    win_categories: list[TerminationCategoryItem]
    loss_categories: list[TerminationCategoryItem]
    draw_categories: list[TerminationCategoryItem]


class OpeningFamilyPerformance(BaseModel):
    color: Literal["white", "black"]
    family_key: str
    display_name: str
    eco_range: str | None = None
    total_games: int
    wins: int
    draws: int
    losses: int
    overall_score_pct: float
    recent_games: int
    recent_score_pct: float | None = None
    baseline_games: int
    baseline_score_pct: float | None = None
    delta_score_pct: float | None = None
    confidence: ConfidenceLevel
    drilldown: GameDrilldownDescriptor


class OpeningRepertoireRead(BaseModel):
    white: list[OpeningFamilyPerformance]
    black: list[OpeningFamilyPerformance]


class ArchiveTrendsRead(BaseModel):
    record: ArchiveRecordSummary
    color_breakdown: list[ColorBreakdownItem]
    time_control_breakdown: list[TimeControlBreakdownItem]
    rating_trajectory: RatingTrajectoryRead
    terminations: TerminationProfileRead
    openings: OpeningRepertoireRead


class EngineCoverageRead(BaseModel):
    total_matching_games: int
    analyzed_matching_games: int
    recent_total_games: int
    recent_analyzed_games: int
    baseline_total_games: int
    baseline_analyzed_games: int
    eligible_player_move_games_overall: int
    eligible_player_move_games_recent: int
    eligible_player_move_games_baseline: int
    has_sufficient_comparison_coverage: bool


class PhaseMetricRead(BaseModel):
    accuracy: MetricComparison
    drilldown: GameDrilldownDescriptor


class PhaseAccuracyRead(BaseModel):
    opening: PhaseMetricRead
    middlegame: PhaseMetricRead
    endgame: PhaseMetricRead


class ErrorProfileRead(BaseModel):
    total_player_moves_overall: int
    total_player_moves_recent: int
    total_player_moves_baseline: int
    blunders_per_game: MetricComparison
    blunders_per_100: MetricComparison
    mistakes_per_game: MetricComparison
    mistakes_per_100: MetricComparison
    inaccuracies_per_game: MetricComparison
    inaccuracies_per_100: MetricComparison
    missed_opportunities_per_game: MetricComparison
    missed_opportunities_per_100: MetricComparison
    blunders_mistakes_per_100: MetricComparison
    drilldown: GameDrilldownDescriptor


class ConversionWindowStats(BaseModel):
    winning_games: int
    converted: int
    unconverted: int
    drawn: int
    lost: int
    rate_pct: float | None = None


class ConversionTrendsRead(BaseModel):
    overall: ConversionWindowStats
    recent: ConversionWindowStats
    baseline: ConversionWindowStats
    comparison: MetricComparison
    converted_drilldown: GameDrilldownDescriptor
    unconverted_drilldown: GameDrilldownDescriptor
    all_drilldown: GameDrilldownDescriptor


class DefenseWindowStats(BaseModel):
    worse_games: int
    saved: int
    won: int
    drawn: int
    lost: int
    rate_pct: float | None = None


class DefenseTrendsRead(BaseModel):
    overall: DefenseWindowStats
    recent: DefenseWindowStats
    baseline: DefenseWindowStats
    comparison: MetricComparison
    saved_drilldown: GameDrilldownDescriptor
    lost_drilldown: GameDrilldownDescriptor
    all_drilldown: GameDrilldownDescriptor


class TimeManagementWindowMetrics(BaseModel):
    clocked_analyzed_games: int
    games_with_time_trouble: int
    time_trouble_game_rate_pct: float | None = None
    tt_moves: int
    tt_games: int
    tt_blunder_rate_per_100: float | None = None
    tt_error_rate_per_100: float | None = None
    tt_accuracy: float | None = None
    normal_moves: int
    normal_games: int
    normal_blunder_rate_per_100: float | None = None
    normal_error_rate_per_100: float | None = None
    normal_accuracy: float | None = None
    penalty_error_rate_delta: float | None = None
    penalty_accuracy_delta: float | None = None
    within_slice_confidence: ConfidenceLevel
    within_slice_status: MetricStatus


class TimeManagementRead(BaseModel):
    status: Literal["ok", "insufficient_data", "not_applicable"]
    not_applicable_reason: str | None = None
    overall: TimeManagementWindowMetrics
    recent: TimeManagementWindowMetrics
    baseline: TimeManagementWindowMetrics
    game_rate_comparison: MetricComparison
    tt_error_rate_comparison: MetricComparison
    drilldown: GameDrilldownDescriptor


class EngineTrendsRead(BaseModel):
    coverage: EngineCoverageRead
    overall_accuracy: MetricComparison
    overall_accuracy_drilldown: GameDrilldownDescriptor
    player_acpl: MetricComparison
    phases: PhaseAccuracyRead
    errors: ErrorProfileRead
    conversion: ConversionTrendsRead
    defense: DefenseTrendsRead
    time_management: TimeManagementRead


class KeySignalRead(BaseModel):
    signal_id: str
    category: SignalCategory
    metric_key: str
    direction: SignalDirection
    confidence: EligibleConfidence
    effect_ratio: float
    unit: SignalUnit
    headline: str
    detail: str
    recent_value: float | None = None
    baseline_value: float | None = None
    delta: float | None = None
    overall_value: float | None = None
    comparison_value: float | None = None
    sample_recent: int | None = None
    sample_baseline: int | None = None
    sample_overall: int | None = None
    sample_comparison: int | None = None
    sample_games: int | None = None
    drilldown: GameDrilldownDescriptor


class OverviewResponse(BaseModel):
    filters: OverviewFilterSlice
    partition: WindowPartitionSummary
    key_signals: list[KeySignalRead]
    archive: ArchiveTrendsRead
    engine: EngineTrendsRead
