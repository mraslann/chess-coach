import { localDateInputToIso } from "../utils/format";
import type {
  AcceptInviteResponse,
  AccountsResponse,
  AdminResetLinkResponse,
  AdminUserListResponse,
  AdminUserRead,
  AnalysisStatus,
  ApproveInviteResponse,
  AskCoachResponse,
  AskStudyCoachRequest,
  AuthStatusResponse,
  AutoSyncResponse,
  BatchAnalysisScope,
  BatchEnqueueResponse,
  CoachingLevelProfile,
  CoachingLevelSetting,
  CoachingThreadListResponse,
  CoachingThreadRead,
  CoachNextStepsResponse,
  CoachStatusResponse,
  DepthPreset,
  DirectInviteResponse,
  DismissDrillResponse,
  DrillAttemptRequest,
  DrillAttemptResponse,
  EnqueueGameAnalysisResponse,
  EvaluatePositionRequest,
  EvaluatePositionResponse,
  GameCoachingReviewRead,
  GameCoachingReviewStateResponse,
  GameDetail,
  GameDrilldownDescriptor,
  GameFiltersState,
  GameQuizGradeRequest,
  GameQuizResponse,
  GenericMessageResponse,
  HealthResponse,
  ImportPgnRequest,
  ImportPgnResponse,
  InvitePreviewResponse,
  InviteRequestListResponse,
  InviteRequestRead,
  LinkedAccountSummary,
  MoveGradeResponse,
  OpeningStudyGuideDetail,
  OverviewCoachBriefRead,
  OverviewCoachBriefStateResponse,
  OverviewFilterSlice,
  OverviewHabitsResponse,
  OverviewRatedScope,
  OverviewResponse,
  OverviewTimeClassFilter,
  PaginatedGamesResponse,
  PhaseStudyGuideDetail,
  PlatformFilter,
  PlayerColor,
  RepertoireDrillCompleteRequest,
  RepertoireDrillCompleteResponse,
  RepertoireDrillMode,
  RepertoireDrillResponse,
  RepertoireRecencyFilter,
  RepertoireTreeResponse,
  SparringStepRequest,
  SparringStepResponse,
  StudyGuideType,
  StudyHubResponse,
  SyncMode,
  SyncRun,
  TablebaseLookupResponse,
  TodayCompleteStepRequest,
  TodayPlanResponse,
  TrainingCategoryFilter,
  TrainingImpactResponse,
  TrainingQueueResponse,
  UserAiSettingsResponse,
  UserPreferencesResponse,
  UserPreferencesUpdateRequest,
  WeeklyDigestResponse,
  WeeklyDigestSendTestResponse,
} from "./types";

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;
  readonly code: string | null;
  readonly retryAfterSec: number | null;

  constructor(
    status: number,
    detail: string,
    code: string | null = null,
    retryAfterSec: number | null = null
  ) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.code = code;
    this.retryAfterSec = retryAfterSec;
  }
}

let unauthorizedHandler: (() => void) | null = null;

const CLIENT_READ_CACHE_TTL_MS = 5 * 60_000;
const CLIENT_READ_CACHE_MAX_ENTRIES = 120;
const clientReadCache = new Map<string, { expiresAt: number; data: unknown }>();
const inflightReadRequests = new Map<string, Promise<unknown>>();

export function clearClientReadCache(): void {
  clientReadCache.clear();
  inflightReadRequests.clear();
}

async function cachedGetJson<T>(
  url: string,
  signal?: AbortSignal
): Promise<T> {
  const now = Date.now();
  const hit = clientReadCache.get(url);
  if (hit && hit.expiresAt > now) {
    return hit.data as T;
  }

  let promise = inflightReadRequests.get(url) as Promise<T> | undefined;
  if (!promise) {
    promise = requestJson<T>(url)
      .then((data) => {
        if (clientReadCache.size >= CLIENT_READ_CACHE_MAX_ENTRIES) {
          const oldest = clientReadCache.keys().next().value;
          if (oldest) clientReadCache.delete(oldest);
        }
        clientReadCache.set(url, {
          expiresAt: Date.now() + CLIENT_READ_CACHE_TTL_MS,
          data,
        });
        return data;
      })
      .finally(() => {
        inflightReadRequests.delete(url);
      });
    inflightReadRequests.set(url, promise);
  }

  if (!signal) {
    return promise;
  }
  if (signal.aborted) {
    throw new DOMException("The operation was aborted.", "AbortError");
  }
  return new Promise<T>((resolve, reject) => {
    const onAbort = () => {
      reject(new DOMException("The operation was aborted.", "AbortError"));
    };
    signal.addEventListener("abort", onAbort, { once: true });
    promise.then(
      (value) => {
        signal.removeEventListener("abort", onAbort);
        resolve(value);
      },
      (err) => {
        signal.removeEventListener("abort", onAbort);
        reject(err);
      }
    );
  });
}

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

function isAuthEndpoint(url: string): boolean {
  return url === "/api/auth" || url.startsWith("/api/auth/");
}

function maybeNotifyUnauthorized(url: string, status: number): void {
  if (status === 401 && !isAuthEndpoint(url)) {
    unauthorizedHandler?.();
  }
}

export function isAbortError(err: unknown): boolean {
  return err instanceof DOMException && err.name === "AbortError";
}

export function getErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    return err.detail;
  }
  if (err instanceof Error && err.message) {
    return err.message;
  }
  return fallback;
}

