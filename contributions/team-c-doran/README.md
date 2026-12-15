# SalesGenie AI — Backend Service

FastAPI backend for SalesGenie AI, an AI-powered sales lead management and intelligence platform. The backend provides lead APIs, outreach and scoring services, CRM synchronization endpoints, and analytics APIs for the dashboard.

**Backend owner:** M. Doran

**Stack:** Python, FastAPI, Pydantic, SQLAlchemy, PostgreSQL

**API version:** 1.0.0

## Backend role in the project

The backend owns the API contracts, persistence models, validation, business-service boundaries, access checks, and dashboard data aggregation used by the SalesGenie frontend and AI/ML components.

Current backend capabilities include:

- Authenticated lead creation, retrieval, update, soft deletion, pagination, filtering, and bounded CSV ingestion with normalized duplicate detection.
- Local outreach draft generation and campaign history persistence.
- Lead score calculation and score-card persistence.
- CRM payload mapping, explicitly simulated sync outcomes, paginated audit logs, and sync status aggregation.
- Analytics for lifecycle counts, conversion rate, estimated pipeline value, top-scored leads, response-time/sales-cycle KPIs, and persisted snapshots.
- JWT role checks across data routes, soft-delete retention, database constraints, response compression, and request timing headers.

Some service implementations are local prototypes. Outreach generation and lead scoring use deterministic local logic. CRM synchronization simulates provider results and does not currently make live Salesforce or HubSpot API calls.

## Architecture

```text
main.py                     FastAPI app, middleware, health check, exception handlers
app/
  api/                      Route handlers for leads, outreach, scoring, CRM, analytics
  core/security.py          JWT verification and role authorization dependencies
  schemas/                  Pydantic request and response models
  services/                 Outreach/scoring logic and CRM mapping/simulator
  database.py               Environment loading, SQLAlchemy engine and session dependency
database/models.py           SQLAlchemy models
tests/                      API integration tests using SQLite
reports/                     Milestone work and deliverables reports
```

The application reads `DATABASE_URL` from the environment or `.env`. PostgreSQL is the configured production target. The automated API tests create an isolated SQLite database. SQLAlchemy models are defined in `database/models.py`; Alembic migrations are in `alembic/`.

## Local setup

### 1. Create a virtual environment and install dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
```

### 2. Configure the environment

Copy `.env.example` to `.env`, then set a valid database URL and a private JWT signing key. Generate a random key with:

```bash
python -c 'import secrets; print(secrets.token_urlsafe(48))'
```

Example configuration shape:

```dotenv
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:5432/DATABASE
JWT_SECRET_KEY=replace-with-the-generated-random-value
JWT_ISSUER=salesgenie-auth
JWT_AUDIENCE=salesgenie-api
AI_PROVIDER=local
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.5-flash
XAI_API_KEY=
XAI_MODEL=grok-4.6
```

The application rejects an unset, placeholder, or shorter-than-32-byte JWT secret and requires the configured issuer and audience when a protected endpoint is called. Keep the real `.env` file and signing key out of source control. A trusted authentication issuer must create tokens signed with HS256 and containing `sub`, `role`, `exp`, `iss`, and `aud` claims; this backend does not provide a login or token-issuing endpoint.

AI calls use the deterministic local fallback by default. Set `AI_PROVIDER=gemini` with `GEMINI_API_KEY`, or `AI_PROVIDER=grok` with `XAI_API_KEY`, to use a remote model. Model names are configurable with `GEMINI_MODEL` or `XAI_MODEL`. Remote calls have a five-second application deadline; the provider key must be kept out of source control. No live provider call is made while `AI_PROVIDER=local`.

For an empty database, apply the schema with `alembic upgrade head`. For a database created manually from the pre-Day-41 models, back it up, verify it matches revision `20261215_0001`, mark that baseline with `alembic stamp 20261215_0001`, then apply `alembic upgrade head`. The second migration checks for invalid status/score data and normalized duplicate lead identities before adding constraints. Do not stamp a database until its schema has been compared with the baseline migration.

### 3. Run the API

```bash
source .venv/bin/activate
uvicorn main:app --reload
```

The service listens at `http://127.0.0.1:8000` by default. Interactive API documentation is available at `/docs`; the alternate schema view is at `/redoc`.

## API endpoints

| Area | Method and route | Purpose |
|---|---|---|
| Health | `GET /health` | Liveness response |
| Health | `GET /ready` | Database readiness check |
| Leads | `POST /leads/` | Create a lead; requires `sales_rep`, `manager`, or `admin` |
| Leads | `GET /leads/?skip=0&limit=20` | List leads; optional `lead_status` and `industry` filters |
| Leads | `POST /leads/upload-csv` | Import CSV leads (5 MiB / 10,000 rows maximum); skip normalized duplicates |
| Leads | `GET /leads/{lead_id}` | Read one lead |
| Leads | `PUT /leads/{lead_id}` | Update lead fields; accepts only forward lifecycle transitions |
| Leads | `DELETE /leads/{lead_id}` | Soft-delete a lead; requires `admin` or `manager` |
| Outreach | `POST /intelligence/outreach` | Generate and persist an outreach draft; write role required |
| Outreach | `GET /intelligence/outreach/{lead_id}?skip=0&limit=20` | Retrieve a bounded campaign-history page |
| Scoring | `POST /intelligence/score/{lead_id}` | Calculate or update a lead score card; write role required |
| Scoring | `GET /intelligence/score/{lead_id}` | Retrieve the current score card |
| CRM | `POST /crm/sync/{lead_id}` | Map and simulate contact, activity, or deal-stage sync; requires `admin` or `manager` JWT role |
| CRM | `GET /crm/logs/{lead_id}?skip=0&limit=20` | Retrieve a bounded, authorized CRM sync-history page |
| CRM | `GET /crm/status` | Report simulated provider status and recent failure rate |
| Analytics | `GET /analytics/overview` | Lead totals, status breakdown, and conversion rate |
| Analytics | `GET /analytics/pipeline-value` | Estimated open pipeline value grouped by priority |
| Analytics | `GET /analytics/top-leads` | Up to ten leads ordered by score |
| Analytics | `GET /analytics/summary` | Conversion, estimated pipeline, average first-response time, and average closed-won cycle |
| Analytics | `POST /analytics/interactions/{lead_id}` | Record `response_received` or `closed_won` timestamps for time-based KPIs |
| Analytics | `POST /analytics/snapshots/refresh` | Persist a KPI snapshot; requires `admin` or `manager` |
| Analytics | `GET /analytics/snapshots/latest` | Retrieve the latest persisted KPI snapshot |

