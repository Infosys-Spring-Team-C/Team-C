# SalesGenie AI — Known Issues Register

Consolidated, **deduplicated** snapshot of open items as of 18 December 2026. Sources (read the
original before acting): [`bac/BAC-01-gap-audit.md`](bac/BAC-01-gap-audit.md) (open gap-audit items),
[`qa/bug-log.md`](qa/bug-log.md) (open defects only), [`bac/BAC-03-security-hardening.md`](bac/BAC-03-security-hardening.md)
(SEC-01…04), plus gaps first recorded in `bac/BAC-02-performance.md` and `bac/BAC-04-integration-failure-handling.md`.
**Status reflects reality — no fix is claimed unless a source document says it shipped.**

## Security

| ID | Issue | Severity | Status | Workaround | Owner |
|---|---|---|---|---|---|
| SEC-01 | IDOR: `owner_id` is set on create but never enforced — any authenticated `rep` can read, edit, re-score and CRM-export any other user's leads; the list endpoint returns every owner's records | **Critical** | Open — fix designed (BAC-03 §4.1), not applied | Treat staging as shared: don't give multiple reps real data until ownership checks ship | Backend lead (M. Isharak) |
| SEC-02 | Same missing ownership check on lead-scoped sub-resources (scores, insights, conversations, outreach campaigns, CRM `lead_ids`) | High | Open — same fix as SEC-01 | Avoid cross-owner CRM sync in multi-user sessions | Backend lead |
| SEC-03 | Dev escape hatch fails **open**: with `AUTH_ENABLED=false` every request gets an `admin` principal, silently disabling RBAC | Medium | Open — not active in staging (verified: anonymous → 401) | Never set `AUTH_ENABLED=false` outside local development | Backend lead |
| SEC-04 (+GAP-13) | Open self-registration (`AUTH_ALLOW_REGISTRATION=true`) with no rate limit/lockout on `/auth/token` or `/auth/register` (role is fixed to `rep`, no escalation path) | Low | Open — product decision | Set `AUTH_ALLOW_REGISTRATION=false` in staging | Backend lead |
| GAP-12 | No security headers (X-Content-Type-Options, X-Frame-Options, CSP), no DAST scan, TLS never exercised (loopback HTTP only) | Medium | Open | Keep the stack on loopback; no internet-facing deploy | Backend lead |

## Reliability

| ID | Issue | Severity | Status | Workaround | Owner |
|---|---|---|---|---|---|
| GAP-07 | Salesforce free-tier tokens rotate (~2 h): a `401 INVALID_SESSION_ID` between demos is expected free-tier behaviour; no automated live CRM test | Low (by design, budget) | Open — operator demo prep | Mint a fresh Salesforce token immediately before any live CRM demo | M Doran / Backend lead |
| G1 | Failure audit gap: syncing a non-existent lead returns 502 whose text claims "attempts are recorded in the sync log", but no `CRMSyncLog` row is written (`sync_log_ids: []`) — rejected IDs are unauditable and not retryable | Medium | Open (BAC-04 T2a/T2b, verified 26→26 logs) | Trust `meta.records`, not the message, for rejected lead IDs | Backend lead |
| BAC-02 §5 | `GET /api/v1/recommendations/{lead_id}` performs a synchronous LLM call — **avg 7.2 s, p95 11.5 s** | Medium | Open — timeout + cache/async fix proposed, not applied | Use *Load strategy* sparingly; the UI allows 20 s | Backend lead |
| CRM-1 / SRS D-06 | Live Salesforce/HubSpot sync not verified against a real org in automation; retry/timeout tuning never validated — FR-041/FR-042 stay PARTIAL | Medium | Open (PARTIAL) | Use the labelled simulated sync for demos | M Doran / Backend lead |
| GAP-08 | No e-mail test delivers to a real external inbox (file mode + local SMTP sink only) | Medium | Open — operator | Keep `EMAIL_DELIVERY_MODE=disabled` (or `file`) in demos | M Doran |
| GAP-06 | No automated browser-rendered UI regression; Playwright helpers are manual and outside the deliverable tree | Medium | Open | Manual browser walkthrough before each release | QA (M. Isharak) |
| GAP-16 | No dependency-down (chaos) test: DB stop → degraded health → recovery is not asserted | Low | Open | Manual `docker compose restart db` check | DevOps (Mahidhar) / QA |
| BUG-011 | Follow-ups are read-only: no `PATCH /api/v1/follow-ups/{id}`, so a follow-up cannot be dismissed (needs an 8-table schema change) | Low (P3) | Open — accepted limitation | Ignore completed items; the panel still works | Backend |
| GAP-10 | `tests/test_postgres.py` (6 tests) is always skipped on SQLite; PostgreSQL is covered only operationally via the staging run | Low | Open | Run the suite with `TEST_DATABASE_URL` set | Sai (Database) / QA |

