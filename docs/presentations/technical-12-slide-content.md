# SalesGenie AI — 12-Slide Presentation Content

Plain-language bullet content for the technical panel. Every claim reflects the actual
implementation; figures were measured, not estimated.

---

Slide 1 — Title

Purpose: introduce the project, the team and the scope.

- SalesGenie AI — an AI-powered sales assistant and lead-intelligence platform
- Infosys Springboard · Team-C · six modules delivered across four milestones
- Team: Mohamed Isharak M (Project Lead & QA) · M Doran (Backend) · Mahek Shaba (Frontend) · Mahidhar Reddy (AI/ML) · Sai Sureka (Database/DevOps)
- Full-stack build: web UI, REST API, database, AI layer and CRM integration — containerised and demo-ready

---

Slide 2 — Problem Statement

Purpose: the operational problems the platform solves.

- Prospect data is scattered across spreadsheets — duplicates and inconsistent stages
- Lead research is slow — every prospect researched manually from scratch
- Outreach writing is repetitive — personalisation at volume is hard to sustain
- Prioritisation is subjective — teams guess which leads deserve attention first
- Conversation context is lost — meeting notes rarely become structured action items
- No real-time visibility — management cannot see pipeline health or follow-up obligations

---

Slide 3 — Proposed Solution & Objectives

Purpose: what was delivered and how success is measured.

- One platform covering the full sales workflow: leads → intelligence → outreach → scoring → conversations → analytics
- Objectives: ≥95% of records manageable through the UI/API, milestone sign-off, ≥85% UAT satisfaction, AI responses under 5 seconds
- Honesty-first design: when a number cannot be justified, the system shows "not available" instead of inventing one
- Every capability ships with its own test evidence — status and proof travel together

---

Slide 4 — System Architecture

Purpose: how the system is structured end to end.

- Three-layer design: presentation (web UI) → application (REST API) → data (database)
- The UI talks to the API over HTTP with a login token; the database is never exposed directly
- The AI layer sits behind a fixed contract — the AI provider can be swapped without touching business logic
- Everything runs in Docker: database, API and UI as three health-checked services
- Architecture diagram and an auto-generated entity-relationship diagram ship with the repository

---

Slide 5 — Technology Stack

Purpose: the exact technologies in production and why each is there.

- Backend: Python + FastAPI + SQLAlchemy (ORM) + Alembic (database migrations)
- AI: LangGraph orchestration with a live Groq large-language model; OpenAI and Gemini adapters ready but unused
- Frontend: Streamlit — a pure API client with no database access and no AI keys
- Data: PostgreSQL 16 as the primary store, SQLite for lightweight development runs
- DevOps: Docker Compose, GitHub Actions CI, Locust load-testing harness

---

Slide 6 — Backend Architecture

Purpose: the request path, API surface and error contract.

- FastAPI application factory with a strict three-layer structure: routes → business logic → data access
- 53 REST endpoints grouped into 7 modules: authentication, leads, intelligence, outreach, scoring, conversations, analytics
- Every request and response is schema-validated — bad input is rejected before it reaches the database
- One consistent error format across the whole API: message, machine-readable code and context — clients always know exactly what went wrong
- Interactive Swagger documentation generated automatically, backed by a Postman collection for contract testing

---

Slide 7 — AI Intelligence Architecture

Purpose: how the AI is wired, validated and kept honest.

- A single intelligence contract defines what the app asks of AI — the engine behind it can be replaced freely
- LangGraph orchestrates a 7-agent pipeline: research → qualification → outreach → follow-up → conversion → conversation → sales insights
- Multi-provider design; deployed with Groq as the live provider — every execution records which provider ran and whether it was live
- Every AI answer is validated against a strict schema — malformed output is rejected, never saved
- Centralised prompt templates with injection defences: user-supplied text is treated as untrusted data, not instructions
- Graceful fallback: if the AI is unavailable, scoring degrades to a deterministic rule-based engine — and the system never fabricates a number

---

Slide 8 — CRM Integration & Data Flow

Purpose: the end-to-end data flow and an honest implemented-vs-optional boundary.

- Full lead lifecycle: prospecting → discovery → qualified → proposal → negotiation → converted / lost
- CSV import with validation, duplicate detection and per-row error reporting — one bad row never aborts the batch
- CSV export with filters, streamed so large exports stay fast
- Two-mode CRM synchronisation: a safe simulator by default; live Salesforce and HubSpot when credentials are configured — every attempt is audited
- Resilient delivery: up to 3 retries with exponential backoff, respects rate-limit signals, fails fast on authentication errors
- Honest boundary: implemented and verified (AI, live CRM sync, audit trail) vs optional (email hand-off mode, manual Salesforce token refresh)

---

Slide 9 — Security & Reliability

Purpose: the controls in place and the honest status of the one critical finding.

- JWT authentication with expiry; role-based access across four roles: admin, manager, rep, viewer
- Passwords hashed with PBKDF2 at 260,000 iterations — never stored in plaintext, no hardcoded credentials
- Schema validation on every endpoint; least privilege enforced per role; self-registration locked to the lowest role
- Object-level authorization: users can only access their own records — an internal security audit found an cross-owner access flaw, which was fixed, deployed and re-verified (cross-user access now returns "not found")
- Reliability: timeouts, retries, health checks and honest error codes throughout the stack

---

Slide 10 — Testing & Validation

Purpose: the actual evidence behind every claim, including what does not exist.

- 287 tests across 21 test modules — latest run: 280 passed, 7 skipped, 0 failed (4 minutes 19 seconds)
- Mix of unit tests, API integration tests, security regression tests and schema-drift checks
- Dual-database strategy: the same suite verified on both SQLite and PostgreSQL 16
- Continuous integration: 3 parallel jobs — SQLite suite + schema check, PostgreSQL suite, and a committed-credential scan
- End-to-end: 25/25 UAT workflows passed; UI verified through automated app tests and recorded browser walkthroughs (no Playwright suite — stated honestly rather than claimed)
- 92 archived evidence files; 20 defects logged, 18 closed, 0 reopened

---

Slide 11 — Results & Key Achievements

Purpose: only measurable engineering outcomes.

- Test suite: 280 passed / 0 failed — 100% pass rate on executed tests, 287 tests in the suite
- API performance: 21 ms p95 for the lead list; a full 5,000-row CSV export in 326 ms — 13.6× faster after optimisation
- Load test: 129 requests/second at 50 concurrent users, p95 of 210 ms against a 1,000 ms budget, zero failures
- Bulk import: 240 rows with ~10% deliberately malformed → 217 imported, 16 rejected, 7 duplicates — every row accounted for
- Backup/restore drill: recovery in under 30 seconds (target: under 5 minutes), zero data loss, restore verified table-by-table
- Live integrations: 6/6 AI operations running on the live model; real records created in HubSpot and Salesforce during verification
- Deliverables shipped: 6 backend proof documents, 7 DevOps reports, 8 process documents, plus the complete documentation set

---

Slide 12 — Conclusion & Future Scope

Purpose: the value delivered, the limitations we do not hide, and what comes next.

- Value: a complete, honest, evidence-backed AI sales workspace — every claim traces back to a test or a measurement
- Limitations stated openly: no calibrated conversion model yet; one recommendation endpoint is slow (~11 s) because it calls the AI synchronously; Salesforce tokens need manual refresh; CI has not yet run on GitHub
- Future scope: labelled dataset to eventually calibrate conversion estimates, move recommendations off the synchronous path, add security headers and login rate-limiting, add a browser smoke test to CI
- Closing principle: we distinguish "built and tested" from "planned" — that is what makes the numbers trustworthy
