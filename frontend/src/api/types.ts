export type AuthMode = "local" | "password" | "multiuser";

export interface AuthUserRead {
  id: number;
  email: string | null;
  display_name: string;
  role: "admin" | "member";
}

export interface AuthStatusResponse {
  auth_mode: AuthMode;
  authenticated: boolean;
  user?: AuthUserRead | null;
  byok_enabled?: boolean | null;
}

export interface GenericMessageResponse {
  ok: boolean;
  message: string;
}

export interface InvitePreviewResponse {
  valid: boolean;
  email: string | null;
  prefill_chesscom_username: string | null;
  expires_at: string | null;
}

export interface AcceptInviteResponse extends AuthStatusResponse {
  auto_linked_username: string | null;
  auto_link_note: string | null;
}

export interface UserAiSettingsResponse {
  byok_enabled: boolean;
  has_byok: boolean;
  byok_provider: "gemini" | "openai_compatible" | null;
  byok_key_hint: string | null;
  byok_base_url: string | null;
  byok_model: string | null;
  shared_ai_available: boolean;
  is_unlimited: boolean;
  daily_quota: number | null;
  used_today: number;
  remaining_today: number | null;
}

export interface InviteRequestRead {
  id: number;
  email: string;
  chesscom_username: string | null;
  note: string | null;
  status: "pending" | "approved" | "declined";
  created_at: string;
  reviewed_at: string | null;
}

export interface InviteRequestListResponse {
  items: InviteRequestRead[];
}

export interface ApproveInviteResponse {
  request: InviteRequestRead;
  invite_url: string;
  email_sent: boolean;
  email_error: string | null;
}

export interface DirectInviteResponse {
  email: string;
  invite_url: string;
  email_sent: boolean;
  email_error: string | null;
}

