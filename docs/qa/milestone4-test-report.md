# Milestone 4 Test Report - Module 6 (Analytics Dashboard) and End-to-End Integration

**Project:** SalesGenie AI - AI Sales Assistant and Lead Intelligence Platform
**Team:** Team C (Infosys Springboard)
**Report date:** 30 November 2026
**Prepared by:** Mohamed Isharak M - QA / Test Engineer
**Repository:** `Infosys-Spring-Team-C/Team-C`
**Build under test:** `main` at `3992944` plus the Milestone 4 working tree (Module 6 KPIs,
`alembic/versions/0002_module6_kpis.py`, dashboard rebuild, analytics tests and documentation).
**Milestone:** M4 evaluation - Module 6 demonstrated; Modules 1-6 integrated end to end.

---

## 1. Executive summary

Module 6 is **implemented, tested and safe to demonstrate**. The dashboard computes all four
SRS KPIs with written definitions (Decision D-10 is resolved), renders seven KPI cards, a
seven-column Kanban pipeline, a follow-up panel and narrative insights, and renders correctly
on an empty dataset. The full regression suite passes, the frontend integration gate passes,
and the live Groq gate returns validated output for all six operations with `used_mock=false`.

| Signal | Result |
|---|---|
| Canonical pytest suite (SQLite) | **200 passed, 7 skipped** (30 Nov 2026) |
| Frontend integration gate | **13/13 checks passed** (auth enabled, live API) |
| Live AI integration gate (Groq) | **6/6 operations**, `used_mock=false` |
| Analytics page browser walkthrough | **PASS** - 7 KPI cards, 7 Kanban columns, no exception |
| Empty-dataset render | **PASS** - all KPIs "No data", 7 empty columns, empty state shown |
| Module 6 requirements verified (FR-046 to FR-053) | **8 of 8** |
| Acceptance criteria AC-026 to AC-030 | **5 of 5 PASS** |

Two limits are stated openly and are **not** presented as achievements:

1. **The HubSpot contacts-read defect is still open.** The private app lacks the
   `crm.objects.contacts.read` scope, so `GET` contacts returns `403` while deals and tasks
   return `200`. CRM **writes** work; `scripts/check_crm_integration.py` therefore reports
   `RESULT: FAIL` on the contact read. Only the portal owner can fix the scope. This report
   does not claim the CRM read path passes.
2. **PostgreSQL and Docker were not re-run this pass.** Docker was unavailable on the test
   machine. The SQLite result is current; the last PostgreSQL run (`177 passed`, 6 Nov 2026)
   and the last Compose verification (27 Oct 2026) are cited as such.

A third honesty note: D-11 (performance measurement conditions), D-12 (UAT satisfaction
definition) and D-13 (scoring accuracy dataset) remain open by design. No latency, satisfaction
or accuracy percentage is quoted anywhere in this report.

---

## 2. What was tested

| Layer | Coverage | Result |
|---|---|---|
| Unit - revenue parser, range midpoint, unparseable rejection | `tests/test_analytics.py` | PASS |
| API - all four KPIs, empty dataset, snapshots | `tests/test_api_ai.py` | PASS |
| Frontend contract - KPI normalisation and defined/pending flags | `tests/test_frontend_compat.py` | PASS |
| Database - new columns, migration, generated-DDL parity | `tests/test_schema.py`, `tests/test_db_workspace.py` | PASS |
| Integration - API to DB, API to AI, API to frontend | suite + live gates | PASS |
| UI - Analytics page with data | browser walkthrough (in-app Chromium) | PASS |
| UI - Analytics page on an empty database | isolated API + UI instance | PASS |
| Regression - full suite after Module 6 changes | `pytest -q` | PASS (200/7) |

---

## 3. Results

### 3.1 Automated tests

