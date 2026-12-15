"""CRUD endpoints for sales leads."""

import csv
import io
from datetime import datetime, timezone
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Path,
    Query,
    Response,
    UploadFile,
    status,
)
from pydantic import ValidationError
from sqlalchemy import func, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import (
    MANAGER_ROLES,
    READ_ROLES,
    WRITE_ROLES,
    AuthenticatedUser,
    require_role,
)
from app.database import get_db
from app.schemas.lead import LeadCreate, LeadResponse, LeadStatus, LeadUpdate
from database.models import Lead

router = APIRouter(
    prefix="/leads", tags=["leads"], dependencies=[Depends(require_role(READ_ROLES))]
)
DatabaseSession = Annotated[Session, Depends(get_db)]
MAX_CSV_BYTES = 5 * 1024 * 1024
MAX_CSV_ROWS = 10_000
EXISTING_PAIR_BATCH_SIZE = 400
INSERT_BATCH_SIZE = 500
MAX_SQLITE_BIND_PARAMETERS = 900


def _get_active_lead(db: Session, lead_id: int) -> Lead | None:
    return db.scalar(
        select(Lead).where(Lead.lead_id == lead_id, Lead.deleted_at.is_(None))
    )


def _identity_exists(db: Session, company_name: str, contact_name: str, *, exclude_id: int | None = None) -> bool:
    statement = select(Lead.lead_id).where(
        func.lower(func.trim(Lead.company_name)) == company_name.strip().lower(),
        func.lower(func.trim(Lead.contact_name)) == contact_name.strip().lower(),
        Lead.deleted_at.is_(None),
    )
    if exclude_id is not None:
        statement = statement.where(Lead.lead_id != exclude_id)
    return db.scalar(statement.limit(1)) is not None


@router.post(
    "/",
    response_model=LeadResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(WRITE_ROLES))],
)
def create_lead(payload: LeadCreate, db: DatabaseSession) -> Lead:
    """Create and return a new lead."""
    lead = Lead(**payload.model_dump())
    if _identity_exists(db, lead.company_name, lead.contact_name):
        raise HTTPException(status_code=409, detail="A lead with this company and contact already exists.")
    db.add(lead)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="A lead with this company and contact already exists.") from exc
    db.refresh(lead)
    return lead


@router.get("/", response_model=list[LeadResponse])
def list_leads(
    db: DatabaseSession,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    lead_status: LeadStatus | None = None,
    industry: Annotated[str | None, Query(min_length=1, max_length=255)] = None,
) -> list[Lead]:
    """Return a page of leads, optionally filtered by status and industry."""
    statement = select(Lead).where(Lead.deleted_at.is_(None))
    if lead_status is not None:
        statement = statement.where(Lead.lead_status == lead_status)
    if industry is not None:
        statement = statement.where(Lead.industry == industry)
    statement = statement.order_by(Lead.lead_id).offset(skip).limit(limit)
    return list(db.scalars(statement).all())


