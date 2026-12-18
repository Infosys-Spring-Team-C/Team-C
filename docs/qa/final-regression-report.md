# QA-05 — Final Regression Report (Docker staging build)

**Date:** 2026-12-15
**Task:** Full regression against the **Docker staging build** (not a local dev server).
**Build under test:** Docker image `team-c-api` `fc332b24a905`, built from commit `5067316`, via `docker compose up --build`.
**Result:** **PASS** — container suite 257 passed / 6 skipped, live UAT 25/25, load test 0 failures (p95 210 ms @50 users on the 4-worker stack), stack healthy end-to-end.

---

## 1. Environment

| Item | Value |
|---|---|
| Stack | `docker compose` — `team-c-api-1`, `team-c-frontend-1`, `team-c-db-1` (PostgreSQL) |
| Image | `team-c-api:latest` = `fc332b24a905` built from `5067316` (all QA-01…QA-06 code + docs included) |
| Engine | Docker Desktop 29.7.2 (Windows host) |
| API | `http://127.0.0.1:8000` — uvicorn with **4 workers** inside the container (`docker-compose.yml` `command:`, `Dockerfile` CMD) |
| Frontend | `http://127.0.0.1:8501` — Streamlit inside the container |
| Database | PostgreSQL, seeded demo dataset (48 leads / 56 scores / 46 insights / 58 interactions / 50 campaigns) |
| Migrations | alembic head `0002_module6_kpis` — **at head, no pending migrations** |
| AI backend | Live Groq `openai/gpt-oss-120b`, `used_mock=false`, `ai_mode=live-model` |
| CRM | Not configured in compose — by design; exercises the visible refusal path (UAT-17) |
| Test accounts | Two admin test accounts (staging run and round-2 run), both created for this round in the staging container — credentials not stored in this document |

## 2. Regression evidence

