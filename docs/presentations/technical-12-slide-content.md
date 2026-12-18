# SalesGenie AI — Technical Presentation Content (12 slides)

Source of truth: the `Team-C/` repository. Every number below was read from or measured
against a repo file, cited per slide. Figures I could not verify are marked `[VERIFY]`.
No credentials, tokens or personal addresses appear in this document.

Slide 1 — Title
Purpose: identifies the project, the team and the scope of this technical review.
Content:
- SalesGenie AI — AI Sales Assistant & Lead Intelligence Platform · Infosys Springboard, Team-C · six modules, four milestones on a 40-day schedule (12 Oct – 20 Nov 2026) (`docs/SRS.md` §2)
- Team credits:
  - Mohamed Isharak M — Project Lead and QA
  - M Doran — Backend
  - Mahek Shaba — Frontend
  - Mahidhar Reddy — AI/ML
  - Sai Sureka — Database/DevOps
- Deck scope: system architecture, backend and AI internals, CRM integration, security, and measured engineering results — each slide cites the repo file its claims come from.
Technical details: Runtime shape — FastAPI backend + Streamlit frontend + PostgreSQL 16 + Docker Compose, with a live Groq LLM path and live Salesforce/HubSpot CRM transports behind an opt-in flag (`docker-compose.yml`, `.env.example`).

Slide 2 — Problem Statement
Purpose: states the operational problems the platform was built to solve, straight from the SRS.
Content:
- Fragmented prospect data — contact and company details scattered across spreadsheets, with duplicates and inconsistent lifecycle stages (`docs/SRS.md` §3.1)
- Slow lead research — industry position, business needs and qualification signals assembled manually, per lead
- Time-consuming outreach — personalised writing at volume is repetitive and inconsistent in tone and quality
- Subjective prioritisation — without scoring, representatives guess which leads deserve attention first
- Lost conversation context — meeting and call notes rarely become structured action items or CRM records
- Limited visibility — management lacks a real-time view of conversion rate, pipeline value and follow-up obligations
Technical details: requirements baseline DOC-SRS v1.0 (22 Oct 2026, owner Mohamed Isharak M). Its Decision Register (D-01…D-14) later forced the honesty rules this implementation is judged by: D-05 (no server-side email send), D-06 (live CRM verification), D-10 (metrics must never be invented), D-13 (no fabricated model accuracy).

Slide 3 — Proposed Solution & Objectives
Purpose: what was delivered as one workspace and the measurable objectives it is judged against.
Content:
- One workspace, six modules: lead management (CRUD, lifecycle stages, CSV import/export), company intelligence, AI outreach, scoring + next-best-action recommendations, conversation intelligence, CRM sync + sales analytics (`docs/milestone-readiness.md`, README §1 status table)
- Objectives OBJ-1…OBJ-6 with targets from the SRS: ≥95% of test records manageable via UI/API; ≥85% scoring accuracy (metric undefined until D-13); milestone sign-off; ≥85% UAT satisfaction (D-12); <5 s analysis/outreach response (D-11) (`docs/SRS.md` §4)
- Honesty-first acceptance: undefined KPIs and uncalibrated probabilities return `null` with a written definition — never a made-up number (defects BUG-004, BUG-005, BUG-015 fixed and guarded by regression tests, `docs/qa/bug-log.md`)
Technical details: every "implemented" claim in README §1 is paired with the test module that proves it (e.g. import → `tests/test_api_import.py`, auth/RBAC → `tests/test_api_auth.py`, CRM → `tests/test_crm_transport.py`), so status and evidence travel together.

