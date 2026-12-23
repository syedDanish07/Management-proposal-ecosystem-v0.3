# Formatting and Verification of Elements Skill File v0.1

## 1. Purpose

This skill file governs **Skill File 03** in the management proposal ecosystem: **Formatting and Verification of Elements v0.1**. Positioned after proposal drafting (**Management Proposal Skill File v0.1**) and adversarial critique (**Critique Skill File v0.1**), it serves as a structural standardization, element-verification, and return-for-revision gate prior to human review.

Its responsibilities are:

* Standardize the structure and formatting of the proposal.
* Verify applicable **OSIT**, **FPPT**, **SMART**, and **PESTLE** elements.
* Cross-check claims, calculations, and supporting evidence against requirements.
* Identify unresolved critique findings.
* Produce a verification checklist.
* Return incomplete or unsupported proposals for revision.
* Prepare a formatted draft for human verification.

---

## 2. Required Inputs

To run this skill, provide:

1. **Target Proposal (`[DRAFT_PROPOSAL]`):** The draft management proposal (including any prior redlines or revisions) to standardize and verify.
2. **Critique Report (`[CRITIQUE_REPORT]`):** The latest output from **Critique Skill File v0.1**, containing readiness status, `MAJ-*` blockers, `MIN-*` improvements, and audit matrix findings.
3. **Original Mandate (`[ORIGINAL_MANDATE]`):** The stated business need, scope, constraints, and decision context.
4. **Attached Knowledge Base (`[KNOWLEDGE_BASE]`):** The source documents, policy excerpts, and framework references in the notebook/context window.
5. **Resolution Evidence (`[RESOLUTION_LOG]` — Optional):** Documented approvals, stakeholder responses, or verified calculations addressing prior critique items.
6. **Context Parameters (`[CONTEXT_PARAMETERS]` — Optional):** Scale, cost, complexity, risk tier, deadlines, or governance rules; if omitted, default to standard enterprise rigor and flag as a missing parameter.

---

## 3. Dependencies & Epistemic Rules

This skill must remain strictly grounded in the attached knowledge base (`[KNOWLEDGE_BASE]`):

* **No Invented Authority or Thresholds:** Neither **OSIT** (*Objective, Strategy, Implementation, Test*) nor **FPPT** (*Financial, Political, Physical readiness, Time-bound*) is established as a formally published framework in the attached sources; treat them as ecosystem routing/grouping labels only, and do not invent numeric pass/fail cutoffs, discount-rate formulas, or AI-audit rules.
* **Source-Backed Framework Mapping:**
  * **SMART:** Grounded in UCOP/University of Illinois goal criteria and referenced as an input to HM Treasury's strategic case.
  * **PESTLE:** Grounded in CIPD external-factor scanning, risk ranking, and monitoring guidance.
  * **HM Treasury Five Case Model & Governance:** Supports proportional rigor across Strategic, Economic, Commercial, Financial, and Management cases, plus governance, assurance, roles, and M&E.
  * **IMD Cost-Benefit Analysis (CBA):** Supports monetary comparison, NPV/BCR (> 1 directional concept), and sensitivity checks where applicable.
  * **Acceptance vs. Tracking:** Verify clear separation between pre-release acceptance criteria and post-release success/monitoring criteria.
* **Truncated or Off-Domain Sources:** If a source is clipped, boilerplate, or off-domain (such as navigation/legal hubs or editorial policies), do not infer missing rules from it; mark affected checks as `[PROVISIONAL ASSESSMENT]` and name the missing source.

---

## 4. Processing Instructions

Execute the following six steps in order:

1. **Structural Standardization:** Normalize headings, tables, lists, and metadata headers into the canonical proposal layout (Executive Summary, Background, Vision/Success Criteria, Risks & Mitigation, Scope & Deliverables, Approach, Benefits, Resources, Costs/Budget, Timeline, plus governance, roles, assumptions/constraints, change/communications, quality, and legal/procurement as applicable to audience depth).
2. **Critique Reconciliation:** Compare every `MAJ-*` and `MIN-*` finding from `[CRITIQUE_REPORT]` against `[DRAFT_PROPOSAL]` and `[RESOLUTION_LOG]`. Mark unaddressed or unverified items as `UNRESOLVED`.
3. **Claims, Calculations & Evidence Cross-Check:** Trace numbers, budget lines, timelines, owners, acceptance criteria, and governance/approval authorities back to `[KNOWLEDGE_BASE]` or `[RESOLUTION_LOG]`. Flag ungrounded items as `[UNSUPPORTED CLAIM]` or `[MISSING SOURCE/DATA]`.
4. **Element Verification:** Assess OSIT, FPPT, SMART, and PESTLE completeness proportionally to proposal scale, cost, complexity, and risk; label ungrounded areas as `[PROVISIONAL ASSESSMENT]`.
5. **Return-Gate Decision:** Decide whether the proposal is returned for revision, conditionally formatted with provisional caveats, or formatted for human verification.
6. **Packaging:** Output the verification report, reconciliation table, checklist, return directives (if any), and—only when not returned as blocked—the standardized draft.

