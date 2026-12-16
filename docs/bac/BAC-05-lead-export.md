# BAC-05 — Lead Export CSV (Test Report)

**Scope:** new `GET /api/v1/leads/export` endpoint (streamed CSV download) plus an **Export CSV** button on the Leads page of the Streamlit UI.
**Files changed:** `backend/routers/leads.py` (endpoint + column/cap constants), `frontend/app.py` (CSV helper + one `st.download_button`), this document. No other files touched, no container rebuild.
**Environment:** FastAPI (team-c-api container) at `http://127.0.0.1:8000`, Streamlit (team-c-frontend container) at `http://127.0.0.1:8501`.
**Auth:** same reader dependency as `GET /api/v1/leads` (`get_current_user`, any authenticated principal). Token obtained via `POST /api/v1/auth/token` (form). Credentials are deliberately not recorded here.
**Method note:** the running containers still serve pre-change code and a rebuild was out of scope for this task. Host-side port forwarding was also refusing connections during the run (same symptom BAC-04 documented), so verification used three layers instead of a plain host `curl`: (1) a live probe **inside** the API container against the deployed (old) code, (2) real HTTP requests against the **new** code served by uvicorn in-process with a temporary SQLite database, and (3) FastAPI `TestClient` assertions plus Streamlit `AppTest` for the UI. No repository data was read or written by the tests; all seed data lived in temp SQLite files.

## What was added

### Backend — `GET /api/v1/leads/export` (`backend/routers/leads.py:166-231`)

| Item | Value |
|------|-------|
| Method / path | `GET /api/v1/leads/export` (alias `GET /api/v1/leads/export/`, not in OpenAPI) |
| Query params | `query` (string, ≤200, case-insensitive match on company/contact/email/industry — same semantics as `GET /api/v1/leads`), `industry` (string, ≤160, exact case-insensitive match) |
| Auth / RBAC | `Depends(get_current_user)` — identical reader dependency to `GET /api/v1/leads`; no role gate (any authenticated user, including `viewer`). Missing/invalid token → 401 `not_authenticated` |
| Response | `200`, `Content-Type: text/csv; charset=utf-8`, `Content-Disposition: attachment; filename=salesgenie_leads.csv`, streamed via `StreamingResponse` (Python `csv` module, header emitted first, then one chunk per row) |
| Ordering | `created_at DESC, id DESC` (same as the list endpoint) |
| Cap | 50 000 rows (`_EXPORT_ROW_CAP`, `leads.py:59`) |
| Columns | `id, company_name, contact_name, email, phone, industry, lifecycle_stage, lead_source, website, company_size, annual_revenue, funding_stage, owner_id, created_at, updated_at` — all real `Lead` model fields (`backend/db.py:129-170`); no invented fields. The model has no separate `status`/`priority` column, so the status field exported is `lifecycle_stage` |
| Route order | Registered before `GET /{lead_id}` so `export` is never parsed as an integer lead ID |

### Frontend — Leads page (`frontend/app.py`)

- `leads_to_csv(rows)` helper (`frontend/app.py:844`): renders already-loaded directory rows to CSV text with the standard `csv` module (same quoting rules and same column names as the backend download, minus `owner_id`/timestamps which the list API does not return).
- One `st.download_button("Export CSV", …)` next to the "N of M prospects" caption (`frontend/app.py:940`), exporting **the rows currently shown** (i.e. after the search/industry/stage filters). `st.download_button` was chosen over a raw fetch because `frontend/api_compat.py` parses responses as JSON only (`_request` → `response.json()`), so it cannot consume a CSV body without changes to that file — which were out of scope. Client-side generation also keeps the button working while containers still run pre-change code.

## Verification

