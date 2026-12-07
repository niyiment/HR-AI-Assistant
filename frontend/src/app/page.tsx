"use client";

import React, { useEffect, useState } from "react";
import { Badge, Button, Card, InputField } from "@/design-system/primitives";
import {
  ApiClientError,
  apiClient,
  type DemoPersona,
  type UserProfile,
} from "@/lib/api-client";

type ThemeName = "light" | "dark" | "high-contrast";

export default function HomePage(): React.JSX.Element {
  const [theme, setTheme] = useState<ThemeName>("light");
  const [authTab, setAuthTab] = useState<"login" | "register">("login");
  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [personas, setPersonas] = useState<DemoPersona[]>([]);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState<boolean>(false);

  // Form states
  const [email, setEmail] = useState<string>("");
  const [password, setPassword] = useState<string>("");
  const [fullName, setFullName] = useState<string>("");
  const [country, setCountry] = useState<string>("NG");
  const [grade, setGrade] = useState<string>("L3");
  const [category, setCategory] = useState<string>("permanent");

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);

  useEffect(() => {
    // Attempt silent HttpOnly refresh on page load
    apiClient
      .refresh()
      .then(async (bundle) => {
        setAccessToken(bundle.access_token);
        setProfile(bundle.profile);
        const list = await apiClient.listDemoPersonas(bundle.access_token);
        setPersonas(list);
      })
      .catch(() => {
        // Not signed in yet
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
      const list = await apiClient.listDemoPersonas(bundle.access_token);
      setPersonas(list);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMsg(
          `${err.message}${err.correlationId ? ` (Ref: ${err.correlationId.slice(0, 8)})` : ""}`
        );
      } else {
        setErrorMsg("Unable to reach the authentication API.");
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
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to switch workspace mode.");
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
            Sign in or create an account to upload policies in your <strong>Live Workspace</strong>{" "}
            or explore the 16-policy <strong>Vanguard Global Holdings Demo Corpus</strong>.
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
            Acting as <strong>{profile.full_name}</strong> ({profile.country ?? "Global"} &bull;{" "}
            {profile.grade ?? "N/A"} &bull; {profile.employee_category ?? "N/A"})
          </span>
        </div>

        <div className="ds-row">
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
                Exit Demo to Live Workspace
              </Button>
            </>
          ) : (
            <Button
              type="button"
              variant="secondary"
              disabled={busy}
              onClick={() => handleModeSwitch("demo", "emp_ng_l3")}
            >
              Activate Vanguard Global Demo Corpus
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

        <div className="ds-grid-two">
          <Card>
            <h2>Active Authorization &amp; Applicability Context</h2>
            <p>
              Every retrieval query filters inside PostgreSQL by your{" "}
              <code>workspace_scope</code>, roles, and HR applicability snapshot before chunks ever
              enter the Gemini context window.
            </p>
            <ul>
              <li>
                <strong>Workspace Scope:</strong> <code>{profile.workspace_scope}</code>
              </li>
              <li>
                <strong>Roles:</strong> {profile.roles.join(", ")}
              </li>
              <li>
                <strong>Satisfied Access Policies:</strong>{" "}
                {profile.satisfied_access_policy_count} active policies
              </li>
              <li>
                <strong>ACL Epoch:</strong> <code>{profile.acl_epoch}</code> (Stale:{" "}
                {profile.snapshot_is_stale ? "Yes — Fail-Closed" : "No — Fresh"})
              </li>
            </ul>
          </Card>

          <Card>
            <h2>Platform Status (Phase 2 Foundation Ready)</h2>
            <p>
              Authentication, RBAC/ABAC session isolation, Dual-Mode Persona switching, Feature
              Flags, and Gemini 4 / Decisions / Embeddings provider adapters are active.
            </p>
            <div className="ds-row">
              <Badge tone="live">Argon2id + JWT + HttpOnly Refresh</Badge>
              <Badge tone="neutral">Gemini store=False Enforced</Badge>
              <Badge tone="demo">16 Demo Policies Ready for R0 Indexing</Badge>
            </div>
          </Card>
        </div>
      </main>
    </>
  );
}