## Data quality

| ID | Issue | Severity | Status | Workaround | Owner |
|---|---|---|---|---|---|
| G2 | Weak e-mail validation: CSV import accepts addresses whose domain ends with a dot (observed: 4 such rows passed validation) | Low | Open | Clean trailing-dot addresses after import | Backend lead |
| SRS D-09 / D-10 | No calibrated conversion model: `conversion_probability` stays `NULL` on the heuristic path; the live Groq estimate is labelled "model judgment, not a calibrated statistic" | High (Must req.) | Open — partially addressed by the live Groq estimate | Never quote the band or estimate as a measured probability | Mahidhar (AI) / Backend lead |
| SRS D-13 | No labelled dataset, so the ≥85% accuracy target is undefined and unmeasured | High (Must req.) | Open | Do not quote any accuracy figure — the UI even has a regression test forbidding fabricated accuracy claims (BUG-015) | QA (M. Isharak) |

## Documentation / process

| ID | Issue | Severity | Status | Workaround | Owner |
|---|---|---|---|---|---|
| GAP-18 | `docs/qa/regression-suite.md` test counts are stale vs the current suite (kept as a historical baseline) | Low | Noted — mitigated by docs | Use README §9 for the current verified counts | QA (M. Isharak) |
| README-7 | CI workflow (`.github/workflows/ci.yml`) added but never executed on GitHub — no green run observed | Medium | Open | Run both suites locally before merging | DevOps (Mahidhar) |
| README-8 | No formal human usability acceptance of the UI (browser E2E done, no signed sign-off) | Low | Open | Schedule a signed UAT pass | QA / Frontend (Mahek) |
| BUG-020 | M. Doran's contributed suite has 1 failing test (`test_delete_lead` sends no JWT → 401 vs expected 204); contribution only, excluded from the root suite | Low (P3) | Open — owner action | Copy the `_auth("manager")` pattern from `tests/test_crm.py` | M. Doran |
| SRS D-01 | Provider selection formally unconfirmed: only Groq is live-verified; OpenAI and Gemini remain unverified (no keys) | Medium | Open | Use Groq for live demos | Mahidhar (AI) |
| SRS D-04 | JWT/RBAC authorization design listed but never independently verified/signed off (BAC-03 is the first matrix) | Medium | Open | — | Backend lead |
| SRS D-11 | The <5 s latency NFR has no agreed measurement protocol (Locust run exists) | Medium | Open | — | QA (M. Isharak) |
| SRS D-07 / D-08 | Ownership gap: Module 2 service/API layer and Module 6 analytics owner not explicitly assigned | Low | Open (documented) | Escalate to the project lead | Project lead |
| GAP-14 | No accessibility (axe/lighthouse) automation; manual visual review only | Low | Open | Manual visual review | Frontend (Mahek) / QA |
| GAP-15 | No row-count / file-size cap on `POST /api/v1/leads/import` (per-row validation exists) | Low | Open | Keep import files small | Backend lead |

By-design exclusions (not defects, listed so they are not re-opened): GAP-09 live-model
assertions, GAP-11 tenant isolation (single workspace), GAP-17 Chromium-only matrix.

## How to report / track

* **New defects** → add an entry to [`qa/bug-log.md`](qa/bug-log.md) with severity
  (Critical/High/Medium/Low), priority (P1–P3), reproduction, status and owner; close it there
  with a verification reference, then refresh this register.
* **New backend gaps** → record them in the next BAC gap audit (`bac/BAC-01-gap-audit.md`)
  so this register can be re-derived from the sources rather than edited in two places.