async function fetchOrThrow(
  url: string,
  options: RequestInit,
  networkErrorMessage: string
): Promise<Response> {
  try {
    return await fetch(url, {
      credentials: "same-origin",
      ...options,
    });
  } catch (err) {
    if (isAbortError(err)) {
      throw err;
    }
    throw new ApiError(0, networkErrorMessage);
  }
}

async function extractErrorInfo(response: Response): Promise<{
  detail: string;
  code: string | null;
  retryAfterSec: number | null;
}> {
  const fallback =
    response.status >= 500
      ? "Something went wrong on the server."
      : "Couldn't complete that request.";

  const retryHeader = response.headers.get("retry-after");
  const parsedHeaderRetry =
    retryHeader && /^\d+$/.test(retryHeader.trim())
      ? Number.parseInt(retryHeader.trim(), 10)
      : null;

  try {
    const contentType = response.headers.get("content-type") ?? "";
    if (!contentType.includes("application/json")) {
      const text = (await response.text()).trim();
      if (!text || /^internal server error$/i.test(text) || text.startsWith("<")) {
        return { detail: fallback, code: null, retryAfterSec: parsedHeaderRetry };
      }
      return { detail: text, code: null, retryAfterSec: parsedHeaderRetry };
    }
    const payload: unknown = await response.json();
    if (payload && typeof payload === "object" && "detail" in payload) {
      const detail = (payload as { detail: unknown }).detail;
      if (typeof detail === "string" && detail.trim()) {
        return {
          detail: /^internal server error$/i.test(detail.trim())
            ? fallback
            : detail,
          code: null,
          retryAfterSec: parsedHeaderRetry,
        };
      }
      if (detail && typeof detail === "object" && !Array.isArray(detail)) {
        const obj = detail as {
          code?: unknown;
          message?: unknown;
          retry_after_sec?: unknown;
        };
        const code = typeof obj.code === "string" ? obj.code : null;
        const retryAfterSec =
          typeof obj.retry_after_sec === "number" &&
          Number.isFinite(obj.retry_after_sec)
            ? Math.max(1, Math.ceil(obj.retry_after_sec))
            : parsedHeaderRetry;
        const message =
          typeof obj.message === "string" && obj.message.trim()
            ? obj.message
            : fallback;
        return { detail: message, code, retryAfterSec };
      }
      if (Array.isArray(detail) && detail.length > 0) {
        const messages = detail
          .map((item) =>
            item && typeof item === "object" && "msg" in item
              ? String((item as { msg: unknown }).msg)
              : null
          )
          .filter((msg): msg is string => Boolean(msg));
        if (messages.length > 0) {
          return {
            detail: messages.join(" "),
            code: null,
            retryAfterSec: parsedHeaderRetry,
          };
        }
      }
    }
  } catch {
    return { detail: fallback, code: null, retryAfterSec: parsedHeaderRetry };
  }
  return { detail: fallback, code: null, retryAfterSec: parsedHeaderRetry };
}

