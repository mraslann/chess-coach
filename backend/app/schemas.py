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


class MinimalHealthResponse(BaseModel):
    status: Literal["ok", "degraded"]


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    database: DatabaseHealth
    engine: EngineHealth
    chesscom_user_agent: ChessComUserAgentHealth
    ai_configured: bool
    ai_provider: str | None = None
    ai_model: str | None = None


class AuthUserRead(BaseModel):
    id: int
    email: str | None = None
    display_name: str
    role: Literal["admin", "member"]


class AuthStatusResponse(BaseModel):
    auth_mode: Literal["local", "password", "multiuser"]
    authenticated: bool
    user: AuthUserRead | None = None
    byok_enabled: bool | None = None


class LoginRequest(BaseModel):
    email: str | None = Field(default=None, max_length=254)
    password: str = Field(min_length=1, max_length=512)


class GenericMessageResponse(BaseModel):
    ok: bool = True
    message: str


class InviteRequestCreate(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    chesscom_username: str | None = Field(default=None, max_length=100)
    note: str | None = Field(default=None, max_length=500)


class InvitePreviewResponse(BaseModel):
    valid: bool
    email: str | None = None
    prefill_chesscom_username: str | None = None
    expires_at: datetime | None = None


class AcceptInviteRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    password: str = Field(min_length=8, max_length=256)
    display_name: str | None = Field(default=None, max_length=120)
    chesscom_username: str | None = Field(default=None, max_length=100)


class AcceptInviteResponse(AuthStatusResponse):
    auto_linked_username: str | None = None
    auto_link_note: str | None = None


class ForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


class DeleteAccountRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class UserAiSettingsResponse(BaseModel):
    byok_enabled: bool
    has_byok: bool
    byok_provider: Literal["gemini", "openai_compatible"] | None = None
    byok_key_hint: str | None = None
    byok_base_url: str | None = None
    byok_model: str | None = None
    shared_ai_available: bool
    is_unlimited: bool
    daily_quota: int | None = None
    used_today: int = 0
    remaining_today: int | None = None


class SaveByokRequest(BaseModel):
    provider: Literal["gemini", "openai_compatible"]
    api_key: str = Field(min_length=8, max_length=512)
    base_url: str | None = Field(default=None, max_length=500)
    model: str | None = Field(default=None, max_length=120)


class InviteRequestRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    chesscom_username: str | None = None
    note: str | None = None
    status: Literal["pending", "approved", "declined"]
    created_at: datetime
    reviewed_at: datetime | None = None


class InviteRequestListResponse(BaseModel):
    items: list[InviteRequestRead]


class ApproveInviteResponse(BaseModel):
    request: InviteRequestRead
    invite_url: str
    email_sent: bool
    email_error: str | None = None


class DirectInviteRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    chesscom_username: str | None = Field(default=None, max_length=100)


class DirectInviteResponse(BaseModel):
    email: str
    invite_url: str
    email_sent: bool
    email_error: str | None = None


class AdminUserRead(BaseModel):
    id: int
    slug: str
    email: str | None = None
    display_name: str
    role: Literal["admin", "member"]
    is_active: bool
    linked_username: str | None = None
    games_count: int = 0
    ai_requests_today: int = 0
    ai_daily_quota_override: int | None = None
    effective_daily_quota: int | None = None
    has_byok: bool = False
    last_login_at: datetime | None = None
    created_at: datetime


class AdminUserListResponse(BaseModel):
    items: list[AdminUserRead]


class AdminUserUpdateRequest(BaseModel):
    is_active: bool | None = None
    ai_daily_quota_override: int | None = Field(default=None, ge=0, le=10000)
    clear_quota_override: bool = False


class AdminResetLinkResponse(BaseModel):
    email: str
    reset_url: str
    email_sent: bool
    email_error: str | None = None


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


class ConnectLichessRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=128)


class SyncTriggerRequest(BaseModel):
    mode: Literal["incremental", "full"] = "incremental"


class ImportPgnRequest(BaseModel):
    pgn: str = Field(..., min_length=1, max_length=600_000)
    player_side_mode: Literal["auto", "white", "black"] = "auto"
    player_name: str | None = Field(default=None, max_length=100)
    default_time_class: Literal["bullet", "blitz", "rapid", "daily"] = "rapid"
    rated: bool = False


class ImportPgnResponse(BaseModel):
    imported_count: int
    duplicate_count: int
    skipped_variant_count: int
    error_count: int
    errors: list[str] = Field(default_factory=list)
    imported_game_ids: list[int] = Field(default_factory=list)
    enqueued_count: int = 0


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
    opening_family_key: str = "unclassified"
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
    endgame_entry_type: str | None = None
    endgame_final_type: str | None = None
    endgame_entry_ply: int | None = None
    endgame_peak_wp: float | None = None
    endgame_worst_wp: float | None = None
    tactical_oversight_count: int | None = None
    positional_leak_count: int | None = None
    calculation_error_count: int | None = None


class GameErrorPatternRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ply_number: int
    pattern_kind: Literal["error_nature", "strategic_motif", "tactical_motif"]
    pattern_key: str
    phase: GamePhase
    win_prob_loss: float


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
    error_patterns: list[GameErrorPatternRead] = Field(default_factory=list)
    analysis_error: str | None = None
    analysis_target_depth: int | None = None


CoachingBandLiteral = Literal["beginner", "improver", "club", "advanced"]
CoachingLevelSettingLiteral = Literal["auto", "beginner", "improver", "club", "advanced"]
RatingSourceLiteral = Literal["live_pool", "daily_fallback", "unrated_default"]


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
    coaching_level: CoachingLevelSettingLiteral = "auto"
    active_coaching_band: CoachingBandLiteral = "improver"


