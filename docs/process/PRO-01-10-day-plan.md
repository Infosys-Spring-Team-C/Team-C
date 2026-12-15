# PRO-01 — 10-Day Plan (Days 41–50): Gap Audit and Planning

**Task:** PRO-01 · **Programme day:** 41 · **Deliverable:** 10-day plan
**Author:** Mohamed Isharak M, QA / Test Engineer & Project Lead
**Project:** SalesGenie AI — Infosys Springboard, Team-C · Milestone 5 (Days 41–50)
**Meeting:** Milestone 5 kickoff — all five members present

---

## 1. Kickoff outcomes

The kickoff confirmed the Milestone 5 goal: close the QA gap audit, harden what the audit
finds, and reach a demo-ready, signed-off release by Day 50. Three decisions were taken in
the first hour:

1. **Owners are assigned per module** (§2) — every deliverable has exactly one accountable
   owner and one reviewer.
2. **A daily stand-up starts today** and runs every working day of the milestone (§3).
3. **The gap audit is the first deliverable** — nothing else is scheduled until the
   "not covered" list exists, so the rest of the plan is built from evidence rather than
   assumptions.

## 2. Owners

| Member | Role | Owns (Milestone 5) | Reviews for |
|---|---|---|---|
| Mohamed Isharak M | QA / Test Engineer & Project Lead | Gap audit, load test, final regression, UAT rounds, this plan | All reports |
| M Doran | Backend Developer | API contract, CRM transport, DOC-1 decision input | AI-layer integration |
| Maheksaba A Shaikh | Frontend Developer | Streamlit UI, mailto send flow, UI demo path | Database docs |
| Mahidhar Reddy | AI/ML Engineer | AI package, live Groq gate, AI load profile | Frontend data contracts |
| Sai Surekha | Database & DevOps | Docker stack, migrations, staging environment, performance hardening | Backend schema changes |

## 3. Daily stand-up

- **When:** every working day of the milestone, 15 minutes, start of day.
- **Format:** each member answers three questions — *What moved yesterday? What moves
  today? What is blocking me?*
- **Tracking:** actions land in this plan (§4) and, for QA items, in
  [`docs/qa/coverage-gap-list.md`](../qa/coverage-gap-list.md); blockers are escalated to
  the Project Lead the same day they are raised.
- **Rule:** a blocker older than one stand-up gets an owner and a mitigation in writing —
  it never carries silently (formally reviewed at Day 45, [PRO-02](PRO-02-mid-review-notes.md)).

## 4. The 10-day plan

| Day | Focus | Key activities | Owner | Deliverable |
|---|---|---|---|---|
| 41 | Gap audit and planning | Kickoff, owners, stand-ups; map every requirement area to its evidence | Mohamed Isharak M | **This plan** |
| 42 | Coverage + negative testing | Finish the gap audit; add the security-hardening and integration-failure suites | Mohamed Isharak M | [`coverage-gap-list.md`](../qa/coverage-gap-list.md), `tests/test_security_hardening.py`, `tests/test_integration_failures.py` |
| 43 | Load baseline | Locust harness; 10 / 25 / 50-user run against the Docker staging build | Mohamed Isharak M + Sai Surekha | [`load-test-report.md`](../qa/load-test-report.md) §3 |
| 44 | Contract alignment | Decide DOC-1 (send contract); align SRS, API contract and READMEs | Mohamed Isharak M + M Doran | [`SRS.md`](../SRS.md) FR-024 / D-05 |
| 45 | **Mid-review and buffer** | Review progress, blockers, risks; confirm buffer usage | All | [PRO-02 — review notes](PRO-02-mid-review-notes.md) |
| 46 | **Backlog decision** | Decide which backlog items are in or out of scope for Day 50 | All | [PRO-03 — scope decision](PRO-03-scope-decision.md) |
| 47 | Performance hardening | 4-worker deployment + supplementary AI-endpoint load profile; re-run the unchanged harness | Sai Surekha + Mohamed Isharak M | [`load-test-report.md`](../qa/load-test-report.md) §6–§7 |
| 48 | Documentation & knowledge transfer | Cross-training: each member explains another role's module | All | [PRO-04 — knowledge-transfer log](PRO-04-knowledge-transfer-log.md) |
| 49 | Final regression + UAT round 2 | Full suite on the staging image; 25-workflow UAT with new users; compile the data | Mohamed Isharak M | [`final-regression-report.md`](../qa/final-regression-report.md), [`uat-round-2-results.md`](../qa/uat-round-2-results.md), [PRO-05 — UAT report](PRO-05-uat-report.md) |
| 50 | **Demo, evaluation, closure** | Final demo, evaluation against the gates, sign-off | All | [PRO-06 — signed closure](PRO-06-closure.md) |

## 5. How this plan is tracked

- **Daily:** stand-up updates the Day column; any day that slips is re-planned the same
  morning, using the buffer held at Days 45–46.
- **At Day 45:** the mid-review formally checks progress against this table
  ([PRO-02](PRO-02-mid-review-notes.md)).
- **At Day 46:** the scope line is frozen ([PRO-03](PRO-03-scope-decision.md)) — nothing
  new enters scope after that day without a written scope change.
- **At Day 50:** every row of this table must point at a real artifact in this repository
  before the closure document is signed ([PRO-06](PRO-06-closure.md)).
