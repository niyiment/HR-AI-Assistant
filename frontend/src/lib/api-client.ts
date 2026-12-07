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
  human_contact?: { label: string; email?: string };
}

export interface DocumentSummary {
  document_id: string;
  slug: string;
  doc_code: string;
  title: string;
  domain: string;
  department_code: string;
  document_type: string;
  authority_tier: number;
  is_exception_or_supplement: boolean;
  high_stakes_eligible: boolean;
  access_policy_slug: string;
  version_number: string;
  status: string;
  effective_date: string | null;
  page_count: number;
  parse_quality_score: number;
  parse_warnings: string[];
}

export interface CitationItem {
  chunk_id: string;
  document_id: string;
  document_version_id: string;
  doc_code?: string;
  title: string;
  version: string;
  section: string;
  page: number;
  snippet: string;
  score: number;
}

export interface ChatResponsePayload {
  message_id: string;
  conversation_id: string;
  answer: string;
  citations: CitationItem[];
  status: string;
  question_class: string;
  evidence_sufficient: boolean;
  assumptions: Record<string, string | null>;
  notices: string[];
  human_contact: { label: string; email?: string };
  verifier_passed: boolean;
  latency_ms: number;
}

export interface ConversationSummary {
  conversation_id: string;
  title: string;
  updated_at: string;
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

  listDocuments(accessToken: string): Promise<DocumentSummary[]> {
    return requestJson<DocumentSummary[]>("/documents", { method: "GET" }, accessToken);
  },

  async uploadDocument(accessToken: string, formData: FormData): Promise<DocumentSummary> {
    const res = await fetch(`${API_BASE}/documents`, {
      method: "POST",
      headers: { Authorization: `Bearer ${accessToken}` },
      body: formData,
      credentials: "include",
    });
    const data = (await res.json()) as DocumentSummary | ProblemDetails;
    if (!res.ok) {
      throw new ApiClientError(data as ProblemDetails);
    }
    return data as DocumentSummary;
  },

  listConversations(accessToken: string): Promise<ConversationSummary[]> {
    return requestJson<ConversationSummary[]>("/conversations", { method: "GET" }, accessToken);
  },

  async streamChatQuestion(
    accessToken: string,
    payload: { message: string; conversation_id?: string | null },
    onDelta: (deltaText: string) => void
  ): Promise<ChatResponsePayload> {
    const res = await fetch(`${API_BASE}/chat`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ ...payload, stream: true }),
      credentials: "include",
    });

    if (!res.ok) {
      const problem = (await res.json()) as ProblemDetails;
      throw new ApiClientError(problem);
    }

    const reader = res.body?.getReader();
    if (!reader) {
      throw new Error("Streaming response body unavailable.");
    }

    const decoder = new TextDecoder();
    let buffer = "";
    let finalPayload: ChatResponsePayload | null = null;

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const events = buffer.split("\n\n");
      buffer = events.pop() ?? "";

      for (const rawEvt of events) {
        const lines = rawEvt.split("\n");
        let eventType = "";
        let dataLine = "";
        for (const ln of lines) {
          if (ln.startsWith("event:")) eventType = ln.slice(6).trim();
          if (ln.startsWith("data:")) dataLine = ln.slice(5).trim();
        }
        if (eventType === "delta" && dataLine) {
          const parsed = JSON.parse(dataLine) as { text: string };
          onDelta(parsed.text);
        } else if (eventType === "completed" && dataLine) {
          finalPayload = JSON.parse(dataLine) as ChatResponsePayload;
        }
      }
    }

    if (!finalPayload) {
      throw new Error("Stream ended before terminal verified payload arrived.");
    }
    return finalPayload;
  },
};
