import type {
  CreateSessionRequest,
  CreateSessionResponse,
  DebriefView,
  Level,
  ProblemPublic,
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
