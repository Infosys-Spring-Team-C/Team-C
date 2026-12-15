"""SQLAlchemy models for SalesGenie AI."""

from datetime import datetime, timezone

from sqlalchemy import (
    DateTime,
    CheckConstraint,
    Float,
    ForeignKey,
    Integer,
    Index,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Base class for declarative SQLAlchemy models."""


class Lead(Base):
    """A sales lead tracked by the SalesGenie platform."""

    __tablename__ = "leads"
    __table_args__ = (
        CheckConstraint(
            "lead_status IN ('new', 'contacted', 'qualified', 'closed')",
            name="ck_leads_status",
        ),
        CheckConstraint("revenue IS NULL OR revenue >= 0", name="ck_leads_revenue_nonnegative"),
        CheckConstraint(
            "revenue IS NULL OR revenue < 1.7976931348623157e308",
            name="ck_leads_revenue_finite",
        ),
    )

    lead_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_name: Mapped[str] = mapped_column(String, index=True, nullable=False)
    industry: Mapped[str] = mapped_column(String, nullable=False)
    contact_name: Mapped[str] = mapped_column(String, nullable=False)
    lead_status: Mapped[str] = mapped_column(
        String, nullable=False, default="new", server_default="new", index=True
    )
    tech_stack: Mapped[str | None] = mapped_column(Text, nullable=True)
    funding_stage: Mapped[str | None] = mapped_column(String, nullable=True)
    company_size: Mapped[str | None] = mapped_column(String, nullable=True)
    revenue: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )


Index(
    "uq_leads_active_normalized_contact",
    func.lower(func.trim(Lead.company_name)),
    func.lower(func.trim(Lead.contact_name)),
    unique=True,
    sqlite_where=Lead.deleted_at.is_(None),
    postgresql_where=Lead.deleted_at.is_(None),
)


class OutreachCampaign(Base):
    """An outreach email campaign generated for a lead."""

    __tablename__ = "outreach_campaigns"

    campaign_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lead_id: Mapped[int] = mapped_column(
        ForeignKey("leads.lead_id", ondelete="CASCADE"), nullable=False, index=True
    )
    email_subject: Mapped[str] = mapped_column(String, nullable=False)
    email_content: Mapped[str] = mapped_column(Text, nullable=False)
    follow_up_strategy: Mapped[str] = mapped_column(Text, nullable=False)
    tone: Mapped[str] = mapped_column(String, nullable=False, default="professional")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
    )


class LeadScore(Base):
    """Current calculated score card for a lead."""

    __tablename__ = "lead_scores"
    __table_args__ = (
        UniqueConstraint("lead_id", name="uq_lead_scores_lead_id"),
        CheckConstraint("lead_score BETWEEN 0 AND 100", name="ck_lead_scores_range"),
        CheckConstraint(
            "conversion_probability BETWEEN 0 AND 1",
            name="ck_lead_scores_probability",
        ),
        CheckConstraint(
            "priority_level IN ('high', 'medium', 'low')",
            name="ck_lead_scores_priority",
        ),
    )

    score_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lead_id: Mapped[int] = mapped_column(
        ForeignKey("leads.lead_id", ondelete="CASCADE"), nullable=False, index=True
    )
    lead_score: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    conversion_probability: Mapped[float] = mapped_column(Float, nullable=False)
    priority_level: Mapped[str] = mapped_column(String, nullable=False, index=True)
    scoring_factors: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
    )


class CRMSyncLog(Base):
    """Audit record for a lead synchronization attempt with a CRM provider."""

    __tablename__ = "crm_sync_logs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('success', 'failed', 'simulated')",
            name="ck_crm_sync_logs_status",
        ),
    )

    log_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lead_id: Mapped[int] = mapped_column(
        ForeignKey(
            "leads.lead_id", ondelete="RESTRICT", name="fk_crm_sync_logs_lead_id_leads"
        ),
        nullable=False,
        index=True,
    )
    crm_provider: Mapped[str] = mapped_column(String, nullable=False, index=True)
    sync_type: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, index=True)
    payload: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        index=True,
    )


class SalesInteraction(Base):
    """Timestamped prospect event used to calculate response and sales-cycle metrics."""

    __tablename__ = "sales_interactions"
    __table_args__ = (
        CheckConstraint(
            "interaction_type IN ('response_received', 'closed_won')",
            name="ck_sales_interactions_type",
        ),
    )

    interaction_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lead_id: Mapped[int] = mapped_column(
        ForeignKey("leads.lead_id", ondelete="RESTRICT"), nullable=False, index=True
    )
    interaction_type: Mapped[str] = mapped_column(String, nullable=False, index=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), server_default=func.now()
    )


class SalesAnalytics(Base):
    """Persisted point-in-time sales KPI snapshot."""

    __tablename__ = "sales_analytics"
    __table_args__ = (
        CheckConstraint("total_leads >= 0", name="ck_sales_analytics_total_leads"),
        CheckConstraint(
            "conversion_rate_percent BETWEEN 0 AND 100",
            name="ck_sales_analytics_conversion_rate",
        ),
        CheckConstraint("total_pipeline_value >= 0", name="ck_sales_analytics_pipeline_value"),
        CheckConstraint(
            "avg_response_time_seconds IS NULL OR avg_response_time_seconds >= 0",
            name="ck_sales_analytics_response_time",
        ),
        CheckConstraint(
            "avg_sales_cycle_days IS NULL OR avg_sales_cycle_days >= 0",
            name="ck_sales_analytics_sales_cycle",
        ),
    )

    snapshot_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    total_leads: Mapped[int] = mapped_column(Integer, nullable=False)
    conversion_rate_percent: Mapped[float] = mapped_column(Float, nullable=False)
    total_pipeline_value: Mapped[float] = mapped_column(Float, nullable=False)
    avg_response_time_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_sales_cycle_days: Mapped[float | None] = mapped_column(Float, nullable=True)
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), server_default=func.now(), index=True
    )
