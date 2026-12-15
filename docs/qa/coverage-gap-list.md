# Coverage Gap List (QA-01)

**Date:** 15 December 2026
**Author:** Mohamed Isharak M - QA / Test Engineer
**Task:** Gap audit and planning - review the regression report and build the
"not covered" list.
**Inputs reviewed:**

- `docs/qa/regression-suite.md` (baseline commands and expected counts, 17 Nov 2026)
- `docs/qa/uat-results.md` and `docs/qa/evidence/*` (UAT round 1, 8 Dec 2026)
- the full test inventory: 20 files under `tests/`, `scripts/qa_uat.py` (25 live workflows),
  `scripts/check_ai_integration.py`, the contributor AI suite, and the manual browser helpers
- `README.md` known limitations and the SRS honesty rules (D-10 … D-13)

**Method:** every requirement area was mapped to the evidence that covers it. Anything without
evidence became a gap with an owner action. Status vocabulary:

- **CLOSED by QA-0x** - this audit found the gap and the matching QA task produced the proof;
- **OPEN** - real, still uncovered; mitigation and recommendation recorded;
- **BY-DESIGN** - deliberately not covered, with the reason;
- **NOTED** - documentation drift corrected by this document.

---

## 1. Gaps closed by this QA round

| ID | Area | What was not covered | Proof produced | Status |
|---|---|---|---|---|
| GAP-01 | Performance / load | No load test of any kind: no requests-per-second, latency or error-rate evidence at 10 / 25 / 50 concurrent users. | **QA-02** - Locust run (`scripts/qa_load_test.py`) with results in `docs/qa/load-test-report.md` | CLOSED by QA-02 |
| GAP-02 | Security negative matrix | `test_api_auth` covered wrong-password/expired/wrong-secret tokens and basic RBAC, but there was no sweep over *all* protected endpoints, no `alg=none` / claim-tampering probes, no viewer-vs-rep-vs-manager matrix per endpoint, no IDOR tests, no SQL-injection or upload path-traversal tests. | **QA-03** - `tests/test_security_hardening.py`, 16 tests (401 sweep of 24 endpoints, forged tokens, 403 matrix of 17 mutating endpoints, IDOR/mass-assignment, injection incl. "did the tables survive" assertions) | CLOSED by QA-03 |
| GAP-03 | Integration / failure handling | CRM failures were only covered at the single-record route level. Not covered: network-layer errors (DNS/refusal, timeout, HTTP 429 + `Retry-After`) wrapping, *bulk* sync with mixed outcomes (partial / all-fail / missing leads) and its per-record audit trail, AI failures at HTTP level (502 `ai_failed`, 503 `ai_unavailable`, recovery, no poisoned state), the `auto` -> heuristic fallback exercised through the API, and the import -> score -> CRM chain. | **QA-04** - `tests/test_integration_failures.py`, 13 tests | CLOSED by QA-04 |
| GAP-04 | Staging regression | The full suite and UAT had only ever run against the local dev process. The Docker stack was verified once by hand (evidence `2026-10-27-docker-compose-verification.txt`) but never used as a regression target. | **QA-05** - full suite + 25 UAT workflows + health/migration checks against the `docker compose` build, in `docs/qa/final-regression-report.md` | CLOSED by QA-05 |
| GAP-05 | UAT round 2, new users | Only round 1 existed (`uat-results.md`, 8 Dec), executed with pre-existing accounts. | **QA-06** - fresh registered users driven through login and the core workflows, in `docs/qa/uat-round-2-results.md` | CLOSED by QA-06 |

## 2. Gaps still open

