# BAC-02 — Performance & Load Testing: Latency Table (p95) & Index Review

**Date:** 16 December 2026 · **Scope:** SalesGenie AI staging API (`team-c-api`, FastAPI) · **Method:**
sequential single-client HTTP benchmark against the live staging stack using a throwaway Python
`urllib` script (temp harness, not committed to the repo). Authentication via the **admin test
account** using `POST /api/v1/auth/token`; bearer token held in memory only — no credentials,
tokens or user identifiers appear in this document.

---

## 1. Environment

| Item | Value |
|---|---|
| API | FastAPI, Docker container `team-c-api-1` (image `team-c-api`), healthy, Swagger at `/docs` |
| DB | **PostgreSQL 16** in Docker (`team-c-db-1`, `postgres:16-alpine`), separate volume |
| Frontend | Streamlit (`team-c-frontend-1`, `:8501`) — not under test |
| Data volume | **58 leads** (current staging set; full table scan of the list endpoint = 16–21 ms) |
| Harness | `urllib.request`, 3 warm-up calls + 40 measured calls per endpoint (12 for the heavy one), pre-obtained token, sequential, no concurrency |
| Collection point | From **inside** the API container over `127.0.0.1:8000`. The Docker Desktop host port-forward (`127.0.0.1:8000` → container) was dropping connections during the test window, so in-container measurement was used — it includes app + DB time and excludes Docker NAT overhead, which makes the numbers *conservative-friendly* (real client RTT adds ≤ a few ms). |

Percentiles use linear interpolation on the sorted sample (`p95 = sorted[t*0.95]`).

## 2. Latency table (p95 headline)

| Endpoint | n | avg ms | **p95 ms** | max ms |
|---|---:|---:|---:|---:|
| `GET /api/v1/leads?page_size=50` | 40 | 17.8 | **22.7** | 48.3 |
| `GET /api/v1/leads` (default page) | 40 | 17.8 | **27.5** | 29.5 |
| `GET /api/v1/leads/{lead_id}` | 40 | 9.9 | **12.2** | 14.3 |
| `GET /api/v1/leads/{lead_id}/insights` | 40 | 10.8 | **13.0** | 18.1 |
| `GET /api/v1/leads/{lead_id}/scores/latest`¹ | 40 | 12.4 | **16.8** | 21.1 |
| `GET /api/v1/crm/status` | 40 | 13.7 | **17.7** | 18.2 |
| `GET /api/v1/crm/sync-logs` | 40 | 11.0 | **13.3** | 14.3 |
| `GET /api/v1/follow-ups` | 40 | 16.3 | **17.6** | 18.6 |
| `GET /api/v1/analytics` (dashboard, heavier) | 40 | 40.2 | **43.2** | 70.0 |
| `GET /api/v1/recommendations/{lead_id}`² (heaviest) | 12 | 7 186.8 | **11 489.0** | 11 697.5 |

¹ Lead with a stored score (a lead without a score correctly returns 404 `score_not_found`).
² Min 1 387.7 ms — this endpoint performs a synchronous **external LLM call** in the request path.

All 10 endpoints returned HTTP 200 on every measured sample (no 5xx, no timeouts).

## 3. Findings

1. **Everything except recommendations is fast.** List/detail/status endpoints sit at **p95 12–28 ms**;
   the aggregate dashboard (`GET /api/v1/analytics`) is **p95 43 ms**. Only one endpoint exceeded 1 s:
   `GET /api/v1/recommendations/{id}` — **avg 7.2 s, p95 11.5 s** (synchronous LLM inference).
2. **SQL-aggregation sanity check:** the lead count was obtained by paging the API
   (`GET /api/v1/leads?page=…&page_size=200`) — **58 leads, 1 page, 16–21 ms total**. No
   count/filter endpoint felt slow at current volume; PostgreSQL (Docker) responds in single-digit ms
   for these queries.
3. **Latency scales linearly with rows, not with indexes, today** — at 58 leads no query plan matters
   yet. The real risks are structural (see §5): `compute_analytics()` loads **all** leads into Python
   (`select(Lead).all()`) and counts in-process, so dashboard cost grows O(N) in both DB transfer and
   API memory.
4. Occasional max spikes (48 ms on the paged list, 70 ms on analytics) are consistent with GC /
   scheduler jitter — p95 stays flat, so no evidence of lock contention or connection-pool exhaustion
   at this load level. Concurrency was **not** exercised (single sequential client); a true load test
   (e.g. 10–50 concurrent workers) remains open — see §6.

## 4. Existing indexes vs. recommended indexes

Current state was read from `backend/db.py` (models). **No model code or migrations were changed.**

Already covered (no action needed):

