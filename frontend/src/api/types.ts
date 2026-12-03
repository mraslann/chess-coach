export type SyncMode = "incremental" | "full";
export type SyncStatus =
  | "queued"
  | "running"
  | "completed"
  | "partial"
  | "failed";

export type TimeClass = "bullet" | "blitz" | "rapid" | "daily";
export type PlayerColor = "white" | "black";
export type PlayerResult = "win" | "loss" | "draw";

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
  timeClass: "" | TimeClass;
  color: "" | PlayerColor;
  result: "" | PlayerResult;
  dateFrom: string;
  dateTo: string;
  search: string;
}

export const EMPTY_GAME_FILTERS: GameFiltersState = {
  timeClass: "",
  color: "",
  result: "",
  dateFrom: "",
  dateTo: "",
  search: "",
};