| ID | Area | What is not covered | Current mitigation | Recommendation | Priority |
|---|---|---|---|---|---|
| GAP-06 | Browser-rendered UI regression | `pytest` never renders the Streamlit UI. The Playwright helpers (`error_hunt.js`, `register_check.js`, …) are manual and kept outside the deliverable tree. | Manual browser audits with evidence (`2026-12-08-browser-*.txt`): desktop 1280 + mobile 390, zero console errors, no horizontal overflow. | Add one CI browser smoke (login -> dashboard -> lead detail) so UI regressions fail the pipeline instead of a human's eyeballs. Chromium-only is an accepted limitation. | Medium |
| GAP-07 | Real CRM organisations | Every automated CRM test uses a scripted fake transport (by design - a unit suite must never write to a customer's CRM). | Live HubSpot sync was verified manually on 15 Dec 2026 (commit `044e268`, contact `623612955375`, `mode: live` audit row). **Salesforce runs on the free tier - a budget design decision**: its tokens are valid for only ~2 hours, so a live Salesforce call requires a token minted immediately beforehand; a `401 INVALID_SESSION_ID` between demos is the expected free-tier behaviour, not a defect. | Before a live Salesforce demo, mint a fresh free-tier token (~2-hour validity is the accepted budget trade-off) and re-run `POST /api/v1/crm/sync` once per provider as the live smoke; refresh the HubSpot token as needed. | By design (budget) - operator demo-prep |
| GAP-08 | Real SMTP delivery | No test delivers to a real external inbox. | `EMAIL_DELIVERY_MODE=file` plus a local SMTP sink were verified (evidence `2026-12-08-email-delivery.txt`); README documents the limitation. | Run one live send with real SMTP credentials before sign-off. | Medium (operator) |
| GAP-09 | Live model-provider output quality | `pytest` pins `SALES_GENIE_LLM_PROVIDER=mock` for determinism; no assertion exists on real Groq output. | Live Groq runs verified manually (evidence `2026-11-30-ai-integration-gate-live-groq.txt`); `scripts/check_ai_integration.py` gates all six operations. | BY-DESIGN for assertions (model output is non-deterministic); keep the manual gate in the release checklist. | BY-DESIGN |
| GAP-10 | PostgreSQL module inside pytest | `tests/test_postgres.py` (6 tests) is skipped: `conftest.py` pins `DATABASE_URL` to a SQLite temp file, so the module can never run under the default command. | Postgres is covered operationally by QA-05: the compose stack runs `alembic upgrade head` against PostgreSQL 16 and all 25 UAT workflows execute against it. | Either parameterise `conftest` behind a `SALES_GENIE_TEST_DB=postgres` flag or accept staging coverage and state it in `regression-suite.md`. | Low |
| GAP-11 | Tenant isolation (IDOR beyond the single workspace) | There is no tenant boundary to test: leads are workspace-shared by design (no tenant column in the schema). | `tests/test_security_hardening.py` documents and asserts the current model: authenticated members share reads; anonymous callers get 401; role escalation attempts get 403. | BY-DESIGN. If multi-tenancy is ever added, revisit `test_leads_are_workspace_shared_but_authentication_is_the_boundary` first. | BY-DESIGN |
| GAP-12 | Security headers / DAST / TLS | No `X-Content-Type-Options`, `X-Frame-Options` or CSP headers; no ZAP/DAST scan; TLS termination is not exercised (loopback HTTP only). | JSON responses only (`Content-Type: application/json` asserted in QA-03); CORS is configured explicitly. | Add a small security-headers middleware and one ZAP baseline scan after the demo. | Medium |
| GAP-13 | Rate limiting / brute-force protection | `POST /api/v1/auth/token` has no throttle or lockout. | Passwords are PBKDF2-HMAC-SHA256 (260k iterations); failed logins return a uniform 401. | Out of current SRS scope; recommend a per-IP throttle before production. | Low |
| GAP-14 | Accessibility (a11y) automation | No axe/lighthouse check in the pipeline. | Manual visual review only. | Add an axe scan to the browser smoke from GAP-06. | Low |
| GAP-15 | CSV import size cap | Field lengths are capped and every row is validated, but there is no maximum row count or file-size cap on `POST /api/v1/leads/import`. | Per-row validation, duplicate detection, non-UTF-8 and non-CSV rejection (12 import tests + QA-04 failure modes). | Add a row/byte cap (e.g. 5 000 rows / 5 MB) with a clear 413. | Low |
| GAP-16 | Dependency-down (chaos) behaviour | No test stops PostgreSQL while the API is running and asserts the health/degradation response. | `/health` and `/api/v1/health` wrap their checks in `try/except` and report `degraded`. | One staging check in the next round: `docker compose stop db` -> expect degraded health, restart -> expect recovery. | Low |
| GAP-17 | Multi-browser / device matrix | Chromium only (Playwright); no Firefox/WebKit or real-device run. | Desktop 1280 + mobile 390 emulation both audited; CSS-only responsive changes make cross-engine drift unlikely. | BY-DESIGN for this deliverable; note in the release report. | BY-DESIGN |

## 3. Documentation drift found during the audit

| ID | Finding | Action |
|---|---|---|
| GAP-18 | `docs/qa/regression-suite.md` still states "198 collected (191 passed + 7 skipped)" from 17 November 2026; the suite has grown since (QA-03/QA-04 alone add 29 tests). | This document records the current totals; the regression report of QA-05 re-states them against the staging build. `regression-suite.md` is kept as the historical baseline it is. |

## 4. Current automated coverage (after this QA round)

| Suite | File(s) | Tests (collected) |
|---|---|---|
| Auth / registration / RBAC | `tests/test_api_auth.py` | 17 |
| Leads CRUD + search | `tests/test_api_leads.py` | 19 |
| CSV import | `tests/test_api_import.py` | 12 |
| AI endpoints (insights, outreach, scoring honesty) | `tests/test_api_ai.py` | 40 |
| CRM transport + audit | `tests/test_crm_transport.py` | 18 |
| **Security hardening (QA-03, new)** | **`tests/test_security_hardening.py`** | **16** |
| **Integration / failure handling (QA-04, new)** | **`tests/test_integration_failures.py`** | **13** |
| Scoring, intelligence, external adapter, merge integration, workflows, analytics, frontend compat, schema, mailer, prompts, db workspace, postgres | remaining 12 `tests/*.py` | 128 |
| **Full-suite total (QA-03/QA-04 included)** | `tests/` | **263 collected - authoritative run: `docs/qa/final-regression-report.md`** |
| Live UAT (against a running API) | `scripts/qa_uat.py` | 25 workflows |
| Load (QA-02, new) | `scripts/qa_load_test.py` | 3 tiers x 45 s |

## 5. Verdict

- **5 gaps closed with hard evidence this round** (GAP-01 … GAP-05 - QA-02 through QA-06).
- **9 open gaps**, none of them blockers for the demo: one operator demo-prep item
  (GAP-07 - refresh the Salesforce free-tier token right before a live CRM call, its
  ~2-hour validity being an accepted budget decision); the rest are recommended hardening
  follow-ups with priorities.
- **3 by-design exclusions** (live-model assertions, tenant isolation, multi-browser)
  - each carries its reason so nobody re-opens them by accident.
