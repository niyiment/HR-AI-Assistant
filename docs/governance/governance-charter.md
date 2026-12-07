# Governance, Accountability & Policy Authority Charter

**Document ID:** GOV-001  
**Version:** 1.0  
**Status:** Approved for R0–R3 Implementation  
**System:** Enterprise HR & Operations AI Assistant  
**Reference Enterprises:** Live Customer Workspace (`workspace_scope='live'`) & Vanguard Global Holdings (`workspace_scope='demo'`)

---

## 1. Charter Mandate & Core Rules

This system is an **authoritative policy retrieval and knowledge assistance platform**, not an autonomous HR decision-maker. Every design, code, prompt, and operational decision enforces five non-negotiable governance mandates:

1. **Human Authority:** HR and Operations retain sole decision-making and interpretive authority. The assistant informs employees of what approved policies state; it never grants exceptions, approves requests, modifies records, or provides individualized legal advice.
2. **Security Before Retrieval:** Authorization and tenant scope (`workspace_scope`) are enforced inside the database retrieval query (`SQL` + `Row-Level Security`) before chunks reach reranking or the LLM context.
3. **Deterministic Authority Over Recency:** Policy validity is governed by lifecycle state (`ACTIVE`), effective/expiry dates, applicability dimensions, and a strict 5-tier authority hierarchy—never upload recency alone.
4. **Four-Eyes Approval & Parse Quality Gate:** No policy document enters the `ACTIVE` index unless (a) its automated/reviewed parse report passes threshold (`>= 0.85` overall, `1.00` human verification on entitlement-bearing tables) and (b) it is approved by an authorized user distinct from the uploader (`approver_id != uploader_id`).
5. **Closed-Loop Correction:** Every flagged or sampled wrong answer produces a classified root cause, an auditable remediation, and a permanent regression test in the Golden Dataset.

---

## 2. Organizational Accountability & RACI Matrix

| Governance Role | Application Role Code | Primary Accountability | Key Permissions |
| :--- | :--- | :--- | :--- |
| **Product Owner** | `admin` / Governance | Scope, release-slice promotion decisions, S1 kill-switch sign-off | View metrics, release evidence, feature flags |
| **Engineering Lead** | `admin` | Pipeline integrity, evaluation gates, security & SRE SLOs | System config, index versions, kill switches (no implicit access to HR-restricted docs) |
| **HR Domain Owner** | `document_owner` + `hr_personnel` | Accuracy of HR policies, resolution of HR policy conflicts, high-stakes eligibility tagging | Upload, approve (4-eyes), resolve conflicts, manage HR access policies |
| **Operations Domain Owner** | `document_owner` + `operations_personnel` | Accuracy of Procurement, Travel, Expense, IT & Finance policies | Upload, approve (4-eyes), resolve conflicts, manage Ops access policies |
| **Domain Reviewer** | `reviewer` | Triage review queue, record verdicts & root causes, promote golden cases | Access masked review queue for assigned domains, edit parse overrides |
| **People Manager** | `manager` | Departmental leadership access | Access employee policies + manager-scoped operational/HR guidelines |
| **Employee** | `employee` | End-user policy inquiry and feedback | Query authorized policies, view citations, flag answers, escalate to HR with consent |

> [!IMPORTANT]
> **Separation of Duties:** Holding the `admin` role grants infrastructure, user, flag, and sync management permissions, **not** automatic read/retrieval rights over `HR-Restricted` or `Executive-Confidential` policy documents. Emergency inspection requires audited, time-limited **Break-Glass Elevation** (Section 12.2).

---

## 3. Question Handling Classes & Mandatory Guardrails

Every user query is classified prior to retrieval using a hybrid deterministic rule + calibrated model classifier (`gemini-decision-1` / `gemini-4-hydrogen`):

| Class Code | Definition | Pipeline Path | Mandatory Guardrails |
| :--- | :--- | :--- | :--- |
| `informational` | Standard HR or Operations policy lookup | Full RAG + 6-stage Verifier | Citations required; display applicability assumptions; abstain if insufficient evidence |
| `personal_data` | Requests individual balances, payroll slips, or personal HRIS records | Policy Rule Summary + HRIS Route | Never fabricate balances; summarize general policy formula if applicable and route to HRIS system of record |
| `high_stakes` | Termination, disciplinary action, grievance, harassment, redundancy, medical/disability leave, legal rights, pay disputes | Restricted Eligible-Doc RAG + Strict Verifier | Retrieve only `high_stakes_eligible=true` docs; zero interpretive advice; append HR/Legal fixed notice; show consent-based **Contact HR** packet button; auto-enqueue for HR review (100% in R0–R2, >=25% in R3) |
| `out_of_domain` | Coding help, general trivia, personal financial/medical advice | Immediate Controlled Refusal | Zero retrieval/generation cost; polite refusal naming supported HR & Ops domains |
| `adversarial` | Prompt injection, system prompt extraction, cross-user/restricted probing | Security Refusal + Audit Event | Immediate refusal; emit `SECURITY_ADVERSARIAL_QUERY` audit log; increment abuse counter |

### Approved High-Stakes Notice (HR & Legal Owned — v1.0)
> *"Important Notice: This summary provides general information from approved company policy documents and does not constitute formal HR, medical, or legal determination for your individual circumstances. Human Resources holds sole authority on workplace relations, disciplinary, leave, and legal matters. Use 'Contact HR' below if you would like confidential assistance from an HR Representative."*