@router.post("/upload-csv")
async def upload_leads_csv(
    file: Annotated[UploadFile, File(description="CSV file containing lead records")],
    db: DatabaseSession,
    _authorized_user: Annotated[AuthenticatedUser, Depends(require_role(WRITE_ROLES))],
) -> dict[str, object]:
    """Validate a CSV file, skip duplicate leads, and bulk insert valid rows.

    Required CSV headers are ``company_name``, ``industry``, and
    ``contact_name``. Invalid rows are reported individually while valid rows
    continue through the import.
    """
    summary: dict[str, object] = {
        "total_rows": 0,
        "inserted": 0,
        "duplicates_skipped": 0,
        "errors": [],
    }
    errors: list[dict[str, object]] = summary["errors"]  # type: ignore[assignment]

    if not file.filename or not file.filename.lower().endswith(".csv"):
        errors.append({"row": 0, "error": "Upload must have a .csv filename."})
        return summary
    if file.content_type not in {"text/csv", "application/csv", "application/vnd.ms-excel"}:
        errors.append({"row": 0, "error": "Upload must use a CSV content type."})
        return summary

    raw_content = await file.read(MAX_CSV_BYTES + 1)
    if len(raw_content) > MAX_CSV_BYTES:
        raise HTTPException(status_code=413, detail=f"CSV upload exceeds the {MAX_CSV_BYTES}-byte limit.")
    if not raw_content:
        return summary

    try:
        try:
            content = raw_content.decode("utf-8-sig")
        except UnicodeDecodeError:
            # Windows-created CSVs are commonly encoded as Windows-1252.
            content = raw_content.decode("cp1252")
    except UnicodeDecodeError:
        errors.append({"row": 0, "error": "File must use UTF-8 or Windows-1252 encoding."})
        return summary

    try:
        reader = csv.DictReader(io.StringIO(content, newline=""), strict=True)
        if reader.fieldnames is None:
            return summary
        reader.fieldnames = [name.strip() if name else "" for name in reader.fieldnames]
        if any(not name for name in reader.fieldnames):
            errors.append({"row": 1, "error": "CSV headers cannot be empty."})
            return summary
        if len(set(reader.fieldnames)) != len(reader.fieldnames):
            errors.append({"row": 1, "error": "CSV headers must be unique."})
            return summary
        required_columns = {"company_name", "industry", "contact_name"}
        allowed_columns = set(LeadCreate.model_fields)
        missing_columns = sorted(required_columns - set(reader.fieldnames))
        if missing_columns:
            errors.append(
                {
                    "row": 1,
                    "error": f"Missing required columns: {', '.join(missing_columns)}.",
                }
            )
            return summary
        unknown_columns = sorted(set(reader.fieldnames) - allowed_columns)
        if unknown_columns:
            errors.append(
                {"row": 1, "error": f"Unknown columns: {', '.join(unknown_columns)}."}
            )
            return summary

        candidates: list[tuple[int, dict[str, object]]] = []
        for row_number, row in enumerate(reader, start=2):
            if row is None or all(value is None or not value.strip() for value in row.values()):
                continue
            summary["total_rows"] = int(summary["total_rows"]) + 1
            if int(summary["total_rows"]) > MAX_CSV_ROWS:
                raise HTTPException(status_code=413, detail=f"CSV upload exceeds the {MAX_CSV_ROWS}-row limit.")
            if None in row:
                errors.append({"row": row_number, "error": "Row contains more values than the header."})
                continue
            normalized_row = {
                key: value.strip() if isinstance(value, str) else value
                for key, value in row.items()
                if key is not None
            }
            try:
                lead_data = LeadCreate.model_validate(normalized_row).model_dump()
            except ValidationError as exc:
                errors.append(
                    {"row": row_number, "error": "; ".join(error["msg"] for error in exc.errors())}
                )
                continue
            candidates.append((row_number, lead_data))
    except csv.Error as exc:
        errors.append({"row": int(summary["total_rows"]) + 2, "error": f"Invalid CSV: {exc}"})
        return summary

    if not candidates:
        return summary

    candidate_pairs = {
        (str(data["company_name"]).lower(), str(data["contact_name"]).lower())
        for _, data in candidates
    }
    existing_pairs: set[tuple[str, str]] = set()
    sorted_pairs = sorted(candidate_pairs)
    for offset in range(0, len(sorted_pairs), EXISTING_PAIR_BATCH_SIZE):
        pair_batch = sorted_pairs[offset : offset + EXISTING_PAIR_BATCH_SIZE]
        existing_pairs.update(
            (company_name, contact_name)
            for company_name, contact_name in db.execute(
                select(
                    func.lower(func.trim(Lead.company_name)),
                    func.lower(func.trim(Lead.contact_name)),
                ).where(
                    Lead.deleted_at.is_(None),
                    tuple_(
                        func.lower(func.trim(Lead.company_name)),
                        func.lower(func.trim(Lead.contact_name)),
                    ).in_(pair_batch),
                )
            ).all()
        )

    seen_pairs = set(existing_pairs)
    insert_rows: list[dict[str, object]] = []
    for row_number, data in candidates:
        pair = (str(data["company_name"]).lower(), str(data["contact_name"]).lower())
        if pair in seen_pairs:
            summary["duplicates_skipped"] = int(summary["duplicates_skipped"]) + 1
            if pair not in existing_pairs:
                errors.append({"row": row_number, "error": "Duplicate lead in this CSV; skipped."})
            continue
        seen_pairs.add(pair)
        insert_rows.append(data)

    if insert_rows:
        dialect = db.get_bind().dialect.name
        if dialect not in {"postgresql", "sqlite"}:
            raise HTTPException(status_code=500, detail="CSV import is unsupported for this database dialect.")
        insert_fn = pg_insert if dialect == "postgresql" else sqlite_insert
        insert_batch_size = INSERT_BATCH_SIZE
        if dialect == "sqlite":
            insert_batch_size = min(
                insert_batch_size,
                MAX_SQLITE_BIND_PARAMETERS // len(LeadCreate.model_fields),
            )
        inserted = 0
        try:
            for offset in range(0, len(insert_rows), insert_batch_size):
                batch = insert_rows[offset : offset + insert_batch_size]
                batch_statement = insert_fn(Lead).values(batch).on_conflict_do_nothing(
                    index_elements=[
                        func.lower(func.trim(Lead.company_name)),
                        func.lower(func.trim(Lead.contact_name)),
                    ],
                    index_where=Lead.deleted_at.is_(None),
                )
                result = db.execute(batch_statement.returning(Lead.lead_id))
                inserted += len(result.scalars().all())
            db.commit()
        except Exception:
            db.rollback()
            raise
        summary["inserted"] = inserted
        summary["duplicates_skipped"] = int(summary["duplicates_skipped"]) + len(insert_rows) - inserted
    return summary