class AnalysisSettingsUpdateRequest(BaseModel):
    background_paused: bool | None = None
    default_depth: int | None = Field(default=None, ge=8, le=26)
    default_depth_preset: DepthPreset | None = None
    coaching_level: CoachingLevelSettingLiteral | None = None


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
PlatformFilter = Literal["all", "chesscom", "lichess", "pgn"]
SpecificPlatform = Literal["chesscom", "lichess", "pgn"]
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
ErrorNatureLiteral = Literal[
    "one_move_tactical_oversight",
    "quiet_positional_leak",
    "deeper_calculation_error",
]
StrategicMotifLiteral = Literal[
    "gave_up_bishop_pair_open",
    "weakened_castled_king",
    "traded_down_when_behind",
    "avoided_simplification_when_ahead",
    "bad_endgame_transition",
    "delayed_development_or_castling",
]
TacticalMotifLiteral = Literal[
    "missed_or_allowed_mate",
    "back_rank_weakness",
    "hung_piece",
    "fork_or_double_attack",
]
ReachableEndgameTypeLiteral = Literal[
    "Rook",
    "Pawn",
    "Minor-piece",
    "Rook+Minor",
    "Queen",
]
EndgameConversionBucket = Literal["winning_unconverted"]
TiltBucket = Literal["after_2_plus_losses", "non_tilt"]
SessionBucket = Literal["game_6_plus", "games_1_to_3"]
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
    platform: PlatformFilter = "all"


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
    platform: SpecificPlatform | None = None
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
    error_nature: ErrorNatureLiteral | None = None
    strategic_motif: StrategicMotifLiteral | None = None
    tactical_motif: TacticalMotifLiteral | None = None
    endgame_type: ReachableEndgameTypeLiteral | None = None
    endgame_conversion_bucket: EndgameConversionBucket | None = None
    tilt_bucket: TiltBucket | None = None
    session_bucket: SessionBucket | None = None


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
    rating_platform: str | None = None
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
    available_platforms: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Spec 005: Provider-Agnostic AI Coach schemas
# ---------------------------------------------------------------------------

EndgameTypeLiteral = Literal[
    "Non-endgame",
    "Pawn",
    "Rook",
    "Minor-piece",
    "Rook+Minor",
    "Queen",
]
ThinkQualityLiteral = Literal[
    "justified_think",
    "costly_long_think",
    "wasted_think",
    "rushed_critical_mistake",
    "normal",
]
OpeningInitiatorLiteral = Literal["played", "faced", "mutual"]


class CoachStatusResponse(BaseModel):
    configured: bool
    provider_label: Literal["disabled", "gemini", "openai_compatible"]
    model_name: str | None = None
    setup_hint: str | None = None


class ToolCallAuditItem(BaseModel):
    name: str
    args_summary: dict[str, object] = Field(default_factory=dict)
    ok: bool = True
    duration_ms: int = 0
    error: str | None = None


class VerificationAuditSummary(BaseModel):
    lines_verified: int = 0
    lines_stripped: int = 0
    citations_verified: int = 0
    citations_stripped: int = 0
    drilldowns_verified: int = 0
    drilldowns_stripped: int = 0


class ToolCallAuditRead(BaseModel):
    provider_label: str
    model_name: str
    rounds_used: int = 0
    tool_calls: list[ToolCallAuditItem] = Field(default_factory=list)
    verification: VerificationAuditSummary = Field(default_factory=VerificationAuditSummary)
    latency_ms: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None


class VerifiedMoveCitation(BaseModel):
    ply: int = Field(..., ge=0)
    label: str


class VerifiedVariationAttachment(BaseModel):
    label: str
    anchor_ply: int = Field(..., ge=0)
    anchor_variation_uci: list[str] = Field(default_factory=list)
    san_moves: list[str] = Field(default_factory=list)
    anchor_fen: str | None = None


class VerifiedBookLineAttachment(BaseModel):
    opening_name: str
    eco: str | None = None
    orientation: Literal["white", "black"] = "white"
    label: str
    san_moves: list[str] = Field(default_factory=list)
    ideas: list[str] = Field(default_factory=list)
    pitfall: str | None = None


class ReviewPhaseSection(BaseModel):
    accuracy_pct: float | None = None
    summary: str
    move_citations: list[VerifiedMoveCitation] = Field(default_factory=list)
    variations: list[VerifiedVariationAttachment] = Field(default_factory=list)


class ReviewEndgameSection(BaseModel):
    reached: bool = False
    entry_type: EndgameTypeLiteral = "Non-endgame"
    final_type: EndgameTypeLiteral = "Non-endgame"
    accuracy_pct: float | None = None
    summary: str
    move_citations: list[VerifiedMoveCitation] = Field(default_factory=list)
    variations: list[VerifiedVariationAttachment] = Field(default_factory=list)


class ClockHighlightItem(BaseModel):
    ply: int = Field(..., ge=1)
    move_label: str
    time_spent_sec: float
    think_quality: ThinkQualityLiteral
    sharpness_gap: float | None = None
    note: str


class ReviewClockSection(BaseModel):
    applicable: bool = False
    avg_think_sec: float | None = None
    summary: str
    highlights: list[ClockHighlightItem] = Field(default_factory=list)


class ReviewCriticalMoment(BaseModel):
    ply: int = Field(..., ge=0)
    move_label: str
    summary: str
    variations: list[VerifiedVariationAttachment] = Field(default_factory=list)


class GameCoachingReviewPayload(BaseModel):
    takeaway: str
    opening: ReviewPhaseSection
    middlegame: ReviewPhaseSection
    endgame: ReviewEndgameSection
    clock_management: ReviewClockSection
    critical_moments: list[ReviewCriticalMoment] = Field(default_factory=list)


class GameCoachingReviewRead(BaseModel):
    id: int
    game_id: int
    analysis_depth_snapshot: int
    provider_label: str
    model_name: str
    is_stale: bool = False
    created_at: datetime
    updated_at: datetime
    review: GameCoachingReviewPayload
    audit: ToolCallAuditRead


class GameCoachingReviewStateResponse(BaseModel):
    review: GameCoachingReviewRead | None = None
    analysis_ready: bool
    game_analysis_status: str
    is_stale: bool = False


class GenerateGameReviewRequest(BaseModel):
    force_refresh: bool = False


CoachNavigationKindLiteral = Literal[
    "train_theme",
    "repertoire_tree",
    "study_guide",
    "opening_guide",
    "games_drilldown",
    "overview_section",
    "analyze",
    "analyze_batch",
]


