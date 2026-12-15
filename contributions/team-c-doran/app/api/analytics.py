"""SQL aggregation and persistence endpoints for dashboard sales KPIs."""

from datetime import datetime, timedelta, timezone
from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedUser, MANAGER_ROLES, READ_ROLES, WRITE_ROLES, require_role
from app.database import get_db
from app.schemas.analytics import (
    AnalyticsSummaryResponse,
    InteractionType,
    LeadOverview,
    LeadPriority,
    PipelineValueResponse,
    PriorityPipelineValue,
    SalesAnalyticsResponse,
    SalesInteractionCreate,
    SalesInteractionResponse,
    TopLead,
)
from database.models import Lead, LeadScore, SalesAnalytics, SalesInteraction

router = APIRouter(prefix="/analytics", tags=["analytics"])
DatabaseSession = Annotated[Session, Depends(get_db)]
LEAD_STATUSES = ("new", "contacted", "qualified", "closed")
LEAD_PRIORITIES: tuple[LeadPriority, ...] = ("high", "medium", "low")
MAX_INTERACTION_FUTURE_SKEW = timedelta(minutes=5)


def _overview(db: Session) -> LeadOverview:
    """Count qualified and closed stages as converted per the project schedule."""
    count_columns = [
        func.coalesce(
            func.sum(case((Lead.lead_status == lead_status, 1), else_=0)),
            0,
        ).label(lead_status)
        for lead_status in LEAD_STATUSES
    ]
    row = db.execute(
        select(func.count(Lead.lead_id).label("total_leads"), *count_columns).where(
            Lead.deleted_at.is_(None)
        )
    ).one()
    total_leads = int(row.total_leads or 0)
    status_breakdown = {
        lead_status: int(getattr(row, lead_status) or 0)
        for lead_status in LEAD_STATUSES
    }
    converted_count = status_breakdown["qualified"] + status_breakdown["closed"]
    conversion_rate = converted_count / total_leads * 100 if total_leads else 0.0
    return LeadOverview(
        total_leads=total_leads,
        status_breakdown=cast(dict, status_breakdown),
        conversion_rate_percent=round(conversion_rate, 2),
    )


def _pipeline_value(db: Session) -> PipelineValueResponse:
    # Revenue is a documented proxy because the lead schema has no deal amount.
    estimated_value = func.coalesce(Lead.revenue, 0.0) * LeadScore.conversion_probability
    statement = (
        select(
            LeadScore.priority_level.label("priority_level"),
            func.count(LeadScore.score_id).label("lead_count"),
            func.coalesce(func.sum(estimated_value), 0.0).label("estimated_value"),
        )
        .join(Lead, Lead.lead_id == LeadScore.lead_id)
        .where(Lead.lead_status != "closed", Lead.deleted_at.is_(None))
        .group_by(LeadScore.priority_level)
    )
    grouped_values: dict[str, PriorityPipelineValue] = {
        priority: PriorityPipelineValue(lead_count=0, estimated_value=0.0)
        for priority in LEAD_PRIORITIES
    }
    for row in db.execute(statement):
        if row.priority_level in grouped_values:
            grouped_values[row.priority_level] = PriorityPipelineValue(
                lead_count=int(row.lead_count),
                estimated_value=round(float(row.estimated_value or 0.0), 2),
            )

    total = sum(group.estimated_value for group in grouped_values.values())
    return PipelineValueResponse(
        total_pipeline_value=round(total, 2),
        by_priority=cast(dict[LeadPriority, PriorityPipelineValue], grouped_values),
    )


def _average_elapsed_seconds(db: Session, event_type: InteractionType) -> float | None:
    """Average the first event elapsed time from lead creation for each lead."""
    event_time = func.min(SalesInteraction.occurred_at)
    if db.get_bind().dialect.name == "sqlite":
        elapsed = (func.julianday(event_time) - func.julianday(Lead.created_at)) * 86_400
    else:
        elapsed = func.extract("epoch", event_time - Lead.created_at)

    per_lead = (
        select(elapsed.label("elapsed_seconds"))
        .select_from(SalesInteraction)
        .join(Lead, Lead.lead_id == SalesInteraction.lead_id)
        .where(
            SalesInteraction.interaction_type == event_type,
            SalesInteraction.occurred_at >= Lead.created_at,
            Lead.deleted_at.is_(None),
        )
        .group_by(Lead.lead_id, Lead.created_at)
        .subquery()
    )
    average = db.scalar(select(func.avg(per_lead.c.elapsed_seconds)))
    return round(float(average), 2) if average is not None else None


def _summary(db: Session) -> AnalyticsSummaryResponse:
    overview = _overview(db)
    pipeline = _pipeline_value(db)
    response_seconds = _average_elapsed_seconds(db, "response_received")
    sales_cycle_seconds = _average_elapsed_seconds(db, "closed_won")
    return AnalyticsSummaryResponse(
        total_leads=overview.total_leads,
        conversion_rate_percent=overview.conversion_rate_percent,
        total_pipeline_value=pipeline.total_pipeline_value,
        avg_response_time_seconds=response_seconds,
        avg_sales_cycle_days=(
            round(sales_cycle_seconds / 86_400, 2)
            if sales_cycle_seconds is not None
            else None
        ),
    )