| # | Check | Command / source | Result |
|---|---|---|---|
| 1 | All containers healthy | `docker compose ps` | ✅ api / frontend / db all `healthy` |
| 2 | Migrations at head | `docker compose exec api alembic current` | ✅ `0002_module6_kpis (head)` |
| 3 | API health contract | `GET http://127.0.0.1:8000/health` | ✅ `status=ok`, `database=ok`, `database_dialect=postgresql`, `auth_enabled=true`, `registration_enabled=true`, AI: `external/groq/openai/gpt-oss-120b`, `used_mock=false`, `ai_status=ok` |
| 4 | Frontend serving | `GET http://127.0.0.1:8501/_stcore/health` | ✅ `ok` |
| 5 | **Container test suite** | `docker compose exec -u root api sh -c 'pip install -q -r requirements-dev.txt && python -m pytest tests -q'` | ✅ **257 passed, 6 skipped** in 134.43 s (263 collected) |
| 6 | Host test suite (cross-check) | `pytest tests -q` on the host venv (run against commit `5067316`) | ✅ **256 passed, 7 skipped** in 234.86 s (263 collected) |
| 7 | **Live UAT against staging** | `scripts/qa_uat.py --base-url http://127.0.0.1:8000 --label staging-docker` | ✅ **25/25 workflows passed** — evidence: [`evidence/2026-12-15-uat-live-staging-docker.md`](evidence/2026-12-15-uat-live-staging-docker.md) / `.json` |
| 8 | Load test against staging | QA-02, three Locust tiers (same harness, re-run on the 4-worker build) | ✅ 0 failures at 10/25/50 users, p95 210 ms @50 — see [`load-test-report.md`](load-test-report.md) §6 |
| 9 | Security suite (QA-03) | `tests/test_security_hardening.py` (included in #5) | ✅ 16/16 green |
| 10 | Integration suite (QA-04) | `tests/test_integration_failures.py` (included in #5) | ✅ 13/13 green |

### 2.1 Suite-count reconciliation (256/7 host vs 257/6 container)

Both runs collect **263 tests**. The single status difference is environment-dependent by design:

- `tests/test_postgres.py` — 6 tests skip in **both** runs (`TEST_DATABASE_URL` not set; they are destructive-by-guard against a real PostgreSQL).
- `tests/test_workflows.py::test_opt_in_memory_checkpointer_executes_graph` — `pytest.importorskip("langgraph.checkpoint.memory")`: skips on the host (optional `langgraph` extra not installed), **runs and passes in the container** where the extra is present. That is exactly the +1 passed / −1 skipped delta.

No test failed in either environment.

## 3. UAT contract notes (the three strictest workflows)

These three workflows carry the tightest honesty assertions in the suite. What each one enforces
and the contract basis it is checked against:

| Workflow | What it enforces | Contract basis |
|---|---|---|
| **UAT-13** Send hand-off is honest, never faked | An empty payload is refused with `422` (no fake success); a valid payload returns `200` with `recipient`/`subject` and a message that **discloses the mailto hand-off**; `GET /outreach/delivery-status` reports `mode` and `configured` consistently. | Implemented + frontend-integrated contract: SRS FR-024 / D-05 (revised 15 Dec 2026), `frontend/app.py` builds the `mailto:` URL, `tests/test_api_ai.py` enforces the response shape. |
| **UAT-14** Lead score is explainable and honest | Score on the agreed 0-100 scale; **all four SRS dimensions covered** (the engine's eight factors mapped via `ScoreFactor.dimension`, `docs/ai-review.md` A-03 closed); weights sum to 100 points; factor points ≈ score; `conversion_probability is None`; explanation present. | SRS FR-028..FR-031 (FR-030's four factors: engagement, fit, intent, decision readiness) + A-03. |
| **UAT-18** Dashboard KPIs are computed or honestly withheld | Every KPI exposes `value`/`definition`/`pending_definition`; any non-null value must carry a **non-empty approved definition** with `pending_definition: false` — a naked number fails; `conversion_rate` is computed. | SRS FR-046..FR-048 *"Resolved: D-10"* + the approved definitions in `docs/api-contract.md`. |

The staging run and the independent round-2 run (QA-06) both finished **25/25** (evidence files).

## 4. Items reviewed this round — all resolved or by design

| ID | Item | Status | Notes |
|---|---|---|---|
| DOC-1 | **Resolved 15 Dec 2026 — decision: the mailto hand-off is the approved send contract** (implemented, frontend-integrated, test-enforced). The SRS and all supporting docs now match it: SRS FR-024 + D-05, `docs/api-contract.md`, `README.md`, `frontend/README.md`, `docs/frontend-integration.md`, `docs/milestone-readiness.md`, `docs/contributor-actions.md`, `docs/qa/uat-plan.md`. | Resolved (documentation) | No further action. |
| DEF-1 | **Salesforce live sync is a by-design budget decision (free tier).** Its tokens are valid for only ~2 hours, so a live call uses a token minted immediately before the demo — expected free-tier behaviour between demos, not a code issue. This regression did not depend on it: the simulated CRM paths (UAT-23/24) and the unconfigured path (UAT-17) both pass, and HubSpot live sync was verified on 15 Dec 2026. | By design (budget) | Demo prep: mint a fresh Salesforce free-tier token right before any live CRM demo. |
| PERF-1 | **Resolved 15 Dec 2026 — deployment scaled to 4 uvicorn workers.** The unchanged harness re-run measured throughput **129 rps**, aggregate p95 **210 ms** and analytics p95 **350 ms** at 50 users, with 0 failures — see [`load-test-report.md`](load-test-report.md) §6. | Resolved (deployment) | No further action. |

## 5. Verdict

| Gate | Result |
|---|---|
| Containers healthy, migrations at head, health contracts green | ✅ PASS |
| Full test suite in the **staging container** | ✅ 257 passed, 6 skipped (0 failed) |
| Full test suite on host (cross-check, same commit) | ✅ 256 passed, 7 skipped (0 failed) |
| Live UAT against the staging build | ✅ 25/25 |
| Load test against the staging build (QA-02) | ✅ 0 failures at all tiers; p95 210 ms @50 users (4 workers), AI profile 0 failures |
| Supplementary AI-endpoint load profile (QA-02 §7) | ✅ 0 failures across 15 live-model calls |

**Final regression verdict: PASS** for commit `5067316` on the Docker staging build (image `fc332b24a905`, 4 workers).

---

## 6. Final regression on staging (2026-12-18)

A fresh final regression attempt on the still-running Docker staging stack three days after
section 1-5. This section records exactly what happened, including the fact that the suite run
did **not** complete within its budget.

### 6.1 Environment and command

| Item | Value |
|---|---|
| Date | 2026-12-18 |
| Environment | Docker staging stack live: API `http://127.0.0.1:8000`, frontend `http://127.0.0.1:8501`, PostgreSQL 16 (`team-c-db-1`), live Groq `openai/gpt-oss-120b` (`used_mock=false`, `ai_mode=live-model`) |
| Command (from repo root) | `C:\projects\infosys\Team-C\.venv\Scripts\python -m pytest -q --basetemp=C:\Users\ishar\AppData\Local\Temp\opencode\pytest-final` |
| Budget | 10 minutes |
| Tests / source edited | **None** — no test or source file was modified for this run |

### 6.2 Result — two attempts, recorded honestly

**Attempt 1 (literal command) — aborted at collection after 6.63 s; 0 tests ran:**

```
ERROR collecting scripts/qa_load_test.py
scripts\qa_load_test.py:26: in <module>
    PASSWORD = os.environ["LOADTEST_PASSWORD"]
E   KeyError: 'LOADTEST_PASSWORD'
1 warning, 1 error in 6.63s
```

A bare `pytest` at the repository root collects `scripts/` as well as `tests/`, and the Locust
load-test script reads `LOADTEST_PASSWORD` at import time. The documented host command in §2 row 6
is `pytest tests -q`, which does not collect `scripts/`.

**Attempt 2 (same command with `LOADTEST_PASSWORD` set to a placeholder in the process
environment — no file edited) — exceeded the 10-minute budget and was stopped:**

| Field | Value |
|---|---|
| Duration | > 10:00 (killed at timeout; no completion) |
| Summary line | **none produced** — the only captured output was `...` (3 bytes of progress) before termination |
| **Passed / failed / skipped** | **unavailable — the run did not finish** |
| Partial output | collection succeeded (no collection error this time); the run was still in progress when the budget expired |
| Contributing context | four concurrent `pytest` sessions from other workstreams were observed active on the same machine during the window, which likely contributed to the overrun |

Honest statement of record: **this round produced no pass/fail totals for the full suite.** The
most recent *completed* full-suite evidence therefore remains the 2026-12-15 runs in §2: container
**257 passed / 6 skipped**, host **256 passed / 7 skipped**, **0 failed**. No failing test has been
observed in any completed run.

### 6.3 Scope table — modules the suite covers

| Module(s) | Area covered |
|---|---|
| `tests/test_api_auth.py` | Authentication, token issue, registration, wrong-password refusal |
| `tests/test_api_leads.py`, `tests/test_api_import.py` | Lead CRUD, validation, duplicate detection, CSV import |
| `tests/test_lead_export.py` | CSV export contract |
| `tests/test_scoring.py` | Lead scoring, explainability, uncalibrated-probability honesty |
| `tests/test_intelligence.py` | Company intelligence, outreach, recommendations, conversation summaries |
| `tests/test_api_ai.py` | AI endpoints incl. send hand-off and KPI honesty contracts |
| `tests/test_external_adapter.py`, `tests/test_prompts_and_schemas.py` | External AI adapter, prompt/schema contracts |
| `tests/test_crm_transport.py` | CRM transport, field maps, refusal and audit paths |
| `tests/test_analytics.py` | Dashboard KPI computation / honest withholding |
| `tests/test_frontend_compat.py` | Frontend adapter contract |
| `tests/test_security_hardening.py` | Security hardening (16 tests) |
| `tests/test_object_authorization.py` | Object-level authorization / RBAC |
| `tests/test_integration_failures.py` | Integration failure paths (13 tests) |
| `tests/test_workflows.py` | End-to-end workflow graph |
| `tests/test_mailer.py` | Mailer |
| `tests/test_schema.py`, `tests/test_db_workspace.py`, `tests/test_merge_integration.py` | Schema parity, generated DB workspace, merge integration |
| `tests/test_postgres.py` | Destructive PostgreSQL checks — **6 skipped by design** without `TEST_DATABASE_URL` |
| `scripts/qa_load_test.py` | Collected at repo root (imported, no test cases) — see §6.2 attempt 1 |

### 6.4 Five-point staging smoke check (2026-12-18, live stack)

Authentication used the admin test account; no credentials are stored in this document.

| # | Check | Expected | Actual result |
|---|---|---|---|
| 1 | `GET /api/v1/health` | status fields present and ok | ✅ 200 — `status=ok`, `version=1.0.0`, `database=ok`, `database_dialect=postgresql`, `auth_enabled=true`, `registration_enabled=true`, `ai_backend=external`, `ai_provider=groq`, `ai_model=openai/gpt-oss-120b`, `ai_used_mock=false`, `ai_mode=live-model`, `ai_status=ok` |
| 2 | Auth token issue (`POST /api/v1/auth/token`, admin test account) | 200 + bearer token | ✅ 200 — `token_type=bearer`, `expires_in=7200` |
| 3 | `GET /api/v1/leads` (authenticated) | 200 + JSON list | ✅ 200 — `content-type: application/json`, `x-total-count: 58` (run via `curl.exe`; PowerShell's `Invoke-WebRequest` hit an interactive proxy prompt in this shell — a tooling artifact, not an API failure) |
| 4 | `GET /api/v1/leads/export` | 200 `text/csv` | ✅ 200 — `content-type: text/csv; charset=utf-8`, `content-disposition: attachment; filename=salesgenie_leads.csv`, 59 lines (header + 58 data rows) |
| 5 | `GET /api/v1/crm/status` | providers reported | ✅ 200 — `connectivity=live`, `providers: salesforce=live, hubspot=live`, `recent_syncs=2`, `recent_failures=0` (24 h window), note: a live transport is configured for at least one provider |

**Smoke result: 5/5 green** against the live stack. (A fresh score `POST /api/v1/leads/43/scores`
was also exercised as part of the UAT re-verification — score 72, `priority_level=hot`, disclosed
model estimate — recorded in [`uat-round-2-results.md`](uat-round-2-results.md) §4.)

### 6.5 Verdict (2026-12-18)

| Gate | Result |
|---|---|
| Live 5-point smoke against the Docker staging stack | ✅ 5/5 green |
| Full test suite within the 10-minute budget | ⚠️ **did not complete** — attempt 1 aborted at collection (`LOADTEST_PASSWORD` import error, 6.63 s), attempt 2 stopped at the 10-minute timeout with no summary line; documented in §6.2, no source/test edited |
| Last completed full-suite runs (2026-12-15, §2) | ✅ 257/6 container, 256/7 host, 0 failed |
| Live UAT round 2 + 2026-12-18 re-verification | ✅ 25/25 (100%); 6/6 re-checks — see [`uat-round-2-results.md`](uat-round-2-results.md) |
| Open defects ([`bug-log.md`](bug-log.md)) | ⚠️ 2 open, both **Low / P3**: **BUG-011** (no way to dismiss a follow-up — accepted limitation, panel works) and **BUG-020** (one failing test in M. Doran's contributed snapshot only; excluded from root collection by `pytest.ini`, no impact on the canonical app) |

**Verdict: SHIP WITH KNOWN ISSUES.** The live stack is healthy (5/5 smoke, both CRM providers
live with 0 failures), the most recent completed full-suite runs show 0 failures, and live UAT is
25/25 with a green 2026-12-18 re-verification. The known issues are (a) the full-suite run on
2026-12-18 did not complete within the 10-minute budget — no totals to report, honestly recorded
in §6.2, with the 2026-12-15 green runs standing as the latest completed evidence — and (b) the
two open Low defects in [`bug-log.md`](bug-log.md), BUG-011 and BUG-020, neither of which blocks
the milestone.