- `leads.company_name` — `index=True` plus composite `ix_leads_company_contact (company_name, contact_name)` ✅
- `lead_scores.lead_id` — FK `index=True` plus `ix_lead_scores_lead_created (lead_id, created_at)` ✅
- `crm_sync_logs` — `ix_crm_sync_provider_status (provider, status)`, `status`, `lead_id` indexed ✅
- `sales_interactions (lead_id, interaction_date)`, `outreach_campaigns (lead_id, status)` ✅

Recommended for a **future** migration (hot paths currently unindexed — do not apply in this task):

| # | Recommended index | Hot query path | Rationale |
|---|---|---|---|
| 1 | `ix_leads_created_at` on `leads (created_at DESC, id DESC)` | `GET /api/v1/leads` list + CSV export: `ORDER BY created_at DESC, id DESC` + `COUNT(*)` (`routers/leads.py`) | `TimestampMixin.created_at` is **not** indexed; the only composite (`ix_leads_stage_created`) is unusable for the unfiltered sort, so every list call is a full sort. |
| 2 | `ix_crm_sync_logs_created_at` on `crm_sync_logs (created_at)` | `/analytics` window counts: `WHERE crm_sync_logs.created_at >= since` (`routers/analytics.py:466-470`) | `created_at` comes from `TimestampMixin` with no index; sync logs are the highest-churn table — this becomes a sequential scan first to degrade. |
| 3 | Partial `ix_leads_converted_at` on `leads (converted_at) WHERE converted_at IS NOT NULL` | Sales-cycle KPI (`services/analytics.py:237`) | Narrow partial index; avoids scanning all leads for converted-only rows. |

## 5. Optimization next steps (concrete)

1. **Push aggregation into SQL** — rewrite `compute_analytics()` (`backend/services/analytics.py`)
   to use `COUNT(*)`, `GROUP BY lifecycle_stage` and `AVG(score)` over the latest-score CTE instead of
   `select(Lead).all()`. This removes the O(N) Python pass and is the single biggest scalability
   fix before the lead volume grows past a few thousand.
2. **Take the LLM out of the synchronous path** for `GET /api/v1/recommendations/{id}` — add an
   HTTP timeout + heuristic fallback, and cache results keyed by `(lead_id, model_version)`; or make
   it an async job with a fast 202 + poll. Today's **p95 11.5 s** will fail any user-facing SLO and
   occupies a worker slot per request.
3. **Ship indexes #1–#2 as a follow-up Alembic migration** (owner action; explicitly out of scope
   here), then re-run this benchmark and add a **concurrent** load pass (e.g. `ab`/`wrk` or a
   10-worker `ThreadPool` harness) to size the Uvicorn worker/pool configuration. Also restore the
   Docker host port-forward on `127.0.0.1:8000` so external clients can reach the API for load runs.

---

## 7. Implementation round — the fixes this report recommended

Sections 1–6 are the profiling run against staging, which held only **58
leads** and therefore could not exercise a query plan. This section ships the
three fixes §5 called for, then re-measures at the volume the task specifies
(**5,000+ leads**).

**Reproduce:** `.venv\Scripts\python.exe scripts\bac02_benchmark.py --leads 5000 --samples 40`
Raw output: [`evidence/2026-12-16-bac02-benchmark-5000-leads.md`](evidence/2026-12-16-bac02-benchmark-5000-leads.md)

### 7.1 Changes shipped

| # | Change | Where |
|---|---|---|
| 1 | Index `ix_leads_created_at (created_at, id)` — serves the unfiltered `ORDER BY created_at DESC, id DESC` on list **and** export | `backend/db.py`, migration `alembic/versions/0003_hot_path_indexes.py` |
| 2 | Index `ix_crm_sync_logs_created_at (created_at)` — the 24 h sync-health window | same |
| 3 | Partial index `ix_leads_converted_at (converted_at) WHERE converted_at IS NOT NULL` | same |
| 4 | `compute_analytics()` rewritten to `COUNT`/`GROUP BY`/`AVG` instead of `select(Lead).all()` | `backend/services/analytics.py` |
| 5 | CSV export batches its stream (was one `yield` per row) | `backend/routers/leads.py` |

`python scripts/render_db_workspace.py` was re-run so the generated
`init_schema.sql` / `er_diagram.html` stay in step with the ORM
(`tests/test_db_workspace.py` guards this). The migration was verified
`upgrade → downgrade → upgrade` on a scratch SQLite file.

### 7.2 Latency table at 5,000 leads (p95 headline)

In-process `TestClient` against the real app — app + SQL time, no network.
n = 40 measured samples after 5 warm-ups.

