"""Request and response schemas for lead management."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, field_validator, model_validator

LeadStatus = Literal["new", "contacted", "qualified", "closed"]


class LeadBase(BaseModel):
    """Shared lead fields used when creating or updating a lead."""

    model_config = ConfigDict(extra="forbid")

    company_name: str = Field(min_length=1, max_length=255)
    industry: str = Field(min_length=1, max_length=255)
    contact_name: str = Field(min_length=1, max_length=255)
    lead_status: LeadStatus = "new"
    tech_stack: str | None = None
    funding_stage: str | None = Field(default=None, max_length=100)
    company_size: str | None = Field(default=None, max_length=100)
    revenue: FiniteFloat | None = Field(default=None, ge=0)

    @field_validator("company_name", "industry", "contact_name", mode="before")
    @classmethod
    def strip_required_text(cls, value: object) -> object:
        """Normalize required labels and reject whitespace-only values."""
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise ValueError("must contain at least one non-whitespace character")
        return value


class LeadCreate(LeadBase):
    """Fields required to create a lead."""


class LeadUpdate(BaseModel):
    """Optional fields accepted when updating a lead."""

    model_config = ConfigDict(extra="forbid")

    company_name: str | None = Field(default=None, min_length=1, max_length=255)
    industry: str | None = Field(default=None, min_length=1, max_length=255)
    contact_name: str | None = Field(default=None, min_length=1, max_length=255)
    lead_status: LeadStatus | None = None
    tech_stack: str | None = None
    funding_stage: str | None = Field(default=None, max_length=100)
    company_size: str | None = Field(default=None, max_length=100)
    revenue: FiniteFloat | None = Field(default=None, ge=0)

    @model_validator(mode="before")
    @classmethod
    def reject_null_for_required_columns(cls, value: object) -> object:
        """Allow omitted patch fields but reject explicit nulls for non-null columns."""
        if isinstance(value, dict):
            for field_name in ("company_name", "industry", "contact_name", "lead_status"):
                if field_name in value and value[field_name] is None:
                    raise ValueError(f"{field_name} cannot be null")
        return value

    @model_validator(mode="after")
    def require_at_least_one_change(self) -> "LeadUpdate":
        """Reject empty update bodies rather than reporting a no-op as success."""
        if not self.model_fields_set:
            raise ValueError("at least one lead field must be supplied")
        return self

    @field_validator("company_name", "industry", "contact_name", mode="before")
    @classmethod
    def strip_optional_text(cls, value: object) -> object:
        """Normalize supplied text values and reject whitespace-only strings."""
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise ValueError("must contain at least one non-whitespace character")
        return value


class LeadResponse(LeadBase):
    """Lead representation returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    lead_id: int
    created_at: datetime
    updated_at: datetime
