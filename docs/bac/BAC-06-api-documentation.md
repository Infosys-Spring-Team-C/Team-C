# BAC-06 — API Documentation Proof

SalesGenie AI backend (FastAPI, `backend/`). This summary is generated from the
`@router` decorators in `backend/routers/*.py` and the OpenAPI schema served by the app.

## 1. Authentication flow (JWT)

- Obtain a token: `POST /api/v1/auth/token` (OAuth2 password flow, `application/x-www-form-urlencoded`,
  fields `username` = e-mail, `password`).
- Response: `{"access_token": "<jwt>", "expires_in": 7200}`.
- Send it on every other call: `Authorization: Bearer <jwt>` (HS256, `ACCESS_TOKEN_MINUTES`, default 120).
- Related: `POST /api/v1/auth/register` (self-service, role fixed to `rep`), `GET /api/v1/auth/me`.
- Roles: `rep` < `manager` < `admin`. Writes require `admin|manager|rep`; deletes and user
  management require `admin|manager`. Wrong role → `403 forbidden`.

## 2. Endpoint groups (from `backend/routers/*.py`)

| Group | Tag / prefix | Endpoints (main) |
|---|---|---|
| Auth & users/admin | `auth`, `/api/v1/auth` | `POST /token`, `POST /register`, `GET /me`, `GET|POST /users`, `PATCH /users/{user_id}` |
| Leads | `leads`, `/api/v1/leads` | `POST ""`, `GET ""` (paginated), `POST /duplicate-check`, `POST /import`, `GET|PATCH|DELETE /{lead_id}` |
| Scores / scoring | `scoring` | `POST|GET /api/v1/leads/{lead_id}/scores`, `GET .../scores/latest` (alias `POST|GET /api/v1/scoring/{lead_id}` hidden) |
| Intelligence | `intelligence` | `POST|GET /api/v1/leads/{lead_id}/insights` (aliases `/intelligence/...` hidden) |
| Outreach | `outreach` | `POST /api/v1/outreach/generate`, `POST|GET /api/v1/leads/{lead_id}/outreach-drafts`, `GET|PATCH /api/v1/outreach/campaigns/{campaign_id}`, `POST .../mark-sent`, `GET /api/v1/outreach/delivery-status`, `POST /api/v1/outreach/send` |
| Conversations | `conversations` | `POST /api/v1/conversations/summarize`, `POST|GET /api/v1/leads/{lead_id}/conversations`, `GET /api/v1/conversations/{interaction_id}` |
| Analytics | `analytics` | `GET /api/v1/analytics`, `POST /api/v1/analytics/snapshot`, `GET /api/v1/follow-ups`, `GET /api/v1/recommendations/{lead_id}`, `POST /api/v1/analytics/insights` (alias `GET /api/v1/dashboard/summary` hidden) |
| CRM (status/sync/sync-logs) | `analytics` | `GET /crm/providers`, `GET /crm/field-mappings`, `POST /crm/mappings/validate`, `POST /crm/sync/preview`, `POST /crm/sync`, `GET /crm/status`, `GET /crm/sync-logs`, `POST /crm/sync-logs/{log_id}/retry` (all under `/api/v1`) |
| System | app-level | `GET /api/v1/health` (+ hidden `/`, `/health`) |

~51 route decorators total; a handful of compatibility aliases are `include_in_schema=False`
and therefore invisible in Swagger.

## 3. Standard error shape

All errors (except FastAPI internals) use the envelope from `backend/errors.py`:

```json
{"detail": "human readable message", "code": "machine_code", "meta": null}
```

Common codes: `401 not_authenticated` / `invalid_credentials`, `403 forbidden`,
`404 lead_not_found|user_not_found|campaign_not_found|score_not_found|interaction_not_found|sync_log_not_found`,
`422 validation_error` (plus `invalid_provider`, `invalid_lead_ids`, `page_size_too_large`, …),
`502 ai_failed` / `crm_sync_failed`. Also seen: `400 auth_disabled`, `409 user_exists`,
`415 unsupported_file_type`, `501 crm_not_configured`, `503 ai_unavailable`.
Pydantic 422s add an `errors: [{loc, msg, type}]` list.

## 4. Pagination conventions

List endpoints return a JSON array (not a wrapped page object). `GET /api/v1/leads`
accepts `page` (≥1, default 1) and `page_size` (default `DEFAULT_PAGE_SIZE`=50,
max `MAX_PAGE_SIZE`=500; larger → `422 page_size_too_large`) and exposes response
headers `X-Total-Count`, `X-Page`, `X-Page-Size` (CORS `Access-Control-Expose-Headers`
includes them). Other lists are bounded (e.g. sync-logs cap at 250 rows).

## 5. Request/response examples (fake values only)

**Auth token**

```http
POST /api/v1/auth/token
Content-Type: application/x-www-form-urlencoded

username=user%40example.com&password=REDACTED_PASSWORD
```
```json
{"access_token": "eyJhbGciOiJIUzI1NiJ9.REDACTED", "expires_in": 7200}
```

**GET leads**

```http
GET /api/v1/leads?page=1&page_size=2
Authorization: Bearer <jwt>
```
```json
[{"id": 1, "full_name": "Jane Doe", "email": "jane@example.com",
  "company": "Acme Corp", "stage": "new", "score": 72}]
```
Response headers: `X-Total-Count: 128`, `X-Page: 1`, `X-Page-Size: 2`.

**POST crm/sync failure (live transport rejected every record)**

```http
POST /api/v1/crm/sync
Authorization: Bearer <jwt>

{"provider": "salesforce", "operation": "upsert", "lead_ids": [1, 2], "simulate": false}
```
```json
{"detail": "salesforce: The CRM transport rejected every record (...).",
 "code": "crm_sync_failed",
 "meta": {"provider": "salesforce", "operation": "upsert",
          "records": [{"lead_id": 1, "status": "failed", "error": "REDACTED", "http_status": 401, "attempts": 3}],
          "sync_log_ids": [42]}}
```
(With no connector configured the same endpoint answers `501 crm_not_configured`;
with `"simulate": true` it returns a `mode: "simulated"` success body and never calls a vendor.)

## 6. How to regenerate / verify

- Swagger UI: `GET http://127.0.0.1:8000/docs` (auth via **Authorize** button, OAuth2 password).
- OpenAPI JSON: `GET http://127.0.0.1:8000/openapi.json` (machine-verifiable; diff against this file).
- ReDoc: `GET http://127.0.0.1:8000/redoc` (enabled via `redoc_url` in `backend/api.py`).
- Run locally: `uvicorn main:app --reload` from the repo root (`main.py` re-exports `backend.api.app`).
- App metadata (title/version/description) comes from `Settings.app_name` / `Settings.version`
  in `backend/config.py` — no `backend/main.py` exists; the factory is `backend/api.py`.

See also: `docs/api-contract.md` (contract), `docs/qa/api-test-matrix.md` (endpoint test coverage).
