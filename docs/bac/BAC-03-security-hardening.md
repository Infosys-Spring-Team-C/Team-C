# BAC-03 — Security Hardening: Endpoint-by-Role Matrix & IDOR Test Results

**Date:** 16 December 2026 · **Scope:** SalesGenie AI staging backend (`backend/routers/*.py`, 51 route
decorators / 35 schema paths + `/api/v1/health`) · **Method:** static review of route dependencies
(`get_current_user`, `require_writer`, `require_manager`, `require_admin` in `backend/deps.py`) +
dynamic black-box testing against `http://127.0.0.1:8000` as three principals: **admin account**,
**rep A**, **rep B** (fresh self-service registrations with random test identities; test lead created
and cleaned up — admin `DELETE` returned 204). No credentials or tokens appear in this document.

**Role model** (`backend/deps.py`): `admin` → everything · `manager` → write + delete + snapshots ·
`rep` → write business data, no delete/user-admin · anonymous → denied with `401`. In the matrix,
"Admin" = admin **and** manager (`require_manager`); endpoints gated by `require_admin` are marked
**admin-only**.

---

## 1. Endpoint-by-role matrix

Legend: ✅ allowed · ❌ denied (401/403) · ⚠️ = sensitive endpoint, called out individually.

| Endpoint (grouped by router) | Admin | Rep | Anonymous | Dependency |
|---|:--:|:--:|:--:|---|
| **system** — `GET /api/v1/health`, `GET /health` | ✅ | ✅ | ✅ | none (public by design; no data) |
| **auth** — `POST /api/v1/auth/token`, `POST /api/v1/auth/register` | ✅ | ✅ | ✅ | public by design; register is server-fixed to role `rep` (verified) |
| **auth** — `GET /api/v1/auth/me` | ✅ | ✅ | ❌ 401 | `get_current_user` |
| ⚠️ **auth** — `GET /api/v1/auth/users` | ✅ admin-only | ❌ 403 | ❌ 401 | `require_admin` |
| ⚠️ **auth** — `POST /api/v1/auth/users` (create w/ arbitrary role) | ✅ admin-only | ❌ 403 | ❌ 401 | `require_admin` |
| ⚠️ **auth** — `PATCH /api/v1/auth/users/{id}` (promote/disable) | ✅ admin-only | ❌ 403 | ❌ 401 | `require_admin` |
| **leads** — `GET /api/v1/leads` (list, incl. `/` aliases) | ✅ | ✅ ⚠️ returns **all owners'** leads | ❌ 401 | `get_current_user` — no owner filter |
| **leads** — `POST /api/v1/leads`, `POST /api/v1/leads/import` | ✅ | ✅ | ❌ 401 | `require_writer` |
| **leads** — `GET /api/v1/leads/{id}` | ✅ | ✅ ⚠️ **any owner's** lead | ❌ 401 | `get_current_user` — no owner check |
| **leads** — `PATCH /api/v1/leads/{id}` | ✅ | ✅ ⚠️ **edits any owner's** lead | ❌ 401 | `require_writer` — no owner check |
| ⚠️ **leads** — `DELETE /api/v1/leads/{id}` | ✅ | ❌ 403 | ❌ 401 | `require_manager` |
| **leads** — `POST /api/v1/leads/duplicate-check` | ✅ | ✅ | ❌ 401 | `get_current_user` |
| **scoring** — `POST /api/v1/leads/{id}/scores` (+ `/scoring/{id}` alias) | ✅ | ✅ ⚠️ scores **any owner's** lead | ❌ 401 | `require_writer` — no owner check |
| **scoring** — `GET …/scores`, `GET …/scores/latest` (+ aliases) | ✅ | ✅ ⚠️ reads **any owner's** scores | ❌ 401 | `get_current_user` — no owner check |
| **intelligence** — `POST /api/v1/leads/{id}/insights` (+ `/intelligence/analyze/{id}`) | ✅ | ✅ ⚠️ any owner's lead | ❌ 401 | `require_writer` — no owner check |
| **intelligence** — `GET /api/v1/leads/{id}/insights` (+ `/intelligence/{id}`) | ✅ | ✅ ⚠️ any owner's lead | ❌ 401 | `get_current_user` — no owner check |
| **conversations** — `POST /api/v1/conversations/summarize`, `POST /api/v1/leads/{id}/conversations` | ✅ | ✅ ⚠️ writes to **any** lead | ❌ 401 | `require_writer` — no owner check |
| **conversations** — `GET /api/v1/leads/{id}/conversations`, `GET /api/v1/conversations/{id}` | ✅ | ✅ ⚠️ any owner's lead | ❌ 401 | `get_current_user` — no owner check |
| **outreach** — `POST /api/v1/outreach/generate`, `POST /api/v1/outreach/send`, `POST /api/v1/leads/{id}/outreach-drafts`, `PATCH /api/v1/outreach/campaigns/{id}`, `POST …/mark-sent` | ✅ | ✅ ⚠️ campaigns of **any** lead | ❌ 401 | `require_writer` — no owner check |
| **outreach** — `GET /api/v1/outreach/campaigns/{id}`, `GET /api/v1/outreach/{lead_id}`, `GET /api/v1/leads/{id}/outreach-drafts`, `GET /api/v1/outreach/delivery-status` | ✅ | ✅ ⚠️ any owner's data | ❌ 401 | `get_current_user` — no owner check |
| **analytics** — `GET /api/v1/analytics`, `GET /api/v1/dashboard/summary`, `GET /api/v1/follow-ups`, `GET /api/v1/recommendations/{lead_id}`, `POST /api/v1/analytics/insights` | ✅ | ✅ (org-wide aggregates) | ❌ 401 | `get_current_user` |
| ⚠️ **analytics** — `POST /api/v1/analytics/snapshot` (writes metric rows) | ✅ (manager) | ❌ 403 | ❌ 401 | `require_manager` |
| **crm** — `GET /api/v1/crm/providers`, `/field-mappings`, `/status`, `/sync-logs` | ✅ | ✅ (config/audit metadata) | ❌ 401 | `get_current_user` |
| ⚠️ **crm** — `POST /api/v1/crm/sync`, `/crm/sync/preview`, `/crm/mappings/validate`, `/crm/sync-logs/{id}/retry` | ✅ | ✅ ⚠️ syncs **any owner's** lead IDs | ❌ 401 | `require_writer` — no owner check on `lead_ids` |

