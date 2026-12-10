"""Analytics and follow-up computation.

KPI definitions follow SRS FR-046 .. FR-053.  Decision D-10 is now resolved:
every metric below has a written definition that the schema can support.  When
a metric has no supporting data it is returned as ``null`` with
``pending_definition=false`` and the reason appears in ``definition``; it is
never filled with an invented number or a fabricated zero.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.config import Settings
from backend.db import (
    LIFECYCLE_STAGES,
    TERMINAL_STAGES,
    Lead,
    LeadScore,
    OutreachCampaign,
    SalesInteraction,
    utcnow,
)
from backend.schemas import AnalyticsResponse, FollowUpItem, MetricValue

QUALIFIED_STAGES = {"qualified", "proposal", "negotiation"}
OPEN_STAGES: tuple[str, ...] = tuple(
    stage for stage in LIFECYCLE_STAGES if stage not in TERMINAL_STAGES
)

CONVERSION_RATE_DEFINITION = (
    "converted_leads / total_leads across every stored lead; a lead counts as "
    "converted when lifecycle_stage = 'converted'. Definition approved under SRS D-10."
)
PIPELINE_VALUE_DEFINITION = (
    "Sum of annual_revenue for open leads (prospecting, discovery, qualified, "
    "proposal and negotiation). Ranges such as '$50M-$100M' use the midpoint; "
    "leads without a parseable amount are excluded. Amounts are not converted "
    "between currencies. Definition approved under SRS D-10."
)
RESPONSE_TIME_DEFINITION = (
    "Mean days from the lead record's creation to its first logged sales "
    "interaction (any channel). Leads without an interaction are excluded. "
    "Definition approved under SRS D-10."
)
SALES_CYCLE_DEFINITION = (
    "Mean days from lead creation to the conversion timestamp, set when a lead "
    "moves to 'converted'. Leads converted before the timestamp existed are "
    "backfilled from their last update. Definition approved under SRS D-10."
)

_UNIT_MULTIPLIERS = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}
_AMOUNT_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*([kmb])?"
    r"(?:\s*(?:-|–|—|to)\s*(\d+(?:\.\d+)?)\s*([kmb])?)?"
)


def _as_utc(value: datetime | None) -> datetime | None:
    """Normalise a stored datetime to UTC.

    SQLite drops the offset from ``DateTime(timezone=True)`` values, so a
    naive value is interpreted as UTC (the application always writes UTC).
    """
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def parse_revenue_amount(value: Any) -> float | None:
    """Parse the free-text ``annual_revenue`` field into a number.

    Handles plain numbers, currency symbols and suffixes (``"$1.2M"``), and
    ranges (``"$50M-$100M"`` -> midpoint).  Returns ``None`` when no amount can
    be read, so the caller can exclude the lead rather than guess.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if value >= 0 else None

    text = str(value).strip().lower()
    if not text:
        return None
    for token in (",", "$", "€", "£", "usd", "eur", "gbp"):
        text = text.replace(token, "")
    text = (
        text.replace("billion", "b")
        .replace("million", "m")
        .replace("thousand", "k")
        .strip()
    )

    match = _AMOUNT_RE.search(text)
    if not match:
        return None

    first = float(match.group(1)) * _UNIT_MULTIPLIERS.get(match.group(2) or "", 1)
    if match.group(3) is None:
        return round(first, 2)

    second = float(match.group(3)) * _UNIT_MULTIPLIERS.get(match.group(4) or "", 1)
    return round((first + second) / 2, 2)


def _average_days(pairs: list[tuple[datetime | None, datetime | None]]) -> float | None:
    """Mean non-negative elapsed days; ``None`` when no complete pair exists."""
    values: list[float] = []
    for start, end in pairs:
        start_utc, end_utc = _as_utc(start), _as_utc(end)
        if start_utc is None or end_utc is None:
            continue
        days = (end_utc - start_utc).total_seconds() / 86_400
        if days >= 0:
            values.append(days)
    return round(sum(values) / len(values), 1) if values else None


def latest_score_ids():
    return (
        select(func.max(LeadScore.id).label("id"))
        .group_by(LeadScore.lead_id)
        .subquery()
    )


def compute_analytics(db: Session, settings: Settings) -> AnalyticsResponse:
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
        {"stage": stage, "count": stage_counts.get(stage, 0)}
        for stage in LIFECYCLE_STAGES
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
    trend: list[dict[str, Any]] = []
    for offset in range(13, -1, -1):
        day = today - timedelta(days=offset)
        created = sum(1 for lead in leads if lead.created_at and lead.created_at.date() == day)
        trend.append({"date": day.isoformat(), "activity": created})

    open_amounts = [
        amount
        for lead in leads
        if lead.lifecycle_stage in OPEN_STAGES
        for amount in (parse_revenue_amount(lead.annual_revenue),)
        if amount is not None
    ]
    pipeline_value = round(sum(open_amounts), 2) if open_amounts else None

    # Same parsing and same open-stage scope as the pipeline-value KPI, split
    # per stage so the chart always sums back to the headline number.
    value_by_stage: dict[str, float] = {}
    for lead in leads:
        if lead.lifecycle_stage not in OPEN_STAGES:
            continue
        amount = parse_revenue_amount(lead.annual_revenue)
        if amount is not None:
            value_by_stage[lead.lifecycle_stage] = (
                value_by_stage.get(lead.lifecycle_stage, 0.0) + amount
            )
    pipeline_value_by_stage = [
        {"stage": stage, "value": round(value_by_stage[stage], 2)}
        for stage in OPEN_STAGES
        if value_by_stage.get(stage)
    ]

    # Latest stored score joined to its lead: the per-lead profile the
    # distribution charts plot (scatter, box plot, histogram).  Revenue uses
    # the same parser as the pipeline-value KPI so both describe the same
    # reality; unparseable amounts stay ``None`` and are not plotted on the
    # revenue axis rather than being guessed.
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
        pipeline_value=MetricValue(
            value=pipeline_value, definition=PIPELINE_VALUE_DEFINITION
        ),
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


def build_follow_ups(db: Session, limit: int = 20) -> list[FollowUpItem]:
    """Derive the follow-up panel from persisted Module 4 output.

    AC-029 requires the panel to show recommendations derived from M4 output, so
    only leads that already have a stored score are included.  Nothing is
    generated on the fly here.
    """
    latest = latest_score_ids()
    rows = db.execute(
        select(LeadScore, Lead)
        .join(Lead, Lead.id == LeadScore.lead_id)
        .where(LeadScore.id.in_(select(latest.c.id)))
        .order_by(LeadScore.score.desc())
        .limit(limit)
    ).all()

    interaction_dates = dict(
        db.execute(
            select(SalesInteraction.lead_id, func.max(SalesInteraction.interaction_date))
            .group_by(SalesInteraction.lead_id)
        ).all()
    )

    items: list[FollowUpItem] = []
    for score, lead in rows:
        if lead.lifecycle_stage in TERMINAL_STAGES:
            continue
        items.append(
            FollowUpItem(
                lead_id=str(lead.id),
                company_name=lead.company_name,
                priority=score.priority_level,
                recommended_action=score.recommended_next_action,
                score=score.score,
                last_interaction_at=interaction_dates.get(lead.id),
                reason=f"Latest stored score {score.score}/100 ({score.model_version}).",
            )
        )
    return items
