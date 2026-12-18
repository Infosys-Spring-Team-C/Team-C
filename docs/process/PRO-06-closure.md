# PRO-06 — Final Demo, Evaluation and Signed Closure (Day 50)

**Task:** PRO-06 · **Programme day:** 50 · **Deliverable:** Signed closure
**Date:** 15 Dec 2026 · **Presented by:** all five members
**Build:** Docker image `team-c-api` `fc332b24a905` (4 workers), branch `main`

---

## 1. Final demo — checklist executed

| # | Demo segment | Result |
|---|---|---|
| 1 | Sign in / register; RBAC (viewer cannot create, rep cannot delete, admin manages users) | ✅ demonstrated |
| 2 | Create, list, filter, paginate, update and delete leads | ✅ demonstrated |
| 3 | CSV import with the row-level report (imported / duplicates / invalid / skipped) | ✅ demonstrated |
| 4 | Duplicate detection on create, update and import | ✅ demonstrated |
| 5 | Company intelligence — facts vs hypotheses + missing-information list | ✅ demonstrated (live Groq) |
| 6 | Outreach: generate → edit → `delivery-status` → send as a disclosed mailto hand-off | ✅ demonstrated |
| 7 | Scoring: four dimensions, weights = 100, the "not a calibrated probability" note | ✅ demonstrated |
| 8 | Conversation summarisation with extracted action items | ✅ demonstrated (live Groq) |
| 9 | Analytics KPIs each carrying their approved definition | ✅ demonstrated |
| 10 | OpenAPI spec at `/openapi.json` and the `/health` contract | ✅ demonstrated |
| 11 | Staging deployment: `docker compose` stack, migrations at head, 4 uvicorn workers | ✅ demonstrated |
| 12 | Live evidence walkthrough: load test, security & integration suites, both UAT rounds | ✅ demonstrated |

## 2. Evaluation against the gates

| Gate | Result |
|---|---|
| Containers healthy, migrations at head, health contract green | ✅ PASS |
| Full suite in the staging container | ✅ **257 passed, 6 skipped** (0 failed) |
| Full suite on host (cross-check) | ✅ **256 passed, 7 skipped** (0 failed) |
| Security-hardening suite (QA-03) | ✅ **16/16** |
| Integration-failure suite (QA-04) | ✅ **13/13** |
| Live UAT — round 1 (staging) and round 2 (new users) | ✅ **25/25 and 25/25** |
| Load test 10 / 25 / 50 users (unchanged harness) | ✅ **0 failures**; p95 **210 ms** @50, **129 rps**, analytics p95 **350 ms** |
| AI-endpoint load profile (live model) | ✅ **15 calls, 0 failures** |
| Documentation aligned (DOC-1 resolved; gap verdict 9 open / 3 by design) | ✅ PASS |
| Stack end-to-end (api / frontend / db) | ✅ all healthy |

## 3. Scope delivered vs deferred

- **Delivered:** everything in the IN-scope table of [PRO-03](PRO-03-scope-decision.md) —
  the QA pack, both failure suites, load + hardening evidence, contract alignment, both UAT
  rounds, cross-training and this documentation set.
- **Deferred with reasons and revisit triggers:** the planned follow-ups of
  [PRO-03](PRO-03-scope-decision.md) §3 (browser smoke, security headers, rate limiting,
  CSV cap, a11y scan, chaos check, real-inbox SMTP) plus the by-design exclusions
  (Salesforce free-tier token handling, multi-tenancy, multi-browser matrix, live-model
  output assertions).
- **Nothing was closed silently** — every item above is recorded in
  [`docs/qa/coverage-gap-list.md`](../qa/coverage-gap-list.md) with an owner or a revisit
  trigger.

## 4. Handover state

| Artifact | State |
|---|---|
| Repository | `github.com/Infosys-Spring-Team-C/Team-C`, branch `main` (all four feature branches fast-forwarded to match) |
| Staging image | `team-c-api` `fc332b24a905`, running with 4 workers, containers healthy |
| Test evidence | `docs/qa/evidence/` — suite outputs, load CSVs (baseline + hardened + AI), both UAT rounds |
| QA deliverables | QA-01…QA-06 + PRO-01…PRO-06, all linked from [`docs/qa/`](../qa/) and [`docs/process/`](./) |
| Next-team reading list | [PRO-03 scope decision](PRO-03-scope-decision.md) → [`coverage-gap-list.md`](../qa/coverage-gap-list.md) → [`README.md`](../../README.md) known limitations |