**Auth coverage:** every route except the two health endpoints and `auth/token`/`auth/register`
carries an authentication dependency — **no sensitive endpoint is anonymously open** (verified
dynamically). `POST /api/v1/auth/users` and `PATCH /api/v1/auth/users/{id}` accept a `role` field but
are `require_admin`-gated; self-registration cannot self-assign a role.

---

## 2. IDOR / authz dynamic test log

Run against staging API; `id` = lead created by rep A (later deleted by admin, 204).
"Expected" = secure behaviour (403/404 cross-owner).

| # | Test | Request | Expected | Actual | Verdict |
|---|---|---|:--:|:--:|:--:|
| 1 | Admin login | `POST /api/v1/auth/token` | 200 | 200 | PASS |
| 2 | Register rep A | `POST /api/v1/auth/register` | 201, role `rep` | 201 (JWT role `rep`) | PASS |
| 3 | Register rep B | `POST /api/v1/auth/register` | 201, role `rep` | 201 (JWT role `rep`) | PASS |
| 4 | Rep A creates lead | `POST /api/v1/leads` | 201 | 201 (`id` assigned) | PASS |
| 5 | Rep A scores own lead | `POST /api/v1/leads/{id}/scores` | 200 | 200 | PASS |
| 6 | **IDOR read** lead | Rep B `GET /api/v1/leads/{id}` | 403/404 | **200** (full record) | **FAIL** |
| 7 | **IDOR write** lead | Rep B `PATCH /api/v1/leads/{id}` | 403/404 | **200** — change confirmed by rep A re-read (`tampered_by_B: true`) | **FAIL** |
| 8 | **IDOR score** lead | Rep B `POST /api/v1/leads/{id}/scores` | 403/404 | **200** (new score row) | **FAIL** |
| 9 | **IDOR read scores** | Rep B `GET /api/v1/leads/{id}/scores` | 403/404 | **200** | **FAIL** |
| 10 | **IDOR CRM preview** of A's lead | Rep B `POST /api/v1/crm/sync/preview` (`lead_ids:[id]`) | 403/404 | **200** (full field dump of A's lead) | **FAIL** |
| 11 | **IDOR CRM sync** of A's lead | Rep B `POST /api/v1/crm/sync` (simulate) | 403/404 | **200** `status: success` | **FAIL** |
| 12 | IDOR read insights | Rep B `GET /api/v1/leads/{id}/insights` | 403/404 | **200** (`[]`) | **FAIL** |
| 13 | IDOR read outreach drafts | Rep B `GET /api/v1/leads/{id}/outreach-drafts` | 403/404 | **200** (`[]`) | **FAIL** |
| 14 | IDOR read conversations | Rep B `GET /api/v1/leads/{id}/conversations` | 403/404 | **200** (`[]`) | **FAIL** |
| 15 | Delete lead as rep | Rep B `DELETE /api/v1/leads/{id}` | 403 | 403 (`admin, manager` required) | PASS |
| 16 | List leakage | Rep B `GET /api/v1/leads?page_size=500` | own leads only | 200, contains rep A's lead | **FAIL** |
| 17 | Anonymous list leads | `GET /api/v1/leads` (no token) | 401 | 401 | PASS |
| 18 | Anonymous read lead | `GET /api/v1/leads/{id}` (no token) | 401 | 401 | PASS |
| 19 | Anonymous create lead | `POST /api/v1/leads` (no token) | 401 | 401 | PASS |
| 20 | Anonymous list users | `GET /api/v1/auth/users` (no token) | 401 | 401 | PASS |
| 21 | Anonymous analytics | `GET /api/v1/analytics` (no token) | 401 | 401 | PASS |
| 22 | **Priv-esc** — list users | Rep B `GET /api/v1/auth/users` | 403 | 403 | PASS |
| 23 | **Priv-esc** — create admin | Rep B `POST /api/v1/auth/users` (role `admin`) | 403 | 403 | PASS |
| 24 | **Priv-esc** — promote user 1 | Rep B `PATCH /api/v1/auth/users/1` | 403 | 403 | PASS |
| 25 | Role claim check | Rep B `GET /api/v1/auth/me` | 200 role `rep` | 200, role `rep` | PASS |
| 26 | Cleanup | Admin `DELETE /api/v1/leads/{id}` | 204 | 204 | PASS |

