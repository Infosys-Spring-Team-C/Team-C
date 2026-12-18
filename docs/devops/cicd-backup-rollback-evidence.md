# CI/CD Pipeline & Backup/Restore/Rollback Evidence — SalesGenie AI (Team-C)

Prepared by: **DevOps** · Date: **2026-12-18** · Sources: `.github/workflows/ci.yml`, `docker-compose.yml`,
`docs/DEV-05_CICD_Pipeline_Report.pdf`, `docs/DEV-06_Backup_Restore_Rollback_Drill_Evidence.pdf`, plus live drills recorded below.

## 1. CI/CD pipeline (read verbatim from `.github/workflows/ci.yml`)

**Triggers:** `push` → `branches: [main]`; `pull_request` (all branches). Workflow name: `ci`.
All 3 jobs run on `runs-on: ubuntu-latest`, `actions/checkout@v4`, `actions/setup-python@v5` (Python `"3.11"`, `cache: pip`),
then `pip install -r requirements-dev.txt`.

| # | Job id → name | What it runs (verbatim) |
|---|---|---|
| 1 | `sqlite` → **SQLite suite and schema drift** | Schema-drift gate `python scripts/render_db_workspace.py --check`, then `python -m pytest -q` with env `JWT_SECRET=<CI dummy value>`, `AUTH_ENABLED: "true"`, `SALES_GENIE_AI_BACKEND: heuristic`, `SALES_GENIE_LLM_PROVIDER: mock` |
| 2 | `postgres` → **PostgreSQL 16 suite** | Service container `postgres:16-alpine` (`POSTGRES_USER: postgres`, `POSTGRES_DB: salesgenie_test`, `POSTGRES_PASSWORD: <CI dummy value>`, health-cmd `pg_isready -U postgres`, interval/timeout 5s, retries 10), then `python -m pytest -q` with the same env plus `TEST_DATABASE_URL: postgresql+psycopg://postgres:<CI dummy value>@127.0.0.1:5432/salesgenie_test` |
| 3 | `secrets` → **No committed credentials** | `git grep -nE '(gsk_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,})' -- ':!docs/qa/evidence' ':!.github'` — a match prints "A provider key is committed." and `exit 1` fails the job |

**Recent run statuses:** `gh run list --limit 5` was attempted on 2026-12-18; GitHub CLI is not authenticated on this machine
(`To get started with GitHub CLI, please run: gh auth login`). **Status to be checked on GitHub.**

> Reconciliation with DEV-05 PDF: that report describes 5 pipeline stages including a `docker/build-push-action` → `ghcr.io` image push
> and a `*/15 * * * *` scheduled health-alert workflow. Those are *planned/extended* stages — the file on `main` today contains **only
> the 3 jobs above**; no build-push or health-alert workflow exists in `.github/workflows/`. DEV-05 also records the suite sizes:
> SQLite **215 passed, 7 skipped**; PostgreSQL 16 suite **177 tests**.

## 2. Container pipeline (`docker-compose.yml`)

| Service | Build / run | Healthcheck (as written in compose) |
|---|---|---|
| `db` | `postgres:16-alpine`, `POSTGRES_USER: salesgenie`, `POSTGRES_DB: salesgenie`, volume `salesgenie_pgdata` | `pg_isready -U salesgenie -d salesgenie` — interval 5s, timeout 5s, retries 12 |
| `api` | build context `.`, command `alembic upgrade head && uvicorn main:app --host 0.0.0.0 --port 8000 --workers 4`, port `127.0.0.1:8000:8000`, `depends_on: db: condition: service_healthy` | python urllib GET `http://127.0.0.1:8000/api/v1/health` must return 200 — interval 30s, timeout 5s, start_period 30s, retries 3 |
| `frontend` | `frontend/Dockerfile`, port `127.0.0.1:8501:8501`, `depends_on: api: condition: service_healthy`, never receives DB credentials | none defined (gated by api health) |

