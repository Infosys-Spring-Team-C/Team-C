"""Lead scoring endpoints."""

import json
import logging
from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.database import get_db
from app.core.security import AuthenticatedUser, READ_ROLES, WRITE_ROLES, require_role
from app.schemas.scoring import LeadScoreResponse, LeadScoreResult
from app.services import ai_service
from database.models import Lead, LeadScore

router = APIRouter(prefix="/intelligence/score", tags=["scoring"])
DatabaseSession = Annotated[Session, Depends(get_db)]
logger = logging.getLogger("salesgenie.scoring")


def _parse_scoring_result(raw_result: Any) -> LeadScoreResult:
    """Parse and validate a dictionary or JSON string from the scoring service."""
    try:
        if isinstance(raw_result, str):
            raw_result = json.loads(raw_result)
        return LeadScoreResult.model_validate(raw_result)
    except (json.JSONDecodeError, TypeError, ValidationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Scoring service returned an invalid response.",
        ) from exc


@router.post("/{lead_id}", response_model=LeadScoreResponse)
async def score_lead(
    lead_id: Annotated[int, Path(gt=0)],
    db: DatabaseSession,
    _authorized_user: Annotated[AuthenticatedUser, Depends(require_role(WRITE_ROLES))],
) -> LeadScore:
    """Calculate and upsert the current score card for a lead."""
    lead = db.scalar(select(Lead).where(Lead.lead_id == lead_id, Lead.deleted_at.is_(None)))
    if lead is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found")

    lead_dict = {
        "lead_id": lead.lead_id,
        "company_name": lead.company_name,
        "industry": lead.industry,
        "contact_name": lead.contact_name,
        "funding_stage": lead.funding_stage,
        "company_size": lead.company_size,
        "tech_stack": lead.tech_stack,
        "revenue": lead.revenue,
        "status": lead.lead_status,
    }
    try:
        raw_result = await ai_service.invoke_with_timeout(ai_service.score_lead, lead_dict)
    except TimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Lead scoring timed out.",
        ) from exc
    except Exception as exc:
        logger.exception("Scoring service failed for lead_id=%s", lead_id)
        raise HTTPException(status_code=502, detail="Lead scoring failed.") from exc
    result = _parse_scoring_result(raw_result)
    values = result.model_dump()

    dialect = db.get_bind().dialect.name
    if dialect not in {"postgresql", "sqlite"}:
        raise HTTPException(status_code=500, detail="Score upsert is unsupported for this database dialect.")
    insert_fn = pg_insert if dialect == "postgresql" else sqlite_insert
    calculated_at = datetime.now(timezone.utc)
    statement = insert_fn(LeadScore).values(
        lead_id=lead_id,
        **values,
        calculated_at=calculated_at,
    )
    statement = statement.on_conflict_do_update(
        index_elements=[LeadScore.lead_id],
        set_={**values, "calculated_at": calculated_at},
    ).returning(LeadScore)
    score_card = db.scalar(statement)
    if score_card is None:
        raise HTTPException(status_code=500, detail="Score upsert did not return a score card.")
    db.commit()
    db.refresh(score_card)
    return score_card


@router.get("/{lead_id}", response_model=LeadScoreResponse)
def get_lead_score(
    lead_id: Annotated[int, Path(gt=0)],
    db: DatabaseSession,
    _authorized_user: Annotated[AuthenticatedUser, Depends(require_role(READ_ROLES))],
) -> LeadScore:
    """Return the current score card for a lead or 404 if it is not available."""
    score_card = db.scalar(
        select(LeadScore)
        .join(Lead, Lead.lead_id == LeadScore.lead_id)
        .where(LeadScore.lead_id == lead_id, Lead.deleted_at.is_(None))
    )
    if score_card is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead score not found",
        )
    return score_card