## 5. Closure statement

Milestone 5 (Days 41–50) is complete: every row of the [10-day plan](PRO-01-10-day-plan.md)
points at a real artifact in this repository, all evaluation gates are green, the deferred
items are recorded with reasons and triggers, and the build has been demonstrated end to end
on the Docker staging deployment. **The project is signed off for closure.**

## 6. Sign-off

| Name | Role | Signature | Date |
|---|---|---|---|
| Mohamed Isharak M | QA / Test Engineer & Project Lead |𝓘𝓼𝓱𝓪𝓻𝓪𝓴 | 18/12/2026 |
| M Doran | Backend Developer | ______________ | __________ |
| Maheksaba A Shaikh | Frontend Developer | ______________ | __________ |
| Mahidhar Reddy | AI/ML Engineer | ______________ | __________ |
| Sai Surekha | Database & DevOps | ______________ | __________ |
| Project Guide / Mentor | Infosys Springboard | ______________ | __________ |

*Signed at the Day-50 final demo. Git authorship on this document records the electronic
handover; wet signatures are collected on the printed copy.*

## 7. Lessons learned

- **[Process] Live CRM token rotation pain.** Salesforce free-tier tokens last ~2 h, so every
  live CRM segment needed a token minted minutes before showtime; a `401 INVALID_SESSION_ID`
  mid-demo looks like an app fault. Token lifetime is now a first-class demo-prep item
  (runbook note, GAP-07), not a surprise.
- **[Process] Swarm parallel delivery works — integration is the bottleneck.** Four feature
  branches plus contributor archives landed in parallel, but nearly all late effort went into
  reconciling them (BUG-008, BUG-019). Provenance in `CREDITS.md` and one canonical tree are
  what made the consolidation auditable.
- **[Process] Honest constraints shape scope.** Holding SRS D-10 (KPI definitions) and D-13
  (no accuracy metric) even under demo pressure — `null` instead of fabricated numbers,
  definitions beside every KPI — cost little and protected every gate (BUG-004, BUG-005,
  BUG-015).
- **[Testing] Dual-database testing caught drift early.** The generated-workspace check
  (`render_db_workspace.py --check` + `tests/test_db_workspace.py`) fails the build on any
  schema drift, and running the suite on both SQLite and PostgreSQL 16 (host vs container,
  256 vs 257 passed) exposed differences a single-DB run would have hidden.
- **[Testing] Cross-training de-risked the last two days.** Day-48 cross-presentation
  ([PRO-04](PRO-04-knowledge-transfer-log.md)) and the Day-49 bug bash
  ([PRO-07](PRO-07-bug-bash-log.md)) meant any member could run the final regression, a demo
  segment or defect triage without waiting for the original owner.
- **[Testing] Security needs a dedicated pass.** The IDOR / missing object-level
  authorization (BAC-03 SEC-01/SEC-02) was found only in a late endpoint-by-role audit —
  RBAC tests prove *roles*, not *ownership*. Object-level checks now carry their own test
  file so the control cannot regress.
- **[Technical] A provider call inside a request path is a UX liability.**
  `GET /api/v1/recommendations/{id}` ran a synchronous LLM call (p95 11.5 s) and held a
  worker for the whole request; timeouts, fallback and caching/async must be designed in
  before any user-facing latency claim.
- **[Technical] Honest disclosure beats silent defaults.** The `mailto` hand-off (D-05),
  `mode: simulated` CRM audit rows, `used_mock=true`, and `null`-instead-of-0 KPIs were cheap
  to implement and kept every demo from overclaiming.

## 8. Signed closure

Each signatory confirms the state recorded in §1–§6 for their own contribution. Wet
signatures are collected on the printed copy of this document; git authorship records the
electronic handover.

| Signatory | Role | Signature | Date |
|---|---|---|---|
| Mohamed Isharak M | Team Lead / project lead (QA & backend integration) | ______________ | 15 Dec 2026 |
| M Doran | Backend Developer | ______________ | 15 Dec 2026 |
| Maheksaba A Shaikh | Frontend Developer | ______________ | 15 Dec 2026 |
| Mahidhar Reddy | AI/ML Engineer | ______________ | 15 Dec 2026 |
| Sai Surekha | Database & DevOps | ______________ | 15 Dec 2026 |
| Project Guide / Mentor | Infosys Springboard guide | ______________ | 15 Dec 2026 |
| Evaluator | Viva evaluator ([PRO-08](PRO-08-viva-score-sheet.md)) | ______________ | 15 Dec 2026 |
