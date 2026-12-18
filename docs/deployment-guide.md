# SalesGenie AI — Deployment Guide

Runbook for the Docker Compose stack: PostgreSQL 16 + FastAPI API + Streamlit UI. Every value
below is a **placeholder** — never paste real credentials into this file or any committed file.

## 1. Prerequisites

* Docker Desktop with the Compose plugin (stack verified on Docker 29.7.2), ports `8000` and
  `8501` free on `127.0.0.1`.
* The tracked `.env.example` — copy it to `.env`; the real `.env` is **never** committed.

## 2. Environment setup

```powershell
Copy-Item .env.example .env
# Edit .env: set POSTGRES_PASSWORD and JWT_SECRET (both REQUIRED, placeholders below).
python -c "import secrets; print(secrets.token_urlsafe(48))"   # paste into JWT_SECRET
```

## 3. Start the stack

```powershell
docker compose up -d --build
docker compose ps          # db, api, frontend should reach "healthy"
```

The `api` service waits for the database health check, runs `alembic upgrade head`, then starts
uvicorn with 4 workers.

## 4. Service URLs

| Service | URL | Purpose |
|---|---|---|
| API | <http://127.0.0.1:8000/api/v1> | REST endpoints; Swagger at `/docs` |
| Frontend | <http://127.0.0.1:8501> | Streamlit UI (user guide: [`user-guide.md`](user-guide.md)) |
| Database | `db:5432` (internal only) | PostgreSQL 16, database/user `salesgenie` |

## 5. Health verification

```bash
curl http://127.0.0.1:8000/api/v1/health     # API
curl http://127.0.0.1:8501/_stcore/health    # Streamlit (returns "ok")
docker compose ps                            # container health states
```

`GET /api/v1/health` fields:

| Field | Meaning |
|---|---|
| `status` | `ok` when the DB answers `SELECT 1`, otherwise `degraded` |
| `database` / `database_dialect` | `ok` or the failure class, plus `postgresql`/`sqlite` |
| `auth_enabled` / `registration_enabled` | Whether login and self-service sign-up are on |
| `ai_backend`, `ai_provider`, `ai_model` | Scoring engine and model actually in use |
| `ai_used_mock`, `ai_mode` | `true`/`offline-mock` means demo output, never a live model |
| `ai_note`, `ai_status` | Human-readable reason for mock/unavailable states |
| `version` | Application version string |

## 6. Common operations

```powershell
docker compose logs -f api            # tail API logs
docker compose restart api            # restart the API only (e.g. after a .env change)
docker compose up -d --build          # rebuild after git pull (images are cached)
docker compose down                   # stop the stack (data volume is kept)
```

## 7. Environment variables (as passed by `docker-compose.yml`)