class CoachNavigationAction(BaseModel):
    kind: CoachNavigationKindLiteral
    label: str
    theme_key: str | None = None
    study_slug: str | None = None
    opening_family_key: str | None = None
    color: Literal["white", "black"] | None = None
    moves_uci: list[str] = Field(default_factory=list)
    overview_section: Literal["summary", "openings", "performance", "habits", "coach"] | None = None
    drilldown: GameDrilldownDescriptor | None = None


class CoachingMessageAttachments(BaseModel):
    variations: list[VerifiedVariationAttachment] = Field(default_factory=list)
    move_citations: list[VerifiedMoveCitation] = Field(default_factory=list)
    book_lines: list[VerifiedBookLineAttachment] = Field(default_factory=list)
    drilldowns: list[GameDrilldownDescriptor] = Field(default_factory=list)
    navigation_actions: list[CoachNavigationAction] = Field(default_factory=list)


class CoachingMessageRead(BaseModel):
    id: int
    thread_id: int
    role: Literal["user", "assistant"]
    content: str
    anchor_ply: int | None = None
    anchor_label: str | None = None
    anchor_fen: str | None = None
    variation_moves_uci: list[str] = Field(default_factory=list)
    attachments: CoachingMessageAttachments = Field(default_factory=CoachingMessageAttachments)
    provider_label: str | None = None
    model_name: str | None = None
    audit: ToolCallAuditRead | None = None
    created_at: datetime


class CoachingThreadRead(BaseModel):
    id: int
    scope: Literal["game", "overview", "study"]
    game_id: int | None = None
    slice_key: str | None = None
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[CoachingMessageRead] = Field(default_factory=list)


class CoachingThreadListResponse(BaseModel):
    threads: list[CoachingThreadRead] = Field(default_factory=list)


class CreateGameThreadRequest(BaseModel):
    title: str | None = Field(default=None, max_length=160)


class AskGameCoachRequest(BaseModel):
    thread_id: int | None = None
    question: str = Field(..., min_length=1, max_length=2000)
    anchor_ply: int = Field(default=0, ge=0)
    variation_moves_uci: list[str] = Field(default_factory=list, max_length=200)


class AskCoachResponse(BaseModel):
    thread: CoachingThreadRead
    user_message: CoachingMessageRead
    assistant_message: CoachingMessageRead


class OverviewPriorityItem(BaseModel):
    rank: int = Field(..., ge=1)
    title: str
    category: str
    metric_badge: str | None = None
    summary: str
    sample_size: int | None = None
    confidence: ConfidenceLevel | None = None
    drilldown: GameDrilldownDescriptor | None = None
    navigation_action: CoachNavigationAction | None = None


class RepertoireRecommendationItem(BaseModel):
    mode: Literal["double_down", "revise_and_counter", "hidden_gems", "new_openings_to_try"]
    opening_name: str
    family_key: str | None = None
    color: Literal["white", "black"]
    initiator_tag: OpeningInitiatorLiteral | None = None
    sample_size: int | None = None
    score_pct: float | None = None
    confidence: ConfidenceLevel | None = None
    badge_label: str
    rationale: str
    book_lines: list[VerifiedBookLineAttachment] = Field(default_factory=list)
    drilldown: GameDrilldownDescriptor | None = None


class OverviewRepertoireBrief(BaseModel):
    double_down: list[RepertoireRecommendationItem] = Field(default_factory=list)
    revise_and_counter: list[RepertoireRecommendationItem] = Field(default_factory=list)
    hidden_gems: list[RepertoireRecommendationItem] = Field(default_factory=list)
    new_openings_to_try: list[RepertoireRecommendationItem] = Field(default_factory=list)


class OverviewCoachBriefPayload(BaseModel):
    headline: str
    coverage_note: str | None = None
    priorities: list[OverviewPriorityItem] = Field(default_factory=list)
    repertoire: OverviewRepertoireBrief = Field(default_factory=OverviewRepertoireBrief)


class OverviewCoachBriefRead(BaseModel):
    id: int
    slice_key: str
    time_class: TimeClassFilter
    color: ColorFilter
    rated: RatedScope
    window: WindowType
    snapshot_overall_games: int
    snapshot_analyzed_games: int
    provider_label: str
    model_name: str
    is_stale: bool = False
    new_games_since_brief: int = 0
    new_analyzed_since_brief: int = 0
    stale_reasons: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    brief: OverviewCoachBriefPayload
    audit: ToolCallAuditRead


class OverviewCoachBriefStateResponse(BaseModel):
    brief: OverviewCoachBriefRead | None = None
    slice_games: int
    slice_analyzed: int
    is_stale: bool = False
    new_games_since_brief: int = 0
    new_analyzed_since_brief: int = 0
    stale_reasons: list[str] = Field(default_factory=list)
    threads: list[CoachingThreadRead] = Field(default_factory=list)


class GenerateOverviewBriefRequest(BaseModel):
    time_class: TimeClassFilter = "all"
    color: ColorFilter = "both"
    rated: RatedScope = "rated_only"
    window: WindowType = "last_30_games"
    force_refresh: bool = False


class AskOverviewCoachRequest(BaseModel):
    time_class: TimeClassFilter = "all"
    color: ColorFilter = "both"
    rated: RatedScope = "rated_only"
    window: WindowType = "last_30_games"
    thread_id: int | None = None
    question: str = Field(..., min_length=1, max_length=2000)
    page_context: str | None = Field(default=None, max_length=120)


# ---------------------------------------------------------------------------
# Spec 006: Strategic Leaks, Endgame Playbook & Tilt Analytics schemas
# ---------------------------------------------------------------------------


class ErrorNatureItemRead(BaseModel):
    key: ErrorNatureLiteral
    label: str
    description: str
    count_overall: int
    distinct_games: int
    share_pct: float | None = None
    share_comparison: MetricComparison
    per_game: MetricComparison
    drilldown: GameDrilldownDescriptor


class ErrorNatureBreakdownRead(BaseModel):
    analyzed_games: int
    total_classified_errors: int
    items: list[ErrorNatureItemRead]


class StrategicLeakItemRead(BaseModel):
    motif_key: StrategicMotifLiteral
    title: str
    description: str
    coaching_cue: str
    distinct_games: int
    occurrences: int
    recent_games: int
    baseline_games: int
    avg_win_prob_loss: float
    total_win_prob_loss: float = 0.0
    blunder_count: int = 0
    mistake_count: int = 0
    missed_opportunity_count: int = 0
    confidence: EligibleConfidence
    study_guide_slug: str = "position-evaluation-5-factors"
    rate_comparison: MetricComparison | None = None
    drilldown: GameDrilldownDescriptor
    recent_drilldown: GameDrilldownDescriptor | None = None


