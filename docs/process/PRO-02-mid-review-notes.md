# PRO-02 — Mid-Review Notes (Day 45): Progress, Blockers, Risks

**Task:** PRO-02 · **Programme day:** 45 · **Deliverable:** Review notes
**Chair:** Mohamed Isharak M (Project Lead)
**Attendees:** M Doran, Maheksaba A Shaikh, Mahidhar Reddy, Sai Surekha
**Input:** [PRO-01 — 10-day plan](PRO-01-10-day-plan.md) §4

---

## 1. Progress against the plan (Days 41–44)

| Planned | Status | Evidence |
|---|---|---|
| Gap audit mapped to evidence (Days 41–42) | ✅ Complete — 18 entries: 5 closed by QA-01…QA-06, 9 open with owners, 3 by design, 1 documentation note | [`docs/qa/coverage-gap-list.md`](../qa/coverage-gap-list.md) |
| Security-hardening suite (Day 42) | ✅ 16 tests green — 401 sweep of 24 endpoints, forged tokens, 403 matrix of 17 mutating endpoints, IDOR, injection | `tests/test_security_hardening.py` |
| Integration-failure suite (Day 42) | ✅ 13 tests green — network errors, bulk CRM, AI 502/503, import → score → CRM chain | `tests/test_integration_failures.py` |
| Load baseline at 10 / 25 / 50 users (Day 43) | ✅ PASS — 0 failures at every tier, no 5xx | [`docs/qa/load-test-report.md`](../qa/load-test-report.md) §3 |
| DOC-1 contract decision (Day 44) | ✅ Resolved — mailto hand-off approved; SRS FR-024 / D-05 and all supporting docs aligned | [`docs/SRS.md`](../SRS.md) |
| Staging stack green throughout | ✅ api / frontend / db healthy, migrations at head, health contract ok | [`docs/qa/final-regression-report.md`](../qa/final-regression-report.md) §2 |

**Overall: on track — all four planned rows closed on schedule, with no day lost to a
blocker.**

## 2. Blockers encountered and how they were cleared

| Blocker | Impact | Resolution / mitigation | Status |
|---|---|---|---|
| No SMTP credentials for real-inbox delivery | Send could not be shown as a server-side delivery | DOC-1 decided the honest **mailto hand-off** (D-05) — the demo needs no credentials; the server-side transport stays available for later | ✅ Closed (Day 44) |
| Salesforce free-tier tokens expire after ~2 hours | A live Salesforce call fails between demos | Accepted as a **budget design decision**: mint a fresh token immediately before any live CRM demo (an operator step in the demo runbook) | ✅ Managed (by design) |
| Docker CLI hit host memory pressure during one load run | One tier run was interrupted | The stack auto-recovered (containers healthy); the interrupted tier was re-run and every evidence file re-validated — final numbers stand with empty failure CSVs | ✅ Closed |
| No automated browser-test infrastructure | UI regressions rely on manual audits | Deferred as a planned follow-up with the rest of the hardening set — decided at Day 46 ([PRO-03](PRO-03-scope-decision.md)) | ✅ Accepted (see PRO-03) |

## 3. Risks for the second half

| Risk | Likelihood / impact | Mitigation (owner) |
|---|---|---|
| Single-worker throughput limits the load gate at 50 users | High / High — the baseline p95 sat close to the 1 s budget | Day 47 hardening committed: scale the deployment to 4 workers and re-run the **same** harness (Sai Surekha) |
| Live-model latency makes AI steps slow at the demo | Medium / Medium — 7–20 s per AI call on live Groq | Warm the AI paths before the demo; the AI load profile already proves 0 failures across 15 live calls (Mahidhar Reddy) |
| Scope creep on hardening items eats the buffer | Medium / Medium | Scope frozen at Day 46 ([PRO-03](PRO-03-scope-decision.md)); anything new becomes a written follow-up, not a Day-49 task |
| Salesforce token expires mid-demo | Low / Medium | Mint a fresh free-tier token immediately before the CRM segment; HubSpot is already verified live (M Doran) |
| Final regression finds a late regression | Low / High | Day 49 runs the full suite **and** the 25-workflow UAT on the final image before any sign-off (Mohamed Isharak M) |

## 4. Decisions taken at the review

1. **Performance is fixed at the deployment level, never by changing a test** — the Day 47
   hardening must re-run the unchanged harness.
2. **Hardening gaps stay visible but deferred** — rate limiting, security headers, a CSV
   size cap and a browser smoke are written into the scope decision as follow-ups with
   revisit triggers, not dropped.
3. **DOC-1 is closed as decided** — the mailto hand-off is the contract; no further
   documentation drift is accepted.

## 5. Buffer

The buffer held at Days 45–46 is **not consumed**: every Day 41–44 row closed on plan. It is
re-allocated to Day 47 (hardening re-run) and Day 49 (final consolidation) — the two days
with external dependencies (image build + live model).

## 6. Action items

| # | Action | Owner | Due |
|---|---|---|---|
| 1 | Execute the 4-worker hardening and re-run the load tiers | Sai Surekha + Mohamed Isharak M | Day 47 |
| 2 | Add the AI-endpoint load profile and run it against staging | Mohamed Isharak M | Day 47 |
| 3 | Bring each module's in/out items to the scope session | All | Day 46 |
| 4 | Prepare cross-training sessions (presenter ≠ module owner) | All | Day 48 |
| 5 | Keep a fresh Salesforce token in the demo runbook | M Doran | Day 50 |
