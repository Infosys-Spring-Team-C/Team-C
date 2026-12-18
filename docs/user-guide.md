# SalesGenie AI — User Guide (Streamlit app)

**App URL:** <http://127.0.0.1:8501> (the Compose stack must be running — see
[`docs/deployment-guide.md`](deployment-guide.md)). Every screen reads and writes through the
FastAPI backend; the UI never invents data. Sign in with **your staging admin account** or any
account your administrator created for you — no credentials are stored in this document.

---

## 1. Sign in and roles

* The first load shows the **Welcome to SalesGenie** card. Choose **Sign in** (email + password)
  or, when the backend reports `registration_enabled`, **Create account** (full name, email,
  password ≥ 8 non-blank characters, confirmation).
* New self-service accounts always start as **rep**; an administrator can change roles later.
  When registration is disabled the caption tells you to ask the backend administrator.
* The token lives in this browser session only; **Sign out** (sidebar) clears it and all cached data.

| Role | What you can do |
|---|---|
| `admin` | Everything, plus user administration (create users, change roles/disable) |
| `manager` | Write, delete leads, persist analytics snapshots |
| `rep` | Write business data (leads, scores, outreach, conversations, CRM sync); no delete, no user admin |
| `viewer` | Read-only auditor: sees all records but can never change one |

## 2. The sidebar (every screen)

Navigation buttons (**Overview, Leads, Lead Intelligence, Outreach Studio, Conversations,
Analytics**), the **Active prospect** picker used by the screen you are on, **Refresh data**
(reloads leads/health/analytics/follow-ups), the backend status card (scoring engine, model, and
a warning when output comes from the deterministic demo provider), a **Connection** expander to
override the API base URL, your name/role, and **Sign out**. On phones use the **Page** selector
plus the **Account & actions** expander.

## 3. Overview

* **KPI cards:** Total prospects, Qualified (stage qualified or later), Average score,
  Conversion rate, Pipeline value. Undefined metrics read "n/a"/"No data" rather than `0`.
* **Pipeline by stage** and **Qualification bands** (Qualified 70+, Nurture 45–69, Low <45) charts.
* **Recent prospects** (newest six) with **Open leads workspace**.
* **Follow-ups** — the top open recommendations from stored scores, each with a priority badge.
* **Recent activity** — leads created per day over the last 14 days.
* If analytics fail to load you get a "Partial data" warning; qualification figures stay blank.

## 4. Leads (tabs: Directory · Add lead · Import CSV)

* **Directory:** search by company/contact/email, filter by **Industry** and **Stage**, see
  "N of M prospects", then **Export CSV** — downloads exactly the rows currently shown as
  `salesgenie_leads.csv`. Click a row to open the detail card (score band badge, industry,
  size, funding, stage) with jump buttons: **Open intelligence**, **Write outreach**,
  **Summarise a call**.
* **Add lead:** required Company name, Contact name and a valid business email; optional phone,
  industry, company size, funding stage, pipeline stage (New → Proposal Sent) and core need.
  Validation messages appear inline; success shows "Prospect saved." toast.
* **Import CSV:** **Download template** first. `company_name` is required; industry, contact,
  email, phone, company_size, funding_stage and business_need are optional. The file is previewed
  (first six rows) before **Import valid rows**; rejected and duplicate rows are listed in a
  per-row report and the batch never aborts on a bad row.

## 5. Lead Intelligence

1. Pick a prospect, then **Compute score** (qualification) and/or **Analyse company** (research).
2. **Qualification card:** score `/100` with band badge, the **conversion probability** as a
   percentage with an attribution note naming the provider/model rationale and confidence — or,
   when no calibrated model exists, a clearly labelled uncalibrated **Conversion outlook**
   (High/Medium/Low band), plus the **Recommended next action** and model version.
3. **Score factors** table (weight, value, points, signal) with a *Why each factor scored this
   way* expander, and a **Signals and gaps** expander (positive / negative / missing).
4. **Company intelligence:** company overview, **Supplied facts** (badge "Backend record")
   separated from **Generated hypotheses** (badge "Validate in discovery"), product/industry fit,
   buyer relevance, discovery questions, and a qualification/confidence caption.

## 6. Outreach Studio

