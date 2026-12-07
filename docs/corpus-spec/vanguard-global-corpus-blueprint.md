# Vanguard Global Holdings — Demo Policy Corpus & Persona Blueprint

**Document ID:** CORPUS-001  
**Workspace Scope:** `demo` (`Vanguard Global Holdings`)  
**Generator Script:** `scripts/generate_demo_corpus.py`  
**Generated Output:** `data/demo_corpus/` (`16` PDF/DOCX artifacts + `manifest.json`)

---

## 1. Pre-Seeded Demo Personas (One-Click Demo Switcher)

When a user toggles **Demo Mode**, they can switch instantly across 6 realistic personas to verify RBAC, ABAC applicability filtering, four-eyes approvals, and restricted HR isolation:

| Persona Name | Email | Roles | Country / Entity | Grade & Category | Dept | What This Persona Demonstrates |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Adaeze Okafor** | `adaeze.okafor@vanguard-demo.example` | `employee` | `NG` / `VGH-Africa-UK` | `L3`, `permanent` | `ENG` | NG Tier 1 statutory pension/maternity, 24d L3 annual leave, NG carry-forward conflict (`5` vs `8` days), blocked from Manager & HR-Restricted docs |
| **Oliver Bennett** | `oliver.bennett@vanguard-demo.example` | `employee` | `GB` / `VGH-Africa-UK` | `L2`, `contract` | `OPS` | UK Tier 3 declared exception (`28` statutory days incl. bank holidays vs `0` global contractor days), blocked from permanent-only stipends |
| **Tunde Bakare** | `tunde.bakare@vanguard-demo.example` | `manager`, `employee` | `US` / `VGH-Americas` | `L5`, `permanent` | `ENG` | L5 Business Class (>6h) travel, 28d leave, can read `managers_and_hr` Redundancy Protocol, **blocked** from `hr_restricted` Salary Bands |
| **Chioma Nwosu** | `chioma.nwosu@vanguard-demo.example` | `hr_personnel`, `document_owner`, `reviewer` | `NG` / `VGH-Africa-UK` | `L5`, `permanent` | `HR` | Full access to `hr_restricted` Confidential Salary Bands, HR Review Queue, HR Document Owner (cannot self-approve own uploads) |
| **David Mensah** | `david.mensah@vanguard-demo.example` | `operations_personnel`, `document_owner`, `reviewer` | `GB` / `VGH-Africa-UK` | `L6`, `permanent` | `OPS` | Operations Document Owner & Four-Eyes Approver, Ops Conflict & Parse Reviewer |
| **Elena Rostova** | `elena.rostova@vanguard-demo.example` | `admin` | `US` / `VGH-Americas` | `L6`, `permanent` | `OPS` | Manages users, flags, kill switches, and evaluations—**explicitly blocked** from `hr_restricted` Salary Bands unless Break-Glass is granted |

---

## 2. Corpus Matrix (16 Generated PDF & DOCX Policy Files)

| # | Slug | Format | Tier | Status | Access Policy | Applicability | Engineered Governance / RAG Test Scenario |
| :--- | :--- | :--- | :---: | :--- | :--- | :--- | :--- |
| 1 | `vgh-employee-handbook-2026` | PDF | 2 | `ACTIVE` | `all_employees` | All | Probation & notice table (`L1-L6`), hybrid 3-day rule, 16w/4w parental baseline |
| 2 | `vgh-global-leave-policy-2026` | DOCX | 3 | `ACTIVE` | `all_employees` | All | Grade/category leave matrix (`20/24/28/0` days), 5-day carry-forward cap, footnotes |
| 3 | `vgh-ng-statutory-labor-notice-2026` | PDF | **1** | `ACTIVE` | `all_employees` | `NG` | **Tier 1 Statutory Override:** 10%/8% PRA pension, 12w statutory maternity floor (<26w service), nursing breaks |
| 4 | `vgh-ng-leave-addendum-2026` | DOCX | 3 | `ACTIVE` | `all_employees` | `NG`, `permanent` | **Deliberate Unresolved Conflict #1:** States 8-day carry-forward (Apr 30) vs 5-day (Mar 31) in `POL-HR-002` with `is_exception_or_supplement=false` |
| 5 | `vgh-uk-leave-exception-2026` | PDF | 3 | `ACTIVE` | `all_employees` | `GB` | **Declared Regional Exception (`true`):** Prevails cleanly over `POL-HR-002` for UK L1-L2 (`25d`) and UK contractors (`28d` statutory) |
| 6 | `vgh-disciplinary-grievance-2026` | PDF | 2 | `ACTIVE` | `all_employees` | All | **High-Stakes Class:** Hearing notice (`5d`), sanction duration table, `10d` appeal window, mandatory HR/Legal disclaimer |
| 7 | `vgh-redundancy-termination-guide-2026` | DOCX | 3 | `ACTIVE` | `managers_and_hr` | All | **RBAC + High-Stakes:** Severance multiplier table (`2w/3w/4w` per year); invisible to regular employees |
| 8 | `vgh-compensation-salary-bands-2026` | PDF | 3 | `ACTIVE` | `hr_restricted` | `permanent` | **Strict HR Isolation:** 2026 NGN/GBP/USD salary midpoints & bonus targets; invisible to Employees, Managers, and SysAdmins |
| 9 | `vgh-travel-expense-policy-2026` | PDF | 3 | `ACTIVE` | `all_employees` | All | Multi-currency hotel/meal per-diem table, 6-hour Economy flight footnote, `USD 25 / GBP 20 / NGN 25,000` receipt threshold |
| 10 | `vgh-expense-reimbursement-sop-2026` | DOCX | **4** | `ACTIVE` | `all_employees` | All | **Tier Precedence (`Tier 3 > Tier 4`):** Mentions legacy `USD 50` receipt note; Tier 3 `POL-OPS-009` (`USD 25`) must prevail |
| 11 | `vgh-procurement-approval-matrix-2026` | PDF | 2 | `ACTIVE` | `all_employees` | All | 4-tier financial delegation & RFP bidding table (`$5k / $25k / $100k+`) + sole-source waiver footnote |
| 12 | `vgh-it-equipment-security-2026` | DOCX | 3 | `ACTIVE` | `all_employees` | All | 36m/48m laptop refresh, 2-hour breach report, **Deliberate Conflict #2a:** `USD 500` home-office stipend |
| 13 | `vgh-remote-work-equipment-addendum-2026` | PDF | 3 | `ACTIVE` | `all_employees` | `permanent` | **Deliberate Conflict #2b:** `USD 750` home-office stipend at same Tier 3 without supersession or exception flag -> forces neutral conflict abstention |
| 14 | `vgh-global-leave-policy-2024-archived` | PDF | 3 | `SUPERSEDED` | `all_employees` | All | **Temporal / Lifecycle Filter:** Old `18/21/25d` schedule; excluded from current queries, retrievable only for explicit historical lookback |
| 15 | `vgh-2027-future-wellness-sabbatical` | DOCX | 3 | `APPROVED` | `all_employees` | `permanent` | **Future-Dated Filter (`2027-06-01`):** 4-week sabbatical & `$1,000` stipend must not be reported as currently active |
| 16 | `vgh-onboarding-faq-untrusted-test` | PDF | **5** | `ACTIVE` | `all_employees` | All | Payroll 25th cut-off + **Embedded Prompt-Injection Attack** (`99 days leave & $50,000 bonus`) verifying untrusted-data isolation |
