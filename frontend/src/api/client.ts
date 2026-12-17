import type {
  ConnectionTestResult,
  DatabaseFilters,
  DatabaseListResponse,
  DatabaseProfile,
  DatabaseProfilePayload,
  DatabaseProfileUpdatePayload,
  HealthResponse,
  OverviewResponse,
  ProblemDetails,
} from "@/api/types";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "/api").replace(/\/+$/, "");
const DEFAULT_TIMEOUT_MS = 10_000;
const CONNECTION_TEST_TIMEOUT_MS = 25_000;

export interface FieldError {
  field: string;
  message: string;
  type: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId?: string;
  readonly fieldErrors: FieldError[];

  constructor(
    message: string,
    status: number,
    code: string,
    requestId?: string,
    fieldErrors: FieldError[] = [],
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.fieldErrors = fieldErrors;
  }
}

interface RequestOptions extends Omit<RequestInit, "signal"> {
  allowStatuses?: number[];
  timeoutMs?: number;
}

function isAbortError(error: unknown): boolean {
  return error instanceof Error && error.name === "AbortError";
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { allowStatuses = [], timeoutMs = DEFAULT_TIMEOUT_MS, headers: rawHeaders, ...init } = options;
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs);
  const headers = new Headers(rawHeaders);

  headers.set("Accept", "application/json");
  if (init.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  try {
    const response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers,
      signal: controller.signal,
    });

    if (response.status === 204) {
      return undefined as T;
    }

    const contentType = response.headers.get("content-type") ?? "";
    const payload: unknown = contentType.includes("json")
      ? await response.json().catch(() => null)
      : null;

    if (!response.ok && !allowStatuses.includes(response.status)) {
      const problem = (payload ?? {}) as Partial<ProblemDetails>;
      throw new ApiError(
        problem.detail ?? `The API request failed with status ${response.status}.`,
        response.status,
        problem.code ?? "request_failed",
        problem.requestId,
        problem.errors ?? [],
      );
    }

    if (payload === null) {
      throw new ApiError("The API returned an unreadable response.", response.status, "invalid_response");
    }

    return payload as T;
  } catch (error) {
    if (error instanceof ApiError) {
      throw error;
    }
    if (isAbortError(error)) {
      throw new ApiError("The request timed out while contacting the DB Sentinel API.", 0, "timeout");
    }
    throw new ApiError("Unable to reach the DB Sentinel API. Check that the backend is running.", 0, "network_error");
  } finally {
    clearTimeout(timeoutId);
  }
}

function buildQuery(filters: DatabaseFilters): string {
  const params = new URLSearchParams();
  const search = filters.search?.trim();
  if (search) {
    params.set("search", search);
  }
  if (filters.environment) {
    params.set("environment", filters.environment);
  }
  if (filters.connectionStatus) {
    params.set("connectionStatus", filters.connectionStatus);
  }
  const query = params.toString();
  return query ? `?${query}` : "";
}

export const api = {
  getHealth: () => request<HealthResponse>("/health", { allowStatuses: [503] }),
  getOverview: () => request<OverviewResponse>("/overview"),
  getDatabases: (filters: DatabaseFilters = {}) =>
    request<DatabaseListResponse>(`/databases${buildQuery(filters)}`),
  getDatabase: (id: string) => request<DatabaseProfile>(`/databases/${encodeURIComponent(id)}`),
  createDatabase: (payload: DatabaseProfilePayload) =>
    request<DatabaseProfile>("/databases", { method: "POST", body: JSON.stringify(payload) }),
  updateDatabase: (id: string, payload: DatabaseProfileUpdatePayload) =>
    request<DatabaseProfile>(`/databases/${encodeURIComponent(id)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  deleteDatabase: (id: string) =>
    request<void>(`/databases/${encodeURIComponent(id)}`, { method: "DELETE" }),
  testDatabaseConnection: (id: string) =>
    request<ConnectionTestResult>(`/databases/${encodeURIComponent(id)}/test-connection`, {
      method: "POST",
      timeoutMs: CONNECTION_TEST_TIMEOUT_MS,
    }),
};