async function requestJson<T>(
  url: string,
  options: RequestInit = {}
): Promise<T> {
  const response = await fetchOrThrow(
    url,
    {
      ...options,
      headers: {
        Accept: "application/json",
        ...(options.body ? { "Content-Type": "application/json" } : {}),
        ...(options.headers ?? {}),
      },
    },
    "Unable to reach Chess Study Room. Confirm the server is running and try again."
  );

  if (!response.ok) {
    maybeNotifyUnauthorized(url, response.status);
    const { detail, code, retryAfterSec } = await extractErrorInfo(response);
    throw new ApiError(response.status, detail, code, retryAfterSec);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const text = await response.text();
  if (!text) {
    return null as T;
  }
  return JSON.parse(text) as T;
}

export async function getAuthStatus(
  signal?: AbortSignal
): Promise<AuthStatusResponse> {
  return requestJson<AuthStatusResponse>("/api/auth/status", { signal });
}

export async function login(
  password: string,
  email?: string
): Promise<AuthStatusResponse> {
  const body = email !== undefined ? { email, password } : { password };
  return requestJson<AuthStatusResponse>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function logout(): Promise<AuthStatusResponse> {
  clearClientReadCache();
  return requestJson<AuthStatusResponse>("/api/auth/logout", {
    method: "POST",
  });
}

export async function requestInvite(payload: {
  email: string;
  chesscom_username?: string;
  note?: string;
}): Promise<GenericMessageResponse> {
  return requestJson<GenericMessageResponse>("/api/auth/request-invite", {
    method: "POST",
    body: JSON.stringify({
      email: payload.email,
      chesscom_username: payload.chesscom_username?.trim() || null,
      note: payload.note?.trim() || null,
    }),
  });
}

export async function getInvitePreview(
  token: string,
  signal?: AbortSignal
): Promise<InvitePreviewResponse> {
  return requestJson<InvitePreviewResponse>(
    `/api/auth/invite/${encodeURIComponent(token)}`,
    { signal }
  );
}

export async function acceptInvite(payload: {
  token: string;
  password: string;
  display_name?: string;
  chesscom_username?: string;
}): Promise<AcceptInviteResponse> {
  return requestJson<AcceptInviteResponse>("/api/auth/accept-invite", {
    method: "POST",
    body: JSON.stringify({
      token: payload.token,
      password: payload.password,
      display_name: payload.display_name?.trim() || null,
      chesscom_username: payload.chesscom_username?.trim() || null,
    }),
  });
}

export async function forgotPassword(
  email: string
): Promise<GenericMessageResponse> {
  return requestJson<GenericMessageResponse>("/api/auth/forgot-password", {
    method: "POST",
    body: JSON.stringify({ email }),
  });
}

export async function resetPassword(
  token: string,
  newPassword: string
): Promise<GenericMessageResponse> {
  return requestJson<GenericMessageResponse>("/api/auth/reset-password", {
    method: "POST",
    body: JSON.stringify({ token, new_password: newPassword }),
  });
}

export async function changePassword(
  currentPassword: string,
  newPassword: string
): Promise<GenericMessageResponse> {
  return requestJson<GenericMessageResponse>("/api/account/change-password", {
    method: "POST",
    body: JSON.stringify({
      current_password: currentPassword,
      new_password: newPassword,
    }),
  });
}

export async function logoutAllDevices(): Promise<GenericMessageResponse> {
  return requestJson<GenericMessageResponse>("/api/account/logout-all", {
    method: "POST",
  });
}

export async function deleteMyAccount(
  password: string
): Promise<GenericMessageResponse> {
  return requestJson<GenericMessageResponse>("/api/account", {
    method: "DELETE",
    body: JSON.stringify({ password }),
  });
}

export async function getUserAiSettings(
  signal?: AbortSignal
): Promise<UserAiSettingsResponse> {
  return requestJson<UserAiSettingsResponse>("/api/account/ai-settings", {
    signal,
  });
}

export async function saveUserByok(payload: {
  provider: "gemini" | "openai_compatible";
  api_key: string;
  base_url?: string;
  model?: string;
}): Promise<UserAiSettingsResponse> {
  return requestJson<UserAiSettingsResponse>("/api/account/ai-settings/byok", {
    method: "PUT",
    body: JSON.stringify({
      provider: payload.provider,
      api_key: payload.api_key,
      base_url: payload.base_url?.trim() || null,
      model: payload.model?.trim() || null,
    }),
  });
}

export async function deleteUserByok(): Promise<UserAiSettingsResponse> {
  return requestJson<UserAiSettingsResponse>("/api/account/ai-settings/byok", {
    method: "DELETE",
  });
}

export async function listAdminInviteRequests(
  statusFilter: "all" | "pending" | "approved" | "declined" = "all",
  signal?: AbortSignal
): Promise<InviteRequestListResponse> {
  return requestJson<InviteRequestListResponse>(
    `/api/admin/invite-requests?status=${encodeURIComponent(statusFilter)}`,
    { signal }
  );
}

export async function approveAdminInviteRequest(
  requestId: number
): Promise<ApproveInviteResponse> {
  return requestJson<ApproveInviteResponse>(
    `/api/admin/invite-requests/${requestId}/approve`,
    { method: "POST" }
  );
}

export async function declineAdminInviteRequest(
  requestId: number
): Promise<InviteRequestRead> {
  return requestJson<InviteRequestRead>(
    `/api/admin/invite-requests/${requestId}/decline`,
    { method: "POST" }
  );
}

export async function createAdminDirectInvite(payload: {
  email: string;
  chesscom_username?: string;
}): Promise<DirectInviteResponse> {
  return requestJson<DirectInviteResponse>("/api/admin/invites", {
    method: "POST",
    body: JSON.stringify({
      email: payload.email,
      chesscom_username: payload.chesscom_username?.trim() || null,
    }),
  });
}

export async function listAdminUsers(
  signal?: AbortSignal
): Promise<AdminUserListResponse> {
  return requestJson<AdminUserListResponse>("/api/admin/users", { signal });
}

export async function updateAdminUser(
  userId: number,
  payload: {
    is_active?: boolean;
    ai_daily_quota_override?: number | null;
    clear_quota_override?: boolean;
  }
): Promise<AdminUserRead> {
  return requestJson<AdminUserRead>(`/api/admin/users/${userId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function sendAdminPasswordReset(
  userId: number
): Promise<AdminResetLinkResponse> {
  return requestJson<AdminResetLinkResponse>(
    `/api/admin/users/${userId}/reset-password`,
    { method: "POST" }
  );
}

export async function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  const response = await fetchOrThrow(
    "/api/health",
    { headers: { Accept: "application/json" }, signal },
    "Unable to reach the Chess Study Room health endpoint."
  );

  // Health endpoint may return 503 with structured JSON when DB or engine is degraded.
  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) {
    const data = (await response.json()) as Partial<HealthResponse> | null;
    if (data && typeof data === "object" && "status" in data) {
      if (
        "database" in data &&
        "engine" in data &&
        "chesscom_user_agent" in data &&
        data.database &&
        data.engine &&
        data.chesscom_user_agent
      ) {
        return data as HealthResponse;
      }
      // Redacted minimal health payload indicates session expired in password mode.
      maybeNotifyUnauthorized("/api/health", 401);
      throw new ApiError(
        401,
        "Sign in to access Chess Study Room.",
        "auth_required"
      );
    }
  }

  if (!response.ok) {
    maybeNotifyUnauthorized("/api/health", response.status);
    const { detail, code, retryAfterSec } = await extractErrorInfo(response);
    throw new ApiError(response.status, detail, code, retryAfterSec);
  }

  throw new ApiError(response.status, "Unexpected health check response.");
}

export async function getAccounts(
  signal?: AbortSignal
): Promise<LinkedAccountSummary[]> {
  const data = await requestJson<AccountsResponse>("/api/accounts", { signal });
  return Array.isArray(data?.accounts) ? data.accounts : [];
}

export async function connectChessCom(
  username: string
): Promise<LinkedAccountSummary> {
  return requestJson<LinkedAccountSummary>("/api/accounts/chesscom", {
    method: "POST",
    body: JSON.stringify({ username: username.trim() }),
  });
}

export async function connectLichess(
  username: string
): Promise<LinkedAccountSummary> {
  return requestJson<LinkedAccountSummary>("/api/accounts/lichess", {
    method: "POST",
    body: JSON.stringify({ username: username.trim() }),
  });
}

export async function importPgn(
  payload: ImportPgnRequest
): Promise<ImportPgnResponse> {
  clearClientReadCache();
  return requestJson<ImportPgnResponse>("/api/games/import-pgn", {
    method: "POST",
    body: JSON.stringify({
      pgn: payload.pgn,
      player_side_mode: payload.player_side_mode,
      player_name: payload.player_name?.trim() || null,
      default_time_class: payload.default_time_class,
      rated: payload.rated,
    }),
  });
}

export async function deleteUploadedGame(gameId: number): Promise<void> {
  clearClientReadCache();
  await requestJson<void>(`/api/games/${gameId}`, {
    method: "DELETE",
  });
}

export async function triggerSync(
  accountId: number,
  mode: SyncMode = "incremental"
): Promise<SyncRun> {
  clearClientReadCache();
  return requestJson<SyncRun>(`/api/accounts/${accountId}/sync`, {
    method: "POST",
    body: JSON.stringify({ mode }),
  });
}

export async function getLatestSyncRun(
  accountId: number,
  signal?: AbortSignal
): Promise<SyncRun | null> {
  return requestJson<SyncRun | null>(
    `/api/accounts/${accountId}/sync-runs/latest`,
    { signal }
  );
}

export async function unlinkAccount(accountId: number): Promise<void> {
  clearClientReadCache();
  await requestJson<void>(`/api/accounts/${accountId}`, {
    method: "DELETE",
  });
}

export interface GetGamesParams {
  filters: GameFiltersState;
  drilldown?: GameDrilldownDescriptor | null;
  page: number;
  pageSize?: number;
  signal?: AbortSignal;
}

export async function getGames({
  filters,
  drilldown = null,
  page,
  pageSize = 25,
  signal,
}: GetGamesParams): Promise<PaginatedGamesResponse> {
  const params = new URLSearchParams();
  params.set("page", String(page));
  params.set("page_size", String(pageSize));

  if (drilldown) {
    if (drilldown.platform) {
      params.set("platform", drilldown.platform);
    }
    if (drilldown.time_class) {
      params.set("time_class", drilldown.time_class);
    }
    if (drilldown.color) {
      params.set("color", drilldown.color);
    }
    if (drilldown.result) {
      params.set("result", drilldown.result);
    }
    if (drilldown.rated !== null && drilldown.rated !== undefined) {
      params.set("rated", String(drilldown.rated));
    }
    if (drilldown.snapshot_max_played_at) {
      params.set("snapshot_max_played_at", drilldown.snapshot_max_played_at);
    }
    if (drilldown.snapshot_max_game_id !== null) {
      params.set("snapshot_max_game_id", String(drilldown.snapshot_max_game_id));
    }
    if (drilldown.window_min_played_at) {
      params.set("window_min_played_at", drilldown.window_min_played_at);
    }
    if (drilldown.window_min_game_id !== null) {
      params.set("window_min_game_id", String(drilldown.window_min_game_id));
    }
    if (drilldown.window_before_played_at) {
      params.set("window_before_played_at", drilldown.window_before_played_at);
    }
    if (drilldown.window_before_game_id !== null) {
      params.set(
        "window_before_game_id",
        String(drilldown.window_before_game_id)
      );
    }
    if (drilldown.played_from) {
      params.set("played_from", drilldown.played_from);
    }
    if (drilldown.played_before) {
      params.set("played_before", drilldown.played_before);
    }
    if (drilldown.opening_family) {
      params.set("opening_family", drilldown.opening_family);
    }
    if (drilldown.termination_category) {
      params.set("termination_category", drilldown.termination_category);
    }
    if (drilldown.analyzed_only) {
      params.set("analyzed_only", "true");
    }
    if (drilldown.has_player_moves) {
      params.set("has_player_moves", "true");
    }
    if (drilldown.phase_present) {
      params.set("phase_present", drilldown.phase_present);
    }
    if (drilldown.conversion_bucket) {
      params.set("conversion_bucket", drilldown.conversion_bucket);
    }
    if (drilldown.defense_bucket) {
      params.set("defense_bucket", drilldown.defense_bucket);
    }
    if (drilldown.time_trouble_only) {
      params.set("time_trouble_only", "true");
    }
    if (drilldown.error_nature) {
      params.set("error_nature", drilldown.error_nature);
    }
    if (drilldown.strategic_motif) {
      params.set("strategic_motif", drilldown.strategic_motif);
    }
    if (drilldown.tactical_motif) {
      params.set("tactical_motif", drilldown.tactical_motif);
    }
    if (drilldown.endgame_type) {
      params.set("endgame_type", drilldown.endgame_type);
    }
    if (drilldown.endgame_conversion_bucket) {
      params.set(
        "endgame_conversion_bucket",
        drilldown.endgame_conversion_bucket
      );
    }
    if (drilldown.tilt_bucket) {
      params.set("tilt_bucket", drilldown.tilt_bucket);
    }
    if (drilldown.session_bucket) {
      params.set("session_bucket", drilldown.session_bucket);
    }
  } else {
    if (filters.platform) {
      params.set("platform", filters.platform);
    }
    if (filters.timeClass) {
      params.set("time_class", filters.timeClass);
    }
    if (filters.color) {
      params.set("color", filters.color);
    }
    if (filters.result) {
      params.set("result", filters.result);
    }
    if (filters.dateFrom) {
      const playedFrom = localDateInputToIso(filters.dateFrom, false);
      if (playedFrom) {
        params.set("played_from", playedFrom);
      } else {
        params.set("date_from", filters.dateFrom);
      }
    }
    if (filters.dateTo) {
      const playedTo = localDateInputToIso(filters.dateTo, true);
      if (playedTo) {
        params.set("played_to", playedTo);
      } else {
        params.set("date_to", filters.dateTo);
      }
    }
    if (filters.search.trim()) {
      params.set("search", filters.search.trim());
    }
  }

  return requestJson<PaginatedGamesResponse>(
    `/api/games?${params.toString()}`,
    { signal }
  );
}

export async function getOverview(
  filters: OverviewFilterSlice,
  signal?: AbortSignal
): Promise<OverviewResponse> {
  const params = new URLSearchParams();
  if (filters.platform && filters.platform !== "all") {
    params.set("platform", filters.platform);
  }
  params.set("time_class", filters.time_class);
  params.set("color", filters.color);
  params.set("rated", filters.rated);
  params.set("window", filters.window);
  if (filters.time_class === "all" && filters.rating_time_class) {
    params.set("rating_time_class", filters.rating_time_class);
  }
  return cachedGetJson<OverviewResponse>(
    `/api/overview?${params.toString()}`,
    signal
  );
}

export async function getOverviewHabits(
  filters: OverviewFilterSlice,
  signal?: AbortSignal
): Promise<OverviewHabitsResponse> {
  const params = new URLSearchParams();
  if (filters.platform && filters.platform !== "all") {
    params.set("platform", filters.platform);
  }
  params.set("time_class", filters.time_class);
  params.set("color", filters.color);
  params.set("rated", filters.rated);
  params.set("window", filters.window);
  return cachedGetJson<OverviewHabitsResponse>(
    `/api/overview/habits?${params.toString()}`,
    signal
  );
}

export async function getGameDetail(
  gameId: number,
  signal?: AbortSignal
): Promise<GameDetail> {
  return cachedGetJson<GameDetail>(`/api/games/${gameId}`, signal);
}

export async function getAnalysisStatus(
  signal?: AbortSignal
): Promise<AnalysisStatus> {
  return requestJson<AnalysisStatus>("/api/analysis/status", { signal });
}

export async function updateAnalysisSettings(payload: {
  background_paused?: boolean;
  default_depth?: number;
  default_depth_preset?: DepthPreset;
  coaching_level?: CoachingLevelSetting;
}): Promise<AnalysisStatus> {
  clearClientReadCache();
  return requestJson<AnalysisStatus>("/api/analysis/settings", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function enqueueGameAnalysis(
  gameId: number,
  options?: {
    target_depth?: number | null;
    depth_preset?: DepthPreset | null;
    force?: boolean;
  }
): Promise<EnqueueGameAnalysisResponse> {
  return requestJson<EnqueueGameAnalysisResponse>(
    `/api/analysis/games/${gameId}`,
    {
      method: "POST",
      body: JSON.stringify(options ?? {}),
    }
  );
}

export async function enqueueBatchAnalysis(payload: {
  scope: BatchAnalysisScope;
  target_depth?: number | null;
  depth_preset?: DepthPreset | null;
}): Promise<BatchEnqueueResponse> {
  return requestJson<BatchEnqueueResponse>("/api/analysis/batch", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function evaluatePosition(
  payload: EvaluatePositionRequest,
  signal?: AbortSignal
): Promise<EvaluatePositionResponse> {
  return requestJson<EvaluatePositionResponse>(
    "/api/analysis/evaluate-position",
    {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    }
  );
}

// ---------------------------------------------------------------------------
// Spec 005: Provider-Agnostic AI Coach API client
// ---------------------------------------------------------------------------

export async function getCoachStatus(
  signal?: AbortSignal
): Promise<CoachStatusResponse> {
  return requestJson<CoachStatusResponse>("/api/coach/status", { signal });
}

export async function getGameCoachReview(
  gameId: number,
  signal?: AbortSignal
): Promise<GameCoachingReviewStateResponse> {
  return requestJson<GameCoachingReviewStateResponse>(
    `/api/coach/games/${gameId}/review`,
    { signal }
  );
}

export async function generateGameCoachReview(
  gameId: number,
  options?: { force_refresh?: boolean },
  signal?: AbortSignal
): Promise<GameCoachingReviewRead> {
  return requestJson<GameCoachingReviewRead>(
    `/api/coach/games/${gameId}/review`,
    {
      method: "POST",
      body: JSON.stringify({ force_refresh: Boolean(options?.force_refresh) }),
      signal,
    }
  );
}

export async function listGameCoachThreads(
  gameId: number,
  signal?: AbortSignal
): Promise<CoachingThreadListResponse> {
  return requestJson<CoachingThreadListResponse>(
    `/api/coach/games/${gameId}/threads`,
    { signal }
  );
}

export async function createGameCoachThread(
  gameId: number,
  title?: string
): Promise<CoachingThreadRead> {
  return requestJson<CoachingThreadRead>(
    `/api/coach/games/${gameId}/threads`,
    {
      method: "POST",
      body: JSON.stringify({ title: title ?? null }),
    }
  );
}

export async function askGameCoach(
  gameId: number,
  payload: {
    thread_id?: number | null;
    question: string;
    anchor_ply: number;
    variation_moves_uci: string[];
  },
  signal?: AbortSignal
): Promise<AskCoachResponse> {
  return requestJson<AskCoachResponse>(`/api/coach/games/${gameId}/ask`, {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
}

export async function getOverviewCoachBrief(
  filters: OverviewFilterSlice,
  signal?: AbortSignal
): Promise<OverviewCoachBriefStateResponse> {
  const params = new URLSearchParams();
  params.set("time_class", filters.time_class);
  params.set("color", filters.color);
  params.set("rated", filters.rated);
  params.set("window", filters.window);
  return requestJson<OverviewCoachBriefStateResponse>(
    `/api/coach/overview/brief?${params.toString()}`,
    { signal }
  );
}

export async function generateOverviewCoachBrief(
  filters: OverviewFilterSlice,
  options?: { force_refresh?: boolean },
  signal?: AbortSignal
): Promise<OverviewCoachBriefRead> {
  return requestJson<OverviewCoachBriefRead>("/api/coach/overview/brief", {
    method: "POST",
    body: JSON.stringify({
      time_class: filters.time_class,
      color: filters.color,
      rated: filters.rated,
      window: filters.window,
      force_refresh: Boolean(options?.force_refresh),
    }),
    signal,
  });
}

export async function askOverviewCoach(
  filters: OverviewFilterSlice,
  payload: {
    thread_id?: number | null;
    question: string;
    page_context?: string | null;
  },
  signal?: AbortSignal
): Promise<AskCoachResponse> {
  return requestJson<AskCoachResponse>("/api/coach/overview/ask", {
    method: "POST",
    body: JSON.stringify({
      time_class: filters.time_class,
      color: filters.color,
      rated: filters.rated,
      window: filters.window,
      thread_id: payload.thread_id ?? null,
      question: payload.question,
      page_context: payload.page_context ?? null,
    }),
    signal,
  });
}

// ---------------------------------------------------------------------------
// Spec 007: Interactive Phase Study Guides & Rating-Adaptive Coaching client
// ---------------------------------------------------------------------------

export async function getStudyProfile(
  signal?: AbortSignal
): Promise<CoachingLevelProfile> {
  return requestJson<CoachingLevelProfile>("/api/study/profile", { signal });
}

export async function getStudyGuides(
  category:
    | "all"
    | "openings"
    | "tactics_checkmates"
    | "middlegame"
    | "endgame" = "all",
  signal?: AbortSignal
): Promise<StudyHubResponse> {
  const params = new URLSearchParams();
  if (category !== "all") {
    params.set("category", category);
  }
  const qs = params.toString();
  return cachedGetJson<StudyHubResponse>(
    qs ? `/api/study/guides?${qs}` : "/api/study/guides",
    signal
  );
}

export async function getStudyGuideDetail(
  slug: string,
  signal?: AbortSignal
): Promise<PhaseStudyGuideDetail> {
  return cachedGetJson<PhaseStudyGuideDetail>(
    `/api/study/guides/${encodeURIComponent(slug)}`,
    signal
  );
}

export async function getOpeningStudyGuide(
  familyKey: string,
  color?: PlayerColor | null,
  signal?: AbortSignal
): Promise<OpeningStudyGuideDetail> {
  const params = new URLSearchParams();
  if (color) {
    params.set("color", color);
  }
  const qs = params.toString();
  const base = `/api/study/openings/${encodeURIComponent(familyKey)}`;
  return cachedGetJson<OpeningStudyGuideDetail>(qs ? `${base}?${qs}` : base, signal);
}

export async function getStudyCoachThreads(
  guideType: StudyGuideType,
  guideSlug: string,
  signal?: AbortSignal
): Promise<CoachingThreadListResponse> {
  const params = new URLSearchParams({
    guide_type: guideType,
    guide_slug: guideSlug,
  });
  return requestJson<CoachingThreadListResponse>(
    `/api/coach/study/threads?${params.toString()}`,
    { signal }
  );
}

export async function askStudyCoach(
  payload: AskStudyCoachRequest,
  signal?: AbortSignal
): Promise<AskCoachResponse> {
  return requestJson<AskCoachResponse>("/api/coach/study/ask", {
    method: "POST",
    body: JSON.stringify({
      ...payload,
      scenario_label: payload.scenario_label ?? null,
      root_fen: payload.root_fen ?? null,
      thread_id: payload.thread_id ?? null,
    }),
    signal,
  });
}

// ---------------------------------------------------------------------------
// Spec 008: Mistake-Replay Drills, "Quiz Me" & Verified Improvement client
// ---------------------------------------------------------------------------

export async function getGameQuiz(
  gameId: number,
  signal?: AbortSignal
): Promise<GameQuizResponse> {
  return requestJson<GameQuizResponse>(`/api/games/${gameId}/quiz`, { signal });
}

export async function gradeGameQuiz(
  gameId: number,
  payload: GameQuizGradeRequest,
  signal?: AbortSignal
): Promise<MoveGradeResponse> {
  return requestJson<MoveGradeResponse>(`/api/games/${gameId}/quiz/grade`, {
    method: "POST",
    body: JSON.stringify({
      ...payload,
      candidate_uci: payload.candidate_uci ?? null,
    }),
    signal,
  });
}

function appendLocalTimezoneParams(params: URLSearchParams): void {
  try {
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
    if (tz) {
      params.set("tz", tz);
    }
  } catch {
    // Fall back to numeric offset below
  }
  params.set("tz_offset_minutes", String(new Date().getTimezoneOffset()));
}

export async function getTrainingQueue(
  options: {
    category?: TrainingCategoryFilter;
    theme?: string | null;
    includeUpcoming?: boolean;
    limit?: number;
    bypassCache?: boolean;
  } = {},
  signal?: AbortSignal
): Promise<TrainingQueueResponse> {
  const params = new URLSearchParams();
  if (options.category && options.category !== "all") {
    params.set("category", options.category);
  }
  if (options.theme) {
    params.set("theme", options.theme);
  }
  if (options.includeUpcoming) {
    params.set("include_upcoming", "true");
  }
  if (options.limit) {
    params.set("limit", String(options.limit));
  }
  appendLocalTimezoneParams(params);
  const qs = params.toString();
  const url = qs ? `/api/training/queue?${qs}` : "/api/training/queue";
  if (options.bypassCache) {
    clientReadCache.delete(url);
    return requestJson<TrainingQueueResponse>(url, { signal });
  }
  return cachedGetJson<TrainingQueueResponse>(url, signal);
}

export async function submitDrillAttempt(
  drillId: number,
  payload: DrillAttemptRequest,
  signal?: AbortSignal
): Promise<DrillAttemptResponse> {
  clearClientReadCache();
  return requestJson<DrillAttemptResponse>(
    `/api/training/drills/${drillId}/attempt`,
    {
      method: "POST",
      body: JSON.stringify({
        ...payload,
        candidate_uci: payload.candidate_uci ?? null,
      }),
      signal,
    }
  );
}

export async function dismissDrill(
  drillId: number,
  signal?: AbortSignal
): Promise<DismissDrillResponse> {
  clearClientReadCache();
  return requestJson<DismissDrillResponse>(
    `/api/training/drills/${drillId}/dismiss`,
    {
      method: "POST",
      signal,
    }
  );
}

export async function stepSparring(
  payload: SparringStepRequest,
  signal?: AbortSignal
): Promise<SparringStepResponse> {
  return requestJson<SparringStepResponse>("/api/training/sparring/step", {
    method: "POST",
    body: JSON.stringify({
      ...payload,
      drill_id: payload.drill_id ?? null,
      mode: payload.mode ?? "drill",
      prior_worst_slip_move: payload.prior_worst_slip_move ?? null,
    }),
    signal,
  });
}

export async function exportGamePgn(
  gameId: number,
  includeAnnotations = true,
  signal?: AbortSignal
): Promise<{ pgn: string; filename: string }> {
  const qs = includeAnnotations ? "" : "?include_annotations=false";
  const url = `/api/games/${gameId}/export-pgn${qs}`;
  const response = await fetchOrThrow(
    url,
    {
      method: "GET",
      signal,
    },
    "Unable to reach the Chess Study Room server to export PGN."
  );

  if (!response.ok) {
    maybeNotifyUnauthorized(url, response.status);
    throw new ApiError(
      response.status,
      "Unable to export PGN for this game right now."
    );
  }

  const pgn = await response.text();
  const disp = response.headers.get("Content-Disposition") ?? "";
  const match = /filename="([^"]+)"/.exec(disp);
  const filename = match?.[1] || `chesscoach-game-${gameId}.pgn`;
  return { pgn, filename };
}

export async function getTrainingImpact(
  signal?: AbortSignal
): Promise<TrainingImpactResponse> {
  return cachedGetJson<TrainingImpactResponse>("/api/training/impact", signal);
}

// ---------------------------------------------------------------------------
// Spec 013: Repertoire Tree, Smart Auto-Sync, Preferences & Weekly Digest
// ---------------------------------------------------------------------------

export async function triggerAutoSync(): Promise<AutoSyncResponse> {
  const res = await requestJson<AutoSyncResponse>("/api/accounts/auto-sync", {
    method: "POST",
  });
  if (
    Array.isArray(res?.triggered_account_ids) &&
    res.triggered_account_ids.length > 0
  ) {
    clearClientReadCache();
  }
  return res;
}

export interface GetRepertoireTreeParams {
  color: PlayerColor;
  moves_uci?: string[];
  platform?: PlatformFilter;
  time_class?: OverviewTimeClassFilter;
  rated?: OverviewRatedScope;
  recency?: RepertoireRecencyFilter;
  signal?: AbortSignal;
}

export async function getRepertoireTree({
  color,
  moves_uci = [],
  platform = "all",
  time_class = "all",
  rated = "rated_only",
  recency = "all",
  signal,
}: GetRepertoireTreeParams): Promise<RepertoireTreeResponse> {
  const params = new URLSearchParams();
  params.set("color", color);
  if (moves_uci.length > 0) {
    params.set("moves_uci", moves_uci.join(","));
  }
  if (platform !== "all") {
    params.set("platform", platform);
  }
  params.set("time_class", time_class);
  params.set("rated", rated);
  params.set("recency", recency);
  return cachedGetJson<RepertoireTreeResponse>(
    `/api/overview/repertoire-tree?${params.toString()}`,
    signal
  );
}

export async function getWeeklyDigest(
  signal?: AbortSignal
): Promise<WeeklyDigestResponse> {
  return cachedGetJson<WeeklyDigestResponse>(
    "/api/overview/weekly-digest",
    signal
  );
}

export async function getUserPreferences(
  signal?: AbortSignal
): Promise<UserPreferencesResponse> {
  return requestJson<UserPreferencesResponse>("/api/account/preferences", {
    signal,
  });
}

export async function updateUserPreferences(
  payload: UserPreferencesUpdateRequest
): Promise<UserPreferencesResponse> {
  return requestJson<UserPreferencesResponse>("/api/account/preferences", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function sendTestWeeklyDigest(): Promise<WeeklyDigestSendTestResponse> {
  return requestJson<WeeklyDigestSendTestResponse>(
    "/api/account/weekly-digest/send-test",
    { method: "POST" }
  );
}

// ---------------------------------------------------------------------------
// Spec 016: Active Repertoire Trainer & 7-Piece Syzygy Tablebase
// ---------------------------------------------------------------------------

export interface GetRepertoireDrillParams {
  color: PlayerColor;
  moves_uci?: string[];
  mode?: RepertoireDrillMode;
  max_lines?: number;
  platform?: PlatformFilter;
  time_class?: OverviewTimeClassFilter;
  rated?: OverviewRatedScope;
  recency?: RepertoireRecencyFilter;
  signal?: AbortSignal;
}

export async function getRepertoireDrill({
  color,
  moves_uci = [],
  mode = "line",
  max_lines = 6,
  platform = "all",
  time_class = "all",
  rated = "rated_only",
  recency = "all",
  signal,
}: GetRepertoireDrillParams): Promise<RepertoireDrillResponse> {
  const params = new URLSearchParams();
  params.set("color", color);
  params.set("mode", mode);
  params.set("max_lines", String(max_lines));
  if (moves_uci.length > 0) {
    params.set("moves_uci", moves_uci.join(","));
  }
  if (platform !== "all") {
    params.set("platform", platform);
  }
  params.set("time_class", time_class);
  params.set("rated", rated);
  params.set("recency", recency);
  return requestJson<RepertoireDrillResponse>(
    `/api/overview/repertoire-drill?${params.toString()}`,
    { signal }
  );
}

export async function recordRepertoireDrillCompletion(
  payload: RepertoireDrillCompleteRequest
): Promise<RepertoireDrillCompleteResponse> {
  clearClientReadCache();
  return requestJson<RepertoireDrillCompleteResponse>(
    "/api/overview/repertoire-drill/complete",
    {
      method: "POST",
      body: JSON.stringify({
        color: payload.color,
        mode: payload.mode,
        line_key: payload.line_key,
        opening_name: payload.opening_name ?? null,
        clean: payload.clean,
      }),
    }
  );
}

export async function getTablebaseLookup(
  fen: string,
  signal?: AbortSignal
): Promise<TablebaseLookupResponse> {
  const params = new URLSearchParams();
  params.set("fen", fen);
  return requestJson<TablebaseLookupResponse>(
    `/api/analysis/tablebase?${params.toString()}`,
    { signal }
  );
}

// ---------------------------------------------------------------------------
// Spec 017: Trend-Driven Coach Next Steps
// ---------------------------------------------------------------------------

export async function getCoachNextSteps(
  filters: OverviewFilterSlice,
  signal?: AbortSignal
): Promise<CoachNextStepsResponse> {
  const params = new URLSearchParams();
  if (filters.platform && filters.platform !== "all") {
    params.set("platform", filters.platform);
  }
  params.set("time_class", filters.time_class);
  params.set("color", filters.color);
  params.set("rated", filters.rated);
  params.set("window", filters.window);
  appendLocalTimezoneParams(params);
  return cachedGetJson<CoachNextStepsResponse>(
    `/api/overview/next-steps?${params.toString()}`,
    signal
  );
}

// ---------------------------------------------------------------------------
// Guided Today Daily Plan
// ---------------------------------------------------------------------------

export async function getTodayPlan(
  options: { bypassCache?: boolean } = {},
  signal?: AbortSignal
): Promise<TodayPlanResponse> {
  const params = new URLSearchParams();
  appendLocalTimezoneParams(params);
  const url = `/api/today/plan?${params.toString()}`;
  if (options.bypassCache) {
    clientReadCache.delete(url);
    return requestJson<TodayPlanResponse>(url, { signal });
  }
  return cachedGetJson<TodayPlanResponse>(url, signal);
}

export async function completeTodayStep(
  payload: TodayCompleteStepRequest
): Promise<TodayPlanResponse> {
  clearClientReadCache();
  let tz: string | null = null;
  try {
    tz = Intl.DateTimeFormat().resolvedOptions().timeZone || null;
  } catch {
    tz = null;
  }
  return requestJson<TodayPlanResponse>("/api/today/complete-step", {
    method: "POST",
    body: JSON.stringify({
      step_key: payload.step_key,
      target_ref: payload.target_ref ?? null,
      tz,
      tz_offset_minutes: new Date().getTimezoneOffset(),
    }),
  });
}