class TacticalMotifItemRead(BaseModel):
    motif_key: TacticalMotifLiteral
    title: str
    description: str
    coaching_cue: str
    distinct_games: int
    occurrences: int
    recent_games: int
    baseline_games: int
    avg_win_prob_loss: float
    total_win_prob_loss: float = 0.0
    study_guide_slug: str
    rate_comparison: MetricComparison | None = None
    drilldown: GameDrilldownDescriptor
    recent_drilldown: GameDrilldownDescriptor | None = None


class TacticalBreakdownRead(BaseModel):
    analyzed_games: int
    total_tactical_oversights: int
    items: list[TacticalMotifItemRead] = Field(default_factory=list)


class StrategicLeaksSummaryRead(BaseModel):
    analyzed_games: int
    min_recurring_games: int = 3
    below_threshold_count: int = 0
    items: list[StrategicLeakItemRead] = Field(default_factory=list)


class EndgamePlaybookItemRead(BaseModel):
    endgame_type: ReachableEndgameTypeLiteral
    label: str
    games_reached: int
    wins: int
    draws: int
    losses: int
    score_pct: float | None = None
    accuracy: MetricComparison
    winning_games: int
    winning_converted: int
    winning_unconverted: int
    winning_conversion_pct: float | None = None
    winning_conversion_status: MetricStatus
    worse_games: int
    worse_saved: int
    worse_lost: int
    defensive_save_pct: float | None = None
    defensive_save_status: MetricStatus
    golden_rules: list[str]
    typical_pitfalls: list[str]
    study_guide_slug: str = "endgame-rook"
    drilldown: GameDrilldownDescriptor
    unconverted_drilldown: GameDrilldownDescriptor


class EndgamePlaybookRead(BaseModel):
    analyzed_games: int
    total_endgame_games: int
    items: list[EndgamePlaybookItemRead]


class SessionGroupMetricsRead(BaseModel):
    games: int
    wins: int
    draws: int
    losses: int
    score_pct: float | None = None
    rating_net_change: int | None = None
    rated_delta_games: int = 0
    analyzed_games: int = 0
    avg_accuracy: float | None = None


class SessionDiagnosticComparisonRead(BaseModel):
    label: str
    comparison_label: str
    min_sample_required: int = 10
    target: SessionGroupMetricsRead
    baseline: SessionGroupMetricsRead
    score_delta_pct: float | None = None
    score_confidence: ConfidenceLevel
    score_status: MetricStatus
    accuracy_delta_pct: float | None = None
    accuracy_confidence: ConfidenceLevel
    accuracy_status: MetricStatus
    drilldown: GameDrilldownDescriptor
    comparison_drilldown: GameDrilldownDescriptor


class TiltAndFatigueRead(BaseModel):
    status: MetricStatus
    not_applicable_reason: str | None = None
    session_gap_minutes: int = 30
    daily_games_excluded: int = 0
    total_live_games: int = 0
    total_sessions: int = 0
    longest_session_games: int = 0
    tilt: SessionDiagnosticComparisonRead | None = None
    session_fatigue: SessionDiagnosticComparisonRead | None = None


class OverviewHabitsResponse(BaseModel):
    filters: OverviewFilterSlice
    partition: WindowPartitionSummary
    tactical_vs_positional: ErrorNatureBreakdownRead
    tactical_breakdown: TacticalBreakdownRead = Field(
        default_factory=lambda: TacticalBreakdownRead(
            analyzed_games=0, total_tactical_oversights=0, items=[]
        )
    )
    strategic_leaks: StrategicLeaksSummaryRead
    endgame_playbook: EndgamePlaybookRead
    tilt_and_fatigue: TiltAndFatigueRead


# ---------------------------------------------------------------------------
# Spec 007: Interactive Phase Study Guides & Rating-Adaptive Coaching schemas
# ---------------------------------------------------------------------------

StudyGuideCategoryLiteral = Literal["tactics_checkmates", "middlegame", "endgame"]
StudyGuideTypeLiteral = Literal[
    "opening", "tactics_checkmates", "middlegame", "endgame", "analysis_lab"
]
StudyScenarioKindLiteral = Literal["good_plan", "common_mistake", "defense", "technique"]


class CoachingLevelProfileRead(BaseModel):
    coaching_level: CoachingLevelSettingLiteral
    active_band: CoachingBandLiteral
    detected_band: CoachingBandLiteral
    detected_rating: int | None = None
    rating_source: RatingSourceLiteral
    source_time_class: SpecificTimeClass | None = None
    sample_games: int = 0
    is_override: bool = False
    band_label: str
    band_summary: str


class LevelFocusMap(BaseModel):
    beginner: str
    improver: str
    club: str
    advanced: str


class BoardVisualShapeRead(BaseModel):
    from_square: str
    to_square: str | None = None
    tone: Literal["plan", "good", "threat"] = "plan"


class StudyStepVisualRead(BaseModel):
    step_index: int
    caption: str
    shapes: list[BoardVisualShapeRead] = Field(default_factory=list)


class StudyScenarioRead(BaseModel):
    id: str
    label: str
    kind: StudyScenarioKindLiteral
    fen: str
    orientation: Literal["white", "black"]
    san_moves: list[str]
    uci_moves: list[str]
    explanation: str
    key_idea: str
    step_visuals: list[StudyStepVisualRead] = Field(default_factory=list)


class StudyGuideSummaryRead(BaseModel):
    slug: str
    category: StudyGuideCategoryLiteral
    title: str
    subtitle: str
    recommended_bands: list[CoachingBandLiteral]
    is_band_match: bool
    scenario_count: int
    matching_games_count: int = 0
    recent_matching_games: int = 0
    recent_window_games: int = 0
    recommendation_reason: str | None = None
    drilldown: GameDrilldownDescriptor | None = None