| # | Check | Method | Result |
|---|-------|--------|--------|
| T1 | Both edited files compile | `python -m py_compile` (repo `.venv`) | **PASS** (`PY_COMPILE OK`) |
| T2 | Endpoint happy path: 200 + CSV body | Real HTTP (requests) vs new code served in-process on temp SQLite | **PASS** — 200, `text/csv; charset=utf-8`, header row exact, 3 data rows |
| T3 | Auth: no token → 401 | Same run | **PASS** (401) |
| T4 | Filters `industry`, `query` | `TestClient` + HTTP runs | **PASS** — `?industry=fintech` → 2 rows, `?query=beta` → 1 row (of 3 seeded) |
| T5 | No route regression | `TestClient` | **PASS** — `GET /api/v1/leads` → 200, `GET /api/v1/leads/999999` → 404 |
| T6 | Deployed (old) code honestly probed | Live probe inside the API container | **EXPECTED 422** — `/export` falls through to `GET /{lead_id}` (`"loc":["path","lead_id"]`), confirming the container needs the lead agent's rebuild before the endpoint exists at `:8000`; no-token → 401 |
| T7 | UI renders Export CSV button | Streamlit `AppTest` running the real `frontend/app.py` against a live in-process backend | **PASS** — 0 script exceptions, "Export CSV" present in the rendered Leads page, count caption present |
| T8 | UI CSV helper output | Direct call to `leads_to_csv` | **PASS** — header + 1 row for 1 lead; comma in a company name correctly quoted (`"Acme, Inc"`) |

### Evidence (extracted from the runs; no credentials or addresses included)

T2/T3/T4/T5 — `TestClient` run:

```text
[auth] POST /api/v1/auth/token -> 200
[rbac] GET /export no token -> 401
[export] GET /api/v1/leads/export -> 200
[export] content-type: text/csv; charset=utf-8
[export] content-disposition: attachment; filename=salesgenie_leads.csv
[export] header: id,company_name,contact_name,email,phone,industry,lifecycle_stage,lead_source,website,company_size,annual_revenue,funding_stage,owner_id,created_at,updated_at
[export] data rows: 3
[export] industry=fintech -> 200, rows=2
[export] query=beta -> 200, rows=1
[regress] GET /leads -> 200; GET /leads/999999 -> 404
ALL BACKEND ASSERTIONS PASSED
```

T2/T3/T4 — real HTTP round-trip (socket-level, new code):

```text
[http] login POST /api/v1/auth/token -> 200
[http] GET /api/v1/leads/export -> 200
[http] content-type: text/csv; charset=utf-8
[http] content-disposition: attachment; filename=salesgenie_leads.csv
[http] header: id,company_name,contact_name,email,phone,industry,lifecycle_stage,...
[http] data rows: 3
[http] no-token GET -> 401
[http] GET ?industry=fintech -> 200, rows=2
HTTP VERIFICATION PASSED
```

T6 — live probe inside the running container (old code, as expected):

```text
token status: 200
export status: 422
body head: {"detail":"Request validation failed.","code":"validation_error",...,"loc":["path","lead_id"],...}
no-token status: 401
```

T7 — Streamlit `AppTest` (real `frontend/app.py`, live backend):

```text
[backend] listening on 127.0.0.1:8123, login -> 200
[apptest] exceptions: 0
[apptest] 'Export CSV' present: True
[csv] header: id,company_name,contact_name,email,phone,industry,lifecycle_stage,lead_source,website,company_size,annual_revenue,funding_stage
[csv] rows for 1 lead: 1
[csv] quoted comma survives: True
FRONTEND ASSERTIONS PASSED
```

## Known limits

- **Container rebuild required:** the endpoint only exists once the lead agent rebuilds/restarts the API container (T6 shows the old code answers 422 for the path today).
- **UI button exports the loaded page, not the endpoint:** the button serialises rows already in the Leads directory (the list API caps at `page_size=500`, default `api_compat` request uses 500), whereas the backend endpoint streams up to 50 000 rows. Wiring the button to the endpoint would require a raw-response variant in `frontend/api_compat.py` (out of scope for this task).
- **No `stage` filter on the endpoint:** only `query` and `industry` were mirrored; the UI's stage dropdown does not apply to a server-side export (it does apply to the button, since the button exports the filtered view).
- **Single-request cap:** exports are truncated silently at 50 000 rows; no pagination cursor is offered.
- **Not covered:** very large (≥10k row) performance timing and Excel/BOM-variant opens were not tested; the file is plain UTF-8 CSV with `\r\n` terminators (no BOM).
