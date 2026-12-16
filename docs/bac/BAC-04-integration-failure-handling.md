# BAC-04 — Integration and Failure Handling (Test Report)

**Scope:** partial-failure bulk import, CRM sync failure path, request validation, retry policy (static).
**Environment:** FastAPI at `http://127.0.0.1:8000` (team-c-api container), PostgreSQL, CRM live transport **enabled for both Salesforce and HubSpot** (confirmed via `GET /api/v1/crm/status` → `connectivity: live`, `providers: {salesforce: live, hubspot: live}`).
**Auth:** writer-role admin account via `POST /api/v1/auth/token` (form) → Bearer token. Credentials are deliberately not recorded here.
**Safety:** no request in this report writes to a real CRM — all sync calls use a non-existent lead ID or fail request validation before any outbound HTTP call.
**Method note:** HTTP calls were issued from inside the API container against `127.0.0.1:8000` because the host-side Docker port forward was resetting connections during the run; the service, API and DB under test are the same.

## Summary

| # | Test | Expected | Actual | Result |
|---|------|----------|--------|--------|
| T1 | CSV import, 240 rows, ~10% malformed | Batch completes; good rows imported, bad rows reported individually | 217 imported / 16 invalid / 7 duplicate; batch ran to last row | **PASS** |
| T2a | Sync `salesforce`, lead `999999999` | HTTP 502, message names provider + cause, `meta.records`, `meta.sync_log_ids`; audit row in sync-logs | 502 + correct message + meta present, **but no sync-log row written** (`sync_log_ids: []`, log count 26→26) | **PARTIAL (gap G1)** |
| T2b | Same for `hubspot` | Same as T2a | Identical behaviour: 502, `hubspot: Lead not found`, no sync-log row | **PARTIAL (gap G1)** |
| T3a | 501 `lead_ids` | 422 | 422 `invalid_lead_ids` | **PASS** |
| T3b | Empty `lead_ids` | 422 | 422 `invalid_lead_ids` | **PASS** |
| T3c | Unknown provider | documented | 422 `invalid_provider` | **PASS** |
| T3d | `lead_ids` not a list / bad `operation` | 422 | 422 `invalid_lead_ids` / `invalid_operation` | **PASS** |
| T4 | Retry policy (static review) | Settings-driven attempts/backoff/timeout; 4xx not retried | Confirmed in code (see below) | **PASS** |

## T1 — Bulk import with partial failures

- **Request:** `POST /api/v1/leads/import` (multipart), file `bac04<run>_partial.csv` generated in TEMP: header + **240 data rows** = 216 unique good rows + 12 malformed emails (no `@`, leading `@`, trailing-dot domain) + 8 rows with empty `company_name` + 4 exact duplicate rows; bad rows interleaved early, mid-file and as the **final row**.
- **Expected:** HTTP 200 with `ImportReport`; one bad row must not abort the batch; rejected rows individually reported.
- **Actual:** HTTP 200, shape `{filename, imported: 217, invalid: 16, duplicates: 7, total_rows: 240, errors: [{row, error}] × 23, duplicate_rows: [..], skipped: 23}` (`backend/schemas.py:205-218`). Rejected = 23/240 = **9.6 %**. First rejected row 38, **last rejected row 241 (the final data row)** — proving the loop never aborted; `errors` capped at 200 entries (`backend/services/csv_import.py:225`). Each bad row is written inside its own SAVEPOINT (`csv_import.py:186-209`), so earlier rows survive.
- **Counts vs. intent:** intended 216/20/4; actual 217/16/7 — fully reconciled: 4 "trailing-dot domain" emails **pass** current validation (see G2), so those 4 rows entered the normal path, 1 imported + 3 rejected as in-file duplicate emails. Row accounting: 217 + 16 + 7 = 240 ✔.
- **Cleanup:** `DELETE /api/v1/leads/{id}` exists (`backend/routers/leads.py:225`) — all **217** imported leads (located via `GET /api/v1/leads?query=<run>`) deleted with HTTP 204; 0 failures; 0 remaining. No test lead data remains. (Sync-log rows reference leads only for found leads, so nothing dangling.)

## T2 — CRM sync failure handling (no real CRM write)

