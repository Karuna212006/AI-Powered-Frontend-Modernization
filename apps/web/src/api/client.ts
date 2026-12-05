import { useAuthStore } from "@/stores/authStore";
import type { AuthTokenResponse } from "@/types/api";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "/api/v1";

export class ApiError extends Error {
  status: number;
  code: string;
  requestId?: string;

  constructor(message: string, status: number, code = "api_error", requestId?: string) {
    super(message);
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
}

let refreshPromise: Promise<boolean> | null = null;

async function tryRefreshSession(): Promise<boolean> {
  if (refreshPromise) return refreshPromise;
  const { refreshToken, setSession, clearSession } = useAuthStore.getState();
  if (!refreshToken) return false;

  refreshPromise = (async () => {
    try {
      const response = await fetch(`${API_BASE}/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
      if (!response.ok) {
        clearSession();
        return false;
      }
      const data = (await response.json()) as AuthTokenResponse;
      setSession(data);
      return true;
    } catch {
      clearSession();
      return false;
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit & { skipAuth?: boolean } = {},
): Promise<T> {
  const { skipAuth = false, headers: customHeaders, ...rest } = options;
  const { accessToken, activeOrganizationId } = useAuthStore.getState();

  const headers = new Headers(customHeaders);
  if (!headers.has("Content-Type") && rest.body) {
    headers.set("Content-Type", "application/json");
  }
  if (!skipAuth && accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }
  if (!skipAuth && activeOrganizationId) {
    headers.set("X-Organization-Id", activeOrganizationId);
  }

  let response = await fetch(`${API_BASE}${path}`, { ...rest, headers });

  if (response.status === 401 && !skipAuth && path !== "/auth/refresh") {
    const refreshed = await tryRefreshSession();
    if (refreshed) {
      const nextToken = useAuthStore.getState().accessToken;
      if (nextToken) {
        headers.set("Authorization", `Bearer ${nextToken}`);
      }
      response = await fetch(`${API_BASE}${path}`, { ...rest, headers });
    }
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const rawBody = await response.text();
  const parsed = rawBody ? JSON.parse(rawBody) : null;

  if (!response.ok) {
    const err = parsed?.error;
    throw new ApiError(
      err?.message ?? parsed?.detail ?? `Request failed with status ${response.status}`,
      response.status,
      err?.code ?? "http_error",
      err?.request_id,
    );
  }

  return parsed as T;
}