| Endpoint | n | avg ms | **p95 ms** | max ms |
|---|---:|---:|---:|---:|
| `GET /api/v1/leads?page=1&page_size=50` | 40 | 19.1 | **21.0** | 62.8 |
| `GET /api/v1/leads?page=1&page_size=500` | 40 | 49.0 | **92.8** | 93.1 |
| `GET /api/v1/leads/{lead_id}` | 40 | 13.3 | **15.5** | 23.2 |
| `GET /api/v1/analytics` (dashboard) | 40 | 215.3 | **262.0** | 265.5 |
| `GET /api/v1/follow-ups` | 40 | 30.5 | **33.2** | 75.1 |
| `GET /api/v1/crm/sync-logs` | 40 | 23.9 | **30.0** | 33.2 |
| `GET /api/v1/leads/export` (5,000-row CSV) | 40 | 289.8 | **325.5** | 337.4 |
| `GET /api/v1/health` (baseline) | 40 | 9.5 | **11.6** | 11.7 |

**Every endpoint stays under p95 100 ms except the dashboard (262 ms) and the
full 5,000-row CSV export (326 ms)** — both of which are proportional to rows
returned, not to a missing index.

The export was the worst finding of this round: it previously issued **one
`yield` per row**, so 5,000 rows meant 5,001 chunks and the per-chunk ASGI
overhead dominated the response (**p95 4,428 ms** measured before the fix, on
the identical data). Buffering to 64 KiB per chunk brought it to **326 ms —
13.6× faster** — with memory still bounded.

### 7.3 SQL aggregation vs. the legacy Python scan

Both implementations run over the same 5,000 seeded rows and return the same
`AnalyticsResponse`, so the ratio is apples-to-apples (the baseline in
`scripts/bac02_benchmark.py` is a verbatim copy of the pre-change function,
including the chart payload and follow-up panel).

| Strategy | avg ms | speed-up |
|---|---:|---:|
| Legacy Python scan (`select(Lead).all()`) | 641.1 | 1.0x |
| SQL aggregation (shipped) | 180.9 | **3.5x** |

**Parity: all 19 response fields match** the legacy implementation
(`generated_at` excluded) — the rewrite is verified, not assumed.

What stayed in Python, deliberately:

- **`annual_revenue` parsing** — free text (`"$50M-$100M"`) with no portable SQL
  equivalent. Now a **two-column projection over open leads only** instead of
  every column of every lead.
- **`scored_leads`** — chart payload that must be serialised regardless; now a
  column projection rather than ORM entities.

Everything else (counts, stage groups, score bands, the 14-day trend, averages,
response/sales-cycle means) is evaluated by the database.

### 7.4 Does the planner actually use the new indexes?

```
GET /api/v1/leads default sort:
  SCAN leads USING COVERING INDEX ix_leads_created_at      ← index #1 used ✅

converted-lead count:
  SEARCH leads USING COVERING INDEX ix_leads_stage_created (lifecycle_stage=?)

sales-cycle KPI (lifecycle_stage = 'converted' AND converted_at IS NOT NULL):
  SEARCH leads USING INDEX ix_leads_stage_created (lifecycle_stage=?)
```

**Honest finding:** index **#1 does its job** (the unfiltered sort now scans a
covering index instead of sorting 5,000 rows). Index **#3 is *not* chosen** for
the sales-cycle KPI — the planner prefers the pre-existing
`ix_leads_stage_created` because the query always carries the stage predicate.
#3 is therefore belt-and-braces (it would serve a `converted_at`-only scan and
stays narrow thanks to its `WHERE` clause), **not** the win §4 credited it with.
Index #2 (`crm_sync_logs.created_at`) is not exercised by the seeded volume in
this run and remains unverified by a plan.

### 7.5 Known limits of this round

- Measured on **SQLite**, in-process. PostgreSQL was not re-benchmarked; the
  SQL used is portable (`COUNT`/`GROUP BY`/`AVG`, and the day-bucket expression
  is written per dialect in `_day_key()`), but the numbers are SQLite numbers.
- Single sequential client — concurrency is still covered by QA-02's Locust
  run, not here.
- The dashboard's remaining 262 ms is dominated by serialising ~3,500
  `scored_leads` rows for the charts. That is response size, not query cost;
  paginating the chart payload is a separate, undiscussed backlog item.
- `ix_crm_sync_logs_created_at` (#2) has no plan evidence yet.

---
*Sections 1–6: method note — the profiling harness lived in the system temp
directory only; that run modified no repository code, models or migrations.
Section 7 **does** modify the repository: see `backend/db.py`,
`backend/services/analytics.py`, `backend/routers/leads.py`,
`alembic/versions/0003_hot_path_indexes.py` and `scripts/bac02_benchmark.py`,
and it was re-measured from committed code.*