**Build/run commands:** `docker compose up --build` (or `docker compose up -d --build`), `docker compose ps`,
`curl http://127.0.0.1:8000/api/v1/health`, UI at `http://127.0.0.1:8501`. Compose has **no pinned image tags** for `api`/`frontend`
(both are `build:` from the repo), which drives the git-based app rollback in §4.

**Live state — actual output of `docker ps --format "{{.Names}} {{.Status}}"` (executed 2026-12-18):**

```
team-c-api-1 Up 28 seconds (healthy)
team-c-frontend-1 Up 28 seconds (healthy)
team-c-db-1 Up 28 seconds (healthy)
```

## 3. Backup / restore / rollback evidence

### 3a. Distilled from the existing PDF reports

**DEV-06 (Backup, Restore & Rollback Drill Evidence, Day 47)** — two drills against the compose stack, DB `salesgenie` with the
8-table canonical schema (110 columns, 6 FKs, 31 indexes) + `alembic_version`, seeded via `python -m backend.cli seed-demo`:
- *Drill A (backup/restore):* `docker compose exec -T db pg_dump -U salesgenie -d salesgenie -Fc > backups/salesgenie_2026-12-17.dump`
  (+ `sha256sum`), simulated loss with `DROP SCHEMA public CASCADE; CREATE SCHEMA public;`, restored with
  `pg_restore -U salesgenie -d salesgenie --no-owner --clean --if-exists`, then schema-parity check + `curl /api/v1/health`.
- *Drill B (rollback):* `alembic downgrade -1`, redeploy previous image tag `sha-d4f7fd7`, verify `alembic current`, `docker compose ps`, health.
- *Results:* all checkpoints **PASS** — backup 1.8 s, failure sim 0.5 s, restore 2.4 s (all 8 tables/110 columns/6 FKs/31 indexes intact),
  container+schema rollback 18.5 s, post-drill pytest smoke 4.2 s (100% passed).
- *Targets:* RTO target **< 5 minutes**, observed **RTO < 30 seconds**; **RPO = 0** for snapshot-style `pg_dump -Fc`.

**DEV-05 (CI/CD Pipeline Report)** — quality gates: schema-drift + secret scan **ENFORCED**, SQLite suite **ENFORCED** (215 passed/7 skipped),
PostgreSQL 16 suite **ENFORCED** (177 tests), image build/push and `*/15` health polling described as **CONFIGURED** (see reconciliation note in §1).

### 3b. Live backup drill executed 2026-12-18 (this report)

DB user/db taken from `docker-compose.yml` (`POSTGRES_USER: salesgenie`, `POSTGRES_DB: salesgenie`); no secrets printed.
Local socket auth in the container is trust, so no password was needed.

```
$ docker exec team-c-db-1 pg_dump -U salesgenie salesgenie > C:\Users\ishar\AppData\Local\Temp\opencode\backup-20261218.sql
exit=0  size=865204            # NOTE: PowerShell '>' wrote UTF-16 (BOM 0xff) -> restore failed with
                               # "invalid byte sequence for encoding UTF8: 0xff"; reran byte-safe:
$ cmd /c "docker exec team-c-db-1 pg_dump -U salesgenie salesgenie > C:\Users\ishar\AppData\Local\Temp\opencode\backup-20261218.sql"
exit=0  size=431377  first4=2D 2D 0A 2D   # ASCII "--\n-", clean dump
$ head of dump:
--
-- PostgreSQL database dump
--
-- Dumped from database version 16.15
-- Dumped by pg_dump version 16.15
$ grep "^CREATE TABLE" dump → 9 statements: the 8 app tables + alembic_version (full list below)
CREATE TABLE public.alembic_version (   CREATE TABLE public.outreach_campaigns (
CREATE TABLE public.company_insights (  CREATE TABLE public.sales_analytics (
CREATE TABLE public.crm_sync_logs (     CREATE TABLE public.sales_interactions (
CREATE TABLE public.lead_scores (       CREATE TABLE public.users (
CREATE TABLE public.leads (
```