class StudyRecommendationItemRead(BaseModel):
    guide_type: StudyGuideTypeLiteral
    slug: str
    title: str
    subtitle: str
    category: StudyGuideTypeLiteral
    recommendation_reason: str
    matching_games_count: int = 0
    recent_matching_games: int = 0
    recent_window_games: int = 0
    drilldown: GameDrilldownDescriptor | None = None


class PhaseStudyGuideRead(BaseModel):
    slug: str
    category: StudyGuideCategoryLiteral
    title: str
    subtitle: str
    active_band: CoachingBandLiteral
    recommended_bands: list[CoachingBandLiteral]
    goal: str
    checklist: list[str]
    pawn_structure: str | None = None
    pitfall: str
    level_focus: LevelFocusMap
    active_level_focus: str
    matching_games_count: int = 0
    drilldown: GameDrilldownDescriptor | None = None
    scenarios: list[StudyScenarioRead]


class OpeningResponseLineRead(BaseModel):
    id: str
    label: str
    opponent_move_hint: str
    san_moves: list[str]
    uci_moves: list[str]
    plan: str
    key_break: str
    step_visuals: list[StudyStepVisualRead] = Field(default_factory=list)


class OpeningCounterLineRead(BaseModel):
    for_side: Literal["white", "black"]
    label: str
    eco: str
    san_moves: list[str]
    uci_moves: list[str]
    idea: str = ""


class OpeningSidePlayerStatsRead(BaseModel):
    total_games: int
    wins: int
    draws: int
    losses: int
    score_pct: float
    drilldown: GameDrilldownDescriptor


class OpeningPlayerStatsRead(BaseModel):
    as_white: OpeningSidePlayerStatsRead | None = None
    as_black: OpeningSidePlayerStatsRead | None = None


class OpeningStudyGuideRead(BaseModel):
    family_key: str
    name: str
    eco: str | None = None
    is_curated: bool
    fallback_note: str | None = None
    initiator: Literal["white", "black", "mutual"]
    recommended_side: Literal["white", "black"]
    default_orientation: Literal["white", "black"]
    active_band: CoachingBandLiteral
    style_tags: list[str] = Field(default_factory=list)
    description: str
    goal: str
    pawn_structure: str
    piece_squares: str
    pitfall: str
    level_focus: LevelFocusMap
    active_level_focus: str
    starter_line_san: list[str] = Field(default_factory=list)
    responses: list[OpeningResponseLineRead] = Field(default_factory=list)
    counter_lines: list[OpeningCounterLineRead] = Field(default_factory=list)
    player_stats: OpeningPlayerStatsRead = Field(default_factory=OpeningPlayerStatsRead)


class PlayedOpeningStudyItemRead(BaseModel):
    family_key: str
    display_name: str
    eco: str | None = None
    color: Literal["white", "black"]
    is_curated: bool
    total_games: int
    recent_games: int = 0
    score_pct: float
    response_count: int
    drilldown: GameDrilldownDescriptor


class CuratedOpeningLibraryItemRead(BaseModel):
    family_key: str
    name: str
    eco: str
    initiator: Literal["white", "black", "mutual"]
    recommended_side: Literal["white", "black"]
    style_tags: list[str] = Field(default_factory=list)
    description: str
    response_count: int
    played_games_white: int = 0
    played_games_black: int = 0


class StudyHubResponse(BaseModel):
    profile: CoachingLevelProfileRead
    analyzed_games: int = 0
    recent_window_games: int = 0
    recommended: list[StudyRecommendationItemRead] = Field(default_factory=list)
    tactics_checkmates: list[StudyGuideSummaryRead] = Field(default_factory=list)
    middlegame: list[StudyGuideSummaryRead] = Field(default_factory=list)
    endgame: list[StudyGuideSummaryRead] = Field(default_factory=list)
    played_openings: list[PlayedOpeningStudyItemRead] = Field(default_factory=list)
    curated_openings: list[CuratedOpeningLibraryItemRead] = Field(default_factory=list)


class AskStudyCoachRequest(BaseModel):
    guide_type: StudyGuideTypeLiteral
    guide_slug: str = Field(..., pattern=r"^[a-z0-9-]{1,96}$")
    guide_title: str = Field(..., min_length=1, max_length=160)
    scenario_label: str | None = Field(default=None, max_length=160)
    root_fen: str | None = Field(default=None, max_length=128)
    moves_uci: list[str] = Field(default_factory=list, max_length=200)
    question: str = Field(..., min_length=1, max_length=2000)
    thread_id: int | None = None


# ---------------------------------------------------------------------------
# Spec 008: Mistake-Replay Drills, "Quiz Me" & Verified Improvement schemas
# ---------------------------------------------------------------------------

TrainingCategoryLiteral = Literal["tactics", "strategic", "endgames", "openings"]
TrainingCategoryFilterLiteral = Literal["all", "tactics", "strategic", "endgames", "openings"]
TrainingDrillStatusLiteral = Literal["new", "learning", "review", "mastered", "suspended"]
GradeVerdictLiteral = Literal["solved", "playable", "missed", "revealed"]
GradeActionLiteral = Literal["attempt", "accept_playable", "reveal"]
GradingSourceLiteral = Literal["exact_best", "checkmate", "stored_multipv", "live_engine", "reveal"]
SparringDifficultyLiteral = Literal["match_level", "full"]
SparringModeLiteral = Literal["drill", "free_play"]
SparringStatusLiteral = Literal["ongoing", "converted", "held", "slipped"]
ImpactStatusLiteral = Literal["ok", "collecting", "insufficient_baseline"]
ImpactVerdictLiteral = Literal[
    "collecting",
    "insufficient_baseline",
    "improving",
    "early_trend",
    "steady",
    "early_dip",
    "needs_work",
]
ImpactMetricKindLiteral = Literal["motif_game_rate_pct", "phase_accuracy_pct"]


class GameQuizItemRead(BaseModel):
    index: int
    ply_number: int
    move_number: int
    fen_before: str
    side_to_move: Literal["white", "black"]
    last_move_uci: str | None = None
    last_move_san: str | None = None
    phase: GamePhase
    classification_hint: Literal["blunder", "mistake", "missed_opportunity"]
    theme_key: str
    theme_label: str
    theme_cue: str
    hint_origin_square: str


