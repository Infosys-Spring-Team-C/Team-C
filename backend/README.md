# SalesGenie AI — Backend (`backend/`)

FastAPI service for the SalesGenie AI platform: lead management, AI scoring and
intelligence, outreach drafting, conversation summaries, analytics, and CRM
synchronisation (simulated by default, live only when explicitly configured).

## Purpose

- CRUD + CSV import for leads with duplicate detection and stage tracking.
- AI-assisted scoring, company insights, outreach drafts, conversation summaries
  and recommendations through a pluggable intelligence layer.
- Analytics/dashboard, follow-ups, recommendations, CRM field mappings, sync
  preview/sync/status/sync-logs with an audit trail.
- JWT authentication with roles (`admin`, `manager`, `rep`) and user administration.

## Package layout

| Path | Responsibility |
|---|---|
| `backend/api.py` | FastAPI app factory (`create_app`), middleware (CORS), error handlers, `/api/v1/health`, mounts all routers. `main.py` at repo root re-exports `app`. |
| `backend/config.py` | `Settings` dataclass — every value from env vars (optionally `.env`); validation in `__post_init__`. |
| `backend/routers/` | HTTP layer: `auth.py` (token/register/me/users), `leads.py`, `scoring.py`, `intelligence.py`, `outreach.py`, `conversations.py`, `analytics.py` (analytics + CRM endpoints), `_helpers.py` (shared 404 helper). |
| `backend/services/` | Business logic: `leads.py`, `csv_import.py`, `analytics.py`, `crm.py` (provider-neutral mapper + simulator), `crm_transport.py` (live Salesforce/HubSpot HTTP), `mailer.py`. |
| `backend/intelligence/` | Engine selection + implementations: `__init__.py` (`get_engine`, `describe_engine`), `external.py` (adapter around the `ai.*` package), `heuristic.py` (deterministic offline fallback), `contract.py` (engine interface). |
| `backend/db.py` | SQLAlchemy models (`User`, `Lead`, `CompanyInsight`, `OutreachCampaign`, `LeadScore`, `SalesInteraction`, `CRMSyncLog`, `SalesAnalytics`) and session handling. |
| `backend/schemas.py`, `security.py`, `deps.py`, `errors.py` | Pydantic request/response models; password hashing + JWT; principal/RBAC dependencies (`require_writer`, `require_manager`); `{"detail","code","meta"}` error envelope. |
| `backend/cli.py` | Utility CLI (seed/demo helpers). |

## Configuration

All values come from environment variables; copy `.env.example` (repo root) to `.env`
and replace placeholders — **never commit real secrets**. Key variables (defaults from `config.py`):

| Env var | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./salesgenie.db` | SQLAlchemy URL (Postgres in Docker). |
| `AUTH_ENABLED` | `true` | Master switch for JWT auth (dev-only escape hatch). |
| `JWT_SECRET` | *(empty)* | **Required** when auth is on; ≥16 chars, e.g. `CHANGE_ME_LONG_RANDOM_SECRET_AT_LEAST_32_CHARS`. |
| `JWT_ALGORITHM` / `ACCESS_TOKEN_MINUTES` | `HS256` / `120` | Token algorithm and lifetime. |
| `AUTH_ALLOW_REGISTRATION` | `true` | Public self-service signup (role `rep`). |
| `CORS_ORIGINS` | `http://localhost:8501,...` | Comma-separated allowed origins. |
| `SALES_GENIE_AI_BACKEND` | `external` | `external` \| `auto` \| `heuristic` — which engine family. |
| `SALES_GENIE_LLM_PROVIDER` | `auto` | `auto` \| `groq` \| `openai` \| `gemini` \| `mock`. |
| `SALES_GENIE_LLM_MODEL` | *(empty)* | Override model name. |
| `GROQ_API_KEY` / `OPENAI_API_KEY` / `GOOGLE_API_KEY` | *(empty)* | Provider credentials — placeholders only. |
| `CRM_LIVE_ENABLED` | `false` | Opt-in for live CRM writes. |
| `SALESFORCE_*` / `HUBSPOT_*` | *(empty)* | CRM instance URL, tokens, base URLs. |
| `EMAIL_DELIVERY_MODE` | `disabled` | `disabled` \| `smtp` \| `file`. |
| `SMTP_*` | *(empty)* | Relay settings when mode is `smtp`. |
| `DEFAULT_PAGE_SIZE` / `MAX_PAGE_SIZE` | `50` / `500` | Pagination bounds (`X-Total-Count` headers). |

## How the intelligence engine picks mock vs external provider

1. `SALES_GENIE_AI_BACKEND` selects the engine family:
   `external` (default) = adapter around the `ai.*` package, fails loudly if missing;
   `auto` = the `ai.*` package when importable, else the deterministic heuristic;
   `heuristic` = forced offline engine.
2. Inside the external engine, `SALES_GENIE_LLM_PROVIDER=auto` resolves the provider
   in order: **Groq** (`GROQ_API_KEY`) → **OpenAI** (`OPENAI_API_KEY`) → **Gemini**
   (`GOOGLE_API_KEY`) → the package's deterministic **mock** provider.
3. `GET /api/v1/health` reports `ai_provider`, `ai_model`, `ai_used_mock` and
   `ai_mode` (`live-model` / `offline-mock`) so demo output is never passed off as
   a live model call.

## CRM transport overview (simulated vs live)

- **Default: simulator.** `backend/services/crm.py` provides a provider-neutral
  payload mapper and a deterministic Salesforce/HubSpot simulator; sync rows are
  audited with `mode: "simulated"`. Safe for demos/tests — no vendor is contacted.
- **Live: opt-in.** `backend/services/crm_transport.py` performs real HTTP calls
  (stdlib `urllib`) only when `CRM_LIVE_ENABLED=true` **and** provider credentials
  are present; retries 429/5xx with exponential backoff, never logs tokens, and
  writes `mode: "live"` audit rows.
- **Not configured:** without the flag/credentials, `POST /api/v1/crm/sync` refuses
  with `501 crm_not_configured` and records a failed sync log (SRS D-06). A
  simulation is never reported as a live sync.

## Running

```bash
# from repo root
pip install -r requirements.txt
cp .env.example .env        # then set JWT_SECRET (and DB/AI vars as needed)
uvicorn main:app --reload   # http://127.0.0.1:8000
```
Docs: Swagger UI at `/docs`, OpenAPI at `/openapi.json`, ReDoc at `/redoc`.

## Further reading

- `docs/api-contract.md` — full request/response contract.
- `docs/bac/BAC-06-api-documentation.md` — API documentation summary & verification steps.
- `docs/bac/` — BAC deliverable proofs; `docs/qa/` — test evidence.
- `.env.example` (repo root) — every supported variable with placeholder values.
