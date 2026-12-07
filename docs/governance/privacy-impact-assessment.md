# Privacy Impact Assessment (PIA), AI Data Terms & Retention Schedule

**Document ID:** GOV-002  
**Version:** 1.0  
**Status:** Approved  
**Owners:** Legal & Compliance Lead, Security Lead, Engineering Lead

---

## 1. Data Inventory & Minimization Principles

| Data Category | Examples | Classification | Sent to Gemini API? | Controls |
| :--- | :--- | :--- | :--- | :--- |
| **Authentication Credentials** | Email, `Argon2id` password hash, refresh token hashes | Strictly Confidential | **Never** | Salted `Argon2id` (`m=65536, t=3, p=4`); `HttpOnly` SameSite cookies; Redis `jti` revocation |
| **Employee Attribute Snapshot** | Country (`NG`/`GB`/`US`), Grade (`L1–L6`), Category (`permanent`/`contract`), Department, Entity | Internal / PII | **Minimized** (only non-identifying applicability attributes: country, grade, category) | User name, email, employee ID, and manager ID are stripped before LLM prompt assembly |
| **Policy Documents & Chunks** | Handbooks, Leave, Travel, Procurement, Restricted HR Band Docs | Public-Internal to HR-Restricted | **Authorized chunks only** (top 3–8 reranked chunks the user already has ACL permission to read) | Pre-retrieval SQL + RLS filtering; `store=False` on all Gemini API interactions |
| **User Conversations** | Questions, rewritten queries, assistant responses, citations | Confidential (Employee-Private) | Last `N` turns (de-identified) for query rewrite & context | Private to user; masked in HR review queue unless user explicitly consents via `Contact HR` |
| **Audit & Telemetry Logs** | Actor ID, action type, resource ID, correlation ID, token counts, latency | Restricted Operational | **Never** | Append-only `audit_logs`; PII and raw restricted chunk text redacted from OpenTelemetry spans |

---

## 2. Third-Party AI Provider Controls (Google Gemini API)

1. **Zero Server-Side Interaction Storage (`store=False`):**
   - In `google-genai` >= 3.5.0, the Interactions API defaults to `store=True`. Our `GeminiLLMProvider` adapter **explicitly enforces `store=False` on every call** (`classification`, `query_rewrite`, `generation`, `verification`, `judge`), ensuring conversation payloads and internal company policy excerpts are not persisted in external interaction history.
2. **Paid/Enterprise Data Governance Terms:**
   - Production deployments require a Paid-tier Gemini API / Vertex AI billing project governed by Google's Paid Services Data Processing Terms (zero training on customer prompts, embeddings, or policy documents).
3. **No Autonomous Write Tools:**
   - Gemini interactions are invoked strictly without external execution tools (`google_search`, `code_execution`, `url_context`, or database write functions are disabled) so prompt-injected policy documents cannot exfiltrate data over outbound tool calls.
4. **PII Scrubber Gate:**
   - Before prompt transmission, user messages pass a lightweight regex/pattern scrubber that redacts accidental national IDs, bank account numbers, or phone numbers and warns the user not to submit sensitive personal identifiers.

---

## 3. Conversation Privacy & HR Escalation Consent

- **Default Privacy:** HR Personnel, Document Owners, and Administrators **cannot** browse an employee's private chat history.
- **Review Queue Masking:** When a message enters `answer_reviews` (either via random sampling, high-stakes auto-sampling, or user `Flag Answer`), `requester_user_id` is pseudonymized (`EMP-HASH-8char`) in reviewer APIs and screens.
- **Explicit Escalation Consent:** Only when an employee clicks **Contact HR** and checks the explicit consent toggle (`consent_to_share_context = true`) does the system attach the user's identity, question, cited answer, and applicability profile into an HR Service Desk escalation packet.

---

## 4. Data Retention & Deletion Schedule

| Record Type | Retention Period | Expiry / Deletion Mechanism |
| :--- | :--- | :--- |
| **User Conversations & Messages** | 180 days active (user-deletable anytime); hard-purged 30 days after soft-delete or account termination | Nightly Celery cleanup task |
| **Flagged Messages & S1–S3 Incident Traces** | 2 years (de-identified after 90 days unless tied to active legal hold) | Partition archival / anonymization job |
| **Policy Document Versions (`SUPERSEDED` / `ARCHIVED`)** | 7 years for historical audit & historical policy lookback | Immutable object storage with lifecycle policy |
| **Authentication Refresh Sessions** | 7 days rolling TTL (immediately purged on logout or leaver revocation) | Redis TTL + DB session cleanup |
| **Audit Logs (`audit_logs`)** | 3 years append-only | Time-based monthly PostgreSQL partitions |
| **Demo Mode Ephemeral Conversations** | Resettable per session / purged after 24 hours | Scoped cleanup on `workspace_scope = 'demo'` |

---

## 5. Privacy Risk Mitigations Verified in CI

1. **Cross-User Leakage Test:** Automated test verifies User A cannot read User B's conversation, citations, or cached response.
2. **Store-Opt-Out Unit Test:** Unit test asserts every `GeminiLLMProvider` call passes `store=False`.
3. **Prompt Redaction Test:** Verifies `user.email` and `user.full_name` never appear in outbound LLM request payloads.
