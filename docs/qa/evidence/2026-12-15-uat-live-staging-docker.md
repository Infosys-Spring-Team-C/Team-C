# Live UAT run

- **Executed:** 2026-12-15 06:57:44 UTC
- **Target:** `http://127.0.0.1:8000`
- **Operator:** `uat.staging.admin@example.com`
- **Workflows:** 25
- **Result:** 25 passed, 0 partial, 0 failed

| ID | Workflow | Requirement | Status | ms |
|---|---|---|---|---|
| UAT-01 | Health and readiness | NFR-011 | **PASS** | 8 |
| UAT-02 | Administrator can sign in | FR-001 / D-04 | **PASS** | 125 |
| UAT-03 | Wrong password is refused | NFR-005 | **PASS** | 109 |
| UAT-04 | Unauthenticated access is refused | NFR-005 | **PASS** | 7 |
| UAT-05 | Create a prospect manually | FR-001, FR-009 | **PASS** | 32 |
| UAT-06 | Duplicate detection | FR-008 | **PASS** | 25 |
| UAT-07 | List, search and paginate prospects | FR-002 | **PASS** | 34 |
| UAT-08 | Move a prospect between lifecycle stages | FR-005 | **PASS** | 26 |
| UAT-09 | Import prospects from CSV | FR-007, FR-008 | **PASS** | 35 |
| UAT-10 | Invalid input is rejected cleanly | AC-005 | **PASS** | 12 |
| UAT-11 | Company intelligence is generated and stored | FR-011..FR-016 | **PASS** | 6965 |
| UAT-12 | Outreach is generated, edited and retrieved | FR-019..FR-026 | **PASS** | 4261 |
| UAT-13 | Send hand-off is honest, never faked | FR-024 / D-05 | **PASS** | 42 |
| UAT-14 | Lead score is explainable and honest | FR-028..FR-031 | **PASS** | 54 |
| UAT-15 | Next-best-action recommendation | FR-032 | **PASS** | 13004 |
| UAT-16 | Conversation notes are summarised and stored | FR-036..FR-039 | **PASS** | 2033 |
| UAT-17 | CRM sync fails safely and is logged | FR-043, FR-045 | **PASS** | 65 |
| UAT-18 | Dashboard KPIs are computed or honestly withheld | FR-046..FR-050 | **PASS** | 46 |
| UAT-19 | Follow-up panel data | FR-052 | **PASS** | 18 |
| UAT-20 | Role-based access control | NFR-005 | **PASS** | 266 |
| UAT-21 | Delete a prospect | FR-004 | **PASS** | 32 |
| UAT-22 | CRM field mappings cover both providers | FR-040 | **PASS** | 33 |
| UAT-23 | Simulated CRM sync covers contact, activity and deal stage | FR-041..FR-043 | **PASS** | 135 |
| UAT-24 | An invalid CRM operation is refused and not audited | FR-041, AC-024 | **PASS** | 94 |
| UAT-25 | Conversations page data contract | FR-044, AC-023 | **PASS** | 19701 |

## Detail

### UAT-01 - Health and readiness (PASS)

- health={"ai_backend": "external", "ai_mode": "live-model", "ai_model": "openai/gpt-oss-120b", "ai_note": "", "ai_provider": "groq", "ai_status": "ok", "ai_used_mock": false, "auth_enabled": true, "database": "ok", "database_dialect": "postgresql", "registration_enabled": true, "status": "ok", "version": "1.0.0"}

### UAT-02 - Administrator can sign in (PASS)

- token_type=bearer expires_in=7200
- me={"created_at": "2026-12-15T06:36:19.489184Z", "email": "uat.staging.admin@example.com", "full_name": "UAT Staging Admin", "id": 2, "is_active": true, "role": "admin"}

### UAT-03 - Wrong password is refused (PASS)

- body={"detail":"Incorrect email or password.","code":"invalid_credentials","meta":null}

### UAT-04 - Unauthenticated access is refused (PASS)