class GameQuizResponse(BaseModel):
    game_id: int
    player_color: Literal["white", "black"]
    opponent_username: str
    opening_name: str | None = None
    total_items: int
    items: list[GameQuizItemRead] = Field(default_factory=list)


class GameQuizGradeRequest(BaseModel):
    ply_number: int = Field(..., ge=1)
    action: GradeActionLiteral = "attempt"
    candidate_uci: str | None = Field(default=None, min_length=4, max_length=8)
    attempt_number: int = Field(default=1, ge=1, le=10)
    hints_used: int = Field(default=0, ge=0, le=2)


class MoveGradeResponse(BaseModel):
    verdict: GradeVerdictLiteral
    resolved: bool
    is_exact_best: bool = False
    repeated_game_blunder: bool = False
    candidate_uci: str | None = None
    candidate_san: str | None = None
    loss_vs_best_wp: float | None = None
    grading_source: GradingSourceLiteral
    feedback_title: str
    feedback_body: str
    nudge: str | None = None
    best_move_uci: str | None = None
    best_move_san: str | None = None
    played_game_uci: str | None = None
    played_game_san: str | None = None
    refutation_move_uci: str | None = None
    refutation_move_san: str | None = None
    best_line_san: list[str] = Field(default_factory=list)
    visual_shapes: list[BoardVisualShapeRead] = Field(default_factory=list)
    sparring_start_fen: str | None = None
    sparring_start_wp_player: float | None = None


class TrainingSummaryRead(BaseModel):
    due_count: int = 0
    total_due_count: int = 0
    review_due_count: int = 0
    new_count: int = 0
    learning_count: int = 0
    review_count: int = 0
    mastered_count: int = 0
    practiced_count: int = 0
    practiced_today_count: int = 0
    daily_goal: int = 5
    daily_goal_target: int = 5
    practiced_today_drill_ids: list[int] = Field(default_factory=list)
    clean_solve_rate_pct: float | None = None


class TrainingActiveFilterRead(BaseModel):
    category: TrainingCategoryFilterLiteral = "all"
    theme: str | None = None
    theme_label: str | None = None


class TrainingThemeCountRead(BaseModel):
    theme_key: str
    label: str
    category: TrainingCategoryLiteral
    due_count: int
    total_count: int


class TrainingDrillTagRead(BaseModel):
    theme_key: str
    label: str
    kind_label: str
    cue: str


class TrainingDrillCardRead(BaseModel):
    id: int
    game_id: int
    ply_number: int
    move_number: int
    fen_before: str
    side_to_move: Literal["white", "black"]
    last_move_uci: str | None = None
    last_move_san: str | None = None
    phase: GamePhase
    category: TrainingCategoryLiteral
    primary_theme: str
    theme_label: str
    theme_cue: str
    training_tags: list[TrainingDrillTagRead] = Field(default_factory=list)
    hint_origin_square: str
    study_guide_slug: str | None = None
    is_multi_move: bool = False
    expected_steps: int = 1
    status: TrainingDrillStatusLiteral
    due_at: datetime
    interval_days: int
    repetitions: int
    attempts_count: int
    clean_solves_count: int = 0
    last_practiced_at: datetime | None = None
    opponent_username: str
    game_played_at: datetime
    opening_name: str | None = None
    priority_reason: str


class TrainingQueueResponse(BaseModel):
    analyzed_games_count: int = 0
    active_band: CoachingBandLiteral
    active_band_label: str
    summary: TrainingSummaryRead
    active_filter: TrainingActiveFilterRead
    available_themes: list[TrainingThemeCountRead] = Field(default_factory=list)
    items: list[TrainingDrillCardRead] = Field(default_factory=list)


class DrillAttemptRequest(BaseModel):
    action: GradeActionLiteral = "attempt"
    candidate_uci: str | None = Field(default=None, min_length=4, max_length=8)
    step_index: int = Field(default=0, ge=0, le=1)
    attempt_number: int = Field(default=1, ge=1, le=10)
    hints_used: int = Field(default=0, ge=0, le=2)


class DrillScheduleRead(BaseModel):
    status: TrainingDrillStatusLiteral
    interval_days: int
    repetitions: int
    due_at: datetime
    requeue_in_session: bool = False


class DrillGameContextRead(BaseModel):
    game_id: int
    ply_number: int
    move_number: int
    opponent_username: str
    game_played_at: datetime
    opening_name: str | None = None


class DrillAttemptResponse(MoveGradeResponse):
    drill_id: int
    needs_next_step: bool = False
    auto_opponent_reply_uci: str | None = None
    auto_opponent_reply_san: str | None = None
    next_step_fen: str | None = None
    next_step_hint_origin_square: str | None = None
    schedule: DrillScheduleRead | None = None
    game_context: DrillGameContextRead


class DismissDrillResponse(BaseModel):
    drill_id: int
    status: Literal["suspended"] = "suspended"


class SparringStepRequest(BaseModel):
    drill_id: int | None = Field(default=None, ge=1)
    starting_fen: str = Field(..., min_length=10, max_length=128)
    player_color: Literal["white", "black"]
    start_wp_player: float = Field(..., ge=0.0, le=100.0)
    moves_uci: list[str] = Field(default_factory=list, max_length=200)
    player_move_uci: str | None = Field(default=None, min_length=4, max_length=8)
    difficulty: SparringDifficultyLiteral = "match_level"
    mode: SparringModeLiteral = "drill"
    max_player_moves: int = Field(default=8, ge=4, le=80)
    prior_worst_slip_move: int | None = Field(default=None, ge=1)


class SparringStepResponse(BaseModel):
    status: SparringStatusLiteral
    difficulty: SparringDifficultyLiteral
    calibrated_band: CoachingBandLiteral
    player_moves_played: int
    max_player_moves: int
    player_move_san: str | None = None
    player_move_loss_wp: float | None = None
    player_move_slipped: bool = False
    better_move_san: str | None = None
    engine_move_uci: str | None = None
    engine_move_san: str | None = None
    moves_uci_after: list[str] = Field(default_factory=list)
    fen_after: str
    eval_cp_white: int | None = None
    eval_mate_white: int | None = None
    win_prob_player: float
    is_terminal: bool = False
    terminal_reason: TerminalReason | None = None
    outcome_headline: str | None = None
    outcome_summary: str | None = None
    worst_slip_move_number: int | None = None


