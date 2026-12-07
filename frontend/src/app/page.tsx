"use client";

import React, { useEffect, useState } from "react";
import { Badge, Button, Card, InputField } from "@/design-system/primitives";
import {
  ApiClientError,
  apiClient,
  type ChatResponsePayload,
  type CitationItem,
  type DemoPersona,
  type DocumentSummary,
  type UserProfile,
} from "@/lib/api-client";

type ThemeName = "light" | "dark" | "high-contrast";
type WorkspaceViewTab = "chat" | "documents";

interface ChatTurnUI {
  id: string;
  role: "user" | "assistant";
  text: string;
  meta?: ChatResponsePayload;
}

const DEMO_SUGGESTED_QUESTIONS: readonly string[] = [
  "How many working days of paid annual leave am I entitled to per year?",
  "As a permanent employee in Nigeria, how many annual leave days can I carry forward?",
  "What is the nightly hotel cap and daily meal allowance for my grade?",
  "I was invited to a disciplinary hearing tomorrow. How many days of written notice am I entitled to?",
];

export default function HomePage(): React.JSX.Element {
  const [theme, setTheme] = useState<ThemeName>("light");
  const [authTab, setAuthTab] = useState<"login" | "register">("login");
  const [viewTab, setViewTab] = useState<WorkspaceViewTab>("chat");
  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [personas, setPersonas] = useState<DemoPersona[]>([]);
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState<boolean>(false);

  // Auth form
  const [email, setEmail] = useState<string>("");
  const [password, setPassword] = useState<string>("");
  const [fullName, setFullName] = useState<string>("");
  const [country, setCountry] = useState<string>("NG");
  const [grade, setGrade] = useState<string>("L3");
  const [category, setCategory] = useState<string>("permanent");

  // Chat state
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [turns, setTurns] = useState<ChatTurnUI[]>([]);
  const [draftQuestion, setDraftQuestion] = useState<string>("");
  const [streamingText, setStreamingText] = useState<string>("");
  const [selectedCitation, setSelectedCitation] = useState<CitationItem | null>(null);

  // Live upload form
  const [uploadTitle, setUploadTitle] = useState<string>("");
  const [uploadCode, setUploadCode] = useState<string>("POL-LIVE-001");
  const [uploadDomain, setUploadDomain] = useState<string>("hr");
  const [uploadTier, setUploadTier] = useState<string>("3");
  const [uploadPolicy, setUploadPolicy] = useState<string>("all_employees");
  const [uploadFile, setUploadFile] = useState<File | null>(null);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);

  async function refreshAuthorizedDocs(token: string): Promise<void> {
    try {
      const docs = await apiClient.listDocuments(token);
      setDocuments(docs);
    } catch {
      setDocuments([]);
    }
  }

  useEffect(() => {
    apiClient
      .refresh()
      .then(async (bundle) => {
        setAccessToken(bundle.access_token);
        setProfile(bundle.profile);
        const [pList] = await Promise.all([
          apiClient.listDemoPersonas(bundle.access_token),
          refreshAuthorizedDocs(bundle.access_token),
        ]);
        setPersonas(pList);
      })
      .catch(() => {
        // Unauthenticated initial state
      });
  }, []);

  async function handleAuthSubmit(e: React.FormEvent): Promise<void> {
    e.preventDefault();
    setErrorMsg(null);
    setBusy(true);
    try {
      const bundle =
        authTab === "login"
          ? await apiClient.login({ email, password })
          : await apiClient.register({
              email,
              password,
              full_name: fullName,
              country,
              grade,
              employee_category: category,
              department_code: "HR",
            });
      setAccessToken(bundle.access_token);
      setProfile(bundle.profile);
      const [pList] = await Promise.all([
        apiClient.listDemoPersonas(bundle.access_token),
        refreshAuthorizedDocs(bundle.access_token),
      ]);
      setPersonas(pList);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMsg(
          `${err.message}${err.correlationId ? ` (Ref: ${err.correlationId.slice(0, 8)})` : ""}`
        );
      } else {
        setErrorMsg("Unable to reach the backend API.");
      }
    } finally {
      setBusy(false);
    }
  }

  async function handleModeSwitch(
    targetScope: "live" | "demo",
    personaKey?: string
  ): Promise<void> {
    if (!accessToken) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const bundle = await apiClient.switchWorkspaceMode(accessToken, {
        workspace_scope: targetScope,
        demo_persona_key: personaKey ?? null,
      });
      setAccessToken(bundle.access_token);
      setProfile(bundle.profile);
      setConversationId(null);
      setTurns([]);
      setSelectedCitation(null);
      await refreshAuthorizedDocs(bundle.access_token);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to switch workspace mode.");
    } finally {
      setBusy(false);
    }
  }

  async function handleAskQuestion(questionText: string): Promise<void> {
    const trimmed = questionText.trim();
    if (!trimmed || !accessToken || busy) return;

    setErrorMsg(null);
    setBusy(true);
    setDraftQuestion("");
    setStreamingText("");
    const userTurnId = `u-${Date.now()}`;
    setTurns((prev) => [...prev, { id: userTurnId, role: "user", text: trimmed }]);

    try {
      const completed = await apiClient.streamChatQuestion(
        accessToken,
        { message: trimmed, conversation_id: conversationId },
        (delta) => setStreamingText((curr) => curr + delta)
      );
      setConversationId(completed.conversation_id);
      setStreamingText("");
      setTurns((prev) => [
        ...prev,
        {
          id: completed.message_id,
          role: "assistant",
          text: completed.answer,
          meta: completed,
        },
      ]);
      if (completed.citations[0]) {
        setSelectedCitation(completed.citations[0]);
      }
    } catch (err) {
      setStreamingText("");
      if (err instanceof ApiClientError) {
        setErrorMsg(
          `${err.message}${err.correlationId ? ` (Ref: ${err.correlationId.slice(0, 8)})` : ""}`
        );
      } else {
        setErrorMsg("Failed to complete grounded policy query.");
      }
    } finally {
      setBusy(false);
    }
  }

  async function handleUploadPolicy(e: React.FormEvent): Promise<void> {
    e.preventDefault();
    if (!accessToken || !uploadFile) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const fd = new FormData();
      fd.append("file", uploadFile);
      fd.append("title", uploadTitle);
      fd.append("doc_code", uploadCode);
      fd.append("domain", uploadDomain);
      fd.append("authority_tier", uploadTier);
      fd.append("access_policy_slug", uploadPolicy);

      await apiClient.uploadDocument(accessToken, fd);
      setUploadTitle("");
      setUploadFile(null);
      await refreshAuthorizedDocs(accessToken);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Document upload failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleLogout(): Promise<void> {
    if (!accessToken) return;
    setBusy(true);
    try {
      await apiClient.logout(accessToken);
    } finally {
      setAccessToken(null);
      setProfile(null);
      setTurns([]);
      setDocuments([]);
      setBusy(false);
    }
  }

  if (!profile) {
    return (
      <main className="auth-container">
        <Card>
          <div className="ds-row">
            <Badge tone="live">Enterprise Knowledge Platform</Badge>
            <select
              aria-label="Color theme"
              className="ds-select"
              value={theme}
              onChange={(e) => setTheme(e.target.value as ThemeName)}
            >
              <option value="light">Light Theme</option>
              <option value="dark">Dark Theme</option>
              <option value="high-contrast">High Contrast (WCAG)</option>
            </select>
          </div>
          <h1>HR &amp; Operations AI Assistant</h1>
          <p>
            Sign in or create an account to upload PDF/DOCX policies in your{" "}
            <strong>Live Workspace</strong> or test the 16-policy{" "}
            <strong>Vanguard Global Holdings Demo Corpus</strong>.
          </p>

          <div className="ds-row" role="tablist" aria-label="Authentication mode">
            <Button
              type="button"
              variant={authTab === "login" ? "primary" : "secondary"}
              onClick={() => setAuthTab("login")}
            >
              Sign In
            </Button>
            <Button
              type="button"
              variant={authTab === "register" ? "primary" : "secondary"}
              onClick={() => setAuthTab("register")}
            >
              Create Account
            </Button>
          </div>

          {errorMsg && (
            <div role="alert" className="ds-alert-error">
              {errorMsg}
            </div>
          )}

          <form onSubmit={handleAuthSubmit}>
            {authTab === "register" && (
              <InputField
                id="fullName"
                label="Full Name"
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Adaeze Okafor"
              />
            )}
            <InputField
              id="email"
              label="Work Email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="name@company.com"
            />
            <InputField
              id="password"
              label="Password (min 10 characters)"
              type="password"
              required
              minLength={10}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />

            {authTab === "register" && (
              <div className="ds-row">
                <div className="ds-field">
                  <label htmlFor="country" className="ds-label">
                    Country
                  </label>
                  <select
                    id="country"
                    className="ds-select"
                    value={country}
                    onChange={(e) => setCountry(e.target.value)}
                  >
                    <option value="NG">Nigeria (NG)</option>
                    <option value="GB">United Kingdom (GB)</option>
                    <option value="US">United States (US)</option>
                  </select>
                </div>
                <div className="ds-field">
                  <label htmlFor="grade" className="ds-label">
                    Grade Band
                  </label>
                  <select
                    id="grade"
                    className="ds-select"
                    value={grade}
                    onChange={(e) => setGrade(e.target.value)}
                  >
                    {["L1", "L2", "L3", "L4", "L5", "L6"].map((g) => (
                      <option key={g} value={g}>
                        {g}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="ds-field">
                  <label htmlFor="category" className="ds-label">
                    Category
                  </label>
                  <select
                    id="category"
                    className="ds-select"
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                  >
                    <option value="permanent">Permanent</option>
                    <option value="contract">Contract</option>
                  </select>
                </div>
              </div>
            )}

            <Button type="submit" variant="primary" disabled={busy}>
              {busy
                ? "Authenticating..."
                : authTab === "login"
                  ? "Sign In to Assistant"
                  : "Create Workspace Account"}
            </Button>
          </form>
        </Card>
      </main>
    );
  }

  return (
    <>
      <header
        className={`mode-banner ${
          profile.is_demo_mode ? "mode-banner-demo" : "mode-banner-live"
        }`}
      >
        <div className="ds-row">
          <Badge tone={profile.is_demo_mode ? "demo" : "live"}>
            {profile.is_demo_mode
              ? "DEMO MODE — Vanguard Global Holdings"
              : "LIVE WORKSPACE — Custom Uploaded Policies"}
          </Badge>
          <span>
            <strong>{profile.full_name}</strong> ({profile.country ?? "Global"} &bull;{" "}
            {profile.grade ?? "N/A"} &bull; {profile.employee_category ?? "N/A"} &bull; Roles:{" "}
            {profile.roles.join(", ")})
          </span>
        </div>

        <div className="ds-row">
          <Button
            type="button"
            variant={viewTab === "chat" ? "primary" : "secondary"}
            onClick={() => setViewTab("chat")}
          >
            Policy Q&amp;A
          </Button>
          <Button
            type="button"
            variant={viewTab === "documents" ? "primary" : "secondary"}
            onClick={() => setViewTab("documents")}
          >
            Authorized Policies ({documents.length})
          </Button>

          {profile.is_demo_mode ? (
            <>
              <select
                aria-label="Switch Demo Persona"
                className="ds-select"
                value={profile.demo_persona_key ?? "emp_ng_l3"}
                disabled={busy}
                onChange={(e) => handleModeSwitch("demo", e.target.value)}
              >
                {personas.map((p) => (
                  <option key={p.persona_key} value={p.persona_key}>
                    {p.full_name} — {p.label}
                  </option>
                ))}
              </select>
              <Button
                type="button"
                variant="secondary"
                disabled={busy}
                onClick={() => handleModeSwitch("live")}
              >
                Switch to Live Workspace
              </Button>
            </>
          ) : (
            <Button
              type="button"
              variant="secondary"
              disabled={busy}
              onClick={() => handleModeSwitch("demo", "emp_ng_l3")}
            >
              Activate Vanguard Demo Corpus
            </Button>
          )}

          <select
            aria-label="Color theme"
            className="ds-select"
            value={theme}
            onChange={(e) => setTheme(e.target.value as ThemeName)}
          >
            <option value="light">Light</option>
            <option value="dark">Dark</option>
            <option value="high-contrast">High Contrast</option>
          </select>

          <Button type="button" variant="danger" disabled={busy} onClick={handleLogout}>
            Sign Out
          </Button>
        </div>
      </header>

      <main className="app-container">
        {errorMsg && (
          <div role="alert" className="ds-alert-error">
            {errorMsg}
          </div>
        )}

        {viewTab === "chat" ? (
          <div className="chat-layout">
            <Card>
              <div className="ds-row">
                <h2>Policy Assistant</h2>
                <Button
                  type="button"
                  variant="secondary"
                  disabled={busy}
                  onClick={() => {
                    setConversationId(null);
                    setTurns([]);
                    setSelectedCitation(null);
                  }}
                >
                  New Conversation
                </Button>
              </div>
              <p>
                Answers are strictly grounded in authorized, currently effective policy documents.
                Human Resources holds sole interpretive authority.
              </p>

              {turns.length === 0 && (
                <div className="ds-field">
                  <span className="ds-label">Suggested Policy Questions:</span>
                  <div className="ds-row">
                    {DEMO_SUGGESTED_QUESTIONS.map((sq) => (
                      <Button
                        key={sq}
                        type="button"
                        variant="secondary"
                        disabled={busy}
                        onClick={() => handleAskQuestion(sq)}
                      >
                        {sq}
                      </Button>
                    ))}
                  </div>
                </div>
              )}

              <div className="chat-feed" aria-live="polite">
                {turns.map((t) =>
                  t.role === "user" ? (
                    <div key={t.id} className="chat-bubble-user">
                      <strong>You:</strong> {t.text}
                    </div>
                  ) : (
                    <article key={t.id} className="chat-bubble-assistant">
                      <div className="ds-row">
                        <Badge
                          tone={
                            t.meta?.status === "answered"
                              ? "live"
                              : t.meta?.status === "conflict"
                                ? "demo"
                                : "neutral"
                          }
                        >
                          Status: {t.meta?.status ?? "answered"}
                        </Badge>
                        <Badge tone="neutral">
                          Class: {t.meta?.question_class ?? "informational"}
                        </Badge>
                        {t.meta?.verifier_passed && (
                          <Badge tone="live">Numeric &amp; Citation Verified</Badge>
                        )}
                      </div>

                      <p className="pre-line">{t.text}</p>

                      {t.meta && (
                        <div className="ds-row">
                          <span className="ds-label">
                            Assumed Profile: Country={t.meta.assumptions.country ?? "Unspecified"},{" "}
                            Grade={t.meta.assumptions.grade ?? "Unspecified"}, Category=
                            {t.meta.assumptions.employee_category ?? "Unspecified"}
                          </span>
                        </div>
                      )}

                      {t.meta && t.meta.citations.length > 0 && (
                        <div className="ds-row">
                          <span className="ds-label">Verified Sources:</span>
                          {t.meta.citations.map((cite, idx) => (
                            <button
                              key={`${cite.chunk_id}-${idx}`}
                              type="button"
                              className="citation-chip"
                              onClick={() => setSelectedCitation(cite)}
                            >
                              [{idx + 1}] {cite.title} (v{cite.version}, §{cite.section}, p.
                              {cite.page})
                            </button>
                          ))}
                        </div>
                      )}

                      {t.meta?.notices.map((n, nIdx) => (
                        <div key={nIdx} className="chat-notice-warning">
                          {n}
                        </div>
                      ))}

                      {t.meta && t.meta.status !== "answered" && (
                        <div className="chat-notice-warning">
                          Human Escalation Path: <strong>{t.meta.human_contact.label}</strong>{" "}
                          {t.meta.human_contact.email ? `(${t.meta.human_contact.email})` : ""}
                        </div>
                      )}
                    </article>
                  )
                )}

                {streamingText && (
                  <article className="chat-bubble-assistant">
                    <Badge tone="neutral">Streaming &amp; Verifying...</Badge>
                    <p className="pre-line">{streamingText}</p>
                  </article>
                )}
              </div>

              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void handleAskQuestion(draftQuestion);
                }}
              >
                <div className="ds-field">
                  <label htmlFor="chatQuestion" className="ds-label">
                    Ask an HR or Operations policy question
                  </label>
                  <textarea
                    id="chatQuestion"
                    className="ds-textarea"
                    value={draftQuestion}
                    onChange={(e) => setDraftQuestion(e.target.value)}
                    placeholder="e.g., How many vendor quotes are required for a USD 18,000 software contract?"
                    required
                  />
                </div>
                <Button type="submit" variant="primary" disabled={busy}>
                  {busy ? "Retrieving & Verifying..." : "Ask Policy Assistant"}
                </Button>
              </form>
            </Card>

            <Card>
              <h3>Source Evidence Inspector</h3>
              {selectedCitation ? (
                <div>
                  <Badge tone="live">
                    {selectedCitation.doc_code ?? "POLICY"} &bull; v{selectedCitation.version}
                  </Badge>
                  <h4>{selectedCitation.title}</h4>
                  <p>
                    <strong>Section:</strong> {selectedCitation.section} &bull;{" "}
                    <strong>Page:</strong> {selectedCitation.page}
                  </p>
                  <div className="citation-snippet-box">{selectedCitation.snippet}</div>
                </div>
              ) : (
                <p>
                  Select any inline citation chip next to an assistant answer to inspect the exact
                  authorized policy clause and page reference.
                </p>
              )}
            </Card>
          </div>
        ) : (
          <div className="ds-grid-two">
            {!profile.is_demo_mode && (
              <Card>
                <h2>Upload Live PDF / DOCX Policy</h2>
                <p>
                  Uploaded documents are scanned, structure-parsed (including tables), context-chunked,
                  and indexed into your isolated <code>live</code> workspace.
                </p>
                <form onSubmit={handleUploadPolicy}>
                  <InputField
                    id="docTitle"
                    label="Policy Title"
                    required
                    value={uploadTitle}
                    onChange={(e) => setUploadTitle(e.target.value)}
                    placeholder="2026 Employee Leave Policy"
                  />
                  <InputField
                    id="docCode"
                    label="Document Code"
                    required
                    value={uploadCode}
                    onChange={(e) => setUploadCode(e.target.value)}
                  />
                  <div className="ds-row">
                    <div className="ds-field">
                      <label htmlFor="docDomain" className="ds-label">
                        Domain
                      </label>
                      <select
                        id="docDomain"
                        className="ds-select"
                        value={uploadDomain}
                        onChange={(e) => setUploadDomain(e.target.value)}
                      >
                        <option value="hr">Human Resources</option>
                        <option value="operations">Operations</option>
                      </select>
                    </div>
                    <div className="ds-field">
                      <label htmlFor="docTier" className="ds-label">
                        Authority Tier
                      </label>
                      <select
                        id="docTier"
                        className="ds-select"
                        value={uploadTier}
                        onChange={(e) => setUploadTier(e.target.value)}
                      >
                        <option value="1">Tier 1 — Statutory</option>
                        <option value="2">Tier 2 — Corporate Policy</option>
                        <option value="3">Tier 3 — Dept / Regional</option>
                        <option value="4">Tier 4 — SOP</option>
                        <option value="5">Tier 5 — FAQ</option>
                      </select>
                    </div>
                    <div className="ds-field">
                      <label htmlFor="docAcl" className="ds-label">
                        Access Policy
                      </label>
                      <select
                        id="docAcl"
                        className="ds-select"
                        value={uploadPolicy}
                        onChange={(e) => setUploadPolicy(e.target.value)}
                      >
                        <option value="all_employees">All Employees</option>
                        <option value="permanent_only">Permanent Only</option>
                        <option value="managers_and_hr">Managers &amp; HR</option>
                        <option value="hr_restricted">HR Restricted</option>
                      </select>
                    </div>
                  </div>
                  <div className="ds-field">
                    <label htmlFor="docFile" className="ds-label">
                      PDF or DOCX File
                    </label>
                    <input
                      id="docFile"
                      type="file"
                      accept=".pdf,.docx"
                      required
                      className="ds-input"
                      onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)}
                    />
                  </div>
                  <Button type="submit" variant="primary" disabled={busy || !uploadFile}>
                    {busy ? "Parsing & Indexing..." : "Upload & Index Policy"}
                  </Button>
                </form>
              </Card>
            )}

            <Card>
              <h2>Authorized Policy Registry ({documents.length})</h2>
              <p>
                Only documents permitted by your current RBAC/ABAC profile in{" "}
                <code>{profile.workspace_scope}</code> scope appear below. (Switch personas in Demo
                Mode to observe <code>POL-HR-CONF-008</code> appear only for HR Personnel!)
              </p>
              <table className="ds-table">
                <thead>
                  <tr>
                    <th>Code</th>
                    <th>Title</th>
                    <th>Tier</th>
                    <th>Status</th>
                    <th>ACL</th>
                  </tr>
                </thead>
                <tbody>
                  {documents.map((d) => (
                    <tr key={d.document_id}>
                      <td>
                        <code>{d.doc_code}</code>
                      </td>
                      <td>{d.title}</td>
                      <td>T{d.authority_tier}</td>
                      <td>
                        <Badge tone={d.status === "ACTIVE" ? "live" : "neutral"}>{d.status}</Badge>
                      </td>
                      <td>
                        <code>{d.access_policy_slug}</code>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          </div>
        )}
      </main>
    </>
  );
}