- body={"detail":"Not authenticated.","code":"not_authenticated","meta":null}

### UAT-05 - Create a prospect manually (PASS)

- created lead id=53 stage=qualified status=Active

### UAT-06 - Duplicate detection (PASS)

- duplicate-check={"is_duplicate": true, "match_reason": "email", "matched_lead_id": "53"}

### UAT-07 - List, search and paginate prospects (PASS)

- X-Total-Count=49 X-Page=1 X-Page-Size=5
- search returned 3 row(s)

### UAT-08 - Move a prospect between lifecycle stages (PASS)

- stage=proposal status=Active

### UAT-09 - Import prospects from CSV (PASS)

- import report={"filename": "uat-leads.csv", "imported": 2, "duplicates": 1, "invalid": 0, "total_rows": 3, "errors": [{"row": 4, "error": "email already belongs to lead 53"}], "duplicate_rows": [4], "skipped": 1}

### UAT-10 - Invalid input is rejected cleanly (PASS)

- body={"detail":"Request validation failed.","code":"validation_error","meta":null,"errors":[{"loc":["body","company_name"],"msg":"String should have at least 1 character","type":"string_too_short"},{"loc":

### UAT-11 - Company intelligence is generated and stored (PASS)

- provider=groq needs=4 opportunities=3
- persisted insight rows=1

### UAT-12 - Outreach is generated, edited and retrieved (PASS)

- campaign id=52 channel=Email body_chars=559
- draft edit accepted
- history rows=1

### UAT-13 - Send hand-off is honest, never faked (PASS)

- mode=file configured=True hand-off=Mailto redirect prepared; your email client will send the message.

### UAT-14 - Lead score is explainable and honest (PASS)

- score=80 priority=hot probability=None factors=8 dimensions=['decision readiness', 'engagement', 'fit', 'intent'] model=external:rule-based
- latest score id=61

### UAT-15 - Next-best-action recommendation (PASS)

- priority=High timing='Within 2 business days'
- channel field(s) present: ['suggested_channel']

### UAT-16 - Conversation notes are summarised and stored (PASS)

- summary='During the call with Ada Fernandes, the team discussed a dispatch backlog and driver turnover. Ada agreed to send the cu' points=3 actions=2
- stored interactions=1

### UAT-17 - CRM sync fails safely and is logged (PASS)

- code=crm_not_configured meta={'sync_log_id': 5}
- sync log rows 4 -> 5

### UAT-18 - Dashboard KPIs are computed or honestly withheld (PASS)

- total_leads=51 conversion_rate=0.1569 pipeline_value=1747000000.0 pending=False definition_present=True

### UAT-19 - Follow-up panel data (PASS)

- rows=19 first_priority=hot

### UAT-20 - Role-based access control (PASS)

- created viewer id=4
- viewer write denied with 403
- viewer read allowed
- viewer user administration denied

### UAT-21 - Delete a prospect (PASS)

- delete returned 204 and the record is gone

### UAT-22 - CRM field mappings cover both providers (PASS)

- providers=salesforce,hubspot entities=contact,activity,deal
- operations=['activity_log', 'sync_contact', 'update_stage', 'upsert']
- unknown provider -> 422 invalid_provider

### UAT-23 - Simulated CRM sync covers contact, activity and deal stage (PASS)

- sync_contact: record_type=contact external_id=sim-salesforce-e02f5e2d91
- activity_log: record_type=activity external_id=sim-salesforce-e02f5e2d91
- update_stage: record_type=deal external_id=sim-salesforce-e02f5e2d91
- audit rows verified: [6, 7, 8]

### UAT-24 - An invalid CRM operation is refused and not audited (PASS)

- 422 invalid_operation; sync log rows stayed at 8
- status={"connectivity": "simulated", "recent_failures": 2, "recent_syncs": 8}

### UAT-25 - Conversations page data contract (PASS)

- interaction id=62 points=3 actions=2
- api_compat maps interaction_date -> created_at for the page
