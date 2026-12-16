# BAC-01 — Backend Gap Audit and Planning

**Date:** 16 December 2026 · **Scope:** every OPEN issue / known defect in the BACKEND
(SalesGenie AI, Team C) · **Severity:** Critical / High / Medium / Low (per `docs/qa/bug-log.md`)

**Sources:** `docs/qa/bug-log.md`, `docs/qa/coverage-gap-list.md`, `docs/SRS.md`,
`README.md` §10 (known limitations), `CREDITS.md`, `docs/process/PRO-03-scope-decision.md`,
`docs/process/PRO-05-uat-report.md`, `docs/qa/ai-quality-validation.md`, repo grep
(`BUG-`, `GAP-`, `TODO`/`FIXME` — none found in `backend/`), `git log --format="%an %s" -30`.

**Owners** (from `CREDITS.md` + git log): Mohamed Isharak M = Team Lead / Backend; M Doran =
Backend (CRM); Mahidhar = AI/ML & DevOps; Maheksaba A. = Frontend; Sai Surekha = Database.

---

## 1. Open issues and known defects

| ID | Area | Description | Severity | Status | Owner |
|---|---|---|---|---|---|
| BUG-011 | Backend / Follow-ups | No `PATCH /api/v1/follow-ups/{id}`: follow-ups are derived on read and cannot be dismissed (FR-052 panel works; dismissal needs a schema change). | Low (P3) | Open — accepted limitation | Backend (M. Isharak) |
| BUG-020 | Contributions | M. Doran's contributed suite has 1 failing test (`test_delete_lead` sends no JWT → 401 vs expected 204). No impact on canonical app. | Low (P3) | Open — owner action | M. Doran |
| GAP-06 | QA / Frontend | No automated browser-rendered UI regression; Playwright helpers are manual and outside the deliverable tree. | Medium | Open | QA (M. Isharak) |
| GAP-07 | CRM (SRS D-06) | No live test against a real CRM org in automation; **Salesforce free-tier tokens last ~2 h**, so a `401 INVALID_SESSION_ID` between demos is expected free-tier behaviour, not a defect. HubSpot live sync verified manually 15 Dec. | Low (by design, budget) | Open — operator demo-prep | M Doran / Backend lead |
| GAP-08 | Outreach (SRS D-05) | No test delivers to a real external inbox; file mode + local SMTP sink verified only. | Medium | Open — operator | M Doran (transport) / Backend lead |
| GAP-10 | Database / Tests | `tests/test_postgres.py` (6 tests) always skipped: `conftest.py` pins `DATABASE_URL` to SQLite. Postgres covered only operationally via QA-05 staging run. | Low | Open | Sai (Database) / QA |
| GAP-12 | Security | No security headers (`X-Content-Type-Options`, `X-Frame-Options`, CSP), no DAST/ZAP scan, TLS never exercised (loopback HTTP only). | Medium | Open | Backend lead |
| GAP-13 | Security | No rate limiting / lockout on `POST /api/v1/auth/token` (PBKDF2 260k + uniform 401 in place). | Low | Open — out of SRS scope | Backend lead |
| GAP-14 | QA | No accessibility (axe/lighthouse) automation; manual visual review only. | Low | Open | Frontend (Mahek) / QA |
| GAP-15 | Import | No row-count / file-size cap on `POST /api/v1/leads/import` (per-row validation exists). | Low | Open | Backend lead |
| GAP-16 | DevOps | No dependency-down (chaos) test: DB stop → degraded health → recovery not asserted in a round. | Low | Open | DevOps (Mahidhar) / QA |
| CRM-1 | CRM transport | Live CRM transport (`crm_transport.py`) retries `429`/`5xx` with backoff and honours `CRM_TIMEOUT_SECONDS` (default 10 s), but retry/timeout tuning has never been validated against a real Salesforce/HubSpot org — FR-041/FR-042 remain PARTIAL. | Medium | Open | M Doran / Backend lead |
| SRS D-06 | CRM | Live Salesforce/HubSpot sync not verified against a real org in an automated run (see GAP-07, CRM-1). | Medium | Open (PARTIAL) | Backend lead |
| SRS D-09 / D-10 | Scoring / AI | **No calibrated conversion model**; `conversion_probability` stays `NULL` on the heuristic path. *Partially addressed:* with a live provider (Groq) configured, a real model estimate is surfaced, explicitly labelled "model judgment, not a calibrated statistic". KPI definitions (D-10) are resolved. | High (Must req.) | Open — partially addressed by live Groq estimate | Mahidhar (AI) / Backend lead |
| SRS D-13 | AI quality | No labelled dataset, so no accuracy metric (≥85% target undefined and unmeasured). | High (Must req.) | Open | QA (M. Isharak) |
| SRS D-11 | Performance | <5 s latency target: measurement conditions undefined; Locust load test done (QA-02) but the 5 s NFR has no agreed protocol. | Medium | Open | QA (M. Isharak) |
| SRS D-01 | AI providers | Provider selection formally unconfirmed; only Groq is live-verified — OpenAI and Gemini remain unverified (no keys). | Medium | Open | Mahidhar (AI) |
| SRS D-04 | Security | JWT/RBAC authorization design listed but never independently verified/signed off. | Medium | Open | Backend lead |
| SRS D-07 / D-08 | Ownership | SRS records an ownership gap: Module 2 service/API layer and Module 6 analytics computation owner not explicitly assigned. | Low | Open (documented) | Project lead |
| README-7 | DevOps | CI workflow (`.github/workflows/ci.yml`) added but never executed on GitHub — no green run observed. | Medium | Open | DevOps (Mahidhar) |
| README-8 | Frontend / UAT | No formal human usability acceptance of the UI (browser E2E done, no signed sign-off). | Low | Open | QA / Frontend |
| GAP-18 | Docs | `docs/qa/regression-suite.md` test counts are stale vs the 263-test suite (kept as historical baseline). | Low | Noted — mitigated by docs | QA (M. Isharak) |

