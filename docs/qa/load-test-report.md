# QA-02 — Load Test Report

**Date:** 2026-12-15
**Task:** Run a load test at 10 / 25 / 50 concurrent users (Locust) and report the results.
**Target:** Docker Compose staging build on `http://127.0.0.1:8000` (API) — *not* a local dev server.
**Result:** **PASS** — 0 failures at every tier, no 5xx, p95 930 ms at 50 users (< 1000 ms budget).

---

## 1. Environment

| Item | Value |
|---|---|
| Build under test | Docker image `team-c-api` built from commit `71bfe7b` (staging stack: api + frontend + Postgres) |
| Engine | Docker Desktop 29.7.2 (Windows host) |
| API server | `uvicorn main:app` — **single worker**, port 8000 (see `Dockerfile` CMD) |
| Database | PostgreSQL (compose service `db`), seeded demo dataset: 48 leads / 56 scores / 46 insights / 58 interactions / 50 campaigns |
| AI backend | Live Groq (`openai/gpt-oss-120b`, `used_mock=false`) — not exercised by this read-only profile |
| Load tool | Locust 2.48.0, harness `scripts/qa_load_test.py` |
| Credentials | `LOADTEST_EMAIL` / `LOADTEST_PASSWORD` env vars → staging admin `uat.staging.admin@example.com` (local-container account, delete after demo) |

## 2. Methodology

- **Profile:** authenticated **read-only** mix — a load test must not mutate the demo dataset. Each virtual user logs in once (OAuth2 password flow, counted as its own request type), warms up with a lead listing, then loops a weighted task mix with `between(0.1, 0.5)` s think time:

  | Weight | Endpoint |
  |---:|---|
  | 5 | `GET /api/v1/leads` (page of 50) |
  | 4 | `GET /api/v1/leads?query=a` (search) |
  | 3 | `GET /api/v1/analytics` (KPI aggregate) |
  | 2 | `GET /api/v1/follow-ups` |
  | 2 | `GET /api/v1/crm/status` |
  | 2 | `GET /api/v1/crm/sync-logs` |
  | 2 | `GET /api/v1/leads/{id}` + `GET /api/v1/leads/{id}/scores` |
  | 1 | `GET /health` |

- **Tiers:** 10, 25 and 50 concurrent users; spawn rate 5 users/s; **45 s** steady-state per tier; 3 s pause between tiers (cold start per tier).
- **Acceptance criteria (agreed for this round):**
  1. **0 failed requests** at every tier,
  2. **no 5xx** responses,
  3. **p95 < 1000 ms** at 50 concurrent users.

## 3. Results

### 3.1 Aggregate per tier

| Users | Requests | Failures | Req/s | Avg ms | p50 | p95 | p99 | Max |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 1 369 | **0** | 32.0 | 34 | 26 | **85** | 160 | 288 |
| 25 | 2 433 | **0** | 55.4 | 161 | 140 | **350** | 490 | 735 |
| 50 | 2 504 | **0** | 57.0 | 521 | 520 | **930** | 1 200 | 1 841 |

Failure CSVs (`loadtest-{10,25,50}u-failures.csv` in `docs/qa/evidence/`) contain **only the header row** — zero failures, hence zero non-2xx responses, at all three tiers.

### 3.2 Per endpoint — 10 users

| Endpoint | Req | Fail | Avg ms | p95 | Max |
|---|---:|---:|---:|---:|---:|
| `GET /api/v1/analytics` | 187 | 0 | 64 | 110 | 173 |
| `GET /api/v1/leads` | 278 | 0 | 29 | 56 | 179 |
| `GET /api/v1/leads?query=a` | 245 | 0 | 33 | 64 | 131 |
| `GET /api/v1/leads/{id}` | 111 | 0 | 22 | 56 | 79 |
| `GET /api/v1/leads/{id}/scores` | 111 | 0 | 24 | 41 | 60 |
| `GET /api/v1/follow-ups` | 108 | 0 | 32 | 58 | 119 |
| `GET /api/v1/crm/status` | 122 | 0 | 24 | 51 | 148 |
| `GET /api/v1/crm/sync-logs` | 140 | 0 | 22 | 48 | 121 |
| `GET /health` | 47 | 0 | 16 | 35 | 43 |
| `POST /api/v1/auth/token` (login) | 10 | 0 | 192 | 287 | 288 |

### 3.3 Per endpoint — 25 users