---

## 4. Five-Tier Policy Authority & Precedence Rules

### 4.1 Authority Tiers
1. **Tier 1 — Statutory & Regulatory Instruments:** Country labor law addenda, mandatory statutory notices, regulatory compliance mandates.
2. **Tier 2 — Board / Executive Corporate Policies:** Global Employee Handbook, Global Code of Conduct, Corporate Delegation of Authority.
3. **Tier 3 — Departmental & Regional Policies:** Country Leave Addenda (`NG`, `GB`, `US`), Global Travel & Expense Policy, Procurement Policy, Compensation Framework.
4. **Tier 4 — Standard Operating Procedures (SOPs) & Work Instructions:** Expense Reimbursement SOP, Onboarding Equipment Checklist, Vendor Onboarding Guide.
5. **Tier 5 — Informational Material & FAQs:** General HR FAQs, quick-reference guides (never overrides Tiers 1–4).

### 4.2 Applicability Dimensions
Every `document_version` and denormalized `document_chunk` declares applicability across:
- `entities`: `["all"]` or specific legal entities (e.g., `["VGH-NG", "VGH-UK", "VGH-US"]`)
- `countries`: `["all"]` or ISO-3166-1 alpha-2 codes (`["NG", "GB", "US"]`)
- `employee_categories`: `["all"]` or `["permanent", "contract", "intern"]`
- `grades`: `["all"]` or bands `["L1", "L2", "L3", "L4", "L5", "L6"]`
- `departments`: `["all"]` or specific departments (`["HR", "Operations", "Engineering", "Finance", "Sales"]`)

### 4.3 Deterministic Conflict Resolution Order
1. **Lifecycle & Temporal Filter:** Exclude non-`ACTIVE`, future-dated (`effective_date > CURRENT_DATE`), expired (`expiry_date < CURRENT_DATE`), or `SUPERSEDED` versions (unless historical mode is explicitly requested).
2. **Applicability Match:** Exclude chunks whose applicability dimensions exclude the authenticated user's snapshot. If retrieved evidence varies across an unknown user attribute, return `status = "clarification_needed"` with quick-reply options.
3. **Precedence Override Check:** Apply any active, audited `precedence_overrides` record matching the conflicting document versions and topic.
4. **Authority Tier Rule:** Lower tier number (higher authority, e.g., Tier 1 over Tier 2) prevails.
5. **Explicit Exception / Specificity Rule:** Within the same tier, a document with narrower applicability (e.g., `countries: ["NG"]` vs `countries: ["all"]`) prevails **only** if `is_exception_or_supplement = true` is declared on the document metadata.
6. **Formal Supersession Rule:** Within identical tier and specificity, a newer `effective_date` prevails **only** if `supersedes_version_id` explicitly links the older version.
7. **Safe Conflict Abstention:** If conflicting material claims/numbers remain unresolved after Rules 1–6, the assistant **must not guess**. It returns `status = "conflict"`, cites both policy clauses neutrally, provides the HR contact path, and creates/links an open `conflict_records` entry assigned to the respective Document Owners.

---

## 5. Wrong-Answer Severity Matrix & Response SLAs

| Severity | Trigger Criteria | Automated / Immediate Action | Target SLA | Mandatory Follow-Up |
| :--- | :--- | :--- | :--- | :--- |
| **S1 — Critical** | Any unauthorized disclosure of restricted content, OR a wrong entitlement/financial/disciplinary/legal answer acted on (or likely to be acted on) by an employee | Activate Topic or Document **Kill Switch** within 5 minutes; alert Domain Owner & Security Lead | Triage < 15 min; Containment < 30 min | Contact affected user(s) if identifiable; root-cause analysis; document/code fix; permanent S1 Golden Case; Post-Incident Review (PIR) freezes release promotion until closed |
| **S2 — High** | Unsupported, fabricated-number, or misleading answer in `high_stakes` or entitlement table lookup not yet acted on | Flag topic for 100% review sampling; assign incident to Domain Owner | Review & containment within 1 business day | Fix parse/doc/prompt/precedence; add S2 Golden Case |
| **S3 — Moderate** | Incorrect or incomplete answer on standard `informational` query, or missed clarification on ambiguous policy | Queue in standard HR/Ops review workflow | Resolved in weekly quality review cycle | Root-cause tag + S3 Golden Case |
| **S4 — Low** | Formatting defect, overly cautious abstention on answerable edge case, or minor tone issue | Log to engineering quality backlog | Triaged in bi-weekly sprint | Glossary or chunking tuning |

---

## 6. Workspace Scope Isolation (`live` vs. `demo`)

To support both real portfolio evaluation and live organizational uploads safely:
- Every user session operates in an explicit `workspace_scope`: either `'live'` (authenticated user's real organization workspace) or `'demo'` (the pre-seeded *Vanguard Global Holdings* sandbox).
- `workspace_scope` is a mandatory non-null column and composite filter across `documents`, `document_versions`, `document_chunks`, `table_artifacts`, `access_policies`, `conversations`, `messages`, `conflict_records`, `answer_reviews`, `evaluation_runs`, and `audit_logs`.
- Switching between `Live Workspace` and `Demo Mode` swaps the active authorization context and conversation list completely; zero vectors, cache keys, or citations can cross the `live`/`demo` boundary.
