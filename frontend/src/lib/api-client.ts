/**
 * Strict OpenAPI-Aligned Types & API Client (`/api/v1`).
 */

export type WorkspaceScope = "live" | "demo";

export interface UserProfile {
  authenticated_user_id: string;
  effective_user_id: string;
  email: string;
  full_name: string;
  workspace_scope: WorkspaceScope;
  is_demo_mode: boolean;
  demo_persona_key: string | null;
  demo_persona_label: string | null;
  roles: string[];
  groups: string[];
  acl_epoch: number;
  country: string | null;
  legal_entity: string | null;
  grade: string | null;
  employee_category: string | null;
  department_code: string | null;
  snapshot_is_stale: boolean;
  satisfied_access_policy_count: number;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: string;
  expires_at: string;
  profile: UserProfile;
}

export interface DemoPersona {
  persona_key: string;
  email: string;
  full_name: string;
  label: string;
  roles: string[];
  country: string | null;
  grade: string | null;
  employee_category: string | null;
  department_code: string | null;
}

export interface ProblemDetails {
  type: string;
  title: string;
  status: number;
  detail: string;
  correlation_id?: string;
  error_code?: string;
}

const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1";

export class ApiClientError extends Error {
  public readonly status: number;
  public readonly correlationId: string | undefined;

  constructor(problem: ProblemDetails) {
    super(problem.detail || problem.title);
    this.status = problem.status;
    this.correlationId = problem.correlation_id;
  }
}

async function requestJson<T>(
  path: string,
  init: RequestInit = {},
  accessToken?: string | null
): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Content-Type", "application/json");
  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    credentials: "include",
  });

  if (res.status === 204) {
    return undefined as T;
  }

  const data = (await res.json()) as T | ProblemDetails;
  if (!res.ok) {
    throw new ApiClientError(data as ProblemDetails);
  }
  return data as T;
}

export const apiClient = {
  register(payload: {
    email: string;
    password: string;
    full_name: string;
    country: string;
    grade: string;
    employee_category: string;
    department_code: string;
  }): Promise<AuthTokenResponse> {
    return requestJson<AuthTokenResponse>("/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  login(payload: { email: string; password: string }): Promise<AuthTokenResponse> {
    return requestJson<AuthTokenResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  refresh(): Promise<AuthTokenResponse> {
    return requestJson<AuthTokenResponse>("/auth/refresh", { method: "POST" });
  },

  logout(accessToken: string): Promise<void> {
    return requestJson<void>("/auth/logout", { method: "POST" }, accessToken);
  },

  listDemoPersonas(accessToken: string): Promise<DemoPersona[]> {
    return requestJson<DemoPersona[]>("/workspace/demo-personas", { method: "GET" }, accessToken);
  },

  switchWorkspaceMode(
    accessToken: string,
    payload: { workspace_scope: WorkspaceScope; demo_persona_key?: string | null }
  ): Promise<AuthTokenResponse> {
    return requestJson<AuthTokenResponse>(
      "/workspace/mode",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      accessToken
    );
  },
};