| Endpoint | Req | Fail | Avg ms | p95 | Max |
|---|---:|---:|---:|---:|---:|
| `GET /api/v1/analytics` | 314 | 0 | 303 | 500 | 735 |
| `GET /api/v1/leads` | 496 | 0 | 150 | 270 | 628 |
| `GET /api/v1/leads?query=a` | 447 | 0 | 148 | 270 | 551 |
| `GET /api/v1/leads/{id}` | 219 | 0 | 128 | 240 | 486 |
| `GET /api/v1/leads/{id}/scores` | 218 | 0 | 140 | 270 | 482 |
| `GET /api/v1/follow-ups` | 187 | 0 | 149 | 270 | 364 |
| `GET /api/v1/crm/status` | 205 | 0 | 133 | 260 | 550 |
| `GET /api/v1/crm/sync-logs` | 195 | 0 | 124 | 230 | 327 |
| `GET /health` | 102 | 0 | 101 | 170 | 262 |
| `POST /api/v1/auth/token` (login) | 25 | 0 | 171 | 240 | 244 |

### 3.4 Per endpoint — 50 users

| Endpoint | Req | Fail | Avg ms | p95 | Max |
|---|---:|---:|---:|---:|---:|
| `GET /api/v1/analytics` | 314 | 0 | 731 | **1 100** | 1 747 |
| `GET /api/v1/leads` | 502 | 0 | 507 | 880 | 1 309 |
| `GET /api/v1/leads?query=a` | 441 | 0 | 522 | 880 | 1 596 |
| `GET /api/v1/leads/{id}` | 203 | 0 | 463 | 800 | 1 417 |
| `GET /api/v1/leads/{id}/scores` | 201 | 0 | 491 | 900 | 1 543 |
| `GET /api/v1/follow-ups` | 220 | 0 | 522 | 980 | 1 360 |
| `GET /api/v1/crm/status` | 200 | 0 | 523 | 910 | 1 444 |
| `GET /api/v1/crm/sync-logs` | 218 | 0 | 473 | 870 | 1 398 |
| `GET /health` | 105 | 0 | 416 | 840 | 1 092 |
| `POST /api/v1/auth/token` (login) | 50 | 0 | 343 | 690 | 1 841 |

## 4. Verdict vs. acceptance criteria

| # | Criterion | Observed | Verdict |
|---|---|---|---|
| 1 | 0 failed requests at 10 / 25 / 50 users | 0 / 0 / 0 (empty failure CSVs) | ✅ **PASS** |
| 2 | No 5xx at any tier | 0 failures ⇒ no 5xx; every recorded response was 2xx | ✅ **PASS** |
| 3 | p95 < 1000 ms at 50 users | **930 ms** | ✅ **PASS** |

**Overall: PASS.**

## 5. Observations (honest reading of the numbers)

1. **Throughput plateaus at ~57 req/s** (32 → 55 → 57 rps from 10 → 25 → 50 users). The container runs **one uvicorn worker**; beyond ~25 users the single event loop is the ceiling, so extra concurrency converts directly into queueing delay rather than throughput. This is the expected shape for the current deployment, not an application bug.
2. **Latency scales linearly past the plateau** (avg 34 → 161 → 521 ms). No error growth, no timeouts, no connection failures — the system degrades gracefully by queueing.
3. **`GET /api/v1/analytics` is the heaviest endpoint** at every tier (p95 1 100 ms at 50 users — the only endpoint whose p95 crosses 1 s, while the *aggregate* p95 stays at 930 ms). It aggregates four KPI queries over the whole dataset per request; if higher concurrency is a real requirement, this is the first candidate for caching or a materialised summary.
4. **Login is the single slowest request type** (avg 192 ms at 10 users) — password hashing cost, by design; it happens once per user session.
5. **Max latency 1 841 ms** occurred on a login at 50 users; all other endpoints stayed ≤ 1 747 ms. No request failed.

## 6. Reproduce

```powershell
# from the repo root, with the Docker staging stack running on :8000
$env:LOADTEST_EMAIL = "uat.staging.admin@example.com"
$env:LOADTEST_PASSWORD = "Staging-Qa-2026!"          # local container account, delete after demo

foreach ($u in 10, 25, 50) {
  python -m locust -f scripts/qa_load_test.py --headless `
    -u $u --spawn-rate 5 -t 45s --host http://127.0.0.1:8000 `
    --csv "load$u" --loglevel WARNING --only-summary
}
```

Raw Locust output for this run is committed under `docs/qa/evidence/`:

- `loadtest-10u-stats.csv`, `loadtest-10u-failures.csv`
- `loadtest-25u-stats.csv`, `loadtest-25u-failures.csv`
- `loadtest-50u-stats.csv`, `loadtest-50u-failures.csv`

Harness: [`scripts/qa_load_test.py`](../scripts/qa_load_test.py) (committed with QA-02).