| Environment | Command | Result |
|---|---|---|
| SQLite (this pass) | `python -m pytest -q` | **200 passed, 7 skipped** (207 collected) in 176.14s |
| Frontend gate | `python scripts/check_frontend_integration.py` | **13/13 passed** |
| Live AI gate (Groq) | `python scripts/check_ai_integration.py` | **6/6 operations**, `used_mock=false` |
| PostgreSQL 16 (6 Nov 2026) | `pytest -q` with `TEST_DATABASE_URL` | **177 passed** - not repeated |
| Docker Compose (27 Oct 2026) | `docker compose up` | verified previously - not rebuilt |

The 7 skips are 6 PostgreSQL-only tests (they run when `TEST_DATABASE_URL` is set) and 1 opt-in
LangGraph memory-checkpointer test whose optional extra is not installed. The only warning is
the deliberate short-key JWT test.

Evidence: `docs/qa/evidence/2026-11-30-pytest-sqlite.txt`,
`docs/qa/evidence/2026-11-30-frontend-integration-gate.txt`,
`docs/qa/evidence/2026-11-30-ai-integration-gate-live-groq.txt`.

### 3.2 Module 6 KPI definitions (Decision D-10 resolved)

| KPI | Definition implemented |
|---|---|
| Conversion rate (FR-046) | `converted_leads / total_leads` over all stored leads; converted means `lifecycle_stage = 'converted'`. |
| Pipeline value (FR-047) | Sum of `annual_revenue` for open leads (prospecting, discovery, qualified, proposal, negotiation). Ranges such as `$50M-$100M` use the midpoint; unparseable amounts are excluded; no currency conversion. |
| Average response time (FR-048) | Mean days from lead creation to the first logged `sales_interactions` record; leads without an interaction are excluded. |
| Average sales cycle (FR-049) | Mean days from lead creation to `leads.converted_at`, set when a lead moves to `converted`; pre-existing converted leads are backfilled from `updated_at`. |

Every metric carries its definition in the API `definition` field. A metric with no supporting
data returns `value: null` with `pending_definition: false`, which the UI renders as
**"No data"**, never as zero. `pending_definition: true` would mean the definition itself is
undecided; none remain in Module 6.

### 3.3 Live analytics result (demo database)

`GET /api/v1/analytics` returned, authenticated against the running API:

| Field | Value |
|---|---|
| total_leads | 11 |
| qualified_leads | 5 |
| converted_leads | 0 |
| conversion_rate | 0.0 (`pending_definition=false`) |
| pipeline_value | 6,000,000.0 (`pending_definition=false`) |
| average_response_time_days | 0.0 (`pending_definition=false`) |
| average_sales_cycle_days | null (`pending_definition=false`) |

The sales cycle is `null` because no lead has converted in the demo data; the UI shows
"No data", not a fabricated value. Evidence:
`docs/qa/evidence/2026-11-30-analytics-live.json`.

### 3.4 Dashboard walkthrough

**With data (API `:8000`, UI `:8501`):** the Analytics page rendered seven KPI cards
(Total prospects, Qualified, Average score, Conversion rate, Pipeline value, Avg response time,
Avg sales cycle), the "KPI definitions (SRS decision D-10)" expander, a seven-column Kanban
board whose counts matched the stored lifecycle stages, qualification bands, the 14-day activity
trend, the follow-ups panel and the narrative-insights section. Pipeline value showed
`$6,000,000`; the sales-cycle card showed "No data". No exception was raised.

**Empty database (isolated API `:8011`, UI `:8502`, fresh DB with one login):** every KPI card
showed "No data" (never zero), all seven Kanban columns rendered empty, and the page displayed
the "No analytics yet" empty state. The isolated instance was stopped and its temporary database
removed afterwards.

Evidence: `docs/qa/evidence/2026-11-30-m6-analytics.txt`.

### 3.5 Module 6 requirement verdicts

