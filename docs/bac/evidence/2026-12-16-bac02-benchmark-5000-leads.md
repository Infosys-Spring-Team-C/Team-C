Seeding 5000 leads into C:\Users\ishar\AppData\Local\Temp\bac02-bench-encm3qai\bench.db ...
  seeded in 1.1s

## Latency table (in-process TestClient, no network)

| Endpoint | n | avg ms | **p95 ms** | max ms |
|---|---:|---:|---:|---:|
| `/api/v1/leads?page=1&page_size=50` | 40 | 19.1 | **21.0** | 62.8 |
| `/api/v1/leads?page=1&page_size=500` | 40 | 49.0 | **92.8** | 93.1 |
| `/api/v1/analytics` | 40 | 215.3 | **262.0** | 265.5 |
| `/api/v1/follow-ups` | 40 | 30.5 | **33.2** | 75.1 |
| `/api/v1/crm/sync-logs` | 40 | 23.9 | **30.0** | 33.2 |
| `/api/v1/leads/export` | 40 | 289.8 | **325.5** | 337.4 |
| `/api/v1/health` | 40 | 9.5 | **11.6** | 11.7 |
| `GET /api/v1/leads/{id}` | 40 | 13.3 | **15.5** | 23.2 |

## SQL aggregation vs. legacy Python scan (same rows)

| Strategy | avg ms | speed-up |
|---|---:|---:|
| Legacy Python scan (`select(Lead).all()`) | 641.1 | 1.0x |
| SQL aggregation (shipped) | 180.9 | **3.5x** |

Parity: all 19 response fields match the legacy implementation (generated_at excluded).

## EXPLAIN QUERY PLAN (SQLite, `GET /api/v1/leads` default sort)

- SCAN leads USING COVERING INDEX ix_leads_created_at

## EXPLAIN QUERY PLAN (converted-lead count, partial index)

- SEARCH leads USING COVERING INDEX ix_leads_stage_created (lifecycle_stage=?)

## EXPLAIN QUERY PLAN (sales-cycle KPI, BAC-02 index #3)

- SEARCH leads USING INDEX ix_leads_stage_created (lifecycle_stage=?)

Lead count measured: 5000