By-design exclusions (not defects, listed so they are not re-opened): GAP-09 live-model
assertions, GAP-11 tenant isolation (single workspace), GAP-17 Chromium-only matrix.
No `TODO` / `FIXME` / `XXX` / `HACK` markers exist in `backend/`.

## 2. Closed / recently fixed (for context)

- **BUG-004** — heuristic engine persisted a fabricated `conversion_probability`; now `NULL`
  with an uncalibrated `probability_band` + note (fixed, verified by tests/UAT-14).
- **BUG-005** — analytics KPIs stored as `0`; now `null` + `pending_definition` until defined.
- **BUG-015** — UI showed a fabricated "Scoring Accuracy 98.4%"; replaced by engine name,
  with a regression test forbidding the figure.
- **BUG-019** — contributor archives broke bare `pytest`; fixed via `pytest.ini` exclusions.
- **Credential scrub** — recent commits removed remaining demo passwords from load scripts,
  runbooks and QA reports (16 Dec 2026 hardening round); no secrets remain in docs.
- Also closed: BUG-001…003, 006…014, 016…018; GAP-01…05 (load, security matrix,
  integration failures, staging regression, UAT round 2) all closed with evidence.

## 3. Prioritized plan (top 3)

1. **Close the Must-requirement honesty gaps (D-09/D-10, D-13):** agree a labelled test
   dataset and an accuracy metric so the live-Groq conversion estimate can eventually be
   calibrated — until then keep the "not a calibrated statistic" labelling.
2. **Verify the CRM path end-to-end (D-06):** one scripted live smoke per provider right
   after minting a fresh Salesforce free-tier token (~2 h validity), exercising the existing
   retry/timeout config and capturing a `mode: live` audit row for FR-041/FR-042.
3. **Ship the two cheap hardening wins before any internet-facing deployment:**
   security-headers middleware + ZAP baseline (GAP-12), and a login throttle (GAP-13);
   then add the one CI browser smoke (GAP-06) so UI regressions fail the pipeline.
