import { localDateInputToIso } from "../utils/format";
import type {
  AccountsResponse,
  AnalysisStatus,
  BatchAnalysisScope,
  BatchEnqueueResponse,
  DepthPreset,
  EnqueueGameAnalysisResponse,
  GameDetail,
  GameFiltersState,
  HealthResponse,
  LinkedAccountSummary,
  PaginatedGamesResponse,
  SyncMode,
  SyncRun,
} from "./types";

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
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
    return await fetch(url, options);
  } catch (err) {
    if (isAbortError(err)) {
      throw err;
    }
    throw new ApiError(0, networkErrorMessage);
  }
}

async function extractErrorDetail(response: Response): Promise<string> {
  const fallback = `Request failed (${response.status} ${response.statusText || "Error"}).`;
  try {
    const contentType = response.headers.get("content-type") ?? "";
    if (!contentType.includes("application/json")) {
      const text = (await response.text()).trim();
      return text || fallback;
    }
    const payload: unknown = await response.json();
    if (payload && typeof payload === "object" && "detail" in payload) {
      const detail = (payload as { detail: unknown }).detail;
      if (typeof detail === "string" && detail.trim()) {
        return detail;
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
          return messages.join(" ");
        }
      }
    }
  } catch {
    return fallback;
  }
  return fallback;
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
    "Unable to reach the Chess Coach service. Confirm the local server is running and try again."
  );

  if (!response.ok) {
    const detail = await extractErrorDetail(response);
    throw new ApiError(response.status, detail);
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

export async function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  const response = await fetchOrThrow(
    "/api/health",
    { headers: { Accept: "application/json" }, signal },
    "Unable to reach the Chess Coach service health endpoint."
  );

  // Health endpoint may return 503 with structured JSON when DB or engine is degraded.
  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) {
    const data = (await response.json()) as HealthResponse;
    if (data && typeof data === "object" && "status" in data) {
      return data;
    }
  }

  if (!response.ok) {
    const detail = await extractErrorDetail(response);
    throw new ApiError(response.status, detail);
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

export async function triggerSync(
  accountId: number,
  mode: SyncMode = "incremental"
): Promise<SyncRun> {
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
  await requestJson<void>(`/api/accounts/${accountId}`, {
    method: "DELETE",
  });
}

export interface GetGamesParams {
  filters: GameFiltersState;
  page: number;
  pageSize?: number;
  signal?: AbortSignal;
}

export async function getGames({
  filters,
  page,
  pageSize = 25,
  signal,
}: GetGamesParams): Promise<PaginatedGamesResponse> {
  const params = new URLSearchParams();
  params.set("page", String(page));
  params.set("page_size", String(pageSize));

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

  return requestJson<PaginatedGamesResponse>(
    `/api/games?${params.toString()}`,
    { signal }
  );
}

export async function getGameDetail(
  gameId: number,
  signal?: AbortSignal
): Promise<GameDetail> {
  return requestJson<GameDetail>(`/api/games/${gameId}`, { signal });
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
}): Promise<AnalysisStatus> {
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