Slide 4 — System Architecture
Purpose: explains the end-to-end architecture using the repository's own architecture figure.
Content:
- Architecture figure located in the repo: `README.md` §2 "Architecture" (ASCII diagram, lines 51–70) — Streamlit UI (`frontend/`) → HTTP/JSON + Bearer JWT → FastAPI with three layers (`routers/` HTTP layer, `services/` domain logic, `intelligence/` AI port) → SQLAlchemy ORM → PostgreSQL 16 (8 tables); the AI side branches through the `IntelligenceEngine` protocol to `ExternalAIEngine` (the `ai.*` package, auto provider selection) or `HeuristicEngine` (offline fallback)
- Data-model diagram: `salesgenie-db-workspace/er_diagram.html` — generated from `backend/db.py` by `scripts/render_db_workspace.py`, so it cannot drift (guarded by `tests/test_db_workspace.py`); no other architecture image exists under `docs/` or `docs/presentations/`
- Design rules enforced in code: routers never import an LLM SDK or agent graph; the frontend holds no database access and no provider keys; generation and delivery are separate — nothing in this repository can send an email (README §2)
- Deployment topology: `docker-compose.yml` starts `db` (postgres:16-alpine), `api` (runs `alembic upgrade head`, then uvicorn with 4 workers) and `frontend` (Streamlit) with health-gated dependencies; ports bound to 127.0.0.1:8000 (API) and :8501 (UI)
Technical details: canonical schema = 8 tables (`users`, `leads`, `company_insights`, `outreach_campaigns`, `lead_scores`, `sales_interactions`, `crm_sync_logs`, `sales_analytics`); generated DDL vs Alembic migration compared object-by-object on PostgreSQL 16: identical 110 columns, 6 foreign keys, 31 indexes (`docs/qa/evidence/2026-10-26-schema-parity.txt`).