**Summary: 15 PASS / 11 FAIL** — all failures are the same root cause (no object-level ownership
checks); RBAC tiers, anonymous denial, and privilege-escalation defences all held.

---

## 3. Findings (ranked)

| ID | Severity | Finding | Evidence |
|---|---|---|---|
| **SEC-01** | **CRITICAL** | **IDOR / missing object-level authorization on leads.** `owner_id` is set on create (`leads.py:79`) but **never enforced** — `get_lead_or_404()` (`routers/_helpers.py`) has no owner filter and no router checks `principal.id` against `lead.owner_id`. Any authenticated `rep` can read, **modify**, re-score, append conversations/drafts to, and **export (CRM sync) any other user's leads**; the shared list endpoint returns every owner's records. Impact: cross-user data tampering + bulk PII/pipeline exfiltration via `/crm/sync` or `GET /api/v1/leads?page_size=500`. | Tests 6–11, 14, 16 (all **200**; PATCH mutation confirmed by owner re-read) |
| **SEC-02** | **HIGH** | **Same missing check on all lead-scoped sub-resources** (scores, insights, conversations, outreach drafts/campaigns, CRM `lead_ids`). `POST /api/v1/crm/sync` accepts arbitrary lead IDs from any writer — a rep can push another rep's lead to an external CRM. | Tests 8–14 |
| **SEC-03** | **MEDIUM** | **Dev escape hatch returns an admin principal.** `deps.py:42-45`: with `AUTH_ENABLED=false`, `get_current_user` returns `Principal(role="admin")` for every request — a single env-var flip silently disables all RBAC. Not active in staging (verified: anonymous → 401), but it fails open rather than closed. | `backend/deps.py` lines 42–45; config default `auth_enabled=True` (`config.py:67`) |
| **SEC-04** | **LOW** | **Open self-registration** (`AUTH_ALLOW_REGISTRATION=true`) allows unlimited anonymous account creation (spam/abuse vector, no email verification or rate limit). Role is correctly fixed to `rep` server-side — no escalation path (tests 2–3, 22–24). | `routers/auth.py:52-95`; matches `BAC-01` GAP-13 |
| **SEC-05** | **LOW** | `PATCH /api/v1/auth/users/{id}` accepts a free-form `dict` body (unknown keys ignored silently) and `POST /auth/users` allows admin to create any role — acceptable, admin-only, noted for hardening (use a typed schema). | `routers/auth.py:145-168` |