| Variable (as read by Compose) | Placeholder | Required | Purpose |
|---|---|---|---|
| `POSTGRES_PASSWORD` | `<YOUR_DB_PASSWORD>` | **REQUIRED** | DB password; Compose refuses to start without it |
| `POSTGRES_DB` / `POSTGRES_USER` | `salesgenie` / `salesgenie` | fixed | Database and role created by the `db` service |
| `JWT_SECRET` | `<YOUR_LONG_RANDOM_SECRET>` | **REQUIRED** | Signs JWTs (≥ 32 chars random); Compose refuses without it |
| `DATABASE_URL` | derived from `POSTGRES_PASSWORD` | REQUIRED (derived) | Built by Compose for the API container |
| `AUTH_ENABLED` | `true` (fixed by Compose) | fixed | Authentication always on in the container |
| `AUTH_ALLOW_REGISTRATION` | `true` | optional | Self-service sign-up on the login screen |
| `SALES_GENIE_ENV` | `production` | optional | Runtime environment flag |
| `CORS_ORIGINS` | `http://localhost:8501,http://127.0.0.1:8501` | optional | Browser origins allowed to call the API |
| `INSTALL_AI_EXTRAS` | `false` | optional | Build arg: add optional OpenAI/Gemini/LangGraph SDKs |
| `SALES_GENIE_AI_BACKEND` | `external` | optional | `external` (default AI package) / `auto` / `heuristic` |
| `SALES_GENIE_LLM_PROVIDER` | `auto` | optional | `auto` / `groq` / `openai` / `gemini` / `mock` |
| `SALES_GENIE_LLM_MODEL` | `` (provider default) | optional | Overrides the default model name |
| `SALES_GENIE_LLM_TEMPERATURE` | `0.2` | optional | Sampling temperature |
| `SALES_GENIE_AI_TIMEOUT_SECONDS` | `20` | optional | AI request timeout |
| `SALES_GENIE_GROQ_API_KEY` | `<YOUR_GROQ_API_KEY>` | optional (secret) | Live Groq key → `GROQ_API_KEY` in the container |
| `GROQ_BASE_URL` | `https://api.groq.com/openai/v1` | optional | Groq OpenAI-compatible endpoint |
| `GOOGLE_API_KEY` / `OPENAI_API_KEY` | `<YOUR_...>` | optional (secrets) | Alternative live providers (unverified) |
| `OPENAI_BASE_URL` | `` | optional | Custom OpenAI-compatible base URL |
| `CRM_LIVE_ENABLED` | `false` | optional | Live CRM transport master switch (else simulator) |
| `SALESFORCE_INSTANCE_URL` | `https://<YOUR_SF_INSTANCE>.my.salesforce.com` | optional | Salesforce org URL (tokens rotate ~2 h) |
| `SALESFORCE_ACCESS_TOKEN` | `<YOUR_SF_ACCESS_TOKEN>` | optional (secret) | Salesforce session token |
| `SALESFORCE_API_VERSION` | `60.0` | optional | Salesforce REST API version |
| `HUBSPOT_ACCESS_TOKEN` | `<YOUR_HUBSPOT_TOKEN>` | optional (secret) | HubSpot private-app token |
| `HUBSPOT_BASE_URL` | `https://api.hubapi.com` | optional | HubSpot API base |
| `CRM_TIMEOUT_SECONDS` / `CRM_MAX_ATTEMPTS` / `CRM_BACKOFF_SECONDS` | `10` / `3` / `0.5` | optional | Retry/timeout policy (429/5xx only) |
| `EMAIL_DELIVERY_MODE` | `disabled` | optional | `disabled` / `file` / `smtp` e-mail transport |
| `SMTP_HOST` / `SMTP_PORT` | `<YOUR_SMTP_HOST>` / `587` | optional | Relay used only when mode is `smtp` |
| `SMTP_USERNAME` / `SMTP_PASSWORD` | `<YOUR_...>` | optional (secrets) | Relay credentials |
| `SMTP_FROM` / `SMTP_FROM_NAME` | `<YOUR_FROM_ADDRESS>` / `SalesGenie AI` | optional | Sender identity |
| `SMTP_USE_TLS` / `SMTP_USE_SSL` / `SMTP_TIMEOUT_SECONDS` | `true` / `false` / `15` | optional | Transport security and timeout |
| `EMAIL_OUTBOX_DIR` | `/app/email_outbox` | optional | `.eml` outbox when mode is `file` |
| `SALES_GENIE_BACKEND_BASE_URL` | `http://api:8000` | fixed | The UI container's only API target (it never gets DB/AI secrets) |
| `FRONTEND_BACKEND_TOKEN` | `` | optional | Static API token → `SALES_GENIE_BACKEND_TOKEN` for the UI |
| `FRONTEND_BACKEND_EMAIL` / `FRONTEND_BACKEND_PASSWORD` | `<YOUR_...>` / `<YOUR_...>` | optional (secret) | One-off UI login account → `SALES_GENIE_BACKEND_EMAIL`/`_PASSWORD` |

> Note: `docker-compose.yml` reads `SALES_GENIE_GROQ_API_KEY` from `.env` (not `GROQ_API_KEY`),
> which is the name `.env.example` documents as the plain provider key.

## 8. Secrets hygiene

`.gitignore` excludes `.env`, `.env.*` (keeping only `.env.example`). **Never commit** database
passwords, `JWT_SECRET`, AI provider keys, Salesforce/HubSpot tokens, SMTP credentials or the
frontend backend password — `.env.example` must keep placeholders only. CI enforces this with a
committed-credential scan.

## 9. Backup/restore, CI and rollback

* **Database backup & restore:** [`docs/devops/cicd-backup-rollback-evidence.md`](devops/cicd-backup-rollback-evidence.md).
* **CI pipeline:** [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) — SQLite suite +
  generated-schema drift check, PostgreSQL 16 suite against a service container, credential scan.
* **Rollback:** `git revert <bad-commit>` (or check out the last known-good commit), then
  `docker compose up -d --build` and re-run `curl http://127.0.0.1:8000/api/v1/health`.