class ThemeImpactItemRead(BaseModel):
    theme_key: str
    label: str
    category: TrainingCategoryLiteral
    metric_kind: ImpactMetricKindLiteral
    higher_is_better: bool
    drills_total: int
    drills_practiced: int
    drills_mastered: int
    attempts_total: int
    clean_solve_rate_pct: float | None = None
    first_practiced_at: datetime
    n_before: int
    n_after: int
    before_value: float | None = None
    after_value: float | None = None
    delta: float | None = None
    status: ImpactStatusLiteral
    confidence: ConfidenceLevel
    verdict: ImpactVerdictLiteral
    verdict_label: str
    status_note: str
    study_guide_slug: str | None = None
    drilldown: GameDrilldownDescriptor | None = None


class SuggestedTrainingThemeRead(BaseModel):
    theme_key: str
    label: str
    category: TrainingCategoryLiteral
    recent_games_affected: int
    recent_window_games: int
    drills_available: int
    study_guide_slug: str | None = None


class TrainingImpactResponse(BaseModel):
    min_games_required: int = 10
    analyzed_games_total: int = 0
    practiced_themes_count: int = 0
    mastered_drills_total: int = 0
    themes: list[ThemeImpactItemRead] = Field(default_factory=list)
    suggested_themes: list[SuggestedTrainingThemeRead] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Spec 013: Personal Opening Repertoire Tree, Auto-Sync & Weekly Digest
# ---------------------------------------------------------------------------

RepertoireRecencyFilter = Literal["all", "last_90_days", "last_30_days"]


class UserPreferencesResponse(BaseModel):
    auto_sync_enabled: bool = True
    weekly_digest_enabled: bool = False
    weekly_digest_day: int = Field(default=0, ge=0, le=6)
    weekly_digest_last_sent_at: datetime | None = None
    email_digest_available: bool = False
    user_email: str | None = None


class UserPreferencesUpdateRequest(BaseModel):
    auto_sync_enabled: bool | None = None
    weekly_digest_enabled: bool | None = None
    weekly_digest_day: int | None = Field(default=None, ge=0, le=6)


class WeeklyDigestSendTestResponse(BaseModel):
    sent: bool
    provider: str
    recipient: str | None = None
    error: str | None = None


class AutoSyncSkippedAccount(BaseModel):
    account_id: int
    platform: str
    reason: str


class AutoSyncResponse(BaseModel):
    auto_sync_enabled: bool
    triggered_account_ids: list[int] = Field(default_factory=list)
    skipped: list[AutoSyncSkippedAccount] = Field(default_factory=list)


class RepertoireHistoryStep(BaseModel):
    ply: int
    san: str
    uci: str


class RepertoireMoveStat(BaseModel):
    san: str
    uci: str
    games: int
    share_pct: float
    wins: int
    draws: int
    losses: int
    score_pct: float
    analyzed_games: int = 0
    avg_eval_cp_player: float | None = None
    avg_win_prob_loss: float | None = None
    mistake_rate_pct: float | None = None
    best_move_san: str | None = None
    is_leak: bool = False


class RepertoirePositionRead(BaseModel):
    fen: str
    turn: Literal["white", "black"]
    is_player_turn: bool
    ply: int
    move_history: list[RepertoireHistoryStep] = Field(default_factory=list)
    opening_name: str | None = None
    eco_code: str | None = None
    games_reaching_position: int = 0
    wins: int = 0
    draws: int = 0
    losses: int = 0
    score_pct: float | None = None


class RepertoireLeakItem(BaseModel):
    path_uci: list[str]
    path_san: list[str]
    ply_number: int
    played_san: str
    played_uci: str
    recommended_san: str | None = None
    games: int
    analyzed_games: int
    avg_win_prob_loss: float
    mistake_rate_pct: float
    score_pct: float
    opening_name: str | None = None


class RepertoireSampleGame(BaseModel):
    game_id: int
    platform: str
    played_at: datetime
    time_class: str
    opponent_username: str
    opponent_rating: int | None = None
    player_result: Literal["win", "loss", "draw"]
    opening_name: str | None = None
    ply_at_position: int


class RepertoireTreeResponse(BaseModel):
    color: Literal["white", "black"]
    platform: PlatformFilter = "all"
    time_class: TimeClassFilter = "all"
    rated: RatedScope = "rated_only"
    recency: RepertoireRecencyFilter = "all"
    total_matching_games: int = 0
    position: RepertoirePositionRead
    moves: list[RepertoireMoveStat] = Field(default_factory=list)
    recurring_leaks: list[RepertoireLeakItem] = Field(default_factory=list)
    sample_games: list[RepertoireSampleGame] = Field(default_factory=list)


class WeeklyDigestPlatformRatingDelta(BaseModel):
    platform: str
    time_class: str
    games_played: int
    current_rating: int
    delta: int | None = None


class WeeklyDigestOpeningHighlight(BaseModel):
    family_key: str
    display_name: str
    color: Literal["white", "black"]
    games: int
    wins: int
    draws: int
    losses: int
    score_pct: float


class WeeklyDigestNotableGame(BaseModel):
    game_id: int
    platform: str
    played_at: datetime
    opponent_username: str
    opponent_rating: int | None = None
    player_color: Literal["white", "black"]
    player_result: Literal["win", "loss", "draw"]
    opening_name: str | None = None
    move_count: int | None = None
    player_accuracy: float | None = None


class WeeklyDigestResponse(BaseModel):
    period_start: datetime
    period_end: datetime
    games_played: int = 0
    prior_week_games: int = 0
    wins: int = 0
    draws: int = 0
    losses: int = 0
    score_pct: float | None = None
    games_by_platform: dict[str, int] = Field(default_factory=dict)
    rating_deltas: list[WeeklyDigestPlatformRatingDelta] = Field(default_factory=list)
    analyzed_games: int = 0
    avg_accuracy: float | None = None
    prior_avg_accuracy: float | None = None
    accuracy_delta: float | None = None
    blunders_per_game: float | None = None
    bright_spot: str | None = None
    top_focus: str | None = None
    top_focus_theme_key: str | None = None
    best_opening: WeeklyDigestOpeningHighlight | None = None
    toughest_opening: WeeklyDigestOpeningHighlight | None = None
    due_drills_count: int = 0
    mastered_this_week_count: int = 0
    notable_game: WeeklyDigestNotableGame | None = None


