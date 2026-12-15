"""Request and response schemas for AI generated outreach campaigns."""

from pydantic import BaseModel, ConfigDict, Field, field_validator


class OutreachRequest(BaseModel):
    """Options for generating a lead outreach email."""

    model_config = ConfigDict(extra="forbid")

    lead_id: int = Field(gt=0)
    tone: str = Field(default="professional", min_length=1, max_length=80)
    focus_points: str | None = Field(default=None, max_length=2_000)

    @field_validator("tone")
    @classmethod
    def normalize_tone(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("tone cannot be blank")
        return value


class OutreachDraft(BaseModel):
    """Validated content returned by the outreach generation service."""

    model_config = ConfigDict(extra="forbid")

    email_subject: str = Field(min_length=1, max_length=500)
    email_content: str = Field(min_length=1, max_length=20_000)
    follow_up_strategy: str = Field(min_length=1, max_length=10_000)


class OutreachResponse(BaseModel):
    """Persisted outreach campaign returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    campaign_id: int
    lead_id: int
    email_subject: str
    email_content: str
    follow_up_strategy: str