| Requirement | Verdict | Evidence |
|---|---|---|
| FR-046 Display conversion rate | **PASS** | `test_analytics_reports_defined_kpis_without_inventing_data` |
| FR-047 Display pipeline value | **PASS** | `test_pipeline_value_sums_parseable_open_lead_revenue`, parser tests |
| FR-048 Display average response time | **PASS** | `test_average_response_time_uses_first_logged_interaction` |
| FR-049 Display average sales cycle | **PASS** | `test_average_sales_cycle_uses_conversion_timestamp` |
| FR-050 KPI cards | **PASS** | Browser walkthrough 30 Nov 2026 - 7 cards |
| FR-051 Kanban pipeline visualisation | **PASS** | Browser walkthrough 30 Nov 2026 - 7 columns, counts match |
| FR-052 Follow-up recommendations panel | **PASS** | `test_follow_ups_are_derived_from_stored_scores`; panel rendered |
| FR-053 Empty-dataset render consistent with DB | **PASS** | `test_empty_dataset_analytics_is_honest`; isolated empty render |

Acceptance criteria `AC-026` to `AC-030` all pass. The full traceability update is in
[`traceability-matrix.md`](traceability-matrix.md).

### 3.6 Schema change

| Item | Detail |
|---|---|
| Migration | `alembic/versions/0002_module6_kpis.py` (revises `0001_canonical_schema`) |
| New columns | `leads.converted_at`; `sales_analytics.average_response_time_days`, `sales_analytics.average_sales_cycle_days` |
| Backfill | Converted leads get `converted_at` from `updated_at` as a documented best effort |
| Verification | `test_schema.py` migration test; generated `init_schema.sql` and `er_diagram.html` regenerated and parity-tested by `test_db_workspace.py` |

---

## 4. What works, demonstrably

1. **Four defined KPIs.** Conversion rate, pipeline value, average response time and average
   sales cycle are computed from stored data and each carries its written definition.
2. **Honest missing data.** Null values render as "No data"; no KPI is fabricated as zero, and
   `pending_definition` is reserved for genuinely undecided definitions (none remain).
3. **Kanban pipeline.** Seven lifecycle columns render with per-stage counts that match the
   stored records.
4. **KPI cards.** Seven cards render on the dashboard and on the Overview pipeline-value card.
5. **Follow-ups and insights.** The follow-up panel is derived from stored scores and the
   insights endpoint labels its output as observations with evidence.
6. **Empty dataset.** A fresh database renders a correct zero-data dashboard with an explicit
   empty state.
7. **Conversion timestamp integrity.** Moving a lead to `converted` sets `converted_at`; later
   edits do not move it; moving back out clears it.
8. **Regression safety.** The full suite grew from 191/7 to 200/7 with no regressions.

---

## 5. What does not work, or was not verified

| # | Limitation | Why | Consequence |
|---|---|---|---|
| 1 | HubSpot contact **read** returns `403` | Private app lacks `crm.objects.contacts.read` (owner action) | Writes work; `check_crm_integration.py` reports FAIL on the contact read. Not claimed as passing |
| 2 | PostgreSQL not re-run this pass | Docker unavailable | SQLite result is current; PostgreSQL evidence is from 6 Nov 2026 |
| 3 | Compose stack not rebuilt this pass | Docker unavailable | Last verification 27 Oct 2026 |
| 4 | No performance figure | Measurement conditions undefined (D-11) | No latency claim is made |
| 5 | No UAT satisfaction score | Survey undefined (D-12) | No satisfaction percentage is claimed |
| 6 | No scoring-accuracy figure | Dataset/metric undefined (D-13) | No accuracy percentage is claimed |

---

## 6. Quality observations

**Strengths**

* The KPI tests assert exact computed values against known fixtures, so a regression in the
  maths (not just the status code) fails the build.
* The honesty rule is enforced by tests: a null KPI rendered as zero, or a fabricated metric,
  would fail the suite.
* The frontend gate now includes an "analytics KPI contract" check, so the dashboard data
  shape cannot silently drift from the API.
