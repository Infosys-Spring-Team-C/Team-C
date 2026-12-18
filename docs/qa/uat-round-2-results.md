# QA-06 — UAT Round 2 Results

**Date:** 2026-12-15
**Task:** Run a second UAT round **with new users** against the Docker staging build.
**Target:** `http://127.0.0.1:8000` (compose stack, image `2735794c984f` from `71bfe7b`).
**Result:** **PASS** — both new users exercised end-to-end, then **25/25 workflows** passed as the round-2 administrator.

---

## 1. New users created for this round

All three accounts were created fresh for this round through the product's own signup paths.

| # | Account | Role | How created | Exercised |
|---|---|---|---|---|
| 1 | round-2 rep test account 1 | `rep` | `POST /api/v1/auth/register` (self-service registration) | ✅ login (OAuth2 token) → `GET /auth/me` → `POST /leads` (**id 59**, created) → `POST /leads/59/scores` (**score 14**) → `GET /leads` (list visible) |
| 2 | round-2 rep test account 2 | `rep` | `POST /api/v1/auth/register` (self-service registration) | ✅ login → `GET /auth/me` → `POST /leads` (**id 60**, created) → `POST /leads/60/scores` (**score 14**) → `GET /leads` (list visible) |
| 3 | round-2 admin test account | `admin` | `python -m backend.cli create-user` (id=7) | ✅ full 25-workflow UAT run below |

Registration responses returned `access_token` + `expires_in=7200` with `role=rep`; both users resolved their own identity via `/auth/me` (`email` echoed, `role=rep`) and could create and score leads — i.e. the **new-user journey works from signup to scored prospect** end to end.

## 2. UAT round-2 run

```
scripts/qa_uat.py --base-url http://127.0.0.1:8000 \
  --email <round-2 admin test account> \
  --label round2
```

Authentication is supplied at run time; no credentials are stored in this document.

**Result: 25 passed, 0 partial, 0 failed** (evidence: [`evidence/2026-12-15-uat-live-round2.md`](evidence/2026-12-15-uat-live-round2.md) / [`.json`](evidence/2026-12-15-uat-live-round2.json))

| ID | Workflow | Requirement | Status | ms |
|---|---|---|---|---|
| UAT-01 | Health and readiness | NFR-011 | **PASS** | 3 |
| UAT-02 | Administrator can sign in | FR-001 / D-04 | **PASS** | 46 |
| UAT-03 | Wrong password is refused | NFR-005 | **PASS** | 41 |
| UAT-04 | Unauthenticated access is refused | NFR-005 | **PASS** | 3 |
| UAT-05 | Create a prospect manually | FR-001, FR-009 | **PASS** | 13 |
| UAT-06 | Duplicate detection | FR-008 | **PASS** | 13 |
| UAT-07 | List, search and paginate prospects | FR-002 | **PASS** | 17 |
| UAT-08 | Move a prospect between lifecycle stages | FR-005 | **PASS** | 13 |
| UAT-09 | Import prospects from CSV | FR-007, FR-008 | **PASS** | 15 |
| UAT-10 | Invalid input is rejected cleanly | AC-005 | **PASS** | 4 |
| UAT-11 | Company intelligence is generated and stored | FR-011..FR-016 | **PASS** | 7 909 |
| UAT-12 | Outreach is generated, edited and retrieved | FR-019..FR-026 | **PASS** | 2 374 |
| UAT-13 | Send hand-off is honest, never faked | FR-024 / D-05 | **PASS** | 23 |
| UAT-14 | Lead score is explainable and honest | FR-028..FR-031 | **PASS** | 26 |
| UAT-15 | Next-best-action recommendation | FR-032 | **PASS** | 1 738 |
| UAT-16 | Conversation notes are summarised and stored | FR-036..FR-039 | **PASS** | 20 084 |
| UAT-17 | CRM sync fails safely and is logged | FR-043, FR-045 | **PASS** | 39 |
| UAT-18 | Dashboard KPIs are computed or honestly withheld | FR-046..FR-050 | **PASS** | 32 |
| UAT-19 | Follow-up panel data | FR-052 | **PASS** | 9 |
| UAT-20 | Role-based access control | NFR-005 | **PASS** | 106 |
| UAT-21 | Delete a prospect | FR-004 | **PASS** | 18 |
| UAT-22 | CRM field mappings cover both providers | FR-040 | **PASS** | 15 |
| UAT-23 | Simulated CRM sync covers contact, activity and deal stage | FR-041..FR-043 | **PASS** | 54 |
| UAT-24 | An invalid CRM operation is refused and not audited | FR-041, AC-024 | **PASS** | 44 |
| UAT-25 | Conversations page data contract | FR-044, AC-023 | **PASS** | 2 636 |

Notes on the round:

- **UAT-20** creates its own throw-away viewer (`qa.viewer.<ts>@example.com`) each run — RBAC was re-verified with a freshly created user in this round as well.
- **UAT-11 / UAT-16 / UAT-12** hit the **live Groq model** (`openai/gpt-oss-120b`, `used_mock=false`) — 7.9 s / 20.1 s / 2.4 s are live-model latencies from Groq (expected for AI endpoints).
- **UAT-17** verifies the intentionally unconfigured CRM path: the sync refuses visibly with `crm_not_configured` **and writes the audit row** (it did: sync log 0 → 1).
- Round 1 (`--label staging-docker`, same day) also finished **25/25** — round 2 confirms the
  result is **repeatable with a different operator account and newly registered users**.

