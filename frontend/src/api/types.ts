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
export type ActiveView = "games" | "overview";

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
  analysis_status: string;
}

export interface GamePly {
  ply_number: number;
  side_to_move: PlayerColor;
  san: string;
  uci: string;
  fen: string;
  clock_remaining_sec: number | null;
  time_spent_sec: number | null;
}

export interface GameDetail extends GameListItem {
  pgn: string;
  plies: GamePly[];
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
