# PRO-03 — Backlog Scope Decision (Day 46)

**Task:** PRO-03 · **Programme day:** 46 · **Deliverable:** Scope decision
**Decided by:** all five members at the Day-46 backlog session · **Recorded by:** Mohamed Isharak M
**Input:** [`docs/qa/coverage-gap-list.md`](../qa/coverage-gap-list.md) (18 entries), the milestone backlog, [PRO-02 action 3](PRO-02-mid-review-notes.md)

---

## 1. Decision rules

An item is **in scope** for Day 50 only if it clears all four tests:

1. **Demo-critical or evidence-ready** — the demo or an SRS acceptance depends on it, and
   the proof can be produced inside the milestone.
2. **Owned** — one member can carry it to completion in the remaining days.
3. **No external dependency we do not hold** — credentials, paid services or vendor access
   we do not have move it to a follow-up, not to "late".
4. **Budget-honest** — anything that needs spend or a paid tier is a documented decision,
   not a silent omission.

## 2. IN scope — delivered in this milestone

| Item | Owner | Proof |
|---|---|---|
| Gap audit — every requirement area mapped to evidence | Mohamed Isharak M | [`coverage-gap-list.md`](../qa/coverage-gap-list.md) |
| Security-hardening suite (401 sweep, forged tokens, RBAC matrix, IDOR, injection) | Mohamed Isharak M | `tests/test_security_hardening.py` — 16 green |
| Integration-failure suite (network, bulk CRM, AI failures, import → score → CRM chain) | Mohamed Isharak M | `tests/test_integration_failures.py` — 13 green |
| Load test at 10 / 25 / 50 users against the Docker staging build | Mohamed Isharak M + Sai Surekha | [`load-test-report.md`](../qa/load-test-report.md) — 0 failures at every tier |
| Performance hardening: 4-worker deployment + AI-endpoint load profile | Sai Surekha + Mohamed Isharak M | [`load-test-report.md`](../qa/load-test-report.md) §6–§7 — 129 rps, p95 210 ms, 15 AI calls with 0 failures |
| DOC-1 send contract decision + documentation alignment | Mohamed Isharak M + M Doran | [`SRS.md`](../SRS.md) FR-024 / D-05 + the supporting docs |
| Final regression on the staging image + UAT round 2 with new users | Mohamed Isharak M | [`final-regression-report.md`](../qa/final-regression-report.md), [`uat-round-2-results.md`](../qa/uat-round-2-results.md) — 25/25 |
| Cross-training and knowledge transfer | All | [PRO-04](PRO-04-knowledge-transfer-log.md) |
| Documentation and demo pack | All | `README.md`, `docs/`, the demo runbook |

## 3. OUT of scope — planned follow-ups

Each row is **a decision with a reason and a revisit trigger**, not an oversight.

| Item (gap) | Why it is out of scope now | Revisit trigger | Priority |
|---|---|---|---|
| Automated browser smoke (GAP-06) | Manual desktop + mobile audits are green; a CI browser runner needs infrastructure this milestone does not hold | The first pipeline change after the demo | Medium |
| Security headers / ZAP baseline (GAP-12) | JSON-only responses with explicit CORS are asserted today; a headers middleware + one DAST scan is a self-contained next change | Before any internet-facing deployment | Medium |
| Login rate limiting (GAP-13) | Out of current SRS scope; PBKDF2-HMAC-SHA256 (260k iterations) and a uniform 401 are already in place | Before production exposure | Low |
| CSV import size cap (GAP-15) | Per-row validation, duplicate detection and the rejection paths are tested; a row/byte cap with a clear 413 is a small isolated change | Before importing untrusted files | Low |
| Accessibility automation (GAP-14) | Manual visual review only; an axe scan attaches naturally to the browser smoke above | Together with GAP-06 | Low |
| Dependency-down (chaos) check (GAP-16) | Health endpoints already report `degraded` correctly; one staging check covers it next round | The next staging round | Low |
| Real-inbox SMTP delivery (GAP-08) | Needs operator SMTP credentials we do not hold; the mailto hand-off covers the demo | When credentials are supplied | Medium (operator) |
| Continuous Salesforce live sync (GAP-07) | **Free-tier budget decision** — ~2-hour token validity; a live call uses a token minted just before the demo | Any live Salesforce demo | By design (budget) |
| Multi-tenancy (GAP-11), multi-browser matrix (GAP-17), live-model output assertions (GAP-09) | By design for this deliverable — each carries its reason so it is not re-opened by accident | Only if the design changes | By design |

## 4. Explicitly NOT defects (confirmed at the session)

- **Send is a mailto hand-off** (SRS D-05) — the approved contract, not a missing feature.
- **CRM is unconfigured in compose** — it exercises the visible refusal path (UAT-17) by design.
- **Salesforce live sync needs a fresh free-tier token** — a budget decision under the free tier.
- **`conversion_probability` is `NULL`** — no calibrated model exists and the UI says so (D-13).

## 5. Sign-off

Scope frozen at Day 46. Any addition after this point requires a written scope change
approved by the Project Lead and is recorded as a follow-up in
[`coverage-gap-list.md`](../qa/coverage-gap-list.md) — it does not displace a Day-49 or
Day-50 deliverable.

| Member | Role | Confirmed |
|---|---|---|
| Mohamed Isharak M | QA / Test Engineer & Project Lead | ✅ |
| M Doran | Backend Developer | ✅ |
| Maheksaba A Shaikh | Frontend Developer | ✅ |
| Mahidhar Reddy | AI/ML Engineer | ✅ |
| Sai Surekha | Database & DevOps | ✅ |