## 3. Score and raw data

### 3.1 Exact score

| Metric | Value |
|---|---|
| Total test cases | **25** |
| Passed | **25** |
| Failed | **0** |
| Partial | **0** |
| Skipped | **0** |
| **Pass rate** | **100.0%** |
| **Score** | **25/25 (100%)** |

### 3.2 Per-area breakdown

| Area | Workflows | Passed | Failed |
|---|---|---|---|
| Health & readiness | UAT-01 | 1 | 0 |
| Authentication & RBAC | UAT-02, 03, 04, 20 | 4 | 0 |
| Lead management (create, duplicate, list/search, stage, import, validation, delete) | UAT-05, 06, 07, 08, 09, 10, 21 | 7 | 0 |
| Intelligence & outreach (research, drafts, send hand-off) | UAT-11, 12, 13 | 3 | 0 |
| Scoring & recommendations | UAT-14, 15 | 2 | 0 |
| Conversation intelligence | UAT-16, 25 | 2 | 0 |
| CRM (refusal path, field maps, simulated sync, invalid op) | UAT-17, 22, 23, 24 | 4 | 0 |
| Analytics & follow-ups | UAT-18, 19 | 2 | 0 |
| **Total** | **25** | **25** | **0** |

### 3.3 Raw data

The machine-readable and human-readable raw data for this exact run are the evidence files
(captured 2026-12-15 07:54:07 UTC, operator = round-2 admin):

- [`evidence/2026-12-15-uat-live-round2.md`](evidence/2026-12-15-uat-live-round2.md) — per-workflow detail with evidence lines and timings
- [`evidence/2026-12-15-uat-live-round2.json`](evidence/2026-12-15-uat-live-round2.json) — machine-readable: `passed: 25`, `partial: 0`, `failed: 0`, one record per workflow with `status` and `duration_ms`

All numbers in this section are taken directly from those two files; no historical round-2
value has been altered.

## 4. Re-verification (2026-12-18)

Quick live re-check against the same Docker staging stack (`http://127.0.0.1:8000`, Postgres 16,
live Groq) three days after the round-2 run. These are point checks, **not** a re-run of the full
25-workflow suite — the historical round-2 numbers above remain the record of that run.
Authentication used the admin test account; no credentials are stored in this document.

| # | Check | Actual result (2026-12-18) | vs round 2 |
|---|---|---|---|
| 1 | `GET /api/v1/health` | ✅ 200 — `status=ok`, `database=ok`, `database_dialect=postgresql`, `auth_enabled=true`, `registration_enabled=true`, `ai_backend=external`, `ai_provider=groq`, `ai_model=openai/gpt-oss-120b`, `ai_used_mock=false`, `ai_mode=live-model`, `ai_status=ok` | Same as UAT-01 |
| 2 | Auth token issue (`POST /api/v1/auth/token`) | ✅ 200 — `token_type=bearer`, `expires_in=7200` | Same as UAT-02 |
| 3 | `GET /api/v1/leads` | ✅ 200 — `x-total-count: 58` | **Differs:** round-2 run saw `X-Total-Count=53` (UAT-07); the demo dataset has since grown by 5 rows from later test runs — not a regression |
| 4 | `GET /api/v1/leads/export` | ✅ 200 — `content-type: text/csv; charset=utf-8`, `content-disposition: attachment; filename=salesgenie_leads.csv`, 59 lines (header + 58 data rows) | Not covered in round 2; new check |
| 5 | `GET /api/v1/crm/status` | ✅ 200 — `connectivity=live`, `providers: salesforce=live, hubspot=live`, `recent_syncs=2`, `recent_failures=0` | **Differs:** round-2 UAT-17 exercised the `crm_not_configured` refusal path; a live CRM transport has since been enabled on the stack, and both providers now report live with 0 failures in the 24 h window |
| 6 | Fresh score `POST /api/v1/leads/43/scores` | ✅ success — new score `id=74`, `score=72`, `priority_level=hot`, `qualification_category=Qualified`, 4 dimensions (fit, engagement, intent, decision readiness), `conversion_probability=0.78`, `probability_band=high` with an explicit `probability_note` that the number is a model estimate, **not** a calibrated statistic (SRS D-10) | **Differs:** the round-2 UAT-14 score was produced by the rule-based engine (`conversion_probability=null`); this fresh score was produced by the live Groq model and therefore carries a disclosed model estimate instead of `null` |

**Re-verification result: 6/6 checks passed on 2026-12-18.** The three differences noted above
(dataset growth, CRM live transport now enabled, live-model score vs rule-based score) are state
changes on the staging stack, all explained and none contradicting a round-2 assertion.

## 5. Verdict

| Gate | Result |
|---|---|
| New users can register, authenticate and complete the core journey | ✅ PASS (rep1, rep2) |
| Fresh admin can run the full UAT suite | ✅ PASS (round-2 admin, id=7) |
| 25 workflows against the Docker staging build | ✅ **25/25 PASS** |
| Round-2 score | ✅ **25/25 (100%)** — raw data in [`evidence/2026-12-15-uat-live-round2.md`](evidence/2026-12-15-uat-live-round2.md) / [`.json`](evidence/2026-12-15-uat-live-round2.json) |
| Live re-verification 2026-12-18 | ✅ 6/6 checks passed |

**QA-06 verdict: PASS.**
