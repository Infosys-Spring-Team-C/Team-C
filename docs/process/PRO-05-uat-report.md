# PRO-05 — UAT Round 2 Report (Day 49)

**Task:** PRO-05 · **Programme day:** 49 · **Deliverable:** UAT report
**Author:** Mohamed Isharak M, QA / Test Engineer & Project Lead
**Run:** `scripts/qa_uat.py --label round2` · **Executed:** 15 Dec 2026
**Build under test:** Docker image `team-c-api` `fc332b24a905` (4 workers) on `http://127.0.0.1:8000`
**Result:** **25 / 25 workflows PASS — 100%**

---

## 1. User count

Round 2 was executed with **three brand-new accounts** — none existed before this round:

| # | Account | Role | How created | What it exercised |
|---|---|---|---|---|
| 1 | `uat.round2.rep1@example.com` | rep | Self-service `POST /api/v1/auth/register` | Login → `GET /auth/me` → create lead (**id 59**) → score (**14/100**) → list |
| 2 | `uat.round2.rep2@example.com` | rep | Self-service `POST /api/v1/auth/register` | Login → `GET /auth/me` → create lead (**id 60**) → score (**14/100**) → list |
| 3 | `uat.round2.admin@example.com` | admin | `python -m backend.cli create-user` (id=7) | The full 25-workflow UAT run |

**Counts:** 3 new users created this round · 3/3 signed in · 3/3 completed their journey
(5 API steps each — 10 new-user API interactions in total) · 25 workflows executed by the
round-2 administrator. The same-day round-1 run used a separate operator account, so
**4 distinct accounts** validated the build across the two rounds.

## 2. Scores

Every workflow is worth **1 point** (pass = 1, partial = 0.5, fail = 0). Round 2:
**25 passed, 0 partial, 0 failed.**

| Requirement area | Workflows | Passed | Area score |
|---|---|---|---|
| Health, authentication & RBAC | UAT-01…04, 20 | 5 / 5 | **100%** |
| Lead management (create, dedupe, search, stage, import, validate, delete) | UAT-05…10, 21 | 7 / 7 | **100%** |
| AI intelligence, outreach, recommendations, summarisation | UAT-11, 12, 15, 16 | 4 / 4 | **100%** |
| Scoring & send hand-off | UAT-13, 14 | 2 / 2 | **100%** |
| CRM (unconfigured refusal, mappings, simulated sync, invalid operation) | UAT-17, 22, 23, 24 | 4 / 4 | **100%** |
| Analytics & follow-ups | UAT-18, 19 | 2 / 2 | **100%** |
| Conversations data contract | UAT-25 | 1 / 1 | **100%** |
| **Total** | **25** | **25** | **100%** |

## 3. Calculation

```
Area score    = (workflows passed in area ÷ workflows in area) × 100
Overall score = (total workflows passed ÷ total workflows) × 100
              = (25 ÷ 25) × 100
              = 100%
```

- Each workflow carries equal weight (1 point); no area is over-weighted.
- The new-user journey has its own sub-score — *signup → sign in → create → score*:
  **4 of 4 steps passed (100%)** for both registered reps.
- Rounding: percentages to the nearest whole number; no partial credit was needed this round
  (0 partial results).

## 4. Lowest-rated items

With every workflow at 100%, "lowest-rated" is taken from the two non-functional signals the
run actually produced — **execution time** and **follow-up maturity** — rather than from
failures (there were none).

### a) Slowest workflows (live-model dependent) — where a demo operator should budget time

| Rank | Workflow | Time | Note |
|---|---|---|---|
| 1 | UAT-16 conversation summarisation | 20.1 s | Live Groq generation — provider-side latency |
| 2 | UAT-11 company intelligence | 7.9 s | Live Groq generation |
| 3 | UAT-25 conversations page contract | 2.6 s | Aggregates stored interactions |
| 4 | UAT-12 outreach generate | 2.4 s | Live Groq generation |
| 5 | UAT-15 recommendation | 1.7 s | Live Groq generation |

All other 20 workflows completed in **≤ 106 ms**. The AI load profile independently confirms
these paths are healthy: **15 live-model calls, 0 failures**
([`load-test-report.md`](../qa/load-test-report.md) §7).

### b) Lowest-rated quality attributes — the planned follow-ups from [PRO-03](PRO-03-scope-decision.md)

None of these blocks the demo; each has an owner and a revisit trigger.

| Attribute | Gap | Rating basis | Status |
|---|---|---|---|
| Login rate limiting | GAP-13 | No throttle yet (uniform 401 + strong hashing in place) | Planned follow-up |
| Security headers / DAST | GAP-12 | Headers middleware + ZAP baseline not yet added | Planned follow-up |
| CSV import size cap | GAP-15 | Row validation tested; no file-size cap yet | Planned follow-up |
| Automated browser tests | GAP-06 | Manual browser audits green; no CI smoke yet | Planned follow-up |

## 5. Evidence

- [`docs/qa/uat-round-2-results.md`](../qa/uat-round-2-results.md) — full per-workflow table
- [`docs/qa/evidence/2026-12-15-uat-live-round2.md`](../qa/evidence/2026-12-15-uat-live-round2.md) / [`.json`](../qa/evidence/2026-12-15-uat-live-round2.json) — runner output
- Same-day round-1 run: [`2026-12-15-uat-live-staging-docker.md`](../qa/evidence/2026-12-15-uat-live-staging-docker.md) — 25/25, confirming repeatability

**PRO-05 verdict: UAT round 2 = 100% (25/25), with all three new users completing their
journeys end to end.**