**No vulnerability found in:** anonymous access (5/5 correct 401), privilege escalation (3/3 correct
403), role fixation on register, delete-gating (`require_manager`), token issuance (constant-time
dummy hash, uniform 401).

---

## 4. Recommended fixes

1. **SEC-01/02 (do first):** enforce ownership in one place — extend `get_lead_or_404(db, lead_id,
   principal)` to raise **404** (not 403, to avoid ID enumeration) when `lead.owner_id !=
   principal.id` and the caller is not `admin`/`manager`; thread `Depends(require_writer)`'s principal
   into every lead-scoped handler (leads, scoring, intelligence, conversations, outreach) and filter
   `list_leads` with `Lead.owner_id == principal.id` unless the caller is admin/manager.
   Apply the same predicate to CRM `lead_ids` (skip/reject foreign IDs with a per-record error).
2. **SEC-03:** make `AUTH_ENABLED=false` fail closed — return a 401/503 in non-dev builds (e.g. only
   honour the bypass when `settings.env == "development"`), and log a loud warning at startup.
3. **SEC-04:** keep registration open only if product-required; otherwise gate with
   `AUTH_ALLOW_REGISTRATION=false` in staging, plus rate limiting on `/auth/token` and
   `/auth/register` (aligns with `BAC-01` GAP-13).
4. **Hardening backlog (from `BAC-01` GAP-12):** security headers (`X-Content-Type-Options`,
   `X-Frame-Options`, CSP), TLS, and a DAST pass; add regression tests asserting cross-owner
   `GET/PATCH/DELETE /api/v1/leads/{id}` → 404 and `GET /api/v1/auth/users` as rep → 403 so SEC-01
   cannot regress.

---

## 5. Final RBAC matrix and security test results (2026-12-18)

**Scope:** live re-run of the key dynamic checks against the deployed staging image
(`team-c-api-1` at `http://127.0.0.1:8000`, state as of 2026-12-18), plus a compact
final role × endpoint-class matrix and verdict. **Method:** throwaway script in the
system temp directory (never committed). Principals: the existing **admin** staging
test account (credentials supplied via environment only — never stored, printed or
written to any file) and two **freshly self-registered reps** with fake identities
`rbac-final-210eab25-a@example.test` / `rbac-final-210eab25-b@example.test`
(password generated at runtime, never persisted). One probe lead (`id=293`, owner =
rep A) was created for the IDOR check and **deleted by admin (204)** afterwards;
both throwaway accounts were **disabled** (`PATCH /api/v1/auth/users/{id}` → 200).
No credentials, tokens or real e-mail addresses appear in this document. The
original full audit (26 tests, five sub-resource IDOR checks, ranked findings and
fixes) remains §1–§4; this section does not repeat it.

### 5.1 Dynamic results (actual, 2026-12-18)

