"""BAC-02 benchmark: p95 latency and SQL-aggregation check at 5,000+ leads.

The BAC-02 report measured the staging API at 58 leads, which is too small for
any query plan to matter.  This harness answers the part that measurement could
not: it seeds a throwaway SQLite database with a configurable number of leads
(default 5,000) plus scores, interactions and sync logs, then

1. reports p50/p95/max per endpoint through the real FastAPI app,
2. times the *legacy* Python-scan aggregation against the SQL aggregation
   shipped in ``backend.services.analytics.compute_analytics`` on the same rows,
3. prints ``EXPLAIN QUERY PLAN`` for the list query so the new indexes can be
   seen doing their job.

Nothing here touches a real database: ``DATABASE_URL`` is pointed at a temp
file before the backend is imported, and the whole directory is deleted on exit.

Run from the repository root::

    .venv\\Scripts\\python.exe scripts\\bac02_benchmark.py --leads 5000 --samples 40
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:  # pragma: no cover - script entry point
    sys.path.insert(0, str(REPO_ROOT))

# Must be set before any ``backend.*`` import: the engine is built at import
# time from these values.
_WORKDIR = Path(tempfile.mkdtemp(prefix="bac02-bench-"))
os.environ["DATABASE_URL"] = f"sqlite:///{_WORKDIR / 'bench.db'}"
os.environ.setdefault("JWT_SECRET", "bac02-benchmark-secret-not-a-credential")
os.environ["AUTH_ENABLED"] = "true"
os.environ["CRM_LIVE_ENABLED"] = "false"
os.environ["SALES_GENIE_AI_BACKEND"] = "heuristic"

import time  # noqa: E402  (after the env block on purpose)

from sqlalchemy import func, insert, select, text  # noqa: E402

from backend.config import get_settings  # noqa: E402
from backend.db import (  # noqa: E402
    CRMSyncLog,
    LIFECYCLE_STAGES,
    Lead,
    LeadScore,
    OutreachCampaign,
    SalesInteraction,
    SessionLocal,
    User,
    init_db,
    utcnow,
)
from backend.security import create_access_token, hash_password  # noqa: E402
from backend.services.analytics import (  # noqa: E402
    QUALIFIED_STAGES,
    compute_analytics,
    latest_score_ids,
    parse_revenue_amount,
)

INDUSTRIES = ("fintech", "healthcare", "retail", "manufacturing", "logistics", "education")
REVENUES = ("$1.2M", "500000", "$50M-$100M", "2.5 million", "unknown", "$850k", "15000000")
SOURCES = ("inbound", "referral", "outbound", "event")

#: Endpoints measured through the app, in report order.
ENDPOINTS: tuple[tuple[str, str], ...] = (
    ("GET /api/v1/leads (page 1, 50)", "/api/v1/leads?page=1&page_size=50"),
    ("GET /api/v1/leads (page_size 500)", "/api/v1/leads?page=1&page_size=500"),
    ("GET /api/v1/analytics (dashboard)", "/api/v1/analytics"),
    ("GET /api/v1/follow-ups", "/api/v1/follow-ups"),
    ("GET /api/v1/crm/sync-logs", "/api/v1/crm/sync-logs"),
    ("GET /api/v1/leads/export (full CSV)", "/api/v1/leads/export"),
    ("GET /api/v1/health (baseline)", "/api/v1/health"),
)


def percentile(values: list[float], fraction: float) -> float:
    """Linear-free percentile: ``sorted[samples * fraction]``.

    Same convention the BAC-02 report used, so the two tables are comparable.
    """
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * fraction))]


def summarise(values: list[float]) -> dict[str, float]:
    return {
        "avg": sum(values) / len(values),
        "p50": percentile(values, 0.50),
        "p95": percentile(values, 0.95),
        "max": max(values),
    }


def seed(user_count: int, lead_count: int) -> tuple[str, int]:
    """Populate the throwaway database; returns ``(admin_email, lead_id_sample)``."""
    init_db()
    db = SessionLocal()
    try:
        admin = User(
            email="bench.admin@example.com",
            full_name="Benchmark Admin",
            password_hash=hash_password("not-a-real-password-0123456789"),
            role="admin",
            is_active=True,
        )
        db.add(admin)
        db.flush()

        now = utcnow()
        lead_rows = []
        for index in range(lead_count):
            # Spread creation across the 14-day trend window (and a little
            # beyond it) so the trend query has work to do.
            created = now - timedelta(days=index % 18, minutes=index % 720)
            email = f"bench{index}@example.com"
            lead_rows.append(
                {
                    "company_name": f"Benchmark Co {index}",
                    "contact_name": f"Contact {index}",
                    "email": email,
                    "email_key": email,
                    "phone": f"+1000{index:07d}",
                    "industry": INDUSTRIES[index % len(INDUSTRIES)],
                    "lifecycle_stage": LIFECYCLE_STAGES[index % len(LIFECYCLE_STAGES)],
                    "annual_revenue": REVENUES[index % len(REVENUES)],
                    "lead_source": SOURCES[index % len(SOURCES)],
                    "website": f"https://bench{index}.example.com",
                    "company_size": "51-200",
                    "owner_id": admin.id,
                    "created_at": created,
                    "updated_at": created,
                }
            )
        # Chunked bulk insert: 5,000 single-row ORM adds would dominate runtime.
        for start in range(0, len(lead_rows), 1000):
            db.execute(insert(Lead), lead_rows[start : start + 1000])
        db.flush()

        lead_ids = list(db.scalars(select(Lead.id)).all())

        score_rows = [
            {
                "lead_id": lead_id,
                "score": (lead_id * 37) % 101,
                "priority_level": ("hot", "warm", "cold")[lead_id % 3],
                "fit_score": (lead_id * 11) % 101,
                "intent_score": (lead_id * 13) % 101,
                "engagement_score": (lead_id * 17) % 101,
                "decision_readiness_score": (lead_id * 19) % 101,
                "model_version": "heuristic-v1",
                "created_at": now - timedelta(hours=lead_id % 96),
            }
            for lead_id in lead_ids[: int(lead_count * 0.7)]
        ]
        db.execute(insert(LeadScore), score_rows)

        interaction_rows = [
            {
                "lead_id": lead_id,
                "interaction_type": "call",
                "interaction_date": now - timedelta(hours=lead_id % 240),
                "transcript": "",
                "summary": f"Benchmark interaction {lead_id}",
                "key_points": [],
                "action_items": [],
            }
            for lead_id in lead_ids[::3][: int(lead_count * 0.4)]
        ]
        db.execute(insert(SalesInteraction), interaction_rows)

        sync_rows = [
            {
                "lead_id": lead_id,
                "provider": ("salesforce", "hubspot")[lead_id % 2],
                "entity_type": "lead",
                "operation": "upsert",
                "external_record_id": "",
                "status": ("success", "failed", "success")[lead_id % 3],
                "request_metadata": {},
                "response_metadata": {},
                "error_message": "",
                "attempt_count": 1,
                "created_at": now - timedelta(minutes=lead_id % 1440),
                "updated_at": now,
            }
            for lead_id in lead_ids[:400]
        ]
        db.execute(insert(CRMSyncLog), sync_rows)

        db.commit()
        return admin.email, lead_ids[0]
    finally:
        db.close()


def legacy_compute_analytics(db, settings):
    """Verbatim copy of ``compute_analytics`` as it stood before BAC-02.

    Kept here (not in ``backend/``) as the comparison baseline: it is the exact
    O(N) behaviour BAC-02 identified as the scalability risk -- every KPI, the
    chart payload and the follow-up panel, so both sides of the comparison do
    identical work and the timing ratio is honest.  It returns the same
    ``AnalyticsResponse`` so every field can be compared, not just a subset.
    """
    from collections import Counter

    from backend.schemas import AnalyticsResponse, MetricValue
    from backend.services.analytics import (
        CONVERSION_RATE_DEFINITION,
        PIPELINE_VALUE_DEFINITION,
        RESPONSE_TIME_DEFINITION,
        SALES_CYCLE_DEFINITION,
        _average_days,
        build_follow_ups,
    )

    leads = db.scalars(select(Lead)).all()
    total = len(leads)
    qualified = sum(1 for lead in leads if lead.lifecycle_stage in QUALIFIED_STAGES)
    converted = sum(1 for lead in leads if lead.lifecycle_stage == "converted")

    latest = latest_score_ids()
    scores = list(
        db.scalars(select(LeadScore.score).where(LeadScore.id.in_(select(latest.c.id)))).all()
    )
    average_score = round(sum(scores) / len(scores), 1) if scores else None

    stage_counts = Counter(lead.lifecycle_stage for lead in leads)
    pipeline = [
        {"stage": stage, "count": stage_counts.get(stage, 0)} for stage in LIFECYCLE_STAGES
    ]

    bands = {"0-44": 0, "45-69": 0, "70-100": 0}
    for score in scores:
        if score >= 70:
            bands["70-100"] += 1
        elif score >= 45:
            bands["45-69"] += 1
        else:
            bands["0-44"] += 1
    score_distribution = [{"band": band, "count": count} for band, count in bands.items()]

    today = utcnow().date()
    trend = []
    for offset in range(13, -1, -1):
        day = today - timedelta(days=offset)
        created = sum(1 for lead in leads if lead.created_at and lead.created_at.date() == day)
        trend.append({"date": day.isoformat(), "activity": created})

    open_amounts = [
        amount
        for lead in leads
        if lead.lifecycle_stage not in ("converted", "lost")
        for amount in (parse_revenue_amount(lead.annual_revenue),)
        if amount is not None
    ]
    pipeline_value = round(sum(open_amounts), 2) if open_amounts else None

    value_by_stage: dict[str, float] = {}
    for lead in leads:
        if lead.lifecycle_stage in ("converted", "lost"):
            continue
        amount = parse_revenue_amount(lead.annual_revenue)
        if amount is not None:
            value_by_stage[lead.lifecycle_stage] = (
                value_by_stage.get(lead.lifecycle_stage, 0.0) + amount
            )
    pipeline_value_by_stage = [
        {"stage": stage, "value": round(value_by_stage[stage], 2)}
        for stage in ("prospecting", "discovery", "qualified", "proposal", "negotiation")
        if value_by_stage.get(stage)
    ]

    scored_rows = db.execute(
        select(Lead, LeadScore)
        .join(Lead, Lead.id == LeadScore.lead_id)
        .where(LeadScore.id.in_(select(latest.c.id)))
    ).all()
    scored_leads = [
        {
            "lead_id": lead.id,
            "company_name": lead.company_name,
            "stage": lead.lifecycle_stage,
            "industry": lead.industry,
            "score": score.score,
            "priority": score.priority_level,
            "fit": score.fit_score,
            "intent": score.intent_score,
            "engagement": score.engagement_score,
            "decision": score.decision_readiness_score,
            "revenue": parse_revenue_amount(lead.annual_revenue),
        }
        for lead, score in scored_rows
    ]

    first_interactions = dict(
        db.execute(
            select(SalesInteraction.lead_id, func.min(SalesInteraction.interaction_date))
            .group_by(SalesInteraction.lead_id)
        ).all()
    )
    average_response_time = _average_days(
        [
            (lead.created_at, first_interactions.get(lead.id))
            for lead in leads
            if first_interactions.get(lead.id) is not None
        ]
    )
    average_sales_cycle = _average_days(
        [
            (lead.created_at, lead.converted_at)
            for lead in leads
            if lead.lifecycle_stage == "converted" and lead.converted_at is not None
        ]
    )

    follow_ups = build_follow_ups(db)

    return AnalyticsResponse(
        source="database",
        is_demo=False,
        generated_at=utcnow(),
        total_leads=total,
        qualified_leads=qualified,
        converted_leads=converted,
        average_lead_score=average_score,
        conversion_rate=MetricValue(
            value=round(converted / total, 4) if total else None,
            definition=CONVERSION_RATE_DEFINITION,
        ),
        pipeline_value=MetricValue(value=pipeline_value, definition=PIPELINE_VALUE_DEFINITION),
        average_response_time_days=MetricValue(
            value=average_response_time, definition=RESPONSE_TIME_DEFINITION
        ),
        average_sales_cycle_days=MetricValue(
            value=average_sales_cycle, definition=SALES_CYCLE_DEFINITION
        ),
        outreach_activity=db.scalar(select(func.count()).select_from(OutreachCampaign)) or 0,
        sent_campaigns=(
            db.scalar(
                select(func.count())
                .select_from(OutreachCampaign)
                .where(OutreachCampaign.status == "sent")
            )
            or 0
        ),
        interactions_logged=db.scalar(select(func.count()).select_from(SalesInteraction)) or 0,
        pipeline_distribution=pipeline,
        lead_score_distribution=score_distribution,
        activity_trend=trend,
        pipeline_value_by_stage=pipeline_value_by_stage,
        scored_leads=scored_leads,
        follow_up_tasks=len(follow_ups),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--leads", type=int, default=5000)
    parser.add_argument("--samples", type=int, default=40)
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--repeats", type=int, default=3, help="aggregation timings to average")
    args = parser.parse_args()

    from fastapi.testclient import TestClient

    from backend.api import create_app

    print(f"Seeding {args.leads} leads into {_WORKDIR / 'bench.db'} ...", flush=True)
    started = time.perf_counter()
    admin_email, sample_lead_id = seed(1, args.leads)
    print(f"  seeded in {time.perf_counter() - started:.1f}s", flush=True)

    settings = get_settings()
    # ``sub`` is the user's e-mail address: ``deps.get_current_user`` looks the
    # principal up with ``select(User).where(User.email == subject)``.
    token, _ = create_access_token(admin_email, "admin", settings)
    headers = {"Authorization": f"Bearer {token}"}

    client = TestClient(create_app())

    # ---------------------------------------------------------------- latency
    print()
    print("## Latency table (in-process TestClient, no network)")
    print()
    print("| Endpoint | n | avg ms | **p95 ms** | max ms |")
    print("|---|---:|---:|---:|---:|")
    for label, path in ENDPOINTS:
        samples: list[float] = []
        status = None
        for attempt in range(args.samples + args.warmup):
            begin = time.perf_counter()
            response = client.get(path, headers=headers)
            elapsed = (time.perf_counter() - begin) * 1000
            status = response.status_code
            if attempt >= args.warmup:
                if status != 200:
                    print(f"| `{path}` | - | - | - | **HTTP {status}** |")
                    break
                samples.append(elapsed)
        else:
            stats = summarise(samples)
            print(
                f"| `{path}` | {len(samples)} | {stats['avg']:.1f} | "
                f"**{stats['p95']:.1f}** | {stats['max']:.1f} |"
            )

    # Detail endpoint uses the seeded sample id.
    samples = []
    detail_status = None
    for attempt in range(args.samples + args.warmup):
        begin = time.perf_counter()
        response = client.get(f"/api/v1/leads/{sample_lead_id}", headers=headers)
        elapsed = (time.perf_counter() - begin) * 1000
        detail_status = response.status_code
        if attempt >= args.warmup and response.status_code == 200:
            samples.append(elapsed)
    if samples:
        stats = summarise(samples)
        print(
            f"| `GET /api/v1/leads/{{id}}` | {len(samples)} | {stats['avg']:.1f} | "
            f"**{stats['p95']:.1f}** | {stats['max']:.1f} |"
        )
    else:
        print(f"| `GET /api/v1/leads/{{id}}` | - | - | - | **HTTP {detail_status}** |")

    # --------------------------------------------------- aggregation strategy
    print()
    print("## SQL aggregation vs. legacy Python scan (same rows)")
    print()
    db = SessionLocal()
    try:
        legacy_times: list[float] = []
        for _ in range(args.repeats):
            begin = time.perf_counter()
            legacy_result = legacy_compute_analytics(db, settings)
            legacy_times.append((time.perf_counter() - begin) * 1000)

        modern_times: list[float] = []
        for _ in range(args.repeats):
            begin = time.perf_counter()
            modern_result = compute_analytics(db, settings)
            modern_times.append((time.perf_counter() - begin) * 1000)

        legacy_ms = sum(legacy_times) / len(legacy_times)
        modern_ms = sum(modern_times) / len(modern_times)
        print("| Strategy | avg ms | speed-up |")
        print("|---|---:|---:|")
        print(f"| Legacy Python scan (`select(Lead).all()`) | {legacy_ms:.1f} | 1.0x |")
        print(f"| SQL aggregation (shipped) | {modern_ms:.1f} | **{legacy_ms / modern_ms:.1f}x** |")
        print()

        # Same answers, not just the same speed: every field of the response is
        # compared, so a KPI that silently changed meaning fails the run.
        fields = [name for name in type(modern_result).model_fields if name != "generated_at"]
        mismatches = [
            f"{name}: legacy={getattr(legacy_result, name)!r}\n"
            f"{' ' * (len(name) + 10)}sql ={getattr(modern_result, name)!r}"
            for name in fields
            if getattr(legacy_result, name) != getattr(modern_result, name)
        ]
        if mismatches:
            print("**PARITY FAILURES:**")
            for line in mismatches:
                print(f"- {line}")
            return 1
        print(
            f"Parity: all {len(fields)} response fields match the legacy "
            "implementation (generated_at excluded)."
        )
    finally:
        db.close()

    # ------------------------------------------------------------- index use
    print()
    print("## EXPLAIN QUERY PLAN (SQLite, `GET /api/v1/leads` default sort)")
    print()
    db = SessionLocal()
    try:
        plan = db.execute(
            text(
                "EXPLAIN QUERY PLAN SELECT id FROM leads "
                "ORDER BY created_at DESC, id DESC LIMIT 50"
            )
        ).all()
        for row in plan:
            print(f"- {row[-1]}")
        plan_count = db.execute(
            text("EXPLAIN QUERY PLAN SELECT COUNT(*) FROM leads WHERE lifecycle_stage = 'converted'")
        ).all()
        print()
        print("## EXPLAIN QUERY PLAN (converted-lead count, partial index)")
        print()
        for row in plan_count:
            print(f"- {row[-1]}")

        plan_cycle = db.execute(
            text(
                "EXPLAIN QUERY PLAN SELECT created_at, converted_at FROM leads "
                "WHERE lifecycle_stage = 'converted' AND converted_at IS NOT NULL"
            )
        ).all()
        print()
        print("## EXPLAIN QUERY PLAN (sales-cycle KPI, BAC-02 index #3)")
        print()
        for row in plan_cycle:
            print(f"- {row[-1]}")
    finally:
        db.close()

    print()
    print(f"Lead count measured: {args.leads}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    finally:
        import shutil

        shutil.rmtree(_WORKDIR, ignore_errors=True)