@router.get("/overview", response_model=LeadOverview)
def get_analytics_overview(
    db: DatabaseSession,
    _authorized_user: Annotated[AuthenticatedUser, Depends(require_role(READ_ROLES))],
) -> LeadOverview:
    """Return total active leads, lifecycle counts, and conversion rate."""
    return _overview(db)


@router.get("/pipeline-value", response_model=PipelineValueResponse)
def get_pipeline_value(
    db: DatabaseSession,
    _authorized_user: Annotated[AuthenticatedUser, Depends(require_role(READ_ROLES))],
) -> PipelineValueResponse:
    """Estimate open pipeline as revenue proxy multiplied by AI probability."""
    return _pipeline_value(db)


@router.get("/top-leads", response_model=list[TopLead])
def get_top_leads(
    db: DatabaseSession,
    _authorized_user: Annotated[AuthenticatedUser, Depends(require_role(READ_ROLES))],
) -> list[TopLead]:
    """Return the ten highest scored active leads in deterministic order."""
    statement = (
        select(
            Lead.lead_id,
            Lead.company_name,
            Lead.industry,
            Lead.contact_name,
            Lead.lead_status,
            Lead.revenue,
            LeadScore.lead_score,
            LeadScore.conversion_probability,
            LeadScore.priority_level,
        )
        .join(LeadScore, LeadScore.lead_id == Lead.lead_id)
        .where(Lead.deleted_at.is_(None))
        .order_by(
            LeadScore.lead_score.desc(),
            LeadScore.calculated_at.desc(),
            Lead.lead_id.asc(),
        )
        .limit(10)
    )
    return [TopLead.model_validate(row._mapping) for row in db.execute(statement)]


@router.get("/summary", response_model=AnalyticsSummaryResponse)
def get_analytics_summary(
    db: DatabaseSession,
    _authorized_user: Annotated[AuthenticatedUser, Depends(require_role(READ_ROLES))],
) -> AnalyticsSummaryResponse:
    """Compute dashboard KPIs from leads, scores, and timestamped events."""
    return _summary(db)


@router.post(
    "/interactions/{lead_id}",
    response_model=SalesInteractionResponse,
    status_code=status.HTTP_201_CREATED,
)
def record_sales_interaction(
    lead_id: Annotated[int, Path(gt=0)],
    payload: SalesInteractionCreate,
    db: DatabaseSession,
    _authorized_user: Annotated[AuthenticatedUser, Depends(require_role(WRITE_ROLES))],
) -> SalesInteraction:
    """Record a response or closed-won event used by time-based KPIs."""
    lead = db.scalar(
        select(Lead).where(Lead.lead_id == lead_id, Lead.deleted_at.is_(None))
    )
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    lead_created_at = lead.created_at
    if lead_created_at.tzinfo is None or lead_created_at.utcoffset() is None:
        lead_created_at = lead_created_at.replace(tzinfo=timezone.utc)
    if payload.occurred_at.astimezone(timezone.utc) < lead_created_at.astimezone(timezone.utc):
        raise HTTPException(status_code=422, detail="Interaction cannot predate lead creation.")
    if payload.occurred_at.astimezone(timezone.utc) > datetime.now(timezone.utc) + MAX_INTERACTION_FUTURE_SKEW:
        raise HTTPException(status_code=422, detail="Interaction cannot be more than five minutes in the future.")

    interaction = SalesInteraction(
        lead_id=lead_id,
        interaction_type=payload.interaction_type,
        occurred_at=payload.occurred_at,
    )
    db.add(interaction)
    if payload.interaction_type == "closed_won":
        lead.lead_status = "closed"
    db.commit()
    db.refresh(interaction)
    return interaction


@router.post(
    "/snapshots/refresh",
    response_model=SalesAnalyticsResponse,
    status_code=status.HTTP_201_CREATED,
)
def refresh_analytics_snapshot(
    db: DatabaseSession,
    _authorized_user: Annotated[AuthenticatedUser, Depends(require_role(MANAGER_ROLES))],
) -> SalesAnalytics:
    """Calculate and persist an immutable sales KPI snapshot."""
    summary = _summary(db)
    snapshot = SalesAnalytics(**summary.model_dump())
    db.add(snapshot)
    db.commit()
    db.refresh(snapshot)
    return snapshot


@router.get("/snapshots/latest", response_model=SalesAnalyticsResponse)
def get_latest_analytics_snapshot(
    db: DatabaseSession,
    _authorized_user: Annotated[AuthenticatedUser, Depends(require_role(READ_ROLES))],
) -> SalesAnalytics:
    """Return the most recent persisted KPI snapshot."""
    snapshot = db.scalar(
        select(SalesAnalytics).order_by(
            SalesAnalytics.calculated_at.desc(), SalesAnalytics.snapshot_id.desc()
        )
    )
    if snapshot is None:
        raise HTTPException(status_code=404, detail="Analytics snapshot not found")
    return snapshot
