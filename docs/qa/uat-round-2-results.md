# QA-06 — UAT Round 2 Results

**Date:** 2026-12-15
**Task:** Run a second UAT round **with new users** against the Docker staging build.
**Target:** `http://127.0.0.1:8000` (compose stack, image `2735794c984f` from `71bfe7b`).
**Result:** **PASS** — both new users exercised end-to-end, then **25/25 workflows** passed as the round-2 administrator.

---

## 1. New users created for this round

All accounts live in the **local container database only** — delete after the demo.

| # | Account | Role | How created | Exercised |
|---|---|---|---|---|
| 1 | `uat.round2.rep1@example.com` | `rep` | `POST /api/v1/auth/register` (self-service registration) | ✅ login (OAuth2 token) → `GET /auth/me` → `POST /leads` (**id 59**, created) → `POST /leads/59/scores` (**score 14**) → `GET /leads` (list visible) |
| 2 | `uat.round2.rep2@example.com` | `rep` | `POST /api/v1/auth/register` (self-service registration) | ✅ login → `GET /auth/me` → `POST /leads` (**id 60**, created) → `POST /leads/60/scores` (**score 14**) → `GET /leads` (list visible) |
| 3 | `uat.round2.admin@example.com` | `admin` | `python -m backend.cli create-user` (id=7) | ✅ full 25-workflow UAT run below |

Registration responses returned `access_token` + `expires_in=7200` with `role=rep`; both users resolved their own identity via `/auth/me` (`email` echoed, `role=rep`) and could create and score leads — i.e. the **new-user journey works from signup to scored prospect** with no seeded/demo credentials involved.

Accounts and passwords are local to the container database and are deliberately **not
committed**; recreate them with `python -m backend.cli create-user` (admin) or self-service
`POST /api/v1/auth/register` (reps) as shown above.

## 2. UAT round-2 run

```
scripts/qa_uat.py --base-url http://127.0.0.1:8000 \
  --email uat.round2.admin@example.com --password "<local round-2 admin password>" \
  --label round2
```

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
- **UAT-11 / UAT-16 / UAT-12** hit the **live Groq model** (`openai/gpt-oss-120b`, `used_mock=false`) — 7.9 s / 20.1 s / 2.4 s are model latencies, not regressions.
- **UAT-17** relies on CRM being intentionally unconfigured in compose: the sync must refuse visibly with `crm_not_configured` **and write the audit row** (it did: sync log 0 → 1).
- Round 1 (`--label staging-docker`, same day) also finished **25/25** — round 2 confirms the
  result is **repeatable with a different operator account and newly registered users**.

## 3. Verdict

| Gate | Result |
|---|---|
| New users can register, authenticate and complete the core journey | ✅ PASS (rep1, rep2) |
| Fresh admin can run the full UAT suite | ✅ PASS (round-2 admin, id=7) |
| 25 workflows against the Docker staging build | ✅ **25/25 PASS** |

**QA-06 verdict: PASS.**