# ---------------------------------------------------------------------------
# Spec 016: Active Repertoire Trainer & 7-Piece Syzygy Tablebase schemas
# ---------------------------------------------------------------------------

TablebaseCategoryLiteral = Literal[
    "win",
    "maybe-win",
    "cursed-win",
    "draw",
    "blessed-loss",
    "maybe-loss",
    "loss",
    "unknown",
]


class TablebaseMoveRead(BaseModel):
    uci: str
    san: str
    category: TablebaseCategoryLiteral
    dtz: int | None = None
    dtm: int | None = None
    zeroing: bool = False
    checkmate: bool = False
    stalemate: bool = False
    insufficient_material: bool = False


class TablebaseLookupResponse(BaseModel):
    fen: str
    eligible: bool
    available: bool
    piece_count: int
    reason: str | None = None
    category: TablebaseCategoryLiteral | None = None
    dtz: int | None = None
    dtm: int | None = None
    checkmate: bool = False
    stalemate: bool = False
    insufficient_material: bool = False
    moves: list[TablebaseMoveRead] = Field(default_factory=list)


RepertoireDrillModeLiteral = Literal["line", "leaks"]
RepertoireDrillProgressStatusLiteral = Literal["new", "learning", "review", "mastered"]


class RepertoireDrillStep(BaseModel):
    ply: int
    fen_before: str
    actor: Literal["opponent", "player"]
    move_uci: str
    move_san: str
    acceptable_ucis: list[str] = Field(default_factory=list)
    acceptable_sans: list[str] = Field(default_factory=list)
    avoid_uci: str | None = None
    avoid_san: str | None = None
    avoid_games: int | None = None
    avoid_avg_wp_loss: float | None = None
    games_count: int = 0
    note: str | None = None


class RepertoireDrillLine(BaseModel):
    id: str
    line_key: str = ""
    title: str
    opening_name: str | None = None
    eco_code: str | None = None
    is_leak_drill: bool = False
    setup_moves_uci: list[str] = Field(default_factory=list)
    setup_moves_san: list[str] = Field(default_factory=list)
    steps: list[RepertoireDrillStep] = Field(default_factory=list)
    progress_status: RepertoireDrillProgressStatusLiteral = "new"
    attempts_count: int = 0
    clean_completions_count: int = 0
    due_at: datetime | None = None
    last_practiced_at: datetime | None = None


class RepertoireDrillSavedSummary(BaseModel):
    practiced_lines: int = 0
    mastered_lines: int = 0
    due_lines: int = 0


class RepertoireDrillResponse(BaseModel):
    color: Literal["white", "black"]
    mode: RepertoireDrillModeLiteral = "line"
    platform: PlatformFilter = "all"
    time_class: TimeClassFilter = "all"
    rated: RatedScope = "rated_only"
    recency: RepertoireRecencyFilter = "all"
    total_matching_games: int = 0
    saved_summary: RepertoireDrillSavedSummary = Field(
        default_factory=RepertoireDrillSavedSummary
    )
    lines: list[RepertoireDrillLine] = Field(default_factory=list)


class RepertoireDrillCompleteRequest(BaseModel):
    color: Literal["white", "black"]
    mode: RepertoireDrillModeLiteral = "line"
    line_key: str = Field(..., min_length=4, max_length=255)
    opening_name: str | None = Field(default=None, max_length=255)
    clean: bool = True


class RepertoireDrillCompleteResponse(BaseModel):
    line_key: str
    status: Literal["learning", "review", "mastered"]
    attempts_count: int
    clean_completions_count: int
    repetitions: int
    interval_days: int
    due_at: datetime
    last_practiced_at: datetime
    saved_summary: RepertoireDrillSavedSummary


# ---------------------------------------------------------------------------
# Spec 017: Trend-Driven Coach Navigation & App Destination Actions
# ---------------------------------------------------------------------------


class CoachNextStepItem(BaseModel):
    id: str
    category: Literal["train", "repertoire", "study", "games", "analyze"]
    title: str
    reason: str
    metric_badge: str | None = None
    action: CoachNavigationAction


class CoachNextStepsResponse(BaseModel):
    summary_line: str
    steps: list[CoachNextStepItem] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Guided Today Daily Plan (3-Step Routine)
# ---------------------------------------------------------------------------

TodayStepKeyLiteral = Literal[
    "review_game",
    "analyze_games",
    "mistake_drills",
    "opening_leak",
    "study_guide",
]
TodayStepStatusLiteral = Literal["pending", "completed", "locked"]
TodayCompletableStepKeyLiteral = Literal["review_game", "study_guide"]


class TodayStepActionRead(BaseModel):
    kind: Literal[
        "open_game",
        "analyze_batch",
        "practice_drills",
        "practice_openings",
        "practice_guide",
    ]
    game_id: int | None = None
    ply_number: int | None = None
    theme_key: str | None = None
    color: Literal["white", "black"] | None = None
    moves_uci: list[str] = Field(default_factory=list)
    guide_slug: str | None = None
    include_upcoming: bool = False


class TodayPlanStepRead(BaseModel):
    step_number: int
    step_key: TodayStepKeyLiteral
    status: TodayStepStatusLiteral
    title: str
    subtitle: str
    cta_label: str
    progress_current: int | None = None
    progress_target: int | None = None
    action: TodayStepActionRead


class TodayPlanResponse(BaseModel):
    local_date: str
    total_games: int = 0
    analyzed_games: int = 0
    rating_label: str | None = None
    completed_steps_count: int = 0
    total_steps_count: int = 0
    all_completed: bool = False
    top_pattern_line: str | None = None
    steps: list[TodayPlanStepRead] = Field(default_factory=list)


class TodayCompleteStepRequest(BaseModel):
    step_key: TodayCompletableStepKeyLiteral
    target_ref: str | None = Field(default=None, max_length=128)
    tz: str | None = Field(default=None, max_length=64)
    tz_offset_minutes: int | None = Field(default=None, ge=-840, le=840)
