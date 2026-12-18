# PRO-07 — Bug Bash Log (Day 49): Try to Break the App

**Task:** PRO-07 · **Programme day:** 49 · **Deliverable:** Bug bash log
**Date:** 15 Dec 2026 · **Duration:** 1 hour (ran alongside the Day-49 final regression and
[UAT round 2](PRO-05-uat-report.md)) · **Build under test:** Docker image `team-c-api`
`fc332b24a905` (4 workers) on `http://127.0.0.1:8000`
**Participants:** Mohamed Isharak M (Team Lead / QA) · M Doran (Backend) ·
Maheksaba A Shaikh (Frontend) · Mahidhar Reddy (AI/ML) · Sai Surekha (Database & DevOps)

**House rules:** staging stack only, seeded/test data only, no repository, schema or
configuration changes during the hour, and no credentials recorded anywhere in this log.
Severity uses the [`docs/qa/bug-log.md`](../qa/bug-log.md) scale —
Critical: cannot start / data loss · High: a Must requirement unmet or the system states
something untrue · Medium: a Should requirement unmet or a degraded workflow ·
Low: cosmetic, documentation or no user-visible impact.

---

## 1. Method — areas attacked

| Area | Attacked by | What was thrown at it |
|---|---|---|
| Auth | M Doran, Mahidhar Reddy | rapid failed logins, forged/expired tokens, role escalation attempts, account disabled mid-session |
| Leads CRUD | Sai Surekha, Maheksaba A Shaikh | cross-owner read/edit/delete, duplicate e-mails, oversized fields, unknown lifecycle stages |
| CSV import / export | Maheksaba A Shaikh, Sai Surekha | malformed files, repeated header columns, trailing-dot domains, export after filtering |
| Scoring | Mahidhar Reddy | re-score storms, stale pre-model score rows, probing for any fabricated probability or accuracy figure |
| CRM sync | Sai Surekha, M Doran | non-existent lead ids, an expired Salesforce free-tier session, repeated syncs |
| Outreach | Mohamed Isharak M | regenerate with identical inputs, invalid enum values, send without a recipient |
| Analytics | Maheksaba A Shaikh | cross-owner aggregates, manager-only snapshot as a rep, KPI definition probing |
| Concurrency | M Doran | two sessions patching the same lead at once, the same CSV imported twice |
| Malformed input | Mohamed Isharak M, Mahidhar Reddy | unicode/emoji, embedded newlines, wrong JSON types, oversized `page_size` |

## 2. Defect log