- **Request:** `POST /api/v1/crm/sync` `{"provider": "salesforce" | "hubspot", "lead_ids": [999999999]}` (non-existent lead → every record fails before any outbound HTTP call, so no Salesforce/HubSpot write can occur).
- **Expected:** HTTP 502, detail naming provider + cause, `meta.records` + `meta.sync_log_ids`, and a sync-log entry verifiable via `GET /api/v1/crm/sync-logs`.
- **Actual:** HTTP **502**, `code: crm_sync_failed`, `detail: "The CRM transport rejected every record (salesforce: Lead not found). The attempts are recorded in the sync log; no local lead data was changed."` — provider and cause both named; HubSpot variant identical with `hubspot:`. `meta` = `{provider, operation, records: [{lead_id: 999999999, status: "failed", error: "Lead not found"}], sync_log_ids: []}`.
- **Sync-log check:** log count before **26** → after **26**; `new_sync_logs: []`. **No audit row was written**, and `sync_log_ids` is empty — see G1. Partial-vs-failed roll-up logic otherwise correct (`backend/routers/analytics.py:388-420`: all failed → 502; mixed → 200 `status: partial`).

## T3 — Validation / limits (all rejected before any network call)

| Case | Expected | Actual |
|------|----------|--------|
| 501 `lead_ids` | 422 | **422** `invalid_lead_ids` — "lead_ids must contain at most 500 IDs." (`analytics.py:311-312`) |
| `lead_ids: []` | 422 | **422** `invalid_lead_ids` — "Provide at least one lead_id to synchronise." (`analytics.py:307-310`) |
| `provider: "zendesk"` | documented | **422** `invalid_provider` — "provider must be salesforce or hubspot." (`analytics.py:222-224`, checked first, before any transport work) |
| `lead_ids: "not-a-list"` | 422 | **422** `invalid_lead_ids` (`analytics.py:237-238`) |
| `operation: "teleport"` | 422 | **422** `invalid_operation`, lists allowed values (`analytics.py:226-232`) |

No timeout/attempt settings are involved in these paths — validation short-circuits before `transport_for()`/`send_with_retry()`.

## T4 — Retry logic (static review of `backend/services/crm_transport.py`)

- **Attempts/backoff/timeout are settings-driven:** defaults `CRM_MAX_ATTEMPTS=3`, `CRM_TIMEOUT_SECONDS=10`, `CRM_BACKOFF_SECONDS=0.5` (`backend/config.py:110-111`, env parsing `config.py:192-194`) are injected into both transports by `transport_for()` (`crm_transport.py:644-646` salesforce, `654-656` hubspot); the timeout is passed to every socket call (`crm_transport.py:405`, `506`, `598`).
- **Bounded retry with exponential backoff:** `send_with_retry` loops `range(1, max_attempts+1)` and stops at the cap (`crm_transport.py:681`, `688`), sleeping `retry_after` if the provider sent one, else `backoff * 2**(attempt-1)`, clamped to 0–30 s (`crm_transport.py:690-695`); each attempt count is persisted to the sync log (`backend/routers/analytics.py:348`).
- **4xx never burns retries:** only HTTP 429 and 5xx are marked `retryable=True`; every other 4xx — including 401/403 auth failures — is `retryable=False` and breaks on the first attempt (`crm_transport.py:417-422` combined with the `if not exc.retryable ... break` at `688`).
- **Only transport-level transients retry:** DNS/connect/timeouts become `retryable=True` (`crm_transport.py:423-427`), while payload/validation errors raised by the mappers are explicitly `retryable=False` (e.g. `crm_transport.py:240-245`, `286-290`), so a bad payload costs exactly one attempt.

## Gaps found

- **G1 (medium) — failure audit gap / misleading 502 text:** for a non-existent lead, the live path appends a failed record but **never creates a `CRMSyncLog` row** (`backend/routers/analytics.py:317-326` continue before the log insert at `329`), yet the 502 detail claims "The attempts are recorded in the sync log" and returns `sync_log_ids: []`. Result: rejected lead IDs are unauditable and cannot be replayed via `POST /api/v1/crm/sync-logs/{id}/retry`. Verified empirically (T2: 26→26 logs). Fix: write a failed audit row for not-found IDs, or reword the message and drop the empty `sync_log_ids`.
- **G2 (low) — weak email validation:** `csv_import.py:112-114` only checks `@` presence/position after `normalise_email` (strip+lowercase, `services/leads.py:36-37`), so addresses whose domain ends with a dot are accepted and imported (observed in T1: 4 such rows entered the batch). Missing email is intentionally allowed; a real format check would close this.

## Notes

- Optional T5 (one real live lead sync) was **skipped** — all failure paths required here were exercised without touching Salesforce/HubSpot, and a live write adds no coverage for BAC-04.
- Pre-existing 24 h sync health at test time: 10 syncs / 4 failures (from earlier runs by other testers); this report's tests contributed no live attempts.
- Throwaway artifacts (CSV generator + runner script) live only in `C:\Users\ishar\AppData\Local\Temp\opencode\`; no repo code was modified.
