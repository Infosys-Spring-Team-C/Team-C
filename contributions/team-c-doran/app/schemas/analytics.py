"""Typed request and response contracts for sales analytics."""

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, field_validator

LeadPriority = Literal["high", "medium", "low"]
InteractionType = Literal["response_received", "closed_won"]


class LeadOverview(BaseModel):
    """Lead volume and schedule-defined conversion (qualified plus closed)."""

    total_leads: int = Field(ge=0)
    status_breakdown: dict[Literal["new", "contacted", "qualified", "closed"], int]
    conversion_rate_percent: FiniteFloat = Field(
        ge=0.0,
        le=100.0,
        description="Percent of active leads in qualified or closed lifecycle stages.",
    )


class PriorityPipelineValue(BaseModel):
    """Estimated value and lead count for one priority group."""

    lead_count: int = Field(ge=0)
    estimated_value: FiniteFloat = Field(ge=0.0)


class PipelineValueResponse(BaseModel):
    """Estimated open pipeline value grouped by lead priority."""

    total_pipeline_value: FiniteFloat = Field(ge=0.0)
    by_priority: dict[LeadPriority, PriorityPipelineValue]


class TopLead(BaseModel):
    """Lead profile and current AI score included in the leaderboard."""

    lead_id: int
    company_name: str
    industry: str
    contact_name: str
    lead_status: Literal["new", "contacted", "qualified", "closed"]
    revenue: FiniteFloat | None
    lead_score: int = Field(ge=0, le=100)
    conversion_probability: FiniteFloat = Field(ge=0.0, le=1.0)
    priority_level: LeadPriority


class AnalyticsSummaryResponse(BaseModel):
    """Current funnel and time-to-event KPI calculations."""

    total_leads: int = Field(ge=0)
    conversion_rate_percent: FiniteFloat = Field(ge=0.0, le=100.0)
    total_pipeline_value: FiniteFloat = Field(ge=0.0)
    avg_response_time_seconds: FiniteFloat | None = Field(default=None, ge=0.0)
    avg_sales_cycle_days: FiniteFloat | None = Field(default=None, ge=0.0)


class SalesInteractionCreate(BaseModel):
    """Lead-created-to-first-response and lead-created-to-closed-won events."""

    model_config = ConfigDict(extra="forbid")

    interaction_type: InteractionType
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("occurred_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("occurred_at must include a timezone")
        return value


class SalesInteractionResponse(BaseModel):
    """Persisted interaction event."""

    model_config = ConfigDict(from_attributes=True)

    interaction_id: int
    lead_id: int
    interaction_type: InteractionType
    occurred_at: datetime


class SalesAnalyticsResponse(AnalyticsSummaryResponse):
    """Persisted analytics snapshot returned by the snapshot endpoints."""

    model_config = ConfigDict(from_attributes=True)

    snapshot_id: int
    calculated_at: datetime