export interface AdminUserRead {
  id: number;
  slug: string;
  email: string | null;
  display_name: string;
  role: "admin" | "member";
  is_active: boolean;
  linked_username: string | null;
  games_count: number;
  ai_requests_today: number;
  ai_daily_quota_override: number | null;
  effective_daily_quota: number | null;
  has_byok: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface AdminUserListResponse {
  items: AdminUserRead[];
}

export interface AdminResetLinkResponse {
  email: string;
  reset_url: string;
  email_sent: boolean;
  email_error: string | null;
}

export type SyncMode = "incremental" | "full";
export type SyncStatus =
  | "queued"
  | "running"
  | "completed"
  | "partial"
  | "failed";

export type TimeClass = "bullet" | "blitz" | "rapid" | "daily";
export type GamePlatform = "chesscom" | "lichess" | "pgn";
export type PlatformFilter = "all" | GamePlatform;
export type PlayerColor = "white" | "black";
export type PlayerResult = "win" | "loss" | "draw";

export interface ImportPgnRequest {
  pgn: string;
  player_side_mode: "auto" | "white" | "black";
  player_name?: string | null;
  default_time_class: TimeClass;
  rated: boolean;
}

export interface ImportPgnResponse {
  imported_count: number;
  duplicate_count: number;
  skipped_variant_count: number;
  error_count: number;
  errors: string[];
  imported_game_ids: number[];
  enqueued_count: number;
}

export type DepthPreset = "standard" | "deep";
export type AnalysisStatusValue =
  | "pending"
  | "queued"
  | "running"
  | "analyzed"
  | "failed";
export type MovePhase = "opening" | "middlegame" | "endgame";
export type MoveClassification =
  | "best"
  | "good"
  | "inaccuracy"
  | "mistake"
  | "blunder"
  | "missed_opportunity";
export type BatchAnalysisScope = "latest_50" | "all_remaining";

export interface HealthResponse {
  status: string;
  database: {
    ok: boolean;
    error?: string | null;
  };
  engine: {
    ok: boolean;
    name: string | null;
    path: string | null;
    error?: string | null;
  };
  chesscom_user_agent: {
    configured: boolean;
    warning: string | null;
  };
  ai_configured: boolean;
  ai_provider?: string | null;
  ai_model?: string | null;
}

export interface SyncRun {
  id: number;
  mode: SyncMode;
  status: SyncStatus;
  started_at: string | null;
  finished_at: string | null;
  archives_total: number;
  archives_processed: number;
  archives_unchanged: number;
  games_imported: number;
  games_skipped_duplicate: number;
  games_skipped_variant: number;
  games_failed: number;
  error_message: string | null;
  already_running?: boolean;
}

export interface LinkedAccountSummary {
  id: number;
  platform: string;
  normalized_username: string;
  display_username: string;
  platform_profile_url: string | null;
  last_synced_at: string | null;
  games_count: number;
  active_sync: boolean;
  latest_sync_run: SyncRun | null;
}

export interface AccountsResponse {
  accounts: LinkedAccountSummary[];
}

export interface TopPvLine {
  rank: number;
  move_uci: string;
  move_san: string;
  san_line: string[];
  eval_cp: number | null;
  eval_mate: number | null;
  eval_win_prob_white: number;
}

export interface GameAnalysisSummary {
  engine_name: string;
  analysis_depth: number;
  multipv_count: number;
  analyzed_at: string;
  initial_eval_cp: number | null;
  initial_eval_mate: number | null;
  initial_eval_win_prob_white: number | null;
  player_accuracy: number | null;
  opponent_accuracy: number | null;
  opening_accuracy: number | null;
  middlegame_accuracy: number | null;
  endgame_accuracy: number | null;
  player_acpl: number | null;
  best_count: number;
  good_count: number;
  inaccuracy_count: number;
  mistake_count: number;
  blunder_count: number;
  missed_opportunity_count: number;
  critical_moments_count: number;
  time_trouble_moves_count: number | null;
  peak_win_prob: number | null;
  worst_win_prob: number | null;
  peak_advantage_cp: number | null;
  worst_deficit_cp: number | null;
  endgame_entry_type?: string | null;
  endgame_final_type?: string | null;
  endgame_entry_ply?: number | null;
  endgame_peak_wp?: number | null;
  endgame_worst_wp?: number | null;
  tactical_oversight_count?: number | null;
  positional_leak_count?: number | null;
  calculation_error_count?: number | null;
}

export type CoachingBand = "beginner" | "improver" | "club" | "advanced";
export type CoachingLevelSetting =
  | "auto"
  | "beginner"
  | "improver"
  | "club"
  | "advanced";
export type RatingSource = "live_pool" | "daily_fallback" | "unrated_default";

export interface GameErrorPattern {
  ply_number: number;
  pattern_kind: "error_nature" | "strategic_motif" | "tactical_motif";
  pattern_key: string;
  phase: MovePhase;
  win_prob_loss: number;
}

export interface AnalysisStatus {
  total_games: number;
  analyzed_games: number;
  queued_games: number;
  running_games: number;
  pending_games: number;
  failed_games: number;
  background_paused: boolean;
  default_depth: number;
  min_depth: number;
  max_depth: number;
  default_depth_preset: DepthPreset;
  standard_depth: number;
  deep_depth: number;
  active_game_id: number | null;
  coaching_level?: CoachingLevelSetting;
  active_coaching_band?: CoachingBand;
}

export interface EnqueueGameAnalysisResponse {
  game_id: number;
  analysis_status: AnalysisStatusValue | string;
  job_id: number | null;
  priority: number | null;
  depth_preset: DepthPreset | null;
  target_depth: number | null;
  action:
    | "enqueued"
    | "promoted"
    | "already_running"
    | "already_analyzed"
    | string;
}

export interface BatchEnqueueResponse {
  enqueued_count: number;
  already_queued_count: number;
  depth_preset: DepthPreset;
  target_depth: number;
  status: AnalysisStatus;
}

export type TerminalReason =
  | "checkmate"
  | "stalemate"
  | "insufficient_material"
  | "fivefold_repetition"
  | "seventyfive_moves";

export interface EvaluatePositionRequest {
  root_fen?: string | null;
  moves_uci: string[];
  depth?: number;
  multipv?: number;
}

export interface EvaluatePositionResponse {
  fen: string;
  side_to_move: PlayerColor;
  eval_cp: number | null;
  eval_mate: number | null;
  eval_win_prob_white: number;
  is_terminal: boolean;
  terminal_reason: TerminalReason | null;
  engine_name: string;
  depth: number;
  top_pvs: TopPvLine[];
}

export interface GameListItem {
  id: number;
  platform: string;
  external_game_id: string;
  external_url: string;
  played_at: string;
  time_class: TimeClass | string;
  time_control: string;
  rated: boolean;
  rules: string;
  initial_fen: string | null;
  player_color: PlayerColor;
  white_username: string;
  white_rating: number | null;
  black_username: string;
  black_rating: number | null;
  opponent_username: string;
  opponent_rating: number | null;
  player_rating: number | null;
  player_result: PlayerResult;
  termination: string;
  eco_code: string | null;
  opening_name: string | null;
  opening_family_key?: string;
  ply_count: number;
  move_count: number;
  analysis_status: AnalysisStatusValue | string;
  player_accuracy?: number | null;
  analysis_depth?: number | null;
}

export interface GamePly {
  ply_number: number;
  side_to_move: PlayerColor;
  san: string;
  uci: string;
  fen: string;
  clock_remaining_sec: number | null;
  time_spent_sec: number | null;
  eval_cp?: number | null;
  eval_mate?: number | null;
  eval_win_prob_white?: number | null;
  win_prob_loss?: number | null;
  cpl?: number | null;
  best_move_uci?: string | null;
  best_move_san?: string | null;
  top_pvs?: TopPvLine[] | null;
  phase?: MovePhase | null;
  classification?: MoveClassification | null;
  is_critical?: boolean | null;
  is_time_trouble?: boolean | null;
}

export interface GameDetail extends GameListItem {
  pgn: string;
  plies: GamePly[];
  analysis_summary?: GameAnalysisSummary | null;
  error_patterns?: GameErrorPattern[];
  analysis_error?: string | null;
  analysis_target_depth?: number | null;
}

export interface PaginatedGamesResponse {
  items: GameListItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface GameFiltersState {
  platform?: "" | GamePlatform;
  timeClass: "" | TimeClass;
  color: "" | PlayerColor;
  result: "" | PlayerResult;
  dateFrom: string;
  dateTo: string;
  search: string;
}

export const EMPTY_GAME_FILTERS: GameFiltersState = {
  platform: "",
  timeClass: "",
  color: "",
  result: "",
  dateFrom: "",
  dateTo: "",
  search: "",
};

// ---------------------------------------------------------------------------
// Spec 003: Player Overview & Overall vs. Recent Trends types
// ---------------------------------------------------------------------------

export type WorkspaceTab = "coach" | "practice" | "games" | "insights";
export type OverviewTimeClassFilter = "all" | TimeClass;
export type OverviewColorFilter = "both" | PlayerColor;
export type OverviewRatedScope = "rated_only" | "all";
export type OverviewWindowType =
  | "last_30_games"
  | "last_50_games"
  | "last_30_days"
  | "last_90_days";
export type OverviewWindowSlice = "overall" | "recent" | "baseline";
export type ConfidenceLevel = "insufficient" | "low" | "moderate" | "high";
export type EligibleConfidence = "low" | "moderate" | "high";
export type MetricStatus = "ok" | "insufficient_data" | "not_applicable";
export type TerminationCategory =
  | "checkmate"
  | "resignation"
  | "timeout"
  | "abandonment"
  | "agreement"
  | "stalemate"
  | "repetition"
  | "insufficient_material"
  | "fifty_move"
  | "other";
export type ConversionBucket =
  | "winning_all"
  | "winning_converted"
  | "winning_unconverted";
export type DefenseBucket = "worse_all" | "worse_saved" | "worse_lost";
export type ErrorNatureKey =
  | "one_move_tactical_oversight"
  | "quiet_positional_leak"
  | "deeper_calculation_error";
export type StrategicMotifKey =
  | "gave_up_bishop_pair_open"
  | "weakened_castled_king"
  | "traded_down_when_behind"
  | "avoided_simplification_when_ahead"
  | "bad_endgame_transition"
  | "delayed_development_or_castling";
export type TacticalMotifKey =
  | "missed_or_allowed_mate"
  | "back_rank_weakness"
  | "hung_piece"
  | "fork_or_double_attack";
export type ReachableEndgameType =
  | "Rook"
  | "Pawn"
  | "Minor-piece"
  | "Rook+Minor"
  | "Queen";
export type EndgameConversionBucket = "winning_unconverted";
export type TiltBucket = "after_2_plus_losses" | "non_tilt";
export type SessionBucket = "game_6_plus" | "games_1_to_3";
export type SignalDirection =
  | "improvement"
  | "regression"
  | "persistent_pattern";
export type SignalCategory =
  | "results"
  | "accuracy"
  | "phase"
  | "errors"
  | "conversion"
  | "defense"
  | "time_management"
  | "termination"
  | "opening";
export type SignalUnit = "pp" | "%" | "cp" | "per_100_moves" | "per_game";

export interface OverviewFilterSlice {
  platform?: PlatformFilter;
  time_class: OverviewTimeClassFilter;
  color: OverviewColorFilter;
  rated: OverviewRatedScope;
  window: OverviewWindowType;
  rating_time_class: TimeClass | null;
}

export const DEFAULT_OVERVIEW_FILTERS: OverviewFilterSlice = {
  platform: "all",
  time_class: "all",
  color: "both",
  rated: "rated_only",
  window: "last_30_games",
  rating_time_class: null,
};

export interface WindowPartitionSummary {
  computed_at: string;
  window: OverviewWindowType;
  snapshot_max_played_at: string | null;
  snapshot_max_game_id: number | null;
  recent_min_played_at: string | null;
  recent_min_game_id: number | null;
  cutoff_played_at: string | null;
  overall_games: number;
  recent_games: number;
  baseline_games: number;
  overall_analyzed: number;
  recent_analyzed: number;
  baseline_analyzed: number;
  total_archive_games: number;
  unrated_games_in_slice: number;
}

export interface MetricComparison {
  overall: number | null;
  recent: number | null;
  baseline: number | null;
  delta: number | null;
  sample_overall: number;
  sample_recent: number;
  sample_baseline: number;
  min_sample_required: number;
  confidence: ConfidenceLevel;
  status: MetricStatus;
}

export interface GameDrilldownDescriptor {
  label: string;
  expected_count: number;
  platform?: GamePlatform | null;
  time_class: TimeClass | null;
  color: PlayerColor | null;
  rated: boolean | null;
  window_slice: OverviewWindowSlice;
  snapshot_max_played_at: string | null;
  snapshot_max_game_id: number | null;
  window_min_played_at: string | null;
  window_min_game_id: number | null;
  window_before_played_at: string | null;
  window_before_game_id: number | null;
  played_from: string | null;
  played_before: string | null;
  opening_family: string | null;
  result: PlayerResult | null;
  termination_category: TerminationCategory | null;
  analyzed_only: boolean;
  has_player_moves: boolean;
  phase_present: MovePhase | null;
  conversion_bucket: ConversionBucket | null;
  defense_bucket: DefenseBucket | null;
  time_trouble_only: boolean;
  error_nature?: ErrorNatureKey | null;
  strategic_motif?: StrategicMotifKey | null;
  tactical_motif?: TacticalMotifKey | null;
  endgame_type?: ReachableEndgameType | null;
  endgame_conversion_bucket?: EndgameConversionBucket | null;
  tilt_bucket?: TiltBucket | null;
  session_bucket?: SessionBucket | null;
}

export interface RecordSplit {
  wins: number;
  draws: number;
  losses: number;
  total: number;
  score_pct: number | null;
}

export interface ArchiveRecordSummary {
  overall: RecordSplit;
  recent: RecordSplit;
  baseline: RecordSplit;
  score_comparison: MetricComparison;
  recent_drilldown: GameDrilldownDescriptor;
  overall_drilldown: GameDrilldownDescriptor;
}

export interface ColorBreakdownItem {
  color: PlayerColor;
  overall: RecordSplit;
  recent: RecordSplit;
  baseline: RecordSplit;
  score_comparison: MetricComparison;
  drilldown: GameDrilldownDescriptor;
}

export interface TimeControlBreakdownItem {
  time_class: TimeClass;
  overall: RecordSplit;
  recent: RecordSplit;
  baseline: RecordSplit;
  score_comparison: MetricComparison;
  drilldown: GameDrilldownDescriptor;
}

export interface RatingPoolOption {
  time_class: TimeClass;
  rated_games_count: number;
  current_rating: number;
}

export interface RatingPoint {
  played_at: string;
  rating: number;
  partition: "baseline" | "recent";
  game_id: number;
  bucket_games: number;
  min_rating: number;
  max_rating: number;
}

export interface RatingTrajectory {
  active_time_class: TimeClass | null;
  rating_platform?: string | null;
  available_pools: RatingPoolOption[];
  current_rating: number | null;
  period_high: number | null;
  period_low: number | null;
  recent_net_change: number | null;
  total_rated_games: number;
  recent_rated_games: number;
  baseline_rated_games: number;
  recent_boundary_index: number | null;
  recent_boundary_played_at: string | null;
  bucketed: boolean;
  points: RatingPoint[];
}

export interface PartitionCounts {
  overall: number;
  recent: number;
  baseline: number;
}

export interface TerminationCategoryItem {
  category: TerminationCategory;
  label: string;
  count_overall: number;
  count_recent: number;
  count_baseline: number;
  share: MetricComparison;
  drilldown: GameDrilldownDescriptor;
}

export interface TerminationProfile {
  wins_total: PartitionCounts;
  losses_total: PartitionCounts;
  draws_total: PartitionCounts;
  draw_rate: MetricComparison;
  win_categories: TerminationCategoryItem[];
  loss_categories: TerminationCategoryItem[];
  draw_categories: TerminationCategoryItem[];
}

export interface OpeningFamilyPerformance {
  color: PlayerColor;
  family_key: string;
  display_name: string;
  eco_range: string | null;
  total_games: number;
  wins: number;
  draws: number;
  losses: number;
  overall_score_pct: number;
  recent_games: number;
  recent_score_pct: number | null;
  baseline_games: number;
  baseline_score_pct: number | null;
  delta_score_pct: number | null;
  confidence: ConfidenceLevel;
  drilldown: GameDrilldownDescriptor;
}

export interface OpeningRepertoire {
  white: OpeningFamilyPerformance[];
  black: OpeningFamilyPerformance[];
}

export interface ArchiveTrends {
  record: ArchiveRecordSummary;
  color_breakdown: ColorBreakdownItem[];
  time_control_breakdown: TimeControlBreakdownItem[];
  rating_trajectory: RatingTrajectory;
  terminations: TerminationProfile;
  openings: OpeningRepertoire;
}

export interface EngineCoverage {
  total_matching_games: number;
  analyzed_matching_games: number;
  recent_total_games: number;
  recent_analyzed_games: number;
  baseline_total_games: number;
  baseline_analyzed_games: number;
  eligible_player_move_games_overall: number;
  eligible_player_move_games_recent: number;
  eligible_player_move_games_baseline: number;
  has_sufficient_comparison_coverage: boolean;
}

export interface PhaseMetric {
  accuracy: MetricComparison;
  drilldown: GameDrilldownDescriptor;
}

export interface PhaseAccuracies {
  opening: PhaseMetric;
  middlegame: PhaseMetric;
  endgame: PhaseMetric;
}

export interface ErrorProfile {
  total_player_moves_overall: number;
  total_player_moves_recent: number;
  total_player_moves_baseline: number;
  blunders_per_game: MetricComparison;
  blunders_per_100: MetricComparison;
  mistakes_per_game: MetricComparison;
  mistakes_per_100: MetricComparison;
  inaccuracies_per_game: MetricComparison;
  inaccuracies_per_100: MetricComparison;
  missed_opportunities_per_game: MetricComparison;
  missed_opportunities_per_100: MetricComparison;
  blunders_mistakes_per_100: MetricComparison;
  drilldown: GameDrilldownDescriptor;
}

export interface ConversionWindowStats {
  winning_games: number;
  converted: number;
  unconverted: number;
  drawn: number;
  lost: number;
  rate_pct: number | null;
}

export interface ConversionTrends {
  overall: ConversionWindowStats;
  recent: ConversionWindowStats;
  baseline: ConversionWindowStats;
  comparison: MetricComparison;
  converted_drilldown: GameDrilldownDescriptor;
  unconverted_drilldown: GameDrilldownDescriptor;
  all_drilldown: GameDrilldownDescriptor;
}

export interface DefenseWindowStats {
  worse_games: number;
  saved: number;
  won: number;
  drawn: number;
  lost: number;
  rate_pct: number | null;
}

export interface DefenseTrends {
  overall: DefenseWindowStats;
  recent: DefenseWindowStats;
  baseline: DefenseWindowStats;
  comparison: MetricComparison;
  saved_drilldown: GameDrilldownDescriptor;
  lost_drilldown: GameDrilldownDescriptor;
  all_drilldown: GameDrilldownDescriptor;
}

export interface TimeManagementWindowMetrics {
  clocked_analyzed_games: number;
  games_with_time_trouble: number;
  time_trouble_game_rate_pct: number | null;
  tt_moves: number;
  tt_games: number;
  tt_blunder_rate_per_100: number | null;
  tt_error_rate_per_100: number | null;
  tt_accuracy: number | null;
  normal_moves: number;
  normal_games: number;
  normal_blunder_rate_per_100: number | null;
  normal_error_rate_per_100: number | null;
  normal_accuracy: number | null;
  penalty_error_rate_delta: number | null;
  penalty_accuracy_delta: number | null;
  within_slice_confidence: ConfidenceLevel;
  within_slice_status: MetricStatus;
}

export interface TimeManagementTrends {
  status: MetricStatus;
  not_applicable_reason: string | null;
  overall: TimeManagementWindowMetrics;
  recent: TimeManagementWindowMetrics;
  baseline: TimeManagementWindowMetrics;
  game_rate_comparison: MetricComparison;
  tt_error_rate_comparison: MetricComparison;
  drilldown: GameDrilldownDescriptor;
}

export interface EngineTrends {
  coverage: EngineCoverage;
  overall_accuracy: MetricComparison;
  overall_accuracy_drilldown: GameDrilldownDescriptor;
  player_acpl: MetricComparison;
  phases: PhaseAccuracies;
  errors: ErrorProfile;
  conversion: ConversionTrends;
  defense: DefenseTrends;
  time_management: TimeManagementTrends;
}

export interface KeySignal {
  signal_id: string;
  category: SignalCategory;
  metric_key: string;
  direction: SignalDirection;
  confidence: EligibleConfidence;
  effect_ratio: number;
  unit: SignalUnit;
  headline: string;
  detail: string;
  recent_value: number | null;
  baseline_value: number | null;
  delta: number | null;
  overall_value: number | null;
  comparison_value: number | null;
  sample_recent: number | null;
  sample_baseline: number | null;
  sample_overall: number | null;
  sample_comparison: number | null;
  sample_games: number | null;
  drilldown: GameDrilldownDescriptor;
}

export interface OverviewResponse {
  filters: OverviewFilterSlice;
  partition: WindowPartitionSummary;
  key_signals: KeySignal[];
  archive: ArchiveTrends;
  engine: EngineTrends;
  available_platforms?: string[];
}

// ---------------------------------------------------------------------------
// Spec 005: Provider-Agnostic AI Coach types
// ---------------------------------------------------------------------------

export type CoachProviderLabel = "disabled" | "gemini" | "openai_compatible";

export type EndgameType =
  | "Non-endgame"
  | "Pawn"
  | "Rook"
  | "Minor-piece"
  | "Rook+Minor"
  | "Queen";

export type ThinkQuality =
  | "justified_think"
  | "costly_long_think"
  | "wasted_think"
  | "rushed_critical_mistake"
  | "normal";

export type OpeningInitiatorTag = "played" | "faced" | "mutual";

export interface CoachStatusResponse {
  configured: boolean;
  provider_label: CoachProviderLabel;
  model_name: string | null;
  setup_hint: string | null;
}

export interface ToolCallAuditItem {
  name: string;
  args_summary: Record<string, unknown>;
  ok: boolean;
  duration_ms: number;
  error: string | null;
}

export interface VerificationAuditSummary {
  lines_verified: number;
  lines_stripped: number;
  citations_verified: number;
  citations_stripped: number;
  drilldowns_verified: number;
  drilldowns_stripped: number;
}

export interface ToolCallAudit {
  provider_label: string;
  model_name: string;
  rounds_used: number;
  tool_calls: ToolCallAuditItem[];
  verification: VerificationAuditSummary;
  latency_ms: number;
  input_tokens: number | null;
  output_tokens: number | null;
}

export interface VerifiedMoveCitation {
  ply: number;
  label: string;
}

export interface VerifiedVariationAttachment {
  label: string;
  anchor_ply: number;
  anchor_variation_uci: string[];
  san_moves: string[];
  anchor_fen?: string | null;
}

export interface VerifiedBookLineAttachment {
  opening_name: string;
  eco: string | null;
  orientation: PlayerColor;
  label: string;
  san_moves: string[];
  ideas?: string[];
  pitfall?: string | null;
}

export interface ReviewPhaseSection {
  accuracy_pct: number | null;
  summary: string;
  move_citations: VerifiedMoveCitation[];
  variations: VerifiedVariationAttachment[];
}

export interface ReviewEndgameSection {
  reached: boolean;
  entry_type: EndgameType;
  final_type: EndgameType;
  accuracy_pct: number | null;
  summary: string;
  move_citations: VerifiedMoveCitation[];
  variations: VerifiedVariationAttachment[];
}

export interface ClockHighlightItem {
  ply: number;
  move_label: string;
  time_spent_sec: number;
  think_quality: ThinkQuality;
  sharpness_gap: number | null;
  note: string;
}

export interface ReviewClockSection {
  applicable: boolean;
  avg_think_sec: number | null;
  summary: string;
  highlights: ClockHighlightItem[];
}

export interface ReviewCriticalMoment {
  ply: number;
  move_label: string;
  summary: string;
  variations: VerifiedVariationAttachment[];
}

export interface GameCoachingReviewPayload {
  takeaway: string;
  opening: ReviewPhaseSection;
  middlegame: ReviewPhaseSection;
  endgame: ReviewEndgameSection;
  clock_management: ReviewClockSection;
  critical_moments: ReviewCriticalMoment[];
}

export interface GameCoachingReviewRead {
  id: number;
  game_id: number;
  analysis_depth_snapshot: number;
  provider_label: string;
  model_name: string;
  is_stale: boolean;
  created_at: string;
  updated_at: string;
  review: GameCoachingReviewPayload;
  audit: ToolCallAudit;
}

export interface GameCoachingReviewStateResponse {
  review: GameCoachingReviewRead | null;
  analysis_ready: boolean;
  game_analysis_status: string;
  is_stale: boolean;
}

export type CoachNavigationKind =
  | "train_theme"
  | "repertoire_tree"
  | "study_guide"
  | "opening_guide"
  | "games_drilldown"
  | "overview_section"
  | "analyze"
  | "analyze_batch";

export interface CoachNavigationAction {
  kind: CoachNavigationKind;
  label: string;
  theme_key?: string | null;
  study_slug?: string | null;
  opening_family_key?: string | null;
  color?: PlayerColor | null;
  moves_uci?: string[];
  overview_section?:
    | "summary"
    | "openings"
    | "performance"
    | "habits"
    | "coach"
    | null;
  drilldown?: GameDrilldownDescriptor | null;
}

export interface CoachNextStepItem {
  id: string;
  category: "train" | "repertoire" | "study" | "games" | "analyze";
  title: string;
  reason: string;
  metric_badge: string | null;
  action: CoachNavigationAction;
}

export interface CoachNextStepsResponse {
  summary_line: string;
  steps: CoachNextStepItem[];
}

export interface CoachingMessageAttachments {
  variations: VerifiedVariationAttachment[];
  move_citations: VerifiedMoveCitation[];
  book_lines: VerifiedBookLineAttachment[];
  drilldowns: GameDrilldownDescriptor[];
  navigation_actions?: CoachNavigationAction[];
}

export interface CoachingMessageRead {
  id: number;
  thread_id: number;
  role: "user" | "assistant";
  content: string;
  anchor_ply: number | null;
  anchor_label: string | null;
  anchor_fen: string | null;
  variation_moves_uci: string[];
  attachments: CoachingMessageAttachments;
  provider_label: string | null;
  model_name: string | null;
  audit: ToolCallAudit | null;
  created_at: string;
}

export interface CoachingThreadRead {
  id: number;
  scope: "game" | "overview" | "study";
  game_id: number | null;
  slice_key: string | null;
  title: string;
  created_at: string;
  updated_at: string;
  messages: CoachingMessageRead[];
}

export interface CoachingThreadListResponse {
  threads: CoachingThreadRead[];
}

export interface AskCoachResponse {
  thread: CoachingThreadRead;
  user_message: CoachingMessageRead;
  assistant_message: CoachingMessageRead;
}

export interface OverviewPriorityItem {
  rank: number;
  title: string;
  category: string;
  metric_badge: string | null;
  summary: string;
  sample_size: number | null;
  confidence: ConfidenceLevel | null;
  drilldown: GameDrilldownDescriptor | null;
  navigation_action?: CoachNavigationAction | null;
}

export interface RepertoireRecommendationItem {
  mode:
    | "double_down"
    | "revise_and_counter"
    | "hidden_gems"
    | "new_openings_to_try";
  opening_name: string;
  family_key: string | null;
  color: PlayerColor;
  initiator_tag: OpeningInitiatorTag | null;
  sample_size: number | null;
  score_pct: number | null;
  confidence: ConfidenceLevel | null;
  badge_label: string;
  rationale: string;
  book_lines: VerifiedBookLineAttachment[];
  drilldown: GameDrilldownDescriptor | null;
}

export interface OverviewRepertoireBrief {
  double_down: RepertoireRecommendationItem[];
  revise_and_counter: RepertoireRecommendationItem[];
  hidden_gems: RepertoireRecommendationItem[];
  new_openings_to_try: RepertoireRecommendationItem[];
}

export interface OverviewCoachBriefPayload {
  headline: string;
  coverage_note: string | null;
  priorities: OverviewPriorityItem[];
  repertoire: OverviewRepertoireBrief;
}

export interface OverviewCoachBriefRead {
  id: number;
  slice_key: string;
  time_class: OverviewTimeClassFilter;
  color: OverviewColorFilter;
  rated: OverviewRatedScope;
  window: OverviewWindowType;
  snapshot_overall_games: number;
  snapshot_analyzed_games: number;
  provider_label: string;
  model_name: string;
  is_stale: boolean;
  new_games_since_brief?: number;
  new_analyzed_since_brief?: number;
  stale_reasons?: string[];
  created_at: string;
  updated_at: string;
  brief: OverviewCoachBriefPayload;
  audit: ToolCallAudit;
}

export interface OverviewCoachBriefStateResponse {
  brief: OverviewCoachBriefRead | null;
  slice_games: number;
  slice_analyzed: number;
  is_stale: boolean;
  new_games_since_brief?: number;
  new_analyzed_since_brief?: number;
  stale_reasons?: string[];
  threads: CoachingThreadRead[];
}

// ---------------------------------------------------------------------------
// Spec 006: Strategic Leaks, Endgame Playbook & Tilt Analytics types
// ---------------------------------------------------------------------------

export interface ErrorNatureItem {
  key: ErrorNatureKey;
  label: string;
  description: string;
  count_overall: number;
  distinct_games: number;
  share_pct: number | null;
  share_comparison: MetricComparison;
  per_game: MetricComparison;
  drilldown: GameDrilldownDescriptor;
}

export interface ErrorNatureBreakdown {
  analyzed_games: number;
  total_classified_errors: number;
  items: ErrorNatureItem[];
}

export interface StrategicLeakItem {
  motif_key: StrategicMotifKey;
  title: string;
  description: string;
  coaching_cue: string;
  distinct_games: number;
  occurrences: number;
  recent_games: number;
  baseline_games: number;
  avg_win_prob_loss: number;
  total_win_prob_loss: number;
  blunder_count: number;
  mistake_count: number;
  missed_opportunity_count: number;
  confidence: EligibleConfidence;
  study_guide_slug?: string;
  rate_comparison?: MetricComparison | null;
  drilldown: GameDrilldownDescriptor;
  recent_drilldown?: GameDrilldownDescriptor | null;
}

export interface TacticalMotifItem {
  motif_key: TacticalMotifKey;
  title: string;
  description: string;
  coaching_cue: string;
  distinct_games: number;
  occurrences: number;
  recent_games: number;
  baseline_games: number;
  avg_win_prob_loss: number;
  total_win_prob_loss: number;
  study_guide_slug: string;
  rate_comparison?: MetricComparison | null;
  drilldown: GameDrilldownDescriptor;
  recent_drilldown?: GameDrilldownDescriptor | null;
}

export interface TacticalBreakdown {
  analyzed_games: number;
  total_tactical_oversights: number;
  items: TacticalMotifItem[];
}

export interface StrategicLeaksSummary {
  analyzed_games: number;
  min_recurring_games: number;
  below_threshold_count: number;
  items: StrategicLeakItem[];
}

export interface EndgamePlaybookItem {
  endgame_type: ReachableEndgameType;
  label: string;
  games_reached: number;
  wins: number;
  draws: number;
  losses: number;
  score_pct: number | null;
  accuracy: MetricComparison;
  winning_games: number;
  winning_converted: number;
  winning_unconverted: number;
  winning_conversion_pct: number | null;
  winning_conversion_status: MetricStatus;
  worse_games: number;
  worse_saved: number;
  worse_lost: number;
  defensive_save_pct: number | null;
  defensive_save_status: MetricStatus;
  golden_rules: string[];
  typical_pitfalls: string[];
  study_guide_slug?: string;
  drilldown: GameDrilldownDescriptor;
  unconverted_drilldown: GameDrilldownDescriptor;
}

export interface EndgamePlaybook {
  analyzed_games: number;
  total_endgame_games: number;
  items: EndgamePlaybookItem[];
}

export interface SessionGroupMetrics {
  games: number;
  wins: number;
  draws: number;
  losses: number;
  score_pct: number | null;
  rating_net_change: number | null;
  rated_delta_games: number;
  analyzed_games: number;
  avg_accuracy: number | null;
}

export interface SessionDiagnosticComparison {
  label: string;
  comparison_label: string;
  min_sample_required: number;
  target: SessionGroupMetrics;
  baseline: SessionGroupMetrics;
  score_delta_pct: number | null;
  score_confidence: ConfidenceLevel;
  score_status: MetricStatus;
  accuracy_delta_pct: number | null;
  accuracy_confidence: ConfidenceLevel;
  accuracy_status: MetricStatus;
  drilldown: GameDrilldownDescriptor;
  comparison_drilldown: GameDrilldownDescriptor;
}

export interface TiltAndFatigue {
  status: MetricStatus;
  not_applicable_reason: string | null;
  session_gap_minutes: number;
  daily_games_excluded: number;
  total_live_games: number;
  total_sessions: number;
  longest_session_games: number;
  tilt: SessionDiagnosticComparison | null;
  session_fatigue: SessionDiagnosticComparison | null;
}

export interface OverviewHabitsResponse {
  filters: OverviewFilterSlice;
  partition: WindowPartitionSummary;
  tactical_vs_positional: ErrorNatureBreakdown;
  tactical_breakdown?: TacticalBreakdown;
  strategic_leaks: StrategicLeaksSummary;
  endgame_playbook: EndgamePlaybook;
  tilt_and_fatigue: TiltAndFatigue;
}

// ---------------------------------------------------------------------------
// Spec 007: Interactive Phase Study Guides & Rating-Adaptive Coaching types
// ---------------------------------------------------------------------------

export type StudyGuideCategory =
  | "tactics_checkmates"
  | "middlegame"
  | "endgame";
export type StudyGuideType =
  | "opening"
  | "tactics_checkmates"
  | "middlegame"
  | "endgame"
  | "analysis_lab";
export type StudyScenarioKind =
  | "good_plan"
  | "common_mistake"
  | "defense"
  | "technique";

export interface CoachingLevelProfile {
  coaching_level: CoachingLevelSetting;
  active_band: CoachingBand;
  detected_band: CoachingBand;
  detected_rating: number | null;
  rating_source: RatingSource;
  source_time_class: TimeClass | null;
  sample_games: number;
  is_override: boolean;
  band_label: string;
  band_summary: string;
}

export interface LevelFocusMap {
  beginner: string;
  improver: string;
  club: string;
  advanced: string;
}

export interface BoardVisualShape {
  from_square: string;
  to_square: string | null;
  tone: "plan" | "good" | "threat";
}

export interface StudyStepVisual {
  step_index: number;
  caption: string;
  shapes: BoardVisualShape[];
}

export interface StudyScenario {
  id: string;
  label: string;
  kind: StudyScenarioKind;
  fen: string;
  orientation: PlayerColor;
  san_moves: string[];
  uci_moves: string[];
  explanation: string;
  key_idea: string;
  step_visuals?: StudyStepVisual[];
}

export interface StudyGuideSummary {
  slug: string;
  category: StudyGuideCategory;
  title: string;
  subtitle: string;
  recommended_bands: CoachingBand[];
  is_band_match: boolean;
  scenario_count: number;
  matching_games_count: number;
  recent_matching_games?: number;
  recent_window_games?: number;
  recommendation_reason: string | null;
  drilldown: GameDrilldownDescriptor | null;
}

export interface StudyRecommendationItem {
  guide_type: StudyGuideType;
  slug: string;
  title: string;
  subtitle: string;
  category: StudyGuideType;
  recommendation_reason: string;
  matching_games_count: number;
  recent_matching_games?: number;
  recent_window_games?: number;
  drilldown: GameDrilldownDescriptor | null;
}

export interface PhaseStudyGuideDetail {
  slug: string;
  category: StudyGuideCategory;
  title: string;
  subtitle: string;
  active_band: CoachingBand;
  recommended_bands: CoachingBand[];
  goal: string;
  checklist: string[];
  pawn_structure: string | null;
  pitfall: string;
  level_focus: LevelFocusMap;
  active_level_focus: string;
  matching_games_count: number;
  drilldown: GameDrilldownDescriptor | null;
  scenarios: StudyScenario[];
}

export interface OpeningResponseLine {
  id: string;
  label: string;
  opponent_move_hint: string;
  san_moves: string[];
  uci_moves: string[];
  plan: string;
  key_break: string;
  step_visuals?: StudyStepVisual[];
}

export interface OpeningCounterLine {
  for_side: PlayerColor;
  label: string;
  eco: string;
  san_moves: string[];
  uci_moves: string[];
  idea: string;
}

export interface OpeningSidePlayerStats {
  total_games: number;
  wins: number;
  draws: number;
  losses: number;
  score_pct: number;
  drilldown: GameDrilldownDescriptor;
}

export interface OpeningPlayerStats {
  as_white: OpeningSidePlayerStats | null;
  as_black: OpeningSidePlayerStats | null;
}

export interface OpeningStudyGuideDetail {
  family_key: string;
  name: string;
  eco: string | null;
  is_curated: boolean;
  fallback_note: string | null;
  initiator: "white" | "black" | "mutual";
  recommended_side: PlayerColor;
  default_orientation: PlayerColor;
  active_band: CoachingBand;
  style_tags: string[];
  description: string;
  goal: string;
  pawn_structure: string;
  piece_squares: string;
  pitfall: string;
  level_focus: LevelFocusMap;
  active_level_focus: string;
  starter_line_san: string[];
  responses: OpeningResponseLine[];
  counter_lines: OpeningCounterLine[];
  player_stats: OpeningPlayerStats;
}

export interface PlayedOpeningStudyItem {
  family_key: string;
  display_name: string;
  eco: string | null;
  color: PlayerColor;
  is_curated: boolean;
  total_games: number;
  recent_games?: number;
  score_pct: number;
  response_count: number;
  drilldown: GameDrilldownDescriptor;
}

export interface CuratedOpeningLibraryItem {
  family_key: string;
  name: string;
  eco: string;
  initiator: "white" | "black" | "mutual";
  recommended_side: PlayerColor;
  style_tags: string[];
  description: string;
  response_count: number;
  played_games_white: number;
  played_games_black: number;
}

export interface StudyHubResponse {
  profile: CoachingLevelProfile;
  analyzed_games: number;
  recent_window_games?: number;
  recommended: StudyRecommendationItem[];
  tactics_checkmates: StudyGuideSummary[];
  middlegame: StudyGuideSummary[];
  endgame: StudyGuideSummary[];
  played_openings: PlayedOpeningStudyItem[];
  curated_openings: CuratedOpeningLibraryItem[];
}

export interface AskStudyCoachRequest {
  guide_type: StudyGuideType;
  guide_slug: string;
  guide_title: string;
  scenario_label?: string | null;
  root_fen?: string | null;
  moves_uci: string[];
  question: string;
  thread_id?: number | null;
}

// ---------------------------------------------------------------------------
// Spec 008: Mistake-Replay Drills, "Quiz Me" & Verified Improvement Loop types
// ---------------------------------------------------------------------------

export type TrainingCategory = "tactics" | "strategic" | "endgames" | "openings";
export type TrainingCategoryFilter = "all" | TrainingCategory;
export type TrainingDrillStatus =
  | "new"
  | "learning"
  | "review"
  | "mastered"
  | "suspended";
export type GradeVerdict = "solved" | "playable" | "missed" | "revealed";
export type GradeAction = "attempt" | "accept_playable" | "reveal";
export type GradingSource =
  | "exact_best"
  | "checkmate"
  | "stored_multipv"
  | "live_engine"
  | "reveal";
export type SparringDifficulty = "match_level" | "full";
export type SparringMode = "drill" | "free_play";
export type SparringStatus = "ongoing" | "converted" | "held" | "slipped";
export type ImpactStatus = "ok" | "collecting" | "insufficient_baseline";
export type ImpactVerdict =
  | "collecting"
  | "insufficient_baseline"
  | "improving"
  | "early_trend"
  | "steady"
  | "early_dip"
  | "needs_work";
export type ImpactMetricKind = "motif_game_rate_pct" | "phase_accuracy_pct";

export interface GameQuizItem {
  index: number;
  ply_number: number;
  move_number: number;
  fen_before: string;
  side_to_move: PlayerColor;
  last_move_uci: string | null;
  last_move_san: string | null;
  phase: MovePhase;
  classification_hint: "blunder" | "mistake" | "missed_opportunity";
  theme_key: string;
  theme_label: string;
  theme_cue: string;
  hint_origin_square: string;
}

export interface GameQuizResponse {
  game_id: number;
  player_color: PlayerColor;
  opponent_username: string;
  opening_name: string | null;
  total_items: number;
  items: GameQuizItem[];
}

export interface GameQuizGradeRequest {
  ply_number: number;
  action: GradeAction;
  candidate_uci?: string | null;
  attempt_number: number;
  hints_used: number;
}

export interface MoveGradeResponse {
  verdict: GradeVerdict;
  resolved: boolean;
  is_exact_best: boolean;
  repeated_game_blunder: boolean;
  candidate_uci: string | null;
  candidate_san: string | null;
  loss_vs_best_wp: number | null;
  grading_source: GradingSource;
  feedback_title: string;
  feedback_body: string;
  nudge: string | null;
  best_move_uci: string | null;
  best_move_san: string | null;
  played_game_uci: string | null;
  played_game_san: string | null;
  refutation_move_uci?: string | null;
  refutation_move_san?: string | null;
  best_line_san: string[];
  visual_shapes: BoardVisualShape[];
  sparring_start_fen: string | null;
  sparring_start_wp_player: number | null;
}

export interface TrainingSummary {
  due_count: number;
  total_due_count?: number;
  review_due_count: number;
  new_count: number;
  learning_count: number;
  review_count: number;
  mastered_count: number;
  practiced_count?: number;
  practiced_today_count: number;
  daily_goal?: number;
  daily_goal_target?: number;
  practiced_today_drill_ids?: number[];
  clean_solve_rate_pct: number | null;
}

export interface TrainingActiveFilter {
  category: TrainingCategoryFilter;
  theme: string | null;
  theme_label: string | null;
}

export interface TrainingThemeCount {
  theme_key: string;
  label: string;
  category: TrainingCategory;
  due_count: number;
  total_count: number;
}

export interface TrainingDrillTag {
  theme_key: string;
  label: string;
  kind_label: string;
  cue: string;
}

export interface TrainingDrillCard {
  id: number;
  game_id: number;
  ply_number: number;
  move_number: number;
  fen_before: string;
  side_to_move: PlayerColor;
  last_move_uci: string | null;
  last_move_san: string | null;
  phase: MovePhase;
  category: TrainingCategory;
  primary_theme: string;
  theme_label: string;
  theme_cue: string;
  training_tags?: TrainingDrillTag[];
  hint_origin_square: string;
  study_guide_slug: string | null;
  is_multi_move: boolean;
  expected_steps: number;
  status: TrainingDrillStatus;
  due_at: string;
  interval_days: number;
  repetitions: number;
  attempts_count: number;
  clean_solves_count?: number;
  last_practiced_at?: string | null;
  opponent_username: string;
  game_played_at: string;
  opening_name: string | null;
  priority_reason: string;
}

export interface TrainingQueueResponse {
  analyzed_games_count: number;
  active_band: CoachingBand;
  active_band_label: string;
  summary: TrainingSummary;
  active_filter: TrainingActiveFilter;
  available_themes: TrainingThemeCount[];
  items: TrainingDrillCard[];
}

export interface DrillAttemptRequest {
  action: GradeAction;
  candidate_uci?: string | null;
  step_index: number;
  attempt_number: number;
  hints_used: number;
}

export interface DrillSchedule {
  status: TrainingDrillStatus;
  interval_days: number;
  repetitions: number;
  due_at: string;
  requeue_in_session: boolean;
}

export interface DrillGameContext {
  game_id: number;
  ply_number: number;
  move_number: number;
  opponent_username: string;
  game_played_at: string;
  opening_name: string | null;
}

export interface DrillAttemptResponse extends MoveGradeResponse {
  drill_id: number;
  needs_next_step: boolean;
  auto_opponent_reply_uci: string | null;
  auto_opponent_reply_san: string | null;
  next_step_fen: string | null;
  next_step_hint_origin_square: string | null;
  schedule: DrillSchedule | null;
  game_context: DrillGameContext;
}

export interface DismissDrillResponse {
  drill_id: number;
  status: "suspended";
}

export interface SparringStepRequest {
  drill_id?: number | null;
  starting_fen: string;
  player_color: PlayerColor;
  start_wp_player: number;
  moves_uci: string[];
  player_move_uci: string | null;
  difficulty: SparringDifficulty;
  mode?: SparringMode;
  max_player_moves?: number;
  prior_worst_slip_move?: number | null;
}

export interface SparringStepResponse {
  status: SparringStatus;
  difficulty: SparringDifficulty;
  calibrated_band: CoachingBand;
  player_moves_played: number;
  max_player_moves: number;
  player_move_san: string | null;
  player_move_loss_wp: number | null;
  player_move_slipped: boolean;
  better_move_san: string | null;
  engine_move_uci: string | null;
  engine_move_san: string | null;
  moves_uci_after: string[];
  fen_after: string;
  eval_cp_white: number | null;
  eval_mate_white: number | null;
  win_prob_player: number;
  is_terminal: boolean;
  terminal_reason: string | null;
  outcome_headline: string | null;
  outcome_summary: string | null;
  worst_slip_move_number: number | null;
}

export interface ThemeImpactItem {
  theme_key: string;
  label: string;
  category: TrainingCategory;
  metric_kind: ImpactMetricKind;
  higher_is_better: boolean;
  drills_total: number;
  drills_practiced: number;
  drills_mastered: number;
  attempts_total: number;
  clean_solve_rate_pct: number | null;
  first_practiced_at: string;
  n_before: number;
  n_after: number;
  before_value: number | null;
  after_value: number | null;
  delta: number | null;
  status: ImpactStatus;
  confidence: ConfidenceLevel;
  verdict: ImpactVerdict;
  verdict_label: string;
  status_note: string;
  study_guide_slug: string | null;
  drilldown: GameDrilldownDescriptor | null;
}

export interface SuggestedTrainingTheme {
  theme_key: string;
  label: string;
  category: TrainingCategory;
  recent_games_affected: number;
  recent_window_games: number;
  drills_available: number;
  study_guide_slug: string | null;
}

export interface TrainingImpactResponse {
  min_games_required: number;
  analyzed_games_total: number;
  practiced_themes_count: number;
  mastered_drills_total: number;
  themes: ThemeImpactItem[];
  suggested_themes: SuggestedTrainingTheme[];
}

// ---------------------------------------------------------------------------
// Spec 013: Personal Opening Repertoire Tree, Auto-Sync & Weekly Digest
// ---------------------------------------------------------------------------

export type RepertoireRecencyFilter = "all" | "last_90_days" | "last_30_days";

export interface UserPreferencesResponse {
  auto_sync_enabled: boolean;
  weekly_digest_enabled: boolean;
  weekly_digest_day: number;
  weekly_digest_last_sent_at: string | null;
  email_digest_available: boolean;
  user_email: string | null;
}

export interface UserPreferencesUpdateRequest {
  auto_sync_enabled?: boolean;
  weekly_digest_enabled?: boolean;
  weekly_digest_day?: number;
}

export interface WeeklyDigestSendTestResponse {
  sent: boolean;
  provider: string;
  recipient: string | null;
  error: string | null;
}

export interface AutoSyncSkippedAccount {
  account_id: number;
  platform: string;
  reason: string;
}

export interface AutoSyncResponse {
  auto_sync_enabled: boolean;
  triggered_account_ids: number[];
  skipped: AutoSyncSkippedAccount[];
}

export interface RepertoireHistoryStep {
  ply: number;
  san: string;
  uci: string;
}

export interface RepertoireMoveStat {
  san: string;
  uci: string;
  games: number;
  share_pct: number;
  wins: number;
  draws: number;
  losses: number;
  score_pct: number;
  analyzed_games: number;
  avg_eval_cp_player: number | null;
  avg_win_prob_loss: number | null;
  mistake_rate_pct: number | null;
  best_move_san: string | null;
  is_leak: boolean;
}

export interface RepertoirePositionRead {
  fen: string;
  turn: PlayerColor;
  is_player_turn: boolean;
  ply: number;
  move_history: RepertoireHistoryStep[];
  opening_name: string | null;
  eco_code: string | null;
  games_reaching_position: number;
  wins: number;
  draws: number;
  losses: number;
  score_pct: number | null;
}

export interface RepertoireLeakItem {
  path_uci: string[];
  path_san: string[];
  ply_number: number;
  played_san: string;
  played_uci: string;
  recommended_san: string | null;
  games: number;
  analyzed_games: number;
  avg_win_prob_loss: number;
  mistake_rate_pct: number;
  score_pct: number;
  opening_name: string | null;
}

export interface RepertoireSampleGame {
  game_id: number;
  platform: string;
  played_at: string;
  time_class: string;
  opponent_username: string;
  opponent_rating: number | null;
  player_result: PlayerResult;
  opening_name: string | null;
  ply_at_position: number;
}

export interface RepertoireTreeResponse {
  color: PlayerColor;
  platform: PlatformFilter;
  time_class: OverviewTimeClassFilter;
  rated: OverviewRatedScope;
  recency: RepertoireRecencyFilter;
  total_matching_games: number;
  position: RepertoirePositionRead;
  moves: RepertoireMoveStat[];
  recurring_leaks: RepertoireLeakItem[];
  sample_games: RepertoireSampleGame[];
}

export interface WeeklyDigestPlatformRatingDelta {
  platform: string;
  time_class: string;
  games_played: number;
  current_rating: number;
  delta: number | null;
}

export interface WeeklyDigestOpeningHighlight {
  family_key: string;
  display_name: string;
  color: PlayerColor;
  games: number;
  wins: number;
  draws: number;
  losses: number;
  score_pct: number;
}

export interface WeeklyDigestNotableGame {
  game_id: number;
  platform: string;
  played_at: string;
  opponent_username: string;
  opponent_rating: number | null;
  player_color: PlayerColor;
  player_result: PlayerResult;
  opening_name: string | null;
  move_count?: number | null;
  player_accuracy: number | null;
}

export interface WeeklyDigestResponse {
  period_start: string;
  period_end: string;
  games_played: number;
  prior_week_games: number;
  wins: number;
  draws: number;
  losses: number;
  score_pct: number | null;
  games_by_platform: Record<string, number>;
  rating_deltas: WeeklyDigestPlatformRatingDelta[];
  analyzed_games: number;
  avg_accuracy: number | null;
  prior_avg_accuracy: number | null;
  accuracy_delta: number | null;
  blunders_per_game: number | null;
  bright_spot: string | null;
  top_focus: string | null;
  top_focus_theme_key: string | null;
  best_opening: WeeklyDigestOpeningHighlight | null;
  toughest_opening: WeeklyDigestOpeningHighlight | null;
  due_drills_count: number;
  mastered_this_week_count: number;
  notable_game: WeeklyDigestNotableGame | null;
}

// Spec 016: Active Repertoire Trainer & 7-Piece Syzygy Tablebase
export type TablebaseCategory =
  | "win"
  | "maybe-win"
  | "cursed-win"
  | "draw"
  | "blessed-loss"
  | "maybe-loss"
  | "loss"
  | "unknown";

export interface TablebaseMoveRead {
  uci: string;
  san: string;
  category: TablebaseCategory;
  dtz: number | null;
  dtm: number | null;
  zeroing: boolean;
  checkmate: boolean;
  stalemate: boolean;
  insufficient_material: boolean;
}

export interface TablebaseLookupResponse {
  fen: string;
  eligible: boolean;
  available: boolean;
  piece_count: number;
  reason: string | null;
  category: TablebaseCategory | null;
  dtz: number | null;
  dtm: number | null;
  checkmate: boolean;
  stalemate: boolean;
  insufficient_material: boolean;
  moves: TablebaseMoveRead[];
}

export type RepertoireDrillMode = "line" | "leaks";
export type RepertoireDrillProgressStatus =
  | "new"
  | "learning"
  | "review"
  | "mastered";

export interface RepertoireDrillStep {
  ply: number;
  fen_before: string;
  actor: "opponent" | "player";
  move_uci: string;
  move_san: string;
  acceptable_ucis: string[];
  acceptable_sans: string[];
  avoid_uci: string | null;
  avoid_san: string | null;
  avoid_games: number | null;
  avoid_avg_wp_loss: number | null;
  games_count: number;
  note: string | null;
}

export interface RepertoireDrillLine {
  id: string;
  line_key?: string;
  title: string;
  opening_name: string | null;
  eco_code: string | null;
  is_leak_drill: boolean;
  setup_moves_uci: string[];
  setup_moves_san: string[];
  steps: RepertoireDrillStep[];
  progress_status?: RepertoireDrillProgressStatus;
  attempts_count?: number;
  clean_completions_count?: number;
  due_at?: string | null;
  last_practiced_at?: string | null;
}

export interface RepertoireDrillSavedSummary {
  practiced_lines: number;
  mastered_lines: number;
  due_lines: number;
}

export interface RepertoireDrillResponse {
  color: PlayerColor;
  mode: RepertoireDrillMode;
  platform: PlatformFilter;
  time_class: OverviewTimeClassFilter;
  rated: OverviewRatedScope;
  recency: RepertoireRecencyFilter;
  total_matching_games: number;
  saved_summary?: RepertoireDrillSavedSummary;
  lines: RepertoireDrillLine[];
}

export interface RepertoireDrillCompleteRequest {
  color: PlayerColor;
  mode: RepertoireDrillMode;
  line_key: string;
  opening_name?: string | null;
  clean: boolean;
}

export interface RepertoireDrillCompleteResponse {
  line_key: string;
  status: "learning" | "review" | "mastered";
  attempts_count: number;
  clean_completions_count: number;
  repetitions: number;
  interval_days: number;
  due_at: string;
  last_practiced_at: string;
  saved_summary: RepertoireDrillSavedSummary;
}

// Guided Today Daily Plan
export type TodayStepKey =
  | "review_game"
  | "analyze_games"
  | "mistake_drills"
  | "opening_leak"
  | "study_guide";
export type TodayStepStatus = "pending" | "completed" | "locked";
export type TodayCompletableStepKey = "review_game" | "study_guide";

export interface TodayStepAction {
  kind:
    | "open_game"
    | "analyze_batch"
    | "practice_drills"
    | "practice_openings"
    | "practice_guide";
  game_id: number | null;
  ply_number: number | null;
  theme_key: string | null;
  color: PlayerColor | null;
  moves_uci: string[];
  guide_slug: string | null;
  include_upcoming: boolean;
}

export interface TodayPlanStep {
  step_number: number;
  step_key: TodayStepKey;
  status: TodayStepStatus;
  title: string;
  subtitle: string;
  cta_label: string;
  progress_current: number | null;
  progress_target: number | null;
  action: TodayStepAction;
}

export interface TodayPlanResponse {
  local_date: string;
  total_games: number;
  analyzed_games: number;
  rating_label: string | null;
  completed_steps_count: number;
  total_steps_count: number;
  all_completed: boolean;
  top_pattern_line: string | null;
  steps: TodayPlanStep[];
}

export interface TodayCompleteStepRequest {
  step_key: TodayCompletableStepKey;
  target_ref?: string | null;
}