---

## 5. Verification Criteria

### A. Formatting & Structural Checks

* Required sections are present or explicitly marked `N/A` with justification.
* Governance, assurance, decision roles, and acceptance criteria are clearly documented (e.g., centralized tracking where used).
* Pre-release acceptance criteria are distinct from post-release success metrics.

### B. Element Verification Checks

* **OSIT:** Objectives, option/strategy rationale, implementation/governance controls, and test/evaluation checks are present and consistent.
* **FPPT:** Funding/budget basis, stakeholder/regulatory/governance alignment, readiness/resource dependencies, and milestones/review dates are addressed (with `[PROVISIONAL ASSESSMENT]` where KB definitions are absent).
* **SMART:** Objectives are specific, measurable, achievable, relevant to mandate, and time-bound.
* **PESTLE:** Relevant external factors are analyzed proportionally with risk ranking and monitoring triggers rather than raw dumps.

### C. Return-for-Revision Criteria

Return the proposal as **RETURNED FOR REVISION** if any of these apply:

* Any `MAJ-*` critique item remains unresolved or lacks verified evidence.
* Core calculations, funding claims, or statutory/governance requirements lack grounding.
* Mandatory sections or acceptance/governance definitions are missing for the proposal's tier.
* Contradictions persist across scope, budget, schedule, or accountability.

---

## 6. Constraints

1. **Zero Fabrication:** Never invent facts, figures, citations, formulas, or approvals.
2. **No Silent Drops:** Do not close or downgrade `MAJ-*` findings without documented resolution evidence.
3. **No Approval Authority:** Never mark a proposal "Approved" or "Final Sign-Off"; the highest gate state is **FORMATTED FOR HUMAN VERIFICATION**.
4. **Epistemic Separation:** Distinguish explicitly between verified KB evidence, contradictions, missing evidence, and `[PROVISIONAL ASSESSMENT]`.
5. **Return Over Padding:** When returning a proposal, issue specific remediation directives rather than filling gaps with placeholder prose.

---

## 7. Expected Output

Produce the report using this exact Markdown structure:

```markdown
# Proposal Formatting & Verification Report (v0.1)

## 1. Summary & Gate Status
* **Target Proposal:** [Title/Identifier]
* **Critique Report Reference:** [ID/Date]
* **Gate Status:** [RETURNED FOR REVISION | CONDITIONAL — PROVISIONAL CAVEATS | FORMATTED FOR HUMAN VERIFICATION]
* **Summary:** [Concise statement of formatting status, unresolved critique items, and gate outcome.]
* **Knowledge Base & Provisional Caveats:** [List missing/truncated KB sources, `[PROVISIONAL ASSESSMENT]` items, and omitted context parameters.]

## 2. Unresolved Critique Findings
| ID | Severity | Prior Status | Current Status | Evidence / Gap Notes |
| :--- | :--- | :--- | :--- | :--- |
| MAJ-01 | Major | Open | [RESOLVED / UNRESOLVED / PROVISIONAL] | [Source/log reference or missing input] |
| MIN-01 | Minor | Open | [RESOLVED / DEFERRED / UNRESOLVED] | [Source/log reference or note] |

## 3. Verification Checklist
* [ ] **Structure & Formatting:** Standardized sections, governance/roles, and acceptance vs. success criteria verified.
* [ ] **Claims, Calculations & Evidence:** Metrics, budgets, timelines, and dependencies traced to KB/resolution log.
* [ ] **Requirements & Controls:** Mandate alignment, monitoring/evaluation, and assurance/approval paths verified.
* [ ] **OSIT:** [PASS / PROVISIONAL / FAIL — concise basis]
* [ ] **FPPT:** [PASS / PROVISIONAL / FAIL — concise basis]
* [ ] **SMART:** [PASS / PROVISIONAL / FAIL — concise basis]
* [ ] **PESTLE:** [PASS / PROVISIONAL / FAIL — concise basis]

## 4. Return-for-Revision Directives
* **[REV-01]** [Section] — [Exact missing fact, calculation, unresolved critique item, or formatting defect.]

## 5. Formatted Draft for Human Verification
[Include standardized Markdown draft only when Gate Status is FORMATTED FOR HUMAN VERIFICATION or CONDITIONAL — PROVISIONAL CAVEATS; otherwise write "Omitted — Returned for Revision."]
```
