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
| CRM | Not configured in compose (no credentials passed) — by design, exercises the visible-501 path (UAT-17) |
| Test accounts | `uat.staging.admin@example.com` (staging run) and `uat.round2.admin@example.com` (round-2 run) — **local container DB only, delete after demo** |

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

## 4. Open items found during this round (not blocking)

| ID | Item | Severity | Notes |
|---|---|---|---|
| DOC-1 | **SRS FR-024 text drift** (SRS said `503` refusal; app does the mailto hand-off). **Resolved 15 Dec 2026 — decision: the mailto hand-off is the approved contract** (implemented, frontend-integrated, test-enforced). Updated to match: SRS FR-024 + D-05, `docs/api-contract.md`, `README.md`, `frontend/README.md`, `docs/frontend-integration.md`, `docs/milestone-readiness.md`, `docs/contributor-actions.md`, `docs/qa/uat-plan.md`. | Resolved (documentation) | No further action. |
| DEF-1 | **Salesforce live sync returns `401` between demos — by design, not a defect.** Salesforce runs on the **free tier (budget decision)**: its tokens are valid for only ~2 hours, so a live call requires a token minted immediately before the demo. This regression did not depend on it: the simulated CRM paths (UAT-23/24) and the unconfigured-501 path (UAT-17) both pass, and HubSpot live sync was verified on 15 Dec 2026. | By design (budget) | Demo prep: mint a fresh Salesforce free-tier token right before any live CRM demo. |
| PERF-1 | **Resolved 15 Dec 2026.** The baseline single-worker run measured `GET /api/v1/analytics` p95 = 1 100 ms at 50 users and a ~57 rps ceiling. Fixed by scaling the deployment to **4 uvicorn workers** (compose + Dockerfile); the **unchanged** harness re-run measured analytics p95 **350 ms**, aggregate p95 **210 ms**, throughput **129 rps**, 0 failures — see [`load-test-report.md`](load-test-report.md) §6. | Resolved (deployment) | No further action. |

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