* Migration changes are guarded by schema-parity tests and regenerated workspace artefacts.
* The defined/pending distinction keeps "No data" (no supporting records) separate from
  "Not defined" (no agreed formula).

**Weaknesses**

* No one has judged the dashboard's visual polish at multiple viewport sizes; the walkthrough
  captured DOM text and layout, not pixel screenshots.
* The `check_crm_integration.py` gate is red on the HubSpot contact read until the scope is
  fixed; the green signals in this report are the pytest suite, the frontend gate and the AI
  gate, not that script.
* The suite is behavioural, not line-based; no coverage percentage is reported.

---

## 7. Risk assessment for the milestone demonstration

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Reviewer asks why CRM integration is "failing" | Medium | Medium | Explain the HubSpot contacts-read `403` is a scope/config issue; show successful writes and the deals/tasks `200` reads |
| Reviewer asks for a live model call | Low | Low | Show the 30 Nov gate (6/6, `used_mock=false`, live Groq) and the health metadata |
| Reviewer expects a sales-cycle number | Medium | Low | Explain no lead has converted in the demo data; the card correctly shows "No data" |
| Reviewer asks why PostgreSQL was not used | Medium | Low | Show `tests/test_postgres.py` and the 6 Nov run; state the environment limitation |
| Reviewer asks for KPI accuracy | Medium | Medium | Point to the defined formulas and the fixture tests; state that D-13 (accuracy dataset) is open |

---

## 8. Evidence index

| Artifact | Path |
|---|---|
| Pytest, SQLite (200 passed, 7 skipped) | `docs/qa/evidence/2026-11-30-pytest-sqlite.txt` |
| Frontend integration gate (13/13) | `docs/qa/evidence/2026-11-30-frontend-integration-gate.txt` |
| Live AI gate, Groq (6/6, `used_mock=false`) | `docs/qa/evidence/2026-11-30-ai-integration-gate-live-groq.txt` |
| Live analytics response (demo DB) | `docs/qa/evidence/2026-11-30-analytics-live.json` |
| Module 6 verification record (walkthrough, empty render, definitions) | `docs/qa/evidence/2026-11-30-m6-analytics.txt` |
| Pytest, PostgreSQL 16 (177 passed, 6 Nov 2026) | `docs/qa/evidence/2026-11-06-pytest-postgres.txt` |
| Docker Compose verification (27 Oct 2026) | `docs/qa/evidence/2026-10-27-docker-compose-verification.txt` |
| Traceability | [`traceability-matrix.md`](traceability-matrix.md) |
| Test cases | [`test-cases.md`](test-cases.md) |
| Defect log | [`bug-log.md`](bug-log.md) |

---

## 9. Recommendation

**Recommendation: demonstrate Module 6 with the limitations in section 5 stated openly.**

Conditions:

1. Show the Analytics page with the demo data: seven KPI cards, the seven-column Kanban board,
   the follow-ups panel and the KPI-definitions expander.
2. Read out the four written KPI definitions and point to the `definition` field in the API
   response. Do not describe a null KPI as zero.
3. Show the empty-dataset render (or describe it) so the reviewer sees "No data", not a
   fabricated value.
4. State the HubSpot contacts-read `403` plainly; do not claim the CRM read path passes.
5. Do not claim a PostgreSQL run, a Compose rebuild, a latency figure, a satisfaction score or
   an accuracy percentage that was not measured in this pass.
6. Re-run the suite, both gates and the walkthrough after any further merge, and update this
   report.

---

## 10. Sign-off

| Role | Name | Status |
|---|---|---|
| QA / Test Engineer | Mohamed Isharak M | Signed - 30 November 2026 |
| Backend owner | M Doran | Pending |
| Frontend owner | Maheksaba Akbar Shaikh | Done - dashboard walked through 30 Nov 2026 (pixel styling not screenshotted) |
| Database owner | Marri Sai Surekha | Pending - PostgreSQL re-run required |
| AI owner | Mahidhar Reddy | Pending - D-13 accuracy dataset outstanding |