### CRM sync example

```http
POST /crm/sync/123
Authorization: Bearer <JWT>
Content-Type: application/json
```

```json
{
  "crm_provider": "salesforce",
  "action": "sync_contact"
}
```

Accepted providers are `salesforce` and `hubspot`. Accepted actions are `sync_contact`, `update_stage`, and `activity_log`. A `simulated` response indicates only that the local simulator accepted the operation; it does not confirm that an external CRM record was changed. Live provider adapters are not configured.

### Analytics event semantics

`POST /analytics/interactions/{lead_id}` accepts timezone-aware `occurred_at` values for `response_received` and `closed_won`. Average response time is measured from lead creation to each lead’s first recorded response. Average sales-cycle duration is measured from lead creation to each lead’s first recorded closed-won event. Metrics are `null` until at least one corresponding event exists. Estimated pipeline value uses `revenue × conversion_probability` for scored, open leads because no deal-amount field is stored.

The overview conversion-rate formula follows the project schedule: `(qualified leads + closed-stage leads) / active leads × 100`. In this API, `closed` is a funnel stage; the separate `closed_won` interaction is the outcome event used for sales-cycle duration. The overview follows the scheduled formula and does not distinguish closed-won from closed-lost.

## Data models

| Table | Purpose |
|---|---|
| `leads` | Lead company/contact profile and lifecycle stage |
| `outreach_campaigns` | Generated outreach drafts and follow-up strategy |
| `lead_scores` | Current score, conversion probability, priority, and scoring factors |
| `crm_sync_logs` | CRM provider/action, mapped payload, status, error, and timestamp; retained when a lead is soft-deleted |
| `sales_interactions` | Timestamped response and closed-won events used for time-based KPIs |
| `sales_analytics` | Immutable point-in-time KPI snapshots |

The database models use foreign keys from outreach campaigns, lead scores, CRM sync logs, and sales interactions to `leads.lead_id`. Leads are soft-deleted so audit history remains available. The score model enforces one current score row per lead; normalized active company/contact identities are unique.

## Security and performance behavior

- Data routes accept HS256 bearer JWTs containing `sub`, `role`, and `exp` claims. Read access permits `viewer`, `sales_rep`, `manager`, and `admin`; writes permit `sales_rep`, `manager`, and `admin` unless a route is restricted further.
- CRM sync, lead soft deletion, and snapshot refresh permit only `admin` and `manager`.
- CORS allows the Streamlit dashboard at `http://localhost:8501` and local development origins.
- GZip compression is enabled for responses of at least 500 bytes.
- API responses include `X-Process-Time`; the header is exposed to browser clients through CORS.
- Outreach generation and scoring service calls have a five-second wait deadline. A timeout returns `504 Gateway Timeout`.
- Integrity conflicts return `409`; database availability errors are logged and return a generic `503`; request validation errors return `422`.

## Testing

Run the full test suite from the project root:

```bash
source .venv/bin/activate
python -m pytest -q
```

Run only a specific API area:

```bash
python -m pytest -q tests/test_leads.py
python -m pytest -q tests/test_intelligence.py
python -m pytest -q tests/test_crm.py
python -m pytest -q tests/test_analytics.py
```

Latest full-suite result after Day 41 hardening (December 15, 2026):

```text
51 passed, 1 warning in 0.99s
```

Coverage includes lead CRUD and CSV import, outreach and scoring, CRM mapping and audit logging, analytics calculations, selected RBAC rules, GZip/process-time headers, and timeout responses. The timeout tests use a shortened test deadline and slow async stubs; they verify the timeout response path rather than measuring the production five-second SLA.

The tests use SQLite and FastAPI dependency overrides, so they do not require a running PostgreSQL server or live CRM credentials. CRM tests cover the simulated adapter and do not validate external Salesforce or HubSpot API behavior. No PostgreSQL, live Grok/Gemini, full-system UAT, or deployment test result is represented by this suite.

## Project reports

- [Milestone 1 report](reports/Milestone%201%20report.md)
- [Milestone 2 report](reports/Milestone%202%20report.md)
- [Milestone 3 report](reports/Milestone%203%20report.md)
- [Milestone 4 report](reports/Milestone%204%20report.md)

## Known backend follow-up

- Implement provider-specific Salesforce and HubSpot adapters, OAuth credential lifecycle, retries, and external sandbox integration tests.
- Define and implement conversation-summary persistence and APIs with the AI/ML and frontend teams.
- Decide whether local deterministic outreach and scoring services will be replaced by production AI/ML providers.
- Add PostgreSQL CI coverage, production database migration rehearsal, and measured load/latency baselines.