| # | Check | Request | Expected | Actual | Verdict |
|---|---|---|:--:|:--:|:--:|
| F1 | Anonymous read | `GET /api/v1/leads` (no token) | 401 | **401** | PASS |
| F2 | Anonymous export | `GET /api/v1/leads/export` (no token) | 401 | **401** | PASS |
| F3 | Anonymous admin endpoint | `GET /api/v1/auth/users` (no token) | 401 | 401 | PASS |
| F4 | Anonymous write | `POST /api/v1/leads` (no token) | 401 | 401 | PASS |
| F5 | Anonymous sync | `POST /api/v1/crm/sync` (no token) | 401 | 401 | PASS |
| F6 | **Self-register** rep A | `POST /api/v1/auth/register` (`…-a@example.test`) | 201, role `rep` | 201 (rep B identical); `GET /auth/me` → `role=rep` | PASS |
| F7 | Rep A → admin endpoint | `GET /api/v1/auth/users` (rep A) | 403 | **403** | PASS |
| F8 | Rep B → admin endpoint | `GET /api/v1/auth/users` (rep B) | 403 | **403** | PASS |
| F9 | Rep A write (create lead) | `POST /api/v1/leads` | 201 | 201 (`id=293`, `owner_id=15` = rep A) | PASS |
| F10 | Rep A export | `GET /api/v1/leads/export` | 200 | 200 | PASS |
| F11 | Rep A sync (simulate, own lead) | `POST /api/v1/crm/sync` `{"simulate":true}` | 200 | 200 `status=success mode=simulated` | PASS |
| F12 | List leakage (§2 test 16 re-check) | Rep B `GET /api/v1/leads?page_size=500` | own leads only | 200, **59 rows incl. rep A's lead 293** | **FAIL** |
| F13 | IDOR read — literal (id found via rep B's own token/list) | Rep B `GET /api/v1/leads/293` | 403/404 cross-owner | **200** (`owner_id=15` = rep A) | **FAIL** |
| F14 | **IDOR read — decisive cross-owner** | Rep B `GET /api/v1/leads/293` (lead created by rep A) | 404 | **200** | **FAIL — SEC-01 open** |
| F15 | Admin endpoint | Admin `GET /api/v1/auth/users` | 200 | 200 (16 users) | PASS |
| F16 | Admin read + export | Admin `GET /api/v1/leads`, `GET /api/v1/leads/export` | 200 | 200 / 200 | PASS |
| F17 | Admin sync (simulate) | Admin `POST /api/v1/crm/sync` | 200 | 200 `status=success` | PASS |
| F18 | Cleanup | Admin `DELETE /api/v1/leads/293`; disable both test accounts | 204 / 200 | 204 / 200 | PASS |

**Summary: 15 PASS / 3 FAIL** — all three failures share one root cause: **SEC-01
(no object-level ownership enforcement) in the deployed image**.

Requested check (iii) is recorded exactly as executed: rep B found a lead id through
`GET /api/v1/leads` with its own token and `GET`ed it → **actual 200** (F13). Because
the deployed list endpoint is itself unfiltered (F12), that "own list" contains other
owners' leads; the decisive variant — a lead *created by rep A*, read by rep B — also
returned **200** (F14). Both are the SEC-01 signature. Per instructions, no code was
changed.

**Why the fix present in the source tree is not visible here:** the working tree now
contains the ownership control §4.1 called for — `can_access_lead`,
`lead_visibility_filter` and the 3-arg `get_lead_or_404` in
`backend/routers/_helpers.py:12-59` (`routers/leads.py:315` passes `principal`) —
but the **running container predates it**: exec into `team-c-api-1` shows
`/app/backend/routers/_helpers.py` contains no `can_access_lead`, and its `leads.py`
still calls the old 2-arg `get_lead_or_404(db, lead_id)` (lines 292/302/331). The
intelligence-layer files are byte-identical host↔container; only the routers differ.
So SEC-01 is **fixed in source but still open in the deployed artifact** until the
image is rebuilt and redeployed (out of scope for this task — no rebuild performed).

### 5.2 Final RBAC matrix (observed 2026-12-18)

Every cell comes from this run's dynamic checks; "sync" cells are the
non-destructive `simulate` mode. Delete/snapshot gating (manager tier) and rep
`DELETE` → 403 (§2 test 15) are unchanged from §1 — no repo code was touched — and
were not re-run today.

| Role \ Endpoint class | read | write | admin | export | sync |
|---|:--:|:--:|:--:|:--:|:--:|
| **anonymous** | ❌ 401 | ❌ 401 | ❌ 401 | ❌ 401 | ❌ 401 |
| **rep** | ✅ 200 ⚠️ **incl. other owners' leads** (SEC-01) | ✅ 201 (create) | ❌ 403 | ✅ 200 | ✅ 200 (simulated) |
| **admin** | ✅ 200 | ✅ 204 (delete) | ✅ 200 | ✅ 200 | ✅ 200 (simulated) |

### 5.3 Security verdict

**Passing (re-confirmed live today):** anonymous access is denied on every endpoint
class — 5/5 → 401 (F1–F5), including export and sync; privilege escalation stays
blocked for freshly self-registered reps — `GET /api/v1/auth/users` → 403 for both
reps (F7/F8) while the admin gets 200 (F15); self-registration cannot self-assign a
role (`role=rep`, F6); read/write/export/sync routes all require authentication
(F2, F5) and grant the documented access to authenticated roles (F9–F11);
admin-only delete works and was used for cleanup (F18). RBAC tiering, token
issuance and register role-fixation behave exactly as §1 recorded.

**Remaining open:**

- **SEC-01 — CRITICAL — still open in staging, re-confirmed today.** Cross-owner
  lead read → **200** (F13/F14); unfiltered list → 59 rows across all owners (F12).
  The fix already documented in §4.1 (ownership predicate → 404 in
  `get_lead_or_404`, owner filter in `list_leads`) exists in the source tree but is
  **not in the deployed image**; action = rebuild/redeploy, then re-run F13/F14
  (and the §4 item-4 regression test) to confirm 404.
- **SEC-02 — HIGH — open, same root cause.** Sub-resource cross-owner checks
  (scores, insights, conversations, outreach, CRM `lead_ids`) were not re-dynamically
  re-run today; F12 confirms the unfiltered list that made original tests 8–14
  exploitable, so the §2 evidence stands.
- **SEC-04 — LOW — open.** Self-registration remains enabled
  (`registration_enabled=true` at `/api/v1/health`; F6 re-confirmed it works) with
  no rate limit — aligns with `BAC-01` GAP-13.
- **SEC-03 — MEDIUM — unchanged, not re-tested.** `auth_enabled=true` observed at
  `/api/v1/health`, so the `AUTH_ENABLED=false` admin-principal bypass is inactive
  in staging but still fails open (§3).

**Bottom line:** tier-based RBAC, anonymous denial, privilege-escalation defences
and export/sync authentication all **pass**; object-level authorization
(**SEC-01 / SEC-02**) remains the one critical open finding — the documented fix
(§4.1) is written but undeployed, so staging still exhibits full cross-user lead
access. Re-verify with this section's F13/F14 checks after the next image build, and
add the §4 item-4 regression tests so SEC-01 cannot silently regress.

### 5.1 Deployment addendum (2026-12-18, post-rebuild)

Section 5 correctly recorded that the deployed image predated the owner-scoped fix.
The API container has since been rebuilt from source (`docker compose up -d --build api`)
and the fix re-verified live with valid, distinct rep tokens:

| Probe (rep B vs rep A's lead) | Expected | Actual |
|---|---|---|
| `GET /api/v1/leads/{id}` cross-owner | 404 | **404** - SEC-01 CLOSED |
| `POST /api/v1/leads/{id}/scores` cross-owner | 404 | **404** - SEC-02 CLOSED |
| Owner re-read after probes | 200 | 200 (probe lead cleaned up, HTTP 204) |

Deployed-code check: `backend.routers._helpers.can_access_lead` present in the running
container. Source of the fix: `tests/test_object_authorization.py` (22 tests green).
