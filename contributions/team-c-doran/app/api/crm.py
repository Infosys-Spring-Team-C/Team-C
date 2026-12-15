"""CRM synchronization and audit endpoints."""

from datetime import datetime, timedelta, timezone
import logging
from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.core.security import MANAGER_ROLES, READ_ROLES, AuthenticatedUser, require_role
from app.schemas.crm import CRMStatusResponse, CRMSyncAction, CRMSyncLogResponse, CRMSyncRequest
from app.services import crm_service
from database.models import CRMSyncLog, Lead

router = APIRouter(
    prefix="/crm", tags=["crm"], dependencies=[Depends(require_role(READ_ROLES))]
)
DatabaseSession = Annotated[Session, Depends(get_db)]
RECENT_WINDOW_HOURS = 24
logger = logging.getLogger("salesgenie.crm")


@router.post("/sync/{lead_id}", response_model=CRMSyncLogResponse, status_code=201)
def sync_lead_to_crm(
    lead_id: Annotated[int, Path(gt=0)],
    request: CRMSyncRequest,
    db: DatabaseSession,
    _authorized_user: Annotated[
        AuthenticatedUser, Depends(require_role(MANAGER_ROLES))
    ],
) -> CRMSyncLog:
    """Map a lead to the standard CRM payload, simulate sync, and log the attempt."""
    lead = db.get(Lead, lead_id)
    if lead is None or lead.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found")

    action = cast(CRMSyncAction, request.action)
    payload = crm_service.build_standardized_payload(lead, action)
    sync_type = crm_service.ACTION_TO_SYNC_TYPE[action]
    try:
        result = crm_service.simulate_crm_sync(request.crm_provider, payload)
        status_value = result.get("status")
        sync_status = status_value if status_value in {"success", "failed", "simulated"} else "failed"
        error_message = None if sync_status == "simulated" else "CRM provider reported a failed synchronization."
    except Exception:
        logger.exception("CRM adapter failed for provider=%s lead_id=%s", request.crm_provider, lead_id)
        sync_status = "failed"
        error_message = "CRM provider adapter failed; see protected server logs for diagnostics."

    sync_log = CRMSyncLog(
        lead_id=lead_id,
        crm_provider=request.crm_provider,
        sync_type=sync_type,
        status=sync_status,
        payload=payload,
        error_message=error_message,
    )
    db.add(sync_log)
    db.commit()
    db.refresh(sync_log)
    return sync_log


@router.get("/logs/{lead_id}", response_model=list[CRMSyncLogResponse])
def get_lead_crm_logs(
    lead_id: Annotated[int, Path(gt=0)],
    db: DatabaseSession,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[CRMSyncLog]:
    """Return a bounded page of CRM sync history, newest attempt first."""
    if db.get(Lead, lead_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found")
    statement = (
        select(CRMSyncLog)
        .where(CRMSyncLog.lead_id == lead_id)
        .order_by(CRMSyncLog.synced_at.desc(), CRMSyncLog.log_id.desc())
        .offset(skip)
        .limit(limit)
    )
    return list(db.scalars(statement).all())


@router.get("/status", response_model=CRMStatusResponse)
def get_crm_status(db: DatabaseSession) -> CRMStatusResponse:
    """Report simulated provider connectivity and the last 24-hour failure rate."""
    since = datetime.now(timezone.utc) - timedelta(hours=RECENT_WINDOW_HOURS)
    recent_syncs = db.scalar(
        select(func.count(CRMSyncLog.log_id)).where(CRMSyncLog.synced_at >= since)
    ) or 0
    recent_failures = db.scalar(
        select(func.count(CRMSyncLog.log_id)).where(
            CRMSyncLog.synced_at >= since,
            CRMSyncLog.status == "failed",
        )
    ) or 0
    failure_rate = recent_failures / recent_syncs if recent_syncs else 0.0
    return CRMStatusResponse(
        connectivity="simulated",
        recent_window_hours=RECENT_WINDOW_HOURS,
        recent_syncs=recent_syncs,
        recent_failures=recent_failures,
        failure_rate=round(failure_rate, 4),
        providers={"salesforce": "simulated", "hubspot": "simulated"},
    )
