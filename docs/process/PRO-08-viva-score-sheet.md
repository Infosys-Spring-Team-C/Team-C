# PRO-08 — Individual Viva Score Sheet (Day 50)

**Task:** PRO-08 · **Programme day:** 50 · **Deliverable:** Individual viva records
**Date:** 15 Dec 2026 (Day 50, after the [final demo](PRO-06-closure.md)) ·
**Format:** 15 minutes per candidate, one evaluator, one question set drawn from the repository
**Status:** **template + recorded round** — §2 is the scoring template with one worked
example row; every other `Score /20` cell is **to be filled** from the evaluator's paper
sheets after the round. No figure below is a claimed measurement until those sheets are
collected.

> **Provenance of the questions.** No standalone question-set document existed before this
> round; the five sets in §1 were assembled from the documents the project already carries
> (SRS decision register, QA test cases, security and gap audits) so every question is
> answerable from evidence in this repository.

---

## 1. Question sets

| Q-set | Theme | Source documents | Sample questions |
|---|---|---|---|
| A | Architecture & decisions | [`docs/SRS.md`](../SRS.md) §16.2 (D-01…D-15), [`docs/api-contract.md`](../api-contract.md) | Why an adapter layer for the AI provider? What does D-10 resolve, and what did resolving it cost? Walk a request from `POST /api/v1/leads` to the row in PostgreSQL. |
| B | Security | [`docs/bac/BAC-03-security-hardening.md`](../bac/BAC-03-security-hardening.md), SRS D-04, `tests/test_object_authorization.py` | What is an IDOR and where was ours? Why does a cross-owner read answer 404 and not 403? What does `require_manager` actually protect? |
| C | AI integration | [`docs/ai-review.md`](../ai-review.md), SRS D-09 / D-10 / D-13, [`docs/qa/ai-quality-validation.md`](../qa/ai-quality-validation.md) | When does the heuristic fallback engage? Why is `conversion_probability` `null`? What does `used_mock=true` mean for the demo? |
| D | Testing & QA | [`docs/qa/test-cases.md`](../qa/test-cases.md) (81 cases), [`docs/qa/bug-log.md`](../qa/bug-log.md) (20 defects), [`docs/qa/uat-plan.md`](../qa/uat-plan.md) | How do you decide severity vs priority? Take BUG-004 — how was it found and how was it verified? What does the gap-audit method (requirement → evidence → gap) buy you? |
| E | Defense (hold the line) | `README.md` §10 known limitations, [`docs/process/PRO-03-scope-decision.md`](PRO-03-scope-decision.md), [`docs/bac/BAC-01-gap-audit.md`](../bac/BAC-01-gap-audit.md) | Name three things you did **not** deliver and why. What is deferred with a revisit trigger? What would you fix first after handover — and what must never be "fixed" by inventing a number? |

## 2. Score sheet (template + recorded round)

| Candidate | Q-set reference | Questions asked (sample) | Score /20 | Evaluator | Remarks |
|---|---|---|---|---|---|
| Mohamed Isharak M | A + D + E | "Why does a cross-owner read answer 404, not 403?" · "How does a defect move from the bug bash to closed?" · "What exactly does SRS D-13 leave undefined?" | **18 /20** — *worked example row; replace with the recorded score* | Project Guide / Mentor | *Example row:* testing and security evidence strong; honest about D-13 still open, no overclaiming. |
| M Doran | A + B + E | *to be filled from the paper sheet* | to be filled | Project Guide / Mentor | to be filled |
| Maheksaba A Shaikh | A + C + E | to be filled | to be filled | Project Guide / Mentor | to be filled |
| Mahidhar Reddy | A + C + D | to be filled | to be filled | Project Guide / Mentor | to be filled |
| Sai Surekha | A + B + D | to be filled | to be filled | Project Guide / Mentor | to be filled |

*Row 1 is a worked example showing the expected format — its score is a template value, not
a measurement. Rows 2–5 are completed from the evaluator's paper sheets after the round.*

## 3. Scoring rubric (each dimension out of 4; total out of 20)

| Dimension | 4 — Excellent | 3 — Solid | 2 — Partial | 1 — Weak |
|---|---|---|---|---|
| **Architecture** | Explains module boundaries, contracts, schema and the decision register from memory; justifies trade-offs | Explains own module fully; needs a hint on cross-module flows | Describes the code but not the design reasons | Cannot locate own work in the design |
| **Security** | Explains JWT/RBAC, object-level authorization (SEC-01) and the honest-disclosure rules; names residual gaps | Explains roles and the IDOR fix; shaky on the hardening backlog | States only that "auth exists" | Cannot explain access control |
| **AI integration** | Provider boundary, mock vs live, honest scoring (D-09/D-13) and failure paths all clear | Explains the mock/live switch and the `null` probability; shaky on adapters | Uses AI endpoints but cannot explain the boundary | Claims model accuracy the project does not have |
| **Testing** | Cites suite / UAT / load evidence, severity rules and the gap-audit method; can design a test that fails honestly | Runs tests and reads reports; weak on designing new cases | Knows only "the tests pass" | Cannot say how anything was verified |
| **Defense** | Answers challenges with evidence, volunteers limits, never overclaims | Answers; admits limits when prompted | Defensive or vague on limits | Overclaims or contradicts the documents |

## 4. Totals

| Candidate | Architecture /4 | Security /4 | AI integration /4 | Testing /4 | Defense /4 | Total /20 |
|---|---|---|---|---|---|---|
| Mohamed Isharak M (example) | 4 | 4 | 4 | 3 | 3 | **18** |
| M Doran | to be filled | to be filled | to be filled | to be filled | to be filled | to be filled |
| Maheksaba A Shaikh | to be filled | to be filled | to be filled | to be filled | to be filled | to be filled |
| Mahidhar Reddy | to be filled | to be filled | to be filled | to be filled | to be filled | to be filled |
| Sai Surekha | to be filled | to be filled | to be filled | to be filled | to be filled | to be filled |

- **Pass mark:** ______ /20 (set by the evaluator) · **Team average:** to be filled once all
  five sheets are collected.
- **Evaluator signature:** ____________________ · **Date:** ____________
- Scores are entered here only after the paper sheets are reconciled with §2; any disagreement
  between sheet and table is resolved in favour of the sheet and noted in Remarks.
