# BAC-01 — Backend Gap Audit Report

## Document Details

| Field | Value |
|---|---|
| Project | SalesGenie AI |
| Task | BAC-01 — Day 41 Gap Audit and Planning |
| Repository | `Infosys-Spring-Team-C/Team-C` |
| Branch reviewed | `doran-bd,main` |
| Audit date | 2026-12-15 |
| Scope | Prospect Management, CRM Sync, Sales Analytics, authentication, persistence, and API validation |
| Audit boundary | Local working copy; GitHub remote was not fetched or modified |

## Executive Summary

This report highlights five high-impact findings that have been fixed in the local backend and have supporting code or regression-test evidence. The findings are numbered sequentially for this report. Status is shown as the last column in the issue table.

The full test suite passed **59 tests with 1 warning**. SQLite migrations passed upgrade and downgrade checks. Live CRM/AI provider calls, live PostgreSQL execution, and production performance benchmarks remain unverified and are listed separately.

## Closed Findings with Evidence

| Issue ID | Module | File / Endpoint | Finding | Fix and Evidence | Status |
|---|---|---|---|---|---|
| BAC-01-001 | Sales Analytics | `database/models.py`; `app/api/analytics.py` | Analytics persistence and time-based KPI support were missing. | Added `SalesInteraction` and `SalesAnalytics` models, summary and snapshot endpoints, and response/sales-cycle calculations. Tests: `tests/test_analytics.py::test_response_and_sales_cycle_metrics_are_persisted`, `test_overview_counts_lifecycle_and_conversion_rate`. | **Closed** |
| BAC-01-002 | API Security | `app/core/security.py`; protected API routers | Data routes needed consistent role checks, and JWT validation lacked issuer/audience binding. | Routes now apply role-based authorization. JWT validation requires `exp`, `sub`, `role`, configured `iss`, and `aud`. Tests: `tests/test_leads.py::test_jwt_rejects_untrusted_issuer`, `test_lead_routes_require_authentication_and_write_role`; `tests/test_crm.py::test_crm_log_and_status_reads_require_authentication`; `tests/test_analytics.py::test_analytics_requires_authentication`; `tests/test_intelligence.py::test_outreach_requires_authentication`. | **Closed** |
| BAC-01-003 | Prospect Management | `app/schemas/lead.py::LeadUpdate`; `app/api/leads.py::update_lead` | Explicit nulls and backward lifecycle updates could cause invalid records or transitions. | Required fields reject explicit nulls, empty updates are rejected, and lifecycle changes are checked. Tests: `tests/test_leads.py::test_update_rejects_null_and_backward_stage`, `test_update_lead`. | **Closed** |
| BAC-01-004 | Prospect Management / CSV | `app/api/leads.py::upload_leads_csv` | Large or malformed CSV imports needed bounded resource use and safer database insertion. | Enforced file/row/header limits, strict CSV parsing, duplicate protection, and bounded bulk-insert batches. Tests: `tests/test_leads.py::test_csv_upload_enforces_byte_limit`, `test_csv_upload_batches_insert_rows`, `test_csv_upload_and_deduplication`, `test_csv_upload_reports_malformed_quoting`. | **Closed** |
| BAC-01-005 | Lead Scoring | `app/api/scoring.py::score_lead` | Read-then-insert scoring could conflict when concurrent requests created a score for the same lead. | Replaced the read-then-insert path with PostgreSQL/SQLite `ON CONFLICT DO UPDATE`. Test: `tests/test_intelligence.py::test_scoring_upsert_and_read` confirms repeat scoring updates the existing row. A concurrent live PostgreSQL test remains unrun. | **Closed** |

## Verification Evidence

- **Test command:** `./.venv/bin/python -m pytest -q`
- **Run window:** 2026-12-15 20:28:23–20:28:25 IST (`Asia/Kolkata`)
- **Result:** **59 passed, 1 warning** in 1.00 second; exit code 0.
- **Warning:** Starlette deprecation notice regarding `httpx` with `starlette.testclient`; it did not fail the suite.
- **Migration check:** Alembic `upgrade head` and `downgrade base` passed on temporary SQLite. PostgreSQL offline migration SQL generation passed.

## Audit Boundary

“Closed” means the cited local implementation and evidence are present. It does not represent a live provider test, live PostgreSQL verification, deployment, or production performance sign-off. The working-copy changes are not committed or pushed by this report update.