**Restore drill into a scratch database:**

```
$ docker exec team-c-db-1 psql -U salesgenie -d postgres -c "CREATE DATABASE scratch_restore"
CREATE DATABASE
$ docker cp backup-20261218.sql team-c-db-1:/tmp/backup-20261218.sql
$ docker exec team-c-db-1 psql -U salesgenie -d scratch_restore -v ON_ERROR_STOP=1 -f /tmp/backup-20261218.sql
ALTER TABLE   (… repeated, exit=0 — full restore completed with no errors)
$ docker exec team-c-db-1 psql -U salesgenie -d scratch_restore -c "SELECT count(*) FROM information_schema.tables WHERE table_schema='public';" -c "\dt"
 tables
--------
      9
List of relations: alembic_version, company_insights, crm_sync_logs, lead_scores, leads,
outreach_campaigns, sales_analytics, sales_interactions, users   (9 rows, owner salesgenie)
$ row-count parity vs source:
 scratch_restore: users=14  leads=58  alembic=1   |   salesgenie (source): users=14  leads=58
$ docker exec team-c-db-1 psql -U salesgenie -d postgres -c "DROP DATABASE scratch_restore"
DROP DATABASE
$ docker exec team-c-db-1 psql -U salesgenie -d postgres -c "SELECT datname FROM pg_database WHERE datname='scratch_restore';"
 (0 rows)                      # scratch dropped; container /tmp copy removed
```

**Drill result: PASS — dump 431,377 bytes, 9 tables restored, row counts identical to source, scratch DB dropped.**

## 4. Rollback procedures

**App rollback (git-based — compose has no pinned image tags):**
1. Identify the last known-good commit: `git log --oneline -5` (or the SHA in the PR that broke the release).
2. Revert the faulty change: `git revert <bad-sha>` (or `git checkout <good-sha> -- .` on a hotfix branch) and push to `main`.
3. Rebuild and redeploy the previous code: `docker compose up -d --build api frontend`.
4. Verify health: `docker compose ps` (all `(healthy)`), `curl -f http://127.0.0.1:8000/api/v1/health`, open `http://127.0.0.1:8501`.
5. Confirm migrations match the code: `docker compose exec api python -m alembic current` → expect `0001_canonical_schema (head)`.
6. Re-run the smoke suite (`python -m pytest -q`) and, if a bad migration shipped, `alembic downgrade -1` before redeploying (DEV-06 Drill B).

**DB rollback (restore from dump):**
1. Stop writers to avoid a torn restore: `docker compose stop api frontend`.
2. Take a safety dump of the current state first: `cmd /c "docker exec team-c-db-1 pg_dump -U salesgenie salesgenie > backups\pre-rollback.sql"`.
3. Restore the known-good dump: `docker cp backups/<good>.sql team-c-db-1:/tmp/restore.sql` then `docker exec team-c-db-1 psql -U salesgenie -d salesgenie -v ON_ERROR_STOP=1 -f /tmp/restore.sql` (or `pg_restore … --clean --if-exists` for `-Fc` archives).
4. Verify: table list + row counts match the dump manifest, and `docker compose exec api python scripts/render_db_workspace.py --check` passes.
5. Restart the stack: `docker compose up -d api frontend`; re-check `curl -f http://127.0.0.1:8000/api/v1/health`.
6. Re-run post-recovery smoke tests (`pytest tests/test_api_leads.py tests/test_api_auth.py`) as in DEV-06.

## 5. Sign-off

| | |
|---|---|
| Prepared by | DevOps — SalesGenie AI, Team-C |
| Date | 2026-12-18 |
| Evidence | `ci.yml` + `docker-compose.yml` as read this date; `docker ps` output above; live pg_dump/restore drill above; DEV-05/DEV-06 PDFs |
| Caveat | GitHub Actions run history not verifiable offline (gh CLI unauthenticated) — status to be checked on GitHub |