Slide 5 — Technology Stack
Purpose: the exact pinned versions in production and why each component is there.
Content:
- Backend: Python 3.10/3.11 · FastAPI 0.162.0 · Pydantic 2.14.1 · SQLAlchemy 2.0.55 · Alembic 1.20.1 · PyJWT 2.15.1 · uvicorn 0.54.0 — pinned in `requirements.txt` as the exact set of the recorded verification run
- AI layer: LangGraph 1.2.18 (optional — a sequential fallback in `ai/graph.py` produces identical validated output when it is absent) · `openai` SDK 3.39.0 (used for Groq's OpenAI-compatible endpoint) · `google-genai` 2.33.0 (optional) — `ai/requirements.txt`
- Frontend: Streamlit 1.65.0 + pandas 2.3.3 + requests 2.34.2 (`frontend/requirements.txt`) — a pure API client: no database, no AI keys
- Data & ops: PostgreSQL 16 (`postgres:16-alpine`) with Alembic migrations · Docker Compose (3 services, healthchecks) · GitHub Actions CI (3 jobs) · Locust 2.48.0 load harness (`requirements-dev.txt`)
Technical details: the CRM transport is deliberately stdlib-only (`urllib.request`) so the runtime image gains no dependency; optional provider SDKs are opt-in via the `INSTALL_AI_EXTRAS` build argument; test tooling pins pytest 9.1.1 and `httpx2` (fix for the Starlette deprecation warning, BUG-013).

Slide 6 — Backend Architecture
Purpose: the request path, the API surface and the error contract a client can rely on.
Content:
- Application factory `create_app()` in `backend/api.py` (root `main.py` re-exports `app`): CORS middleware exposing `X-Total-Count`/`X-Page`/`X-Page-Size`, global exception handlers, and `GET /api/v1/health` reporting database + AI state
- Router package `backend/routers/` = 9 Python files (7 routers + `__init__.py` + shared `_helpers.py`); the 7 APIRouter modules — auth, leads, intelligence, outreach, scoring, conversations, analytics — mount **53 `@router` operations**, verified by counting the decorators: auth 6 · leads 11 · intelligence 4 · outreach 9 · scoring 5 · conversations 4 · analytics 14; plus 3 app-level routes (`/api/v1/health`, `/health` alias, `/`)
- Layering: routers → services (`leads`, `csv_import`, `analytics`, `crm`, `crm_transport`, `mailer`) → `backend/intelligence` port; a router never imports an LLM SDK or an agent graph (README §2 rules)
- Pydantic validation on every request/response schema (`backend/schemas.py`) and one error envelope `{detail, code, meta}` from `backend/errors.py`, with a structured `errors[]` list on 422; global handlers turn `ApiError` and `RequestValidationError` into that envelope
- OpenAPI served at `/docs`, `/redoc`, `/openapi.json`; compatibility aliases are hidden from Swagger with `include_in_schema=False`, and a 46-request Postman collection mirrors the API (README §12)
Technical details: documented error codes (BAC-06): `401 not_authenticated/invalid_credentials`, `403 forbidden`, `404 *_not_found`, `422 validation_error|invalid_lead_ids|invalid_provider|page_size_too_large`, `501 crm_not_configured`, `502 ai_failed|crm_sync_failed`, `503 auth_disabled`; pagination contract: `page`/`page_size` default 50, max 500 (larger → `422 page_size_too_large`).

Slide 7 — AI Intelligence Architecture
Purpose: how intelligence is wired, validated, and kept honest end to end.
Content:
- Contract first: `backend/intelligence/contract.py` defines the `IntelligenceEngine` protocol (6 operations — analyze_lead, generate_outreach, summarize_conversation, recommend, score_lead, interpret_analytics) plus the Pydantic result models; two implementations exist — the adapter `backend/intelligence/external.py` (default) and the deterministic `backend/intelligence/heuristic.py` (offline fallback)
- LangGraph workflow: `ai/graph.py` builds a `StateGraph` — START → `dispatch` → conditional route over 7 operations (research; lead_intelligence → research → qualification; outreach; conversation; follow_up; sales_insights; conversion_probability) → `finalize` → END, with an execution trace in state and a sequential fallback (`_fallback_execute`) of the same semantics when LangGraph is not installed
- Providers (`ai/providers.py`): `GroqProvider` (live, OpenAI-compatible, JSON-mode, model `openai/gpt-oss-120b`), `OpenAIProvider`, `GeminiProvider` and a deterministic `MockLLMProvider`; `create_provider()` selects by configuration. Deployed configuration = Groq: health reports `ai_provider=groq`, `ai_mode=live-model`, `ai_used_mock=false`, proven by the gate `scripts/check_ai_integration.py` → **6/6 operations passed, every one `used_mock=False`** (`docs/qa/evidence/2026-11-30-ai-integration-gate-live-groq.txt`)
- Structured output discipline: every model answer is validated against Pydantic schemas (`ai/schemas.py`) and then re-validated against the backend's own contract; invalid output becomes `502 ai_failed` — never a silent fallback
- Centralised prompts (`ai/prompts/templates.py`): a `PROMPT_CATALOG` of task templates plus `SECURITY_RULES` and `--- DATA START/END ---` delimiters, so user text is injected as untrusted reference data (prompt-injection defence) and models are told never to invent facts
- Heuristic/rule-based fallback: `ai/scoring/rule_based.py` computes the explainable 8-factor score (mapped onto the 4 SRS dimensions Fit/Intent/Engagement/Decision readiness) and the mock provider keeps the demo runnable without keys; `SALES_GENIE_AI_BACKEND=external` fails loudly rather than degrading silently
- Live conversion estimate with SRS D-10 honesty: when `used_mock=false`, scoring asks the model for a 0–1 estimate (`ai/agents/conversion.py`) and stores it with an attributed note — "Model estimate by groq (openai/gpt-oss-120b) … a model judgment, not a calibrated statistic (SRS D-10)" (`backend/intelligence/external.py`); the heuristic path keeps `conversion_probability = NULL` with an uncalibrated band, and a failed estimate never fails the score
Technical details: AI timeout is settings-driven (`SALES_GENIE_AI_TIMEOUT_SECONDS`, default 20 s, `backend/config.py`); OpenAI and Gemini adapters exist in code but are unverified — no keys were used (README §8).

Slide 8 — CRM Integration & Data Flow
Purpose: the end-to-end data flow and an explicit implemented-vs-optional boundary.
Content:
- Lead lifecycle: 7 canonical stages in `backend/db.py` — `prospecting → discovery → qualified → proposal → negotiation → converted → lost` (terminal: `converted`/`lost`), with legacy UI aliases (`new`, `contacted`, `closed won`, …) mapped onto them
- CSV import (`POST /api/v1/leads/import`, `backend/services/csv_import.py`): header mapping, per-row validation (required `company_name`, field length limits, email shape), duplicate detection in two passes (in-file email/company+contact, then the existing-lead lookup), each row written inside its own SAVEPOINT so one bad row cannot abort the batch, and an `ImportReport` with `imported/invalid/duplicates/total_rows`, per-row `errors[]` (capped at 200) and `duplicate_rows[]`
- CSV export (`GET /api/v1/leads/export`): streamed `text/csv`, 15 real model columns (no invented fields), `query`/`industry` filters, 50,000-row cap, ordered like the list endpoint; the stream is batched into 64 KiB chunks (`docs/bac/BAC-05-lead-export.md`, `docs/bac/BAC-02-performance.md` §7.1)
- CRM synchronisation (`backend/services/crm_transport.py`): Salesforce and HubSpot live transports (stdlib HTTP, header-only credentials), **off by default** — a live call requires `CRM_LIVE_ENABLED=true` plus provider credentials, otherwise the provider-neutral deterministic simulator runs and every response states `mode: simulated | live`; bounded retry = 3 attempts, exponential backoff 0.5 s × 2ⁿ clamped 0–30 s, honours provider `Retry-After`, 10 s timeout, only 429/5xx are retryable (any other 4xx, including 401, fails fast); every attempt is audited to `crm_sync_logs` (provider, entity type, operation, status, external record id, attempt count — never the credential)
- End-to-end data flow: Streamlit → Bearer JWT → FastAPI router → service → (a) PostgreSQL via SQLAlchemy, (b) the intelligence port → Groq, (c) the CRM transport → Salesforce/HubSpot; `GET /api/v1/health` reports database, provider and `ai_used_mock` state so no demo output is misrepresented
- IMPLEMENTED (live, verified): Groq AI (6/6 gate, `used_mock=false`); live HubSpot sync — manual verification 15 Dec 2026 producing contact record `623612955375` with a `mode: live` audit row (commit `044e268`, `docs/qa/coverage-gap-list.md`); live Salesforce transport with connectivity reported by `GET /api/v1/crm/status`; sync audit log + retry endpoint
- OPTIONAL / INCOMPLETE (stated honestly): e-mail delivery modes `disabled | smtp | file` are configured but the shipped default is `disabled`, so `POST /api/v1/outreach/send` is a **mailto hand-off** that returns recipient/subject plus a disclosure (SRS D-05) and `GET /api/v1/outreach/delivery-status` reports the mode; Salesforce free-tier token rotation is an operator step — tokens last ~2 h, so a live Salesforce demo needs a freshly minted token (GAP-07, `docs/process/PRO-03-scope-decision.md`); OpenAI/Gemini adapters are code-complete but unverified; automated CRM tests use scripted fake transports by design
Technical details: documented residual gap G1 — in the live path a non-existent lead ID fails without writing a `crm_sync_logs` row although the 502 text implies it does (`docs/bac/BAC-04-integration-failure-handling.md`).

Slide 9 — Security & Reliability
Purpose: the security controls, the reliability mechanisms, and the honest status of the one critical finding.
Content:
- Authentication: OAuth2 password flow → JWT (PyJWT 2.15.1, HS256), claims `sub`/`role`/`iat`/`exp`, `ACCESS_TOKEN_MINUTES=120` (7200 s); invalid and expired tokens both answer with a uniform 401 (`backend/security.py`)
- Password storage: PBKDF2-HMAC-SHA256, **260,000 iterations**, 16-byte random salt, self-describing stored format `pbkdf2_sha256$260000$salt$digest`, constant-time comparison on verify, minimum 8 characters (standard library only — no extra dependency)
- RBAC: 4 roles `admin` / `manager` / `rep` / `viewer`; `require_roles()` dependency factory in `backend/deps.py` with `WRITE_ROLES` (admin, manager, rep), `ADMIN_ROLES` (admin, manager — deletes and user management) and `READ_ALL_ROLES` (admin, manager, viewer); self-registration is fixed to `rep` server-side; the old fail-open bypass now returns `503 auth_disabled` outside `development` (SEC-03 fixed)
- Input validation: Pydantic schemas on every body, bounded query parameters (`page_size ≤ 500`), 422 responses with a machine-readable `code` and structured `errors[]`
- Reliability: CRM retry/backoff/timeout as on slide 8; AI calls have a 20 s timeout with heuristic/mock fallback and a loud `502 ai_failed` on the strict path; Compose healthchecks (`pg_isready`, `/api/v1/health`) gate service startup; errors are surfaced honestly (`501 crm_not_configured`, `502 crm_sync_failed` with per-record `meta`)
- Known issue, now closed — IDOR / object-level authorization (**SEC-01**): the 16 Dec 2026 audit `docs/bac/BAC-03-security-hardening.md` ran 26 dynamic tests and recorded **15 PASS / 11 FAIL**, with SEC-01 rated CRITICAL (`owner_id` written on create but never enforced) and SEC-02 (sub-resources). Remediation: `backend/routers/_helpers.py` enforces `can_access_lead()` (cross-owner reads answer **404, not 403**, to prevent id enumeration), list queries are filtered by `lead_visibility_filter()`, sub-resources go through `require_lead_visible()`. Status — **committed (2ee1c54), deployed (API rebuilt 18 Dec 2026) and re-verified live**: cross-owner `GET` → 404, cross-owner score POST → 404, with regression tests `tests/test_object_authorization.py` (22 passed) and `tests/test_security_hardening.py`; the re-test is recorded in `docs/bac/BAC-03-security-hardening.md` §5.1
Technical details: remaining hardening backlog from `docs/bac/BAC-01-gap-audit.md`: no security headers or DAST pass yet (GAP-12), no login rate limiting (GAP-13), open self-registration is a low-severity note (SEC-04).

Slide 10 — Testing & Validation
Purpose: the actual test evidence behind every claim, including what does not exist.
Content:
- Suite executed for this deck (SQLite): `python -m pytest -v -p no:cacheprovider tests/ --basetemp=C:\Users\ishar\AppData\Local\Temp\opencode\pytest-slide10` → **280 passed, 7 skipped, 1 warning in 259.65 s (0:04:19)** — 18 Dec 2026, exact command and duration recorded verbatim; 0 failed. The 7 skips are 6 PostgreSQL-only tests (`TEST_DATABASE_URL` not set) + 1 opt-in LangGraph checkpointer test; the single warning is a deliberate short-HMAC-key test
- Suite composition (counted in the repo): 21 test modules (`tests/test_*.py`), 276 `def test_` functions → **287 tests collected** (parametrised cases included); `tests/conftest.py` pins a deterministic environment — test JWT secret, `AUTH_ENABLED=true`, heuristic engine + mock provider, and `CRM_LIVE_ENABLED=false` with blanked credentials so no test can ever reach a real Salesforce/HubSpot org
- The bare `python -m pytest -q` documented in README §9 used to fail before running anything: pytest's default `*_test.py` glob also collected `scripts/qa_load_test.py` (a Locust load harness, not a test) which raises `KeyError: LOADTEST_PASSWORD` at import — root-caused on 18 Dec 2026 and fixed by pinning `python_files = test_*.py` in `pytest.ini`; the bare command now collects **287 tests in 1.25 s with exit 0**. The separate 10-minute stall observed on full-suite runs is attributed to Locust's gevent monkey-patching at import time (mitigated by the same glob fix) `[VERIFY: confirm full bare run end-to-end after the pytest.ini fix]`
- What the suite covers: unit rules (scoring, revenue parsing, CSV validation, prompts/schemas), API integration through FastAPI's `TestClient` on every router (auth/RBAC, leads CRUD, import/export, AI endpoints, CRM failure and retry paths), security regression (object authorization + hardening), frontend adapter contract (`tests/test_frontend_compat.py`), schema and generated-artefact drift (`tests/test_schema.py`, `tests/test_db_workspace.py`)
- E2E — stating it exactly: **no Playwright tests exist in the repository** (no Playwright import anywhere in `tests/`, no `package.json`). Browser E2E is manual and out-of-tree — Playwright scripts (`scripts/fro_viewport_audit.js` and siblings) with captured evidence (`docs/qa/evidence/2026-12-08-browser-desktop.txt`, `-mobile.txt`, `-send.txt`, `2026-12-09-mobile/`, `2026-12-08-registration-browser.txt`); Streamlit `AppTest` runs live in `scripts/qa_conversations_render.py` (7 sections PASS) and in BAC-05 check T7 (0 script exceptions); API-level E2E is `scripts/qa_uat.py` → **25/25 workflows passed** (17 Nov 2026, repeated 15 Dec with fresh users, `docs/qa/uat-round-2-results.md`)
- Dual database: SQLite is the default run (conftest pins `DATABASE_URL` to a temp SQLite file); PostgreSQL 16 tests are gated on `TEST_DATABASE_URL` and refuse any database whose name lacks "test" (`tests/test_postgres.py`) — they are therefore **skipped in this SQLite-only run**; the last recorded PostgreSQL run is **177 passed, 0 skipped in 83.29 s**, covering migration up/down and dialect parity (`docs/qa/evidence/2026-11-06-pytest-postgres.txt`)
- CI gates: `.github/workflows/ci.yml` has exactly **3 jobs** — `sqlite` (suite + `render_db_workspace.py --check` schema-drift gate), `postgres` (suite against a `postgres:16-alpine` service container), `secrets` (git grep for `gsk_`/`sk-` provider keys). Documented as not yet executed on GitHub — no green badge is claimed (README §10.7)
- Evidence archive: `docs/qa/evidence/` holds **92 files** — pytest runs on both databases, live-Groq integration gates, UAT JSON/Markdown, browser checks, Locust CSVs, clean-install and docker-compose verification
Technical details: prior baselines for comparison — 182 collected on 17 Nov (`docs/qa/bug-log.md` BUG-019), 207 collected on 30 Nov (`docs/qa/milestone4-test-report.md`), 257 passed / 6 skipped in the container suite on 15 Dec (`docs/qa/final-regression-report.md`).

Slide 11 — Results & Key Achievements
Purpose: only measurable engineering outcomes, each with the file it comes from.
Content:
- Test suite (this deck, 18 Dec 2026): **280 passed / 7 skipped / 0 failed — 100% pass rate of executed tests, 287 collected across 21 modules in 259.65 s**; prior baselines: 257 passed / 6 skipped in the Docker container suite and 25/25 UAT workflows (`docs/qa/final-regression-report.md`)
- API surface: **53 REST operations across 7 router modules** (counted from `@router` decorators in `backend/routers/*.py`) + 3 app-level routes, documented by OpenAPI and a 46-request Postman collection (`docs/bac/BAC-06-api-documentation.md`, README §12)
- Latency at 5,000 leads (`docs/bac/BAC-02-performance.md` §7.2): leads list **p95 21.0 ms**, detail **15.5 ms**, health **11.6 ms**, analytics dashboard **262 ms**, full 5,000-row CSV export **326 ms** — the export was optimised from **4,428 ms → 326 ms (13.6×)** by 64 KiB chunking, and SQL aggregation is **3.5×** faster than the legacy Python scan (180.9 vs 641.1 ms) with 19/19 response fields at parity
- Load test (`docs/qa/load-test-report.md`, 15 Dec): **0 failures at 10 / 25 / 50 concurrent users**, no 5xx; hardened 4-worker stack **p95 210 ms at 50 users** against a 1,000 ms budget (5× margin) at **129.3 rps** (2.3× vs single worker); supplementary live-AI profile: 0 failures across 15 real Groq calls
- Bulk import with partial failures (`docs/bac/BAC-04-integration-failure-handling.md` T1): a 240-row CSV with ~10% malformed rows → **217 imported / 16 invalid / 7 duplicates**, exact row accounting (217+16+7 = 240), the final row also processed (batch never aborted), per-row errors capped at 200, all 217 rows cleaned up with HTTP 204 afterwards
- Live integrations: AI gate **6/6 operations with `used_mock=false`** on Groq `openai/gpt-oss-120b` (`docs/qa/evidence/2026-11-30-ai-integration-gate-live-groq.txt`); live HubSpot contact record **`623612955375`** written with a `mode: live` audit row (15 Dec 2026, commit `044e268`, `docs/qa/coverage-gap-list.md`); CRM failure paths live-verified with real HTTP codes — **502 `crm_sync_failed`** carrying `meta.records`, **422 `invalid_lead_ids`/`invalid_provider`**, **501 `crm_not_configured`** (`docs/bac/BAC-04`)
- Backup/rollback drill (`docs/devops/cicd-backup-rollback-evidence.md`): **RTO < 30 s against a < 5 min target, RPO = 0**; DEV-06 drills all PASS (backup 1.8 s → restore 2.4 s → rollback 18.5 s, 8 tables / 110 columns / 6 FKs / 31 indexes intact); an independent live drill on 18 Dec restored a **431,377-byte** `pg_dump` into a scratch database — **9 tables, row counts identical to source** (users 14, leads 58)
- Quality record: **20 defects logged → 18 closed, 2 open (both Low), 0 reopened** (`docs/qa/bug-log.md`); proof deliverables shipped: **6 backend proofs BAC-01…BAC-06**, **7 DevOps PDF reports DEV-01…DEV-07**, **8 process documents PRO-01…PRO-08**, plus a QA pack of 81 test cases with a traceability matrix (README §9)

Slide 12 — Conclusion & Future Scope
Purpose: the value delivered, the limitations we do not hide, and the realistic next steps.
Content:
- Value delivered: a credential-free-runnable AI sales workspace — 53-endpoint FastAPI service, live Groq intelligence with structured outputs, explainable scoring, dual-database schema parity, a containerised 3-service stack, and an evidence archive where every claim resolves to a file (92 evidence artifacts, 6 BAC + 7 DEV + 8 PRO proof documents)
- Known limitations, sourced from `docs/known-issues.md` (consolidated register) and `docs/bac/BAC-01-gap-audit.md`:
  - No calibrated conversion model (SRS D-09/D-10): `conversion_probability` stays `NULL` on the heuristic path and the live Groq estimate is labelled "a model judgment, not a calibrated statistic"; the ≥85% accuracy metric is undefined until a labelled dataset exists (D-13)
  - Recommendation endpoint latency: `GET /api/v1/recommendations/{id}` runs a synchronous LLM call in the request path — **p95 11.5 s** (`docs/bac/BAC-02-performance.md` §2)
  - Salesforce live sync needs an operator step: free-tier tokens last ~2 h, so a fresh token must be minted immediately before a live demo (GAP-07 / PRO-03); automated CRM tests use fake transports by design — HubSpot was verified manually, Salesforce live writes are demo-prepared, not automated
  - IDOR SEC-01: **closed** — owner-scoped access committed (2ee1c54), deployed and re-verified 404 on 18 Dec 2026 (BAC-03 §5.1); remaining security backlog is GAP-12/13 headers and rate limiting
  - CI workflow has never executed on GitHub (no observed green run), no browser test in CI (GAP-06), no security headers / login rate limit yet (GAP-12/13), follow-ups are read-only (BUG-011), SMTP delivery was only verified against a local sink (GAP-08)
- Future scope (from the prioritised plan in `docs/bac/BAC-01-gap-audit.md` §3 and `docs/bac/BAC-02-performance.md` §5/§7):
  1. Close the honesty gaps: agree a labelled test dataset and accuracy metric so the live-model conversion estimate can eventually be calibrated — until then keep the labelling
  2. Verify the CRM path end to end: one scripted live smoke per provider right after minting a fresh Salesforce token, capturing `mode: live` audit rows for FR-041/FR-042
  3. Ship the cheap hardening wins before any internet-facing deployment: security-headers middleware + ZAP baseline, login throttling, and one CI browser smoke test so UI regressions fail the pipeline
  4. Performance follow-through: move recommendations off the synchronous path (async job or cached), finish the index plan and re-run the benchmark with a concurrent load pass
Technical details: closing principle — the deck distinguishes implemented-and-tested from planned everywhere (README "Honesty statement"), which is why limitations above are listed with the same prominence as achievements.
