import type {
  AuthConfig,
  CreateSessionRequest,
  CreateSessionResponse,
  DebriefView,
  Level,
  ProblemPublic,
  SessionHistory,
  UserPublic,
} from "./generated/contracts";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!res.ok) {
    // FastAPI errors: {"detail": string | validation-error[]}
    const body: unknown = await res.json().catch(() => null);
    const detail =
      body && typeof body === "object" && "detail" in body && typeof body.detail === "string"
        ? body.detail
        : res.statusText;
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T; // login/logout: no body
  return (await res.json()) as T;
}

export function listProblems(level: Level, signal?: AbortSignal): Promise<ProblemPublic[]> {
  return request(`/api/problems?level=${encodeURIComponent(level)}`, { signal });
}

export function createSession(body: CreateSessionRequest): Promise<CreateSessionResponse> {
  return request("/api/sessions", { method: "POST", body: JSON.stringify(body) });
}

export function getDebrief(sessionId: string, signal?: AbortSignal): Promise<DebriefView> {
  return request(`/api/sessions/${encodeURIComponent(sessionId)}/debrief`, { signal });
}

/** The signed-in user, or null when signed out (the only error that means "show sign-in"). */
export async function getMe(signal?: AbortSignal): Promise<UserPublic | null> {
  try {
    return await request<UserPublic>("/api/me", { signal });
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) return null;
    throw e;
  }
}

export function getAuthConfig(signal?: AbortSignal): Promise<AuthConfig> {
  return request("/api/auth/config", { signal });
}

/** Full-page navigation: the provider's sign-in page, then back to "/" signed in. */
export function oauthLoginUrl(provider: AuthConfig["providers"][number]): string {
  return `/api/auth/login/${provider}`;
}

export function devLogin(email: string): Promise<void> {
  return request("/api/auth/dev-login", { method: "POST", body: JSON.stringify({ email }) });
}

export function logout(): Promise<void> {
  return request("/api/auth/logout", { method: "POST" });
}

export function getHistory(signal?: AbortSignal): Promise<SessionHistory> {
  return request("/api/sessions", { signal });
}