| ID | Area | Steps to reproduce | Severity | Status | Found by |
|---|---|---|---|---|---|
| BB-01 | Auth / leads CRUD / CRM sync | As rep B: `GET`, `PATCH` and `POST /scores` on a lead owned by rep A, then `GET /leads?page_size=500`. The security audit ([BAC-03](../bac/BAC-03-security-hardening.md) tests 6–11, 16) recorded `200`s; re-run in this bash returns `404` and an owner-filtered list. | Critical | **Known (BAC-03 SEC-01/02) — already fixed, re-verified.** Remediation in `backend/routers/_helpers.py` (`get_lead_or_404(db, id, principal)`, 404 not 403) + `tests/test_object_authorization.py`. | Mahidhar Reddy |
| BB-02 | CRM sync | `POST /api/v1/crm/sync` (`simulate: true`, provider `salesforce`) with a lead id that does not exist → `502` whose detail says the attempts are recorded in the sync log, but `sync_log_ids` is empty and the `GET /crm/sync-logs` count does not move (26 → 26). Rejected ids stay unreplayable. | Medium | **Known (BAC-04 gap G1) — open** | Maheksaba A Shaikh |
| BB-03 | CSV import | Import a CSV row whose e-mail domain ends with a dot (`…@acme.`) → the row is counted as imported instead of invalid; per-row validation only checks `@` presence/position (BAC-04 T1: 4 such rows entered the batch). | Low | **Known (BAC-04 gap G2) — open** | Sai Surekha |
| BB-04 | Scoring / recommendations | `GET /api/v1/recommendations/{lead_id}` on a scored lead with the live provider → avg **7.2 s**, p95 **11.5 s**; the synchronous LLM call occupies a worker for the whole request (BAC-02 §2–§3). | Medium | **Known (BAC-02) — open** | Mahidhar Reddy |
| BB-05 | CRM sync | `POST /api/v1/crm/sync` for `salesforce` with a free-token older than ~2 h → `401 INVALID_SESSION_ID`. The error does not tell the operator to mint a fresh token, so the failure looks like an app fault. | Low | **Known (GAP-07) — open, by design (free-tier budget); operator demo-prep** | Sai Surekha |
| BB-06 | Auth | 30 rapid failed `POST /api/v1/auth/token` attempts → every attempt answers a uniform `401` with no lockout or throttle. | Low | **Known (GAP-13) — open, out of SRS scope** | M Doran |
| BB-07 | Scoring display | `GET /api/v1/leads/{id}/scores/latest` for a score row written before the model era → `reason` still carries the pre-model default disclaimer. The UI suppresses that text (`frontend/app.py`, documented suppression), but the API still serves it, so API and UI disclosures disagree. | Low | **Known — open** | Maheksaba A Shaikh |
| BB-08 | CSV export | `GET /api/v1/leads/export?stage=converted` → returns every stage; the endpoint accepts only `query` and `industry`, so a server-side export does not honour the list's stage filter (documented in [BAC-05](../bac/BAC-05-lead-export.md) limits; the UI button exports the filtered view client-side). | Low | **Known (BAC-05) — open** | M Doran |
| BB-09 | Concurrency | Two sessions `PATCH /api/v1/leads/{id}` within the same second → both `200`; the second write silently overwrites the first. No version/`If-Match` check and no conflict response, so one editor's change is lost without a trace. | Medium | **New — open** | M Doran |
| BB-10 | Outreach | `POST /api/v1/outreach/generate` twice with identical inputs on the default heuristic engine → byte-identical body. `variant` is translated only by the external adapter (`backend/intelligence/external.py`), so FR-021 / AC-013 "refresh produces a new variant" is unmet in the default demo configuration — the case `TC-M3-004` never asserted. | Medium | **New — open** | Mohamed Isharak M |
| BB-11 | CSV import (malformed input) | Import a CSV whose header repeats `company_name` twice → rows import with no warning, the value taken from one of the two columns. Per-row validation rejects a *missing* company column but not repeated headers (`TC-M1-008`). | Low | **New — open** | Sai Surekha |
| BB-12 | Outreach (regression retest) | Retest BUG-017: generate outreach for the seeded healthcare contact with an honorific title → the greeting renders the first name (`Hi Sofia,`); the old `Hi Dr.,` defect does not reproduce. | — (retest) | **Already fixed (BUG-017) — not reproducible** | Maheksaba A Shaikh |

## 3. Summary

| Measure | Count |
|---|---|
| **Total reported in the bash** | **12** (11 defects + 1 regression retest) |
| Critical | 1 (BB-01) |
| High | 0 |
| Medium | 4 (BB-02, BB-04, BB-09, BB-10) |
| Low | 6 (BB-03, BB-05, BB-06, BB-07, BB-08, BB-11) |
| Already fixed before the bash (re-verified, not reproducible) | 2 (BB-01, BB-12) |
| Already known, still open | 7 (BB-02 … BB-08) |
| **Newly found in this bash** | **3** (BB-09, BB-10, BB-11) |

**No fix was applied during the hour** — the bash verified and logged only. BB-01 and BB-12
were confirmed already fixed by earlier work (SEC-01/02 remediation, BUG-017); the remaining
open items stay with their owners and feed the deferred-items record in
[`docs/qa/coverage-gap-list.md`](../qa/coverage-gap-list.md) and the BAC-01 backlog. Finders
were cross-assigned — nobody triaged their own module's defect alone.
