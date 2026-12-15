# SalesGenie AI — Milestone 4 Backend Report (Repository-Verified Update)

| Metadata | Details |
|---|---|
| Project | SalesGenie AI |
| Milestone | Milestone 4 — Module 6 Analytics and Full-System Integration |
| Scheduled execution window | November 11–20, 2026 (Days 31–40) |
| Author / role | M Doran, Backend Developer |
| Verification update | December 15, 2026 |
| Repository branch reviewed | `doran-bd` |

> This is an as-built repository report, updated after the Day 41 gap audit. The scheduled date range is project context; the repository does not provide evidence that every capability below was completed during those specific days. The December 15 hardening work must not be attributed to the November schedule.

## 1. Executive Summary

The backend provides prospect CRUD and CSV ingestion, deterministic local outreach and lead scoring, simulated CRM synchronization with audit logging, and SQL-backed sales analytics. The repository includes JWT role checks, soft deletion, bounded CSV processing, Alembic schema migrations, event-based response/sales-cycle metrics, and persisted analytics snapshots.

Salesforce and HubSpot requests are still simulated. No live CRM credentials or external sandbox validation are included. This checkout also does not contain conversation-summary APIs, Docker deployment assets, measured production latency benchmarks, UAT results, or evaluation sign-off evidence. Those items are not represented as completed here.

## 2. Verified Backend Deliverables

| Module | Implemented contracts | Persistence / behavior |
|---|---|---|
| Prospect Management | `POST/GET/PUT/DELETE /leads/`, `POST /leads/upload-csv` | Lead profile and score/outreach associations. Delete is a soft delete. CSV import is limited to 5 MiB and 10,000 rows and uses normalized duplicate detection. |
| CRM Sync | `POST /crm/sync/{lead_id}`, `GET /crm/logs/{lead_id}`, `GET /crm/status` | CRM payload mappings and paginated audit history. Current adapter returns `simulated`; it does not write to Salesforce or HubSpot. |
| Analytics | `GET /analytics/overview`, `/pipeline-value`, `/top-leads`, `/summary`; `POST /analytics/interactions/{lead_id}`; `POST /analytics/snapshots/refresh`; `GET /analytics/snapshots/latest` | SQL aggregation, timestamped response/closed-won events, and persisted `sales_analytics` snapshots. Routes are not versioned under `/api/v1`. |
| Supporting backend | Outreach and scoring routes; `/health` and `/ready` | Local deterministic AI service behavior; five-second request timeout; readiness query checks database availability. |

## 3. Analytics Contract and Data Model

`GET /analytics/summary` returns active lead count, conversion rate, estimated pipeline value, average response time in seconds, and average closed-won sales cycle in days. Time-based KPIs use `sales_interactions`: the average response time is from lead creation to each lead’s first `response_received` event; average sales cycle is from lead creation to the first `closed_won` event. Both values are `null` when no qualifying events exist.

Pipeline value is estimated as `revenue × conversion_probability` for scored, open leads. Revenue is a proxy because the lead model does not include a deal amount. `POST /analytics/snapshots/refresh` stores a point-in-time row in `sales_analytics`; `/snapshots/latest` returns the latest row.

| Table | Purpose |
|---|---|
| `leads` | Prospect data, lifecycle status, revenue proxy, and soft-delete timestamp |
| `lead_scores` | One current score card per lead, with a 0–100 score and 0–1 probability |
| `outreach_campaigns` | Generated draft content and follow-up strategy |
| `crm_sync_logs` | Provider-neutral payload, explicit outcome, diagnostics, and timestamp |
| `sales_interactions` | Time events used by response-time and sales-cycle calculations |
| `sales_analytics` | Persisted KPI snapshots |

## 4. Security, Validation, and Database Operations

Data routes require an HS256 bearer token with `sub`, `role`, and `exp`. Read access is granted to `viewer`, `sales_rep`, `manager`, or `admin`; writes are restricted to write roles, with CRM sync, lead deletion, and snapshot refresh limited to `manager` and `admin`. The application does not issue tokens.

Lead names are normalized and active company/contact pairs are unique. Lead stages and score/priority ranges have request validation and database constraints. CSV import validates its headers, encoding, file size, and row count. Lead deletion retains related CRM audit history. Alembic revisions define the legacy baseline and Day 41 schema changes. For an existing database, operators must verify the schema, stamp the baseline revision, and then upgrade; the upgrade stops if it finds invalid data or duplicate normalized identities.

## 5. Verification Results and Limits

The full local Pytest suite was run after the Day 41 fixes: **51 passed, 1 Starlette/httpx deprecation warning**. Tests use isolated SQLite databases and cover API behavior, role enforcement, validation, event-based KPI calculations, snapshots, soft deletion, duplicate handling, and CRM simulation.

No live PostgreSQL deployment, Salesforce/HubSpot sandbox call, production load test, p95 latency measurement, Docker deployment, full-system UAT, user-satisfaction survey, or Infosys sign-off was performed for this repository update. The migration chain was exercised against SQLite and emitted PostgreSQL offline SQL; it has not been applied to a live PostgreSQL instance.

## 6. Remaining Work

- Configure and test real Salesforce/HubSpot adapters, OAuth lifecycle, retries, and provider-specific error handling.
- Align route versioning and analytics response contracts with the Streamlit dashboard.
- Add PostgreSQL integration CI and rehearse migrations against a staging database.
- Implement conversation-summary persistence/API integration with the AI/ML and frontend teams.
- Collect deployment, load-test, UAT, and evaluation evidence before making production-readiness claims.