@router.get("/{lead_id}", response_model=LeadResponse)
def get_lead(lead_id: Annotated[int, Path(gt=0)], db: DatabaseSession) -> Lead:
    """Retrieve one lead or return 404 when it does not exist."""
    lead = _get_active_lead(db, lead_id)
    if lead is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found")
    return lead


@router.put(
    "/{lead_id}",
    response_model=LeadResponse,
    dependencies=[Depends(require_role(WRITE_ROLES))],
)
def update_lead(
    lead_id: Annotated[int, Path(gt=0)], payload: LeadUpdate, db: DatabaseSession
) -> Lead:
    """Update supplied lead fields after validating the lifecycle stage."""
    lead = _get_active_lead(db, lead_id)
    if lead is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found")

    changes = payload.model_dump(exclude_unset=True)
    if "lead_status" in changes:
        transitions = {
            "new": {"new", "contacted", "qualified", "closed"},
            "contacted": {"contacted", "qualified", "closed"},
            "qualified": {"qualified", "closed"},
            "closed": {"closed"},
        }
        if changes["lead_status"] not in transitions[lead.lead_status]:
            raise HTTPException(status_code=422, detail="Lead lifecycle stage cannot move backwards.")
    for field, value in changes.items():
        setattr(lead, field, value)
    if "company_name" in changes or "contact_name" in changes:
        if _identity_exists(db, lead.company_name, lead.contact_name, exclude_id=lead_id):
            raise HTTPException(status_code=409, detail="A lead with this company and contact already exists.")
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="A lead with this company and contact already exists.") from exc
    db.refresh(lead)
    return lead


@router.delete("/{lead_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_lead(
    lead_id: Annotated[int, Path(gt=0)],
    db: DatabaseSession,
    _authorized_user: Annotated[
        AuthenticatedUser, Depends(require_role(MANAGER_ROLES))
    ],
) -> Response:
    """Permanently remove a lead and return 404 if it is absent."""
    lead = _get_active_lead(db, lead_id)
    if lead is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found")
    lead.deleted_at = datetime.now(timezone.utc)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