* **Left:** stored score with dimension bars (Fit, Intent, Engagement, Decision readiness), then
  **Load strategy** → priority badge, recommended action, timing, channel and content strategy
  (this call performs a live LLM request and can take ~10 s — see [troubleshooting](#10-troubleshooting-faq)).
* **Right — Draft form:** Tone, Length, Channel (cold email, follow-up, LinkedIn message, call
  script, short message), Goal, Product/service, Industry context, Call to action and Known pain
  points → **Generate draft**, or **Regenerate variation** for a new version.
* **Subject** and **Message** are editable after generation; the caption shows word/character
  count plus draft #, status, engine, provider and model. A demo-provider warning appears when
  `used_mock` is set.
* **Actions:** *Copy message* (expander), **Save draft** (persisted against the prospect),
  **Record as sent** (status → sent, explicitly "No e-mail was transmitted by this build"), and
  **Send email** — the honest mailto hand-off: the send is recorded, then your own email client
  opens pre-filled. If delivery is disabled the button explains that nothing will be sent.

## 7. Conversations

* **New summary:** interaction type (call/meeting/demo/email/note) + transcript and/or notes →
  **Summarise**. The backend extracts only what the text contains.
* **Latest summary:** Summary, Key points, Action items (action/owner/due) and Suggested follow-up.
* **CRM sync status:** Connectivity, Syncs (24 h), Failures (24 h), per-provider state and a note.
* **Run a sync:** provider (Salesforce/HubSpot) + workflow (Contact added/updated, Activity logged,
  Deal stage moved, Upsert contact). With live credentials a **Simulate sync** checkbox lets you
  stay on the local audit path. The result card shows provider, operation, status and record id.
* **Field mapping** table (canonical field → CRM field) for the selected provider/entity.
* **Recent activity** feed merges conversation summaries and CRM sync attempts for this prospect
  (including error text), then **History** expanders and **Follow-ups for this prospect**.

## 8. Analytics

Seven KPI cards (Total, Qualified, Average score, Conversion rate, Pipeline value, Avg response
time, Avg sales cycle) with a **KPI definitions** expander (SRS D-10); a Kanban **Sales pipeline**
by lifecycle stage; qualification bands; 14-day activity; leads by industry and by source;
pipeline value by stage; engagement activity; five score-profile charts (score vs revenue, spread
by stage, score distribution with 45/70 rules, pipeline composition, fit × intent matrix); a
read-only **Follow-ups** table; and **Generate insights** for narrative observations, each with
evidence and a caveat.

## 9. CRM sync — how it works, and what you will see

* **Simulated by default.** Live sync needs `CRM_LIVE_ENABLED=true` **and** the provider's
  credentials in `.env` (see the deployment guide). The UI reads `GET /api/v1/crm/status` and
  switches wording automatically; without credentials the button reads *Run simulated sync* and
  no Salesforce/HubSpot request is made.
* **Salesforce tokens rotate (~2 h, free tier).** When the token expires the sync fails: you get
  an error toast that names the provider **and** the cause (for example
  `salesforce: 401 INVALID_SESSION_ID …`) instead of a bare transport message, and a **failed**
  entry appears in the Conversations *Recent activity* feed and in `GET /api/v1/crm/sync-logs`.
  Recovery: mint a fresh token, update `SALESFORCE_ACCESS_TOKEN` in `.env`, restart the `api`
  service. A rejected *non-existent* lead may leave no audit row (known issue — see
  [`docs/known-issues.md`](known-issues.md)).
* **HubSpot:** live sync was verified manually on 15 December 2026; failures surface the same way
  with a `hubspot:` prefixed cause in the toast and the sync log.

## 10. Troubleshooting FAQ

1. **The page is blank or half-rendered** — hard refresh (`Ctrl+Shift+R` / `Ctrl+F5`) to clear the
   cached Streamlit bundle; if it persists, use *Refresh data* in the sidebar.
2. **A CRM sync returns 502** — read the toast: it names the provider and the real cause. Then
   check Conversations → *Recent activity* and `GET /api/v1/crm/sync-logs` for the failed attempt.
3. **My score shows a band, not a percentage** — the lead was scored before the live model
   existed. Open Lead Intelligence and press **Compute score** again to refresh it.
4. **Export CSV is empty** — the button exports exactly what your filters show; clear the search,
   industry and stage filters first.
5. **Ports 8000/8501 are already in use** — another stack is holding them; stop it
   (`docker compose down`) or free the port, then `docker compose up -d`.
6. **Sidebar says "Backend offline"** — the API is not reachable. Start the stack, or correct the
   API base URL in the sidebar **Connection** expander and click *Apply URL*.
7. **No "Create account" option** — self-service registration is disabled; ask your staging
   administrator to create your account.
