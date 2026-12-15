"""API tests for lead management and CSV ingestion."""

import os

# The application constructs its default engine during import. Keep that unused
# engine isolated from any developer or production database configuration.
os.environ["DATABASE_URL"] = "sqlite://"

import csv
import io
from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import leads as leads_api
from app.database import get_db
from app.api.leads import MAX_CSV_BYTES
from database.models import Base, Lead
from main import app

TEST_JWT_SECRET = "lead-api-test-secret-key-with-at-least-32-bytes"


@pytest.fixture
def db_session_factory() -> Generator[sessionmaker[Session], None, None]:
    """Provide a fresh in-memory SQLite database for each test."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    test_session_factory = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    try:
        yield test_session_factory
    finally:
        engine.dispose()


@pytest.fixture
def client(
    db_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    """Provide a client whose database dependency uses the test database."""
    monkeypatch.setenv("JWT_SECRET_KEY", TEST_JWT_SECRET)
    monkeypatch.setenv("JWT_ISSUER", "salesgenie-test-auth")
    monkeypatch.setenv("JWT_AUDIENCE", "salesgenie-test-api")

    def override_get_db() -> Generator[Session, None, None]:
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app, headers=_role_headers("manager")) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_db, None)


def _lead_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "company_name": "Acme Corp",
        "industry": "Technology",
        "contact_name": "Jordan Lee",
        "lead_status": "new",
        "tech_stack": "Python, PostgreSQL",
        "funding_stage": "Series A",
    }
    payload.update(overrides)
    return payload


def _role_headers(role: str) -> dict[str, str]:
    """Create a short-lived test token for a role-protected route."""
    token = jwt.encode(
        {
            "sub": f"test-{role}",
            "role": role,
            "iss": "salesgenie-test-auth",
            "aud": "salesgenie-test-api",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        TEST_JWT_SECRET,
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}


def test_create_lead_success(
    client: TestClient, db_session_factory: sessionmaker[Session]
) -> None:
    """Creating a valid lead returns 201 and persists all supplied fields."""
    response = client.post("/leads/", json=_lead_payload())

    assert response.status_code == 201
    body = response.json()
    assert body["lead_id"] > 0
    assert body["company_name"] == "Acme Corp"
    assert body["lead_status"] == "new"
    assert body["created_at"]
    assert body["updated_at"]

    with db_session_factory() as db:
        saved_lead = db.get(Lead, body["lead_id"])
        assert saved_lead is not None
        assert saved_lead.contact_name == "Jordan Lee"


def test_create_lead_missing_fields(client: TestClient) -> None:
    """Missing required lead fields are rejected by request validation."""
    response = client.post(
        "/leads/",
        json={"company_name": "Acme Corp", "industry": "Technology"},
    )

    assert response.status_code == 422


def test_create_lead_rejects_unknown_fields(client: TestClient) -> None:
    response = client.post("/leads/", json=_lead_payload(compnay_name="typo"))

    assert response.status_code == 422


def test_jwt_rejects_untrusted_issuer(client: TestClient) -> None:
    token = jwt.encode(
        {
            "sub": "untrusted",
            "role": "manager",
            "iss": "other-service",
            "aud": "salesgenie-test-api",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        TEST_JWT_SECRET,
        algorithm="HS256",
    )
    response = client.get("/leads/", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
    assert "detail" in response.json()


def test_lead_routes_require_authentication_and_write_role(client: TestClient) -> None:
    anonymous = client.get("/leads/", headers={"Authorization": ""})
    viewer_write = client.post(
        "/leads/",
        headers=_role_headers("viewer"),
        json=_lead_payload(),
    )

    assert anonymous.status_code == 401
    assert viewer_write.status_code == 403


def test_lead_input_normalizes_names_and_rejects_whitespace(client: TestClient) -> None:
    invalid = client.post("/leads/", json=_lead_payload(company_name="   "))
    normalized = client.post(
        "/leads/",
        json=_lead_payload(company_name="  Acme Corp  ", contact_name=" Jordan Lee "),
    )

    assert invalid.status_code == 422
    assert normalized.status_code == 201
    assert normalized.json()["company_name"] == "Acme Corp"
    assert normalized.json()["contact_name"] == "Jordan Lee"


def test_lead_duplicate_conflict_and_soft_delete_preserves_row(
    client: TestClient, db_session_factory: sessionmaker[Session]
) -> None:
    created = client.post("/leads/", json=_lead_payload())
    duplicate = client.post(
        "/leads/",
        json=_lead_payload(company_name=" acme corp ", contact_name="jordan lee"),
    )
    lead_id = created.json()["lead_id"]
    deleted = client.delete(f"/leads/{lead_id}", headers=_role_headers("manager"))
    recreated = client.post("/leads/", json=_lead_payload())

    assert created.status_code == 201
    assert duplicate.status_code == 409
    assert deleted.status_code == 204
    assert recreated.status_code == 201
    with db_session_factory() as db:
        original = db.get(Lead, lead_id)
        assert original is not None
        assert original.deleted_at is not None


def test_database_constraints_reject_invalid_lead_status_and_infinite_revenue(
    db_session_factory: sessionmaker[Session],
) -> None:
    with db_session_factory() as db:
        db.add(Lead(**_lead_payload(lead_status="unexpected")))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        db.add(Lead(**_lead_payload(revenue=float("inf"))))
        with pytest.raises(IntegrityError):
            db.commit()


def test_csv_upload_enforces_byte_limit(client: TestClient) -> None:
    response = client.post(
        "/leads/upload-csv",
        files={"file": ("large.csv", b"x" * (MAX_CSV_BYTES + 1), "text/csv")},
    )

    assert response.status_code == 413


def test_update_rejects_null_and_backward_stage(client: TestClient, db_session_factory: sessionmaker[Session]) -> None:
    with db_session_factory() as db:
        lead = Lead(**_lead_payload(lead_status="qualified"))
        db.add(lead)
        db.commit()
        lead_id = lead.lead_id

    null_update = client.put(f"/leads/{lead_id}", json={"company_name": None})
    backward_update = client.put(f"/leads/{lead_id}", json={"lead_status": "contacted"})
    empty_update = client.put(f"/leads/{lead_id}", json={})

    assert null_update.status_code == 422
    assert backward_update.status_code == 422
    assert empty_update.status_code == 422


def test_get_lead_by_id(client: TestClient, db_session_factory: sessionmaker[Session]) -> None:
    """A saved lead can be retrieved with its attributes intact."""
    with db_session_factory() as db:
        lead = Lead(**_lead_payload())
        db.add(lead)
        db.commit()
        db.refresh(lead)
        lead_id = lead.lead_id

    response = client.get(f"/leads/{lead_id}")

    assert response.status_code == 200
    assert response.json()["lead_id"] == lead_id
    assert response.json()["company_name"] == "Acme Corp"
    assert response.json()["contact_name"] == "Jordan Lee"


def test_get_lead_not_found(client: TestClient) -> None:
    """Unknown IDs return 404."""
    response = client.get("/leads/999999")

    assert response.status_code == 404
    assert response.json()["detail"] == "Lead not found"


def test_list_leads_pagination_and_filters(
    client: TestClient, db_session_factory: sessionmaker[Session]
) -> None:
    """Listing supports page controls and the status and industry filters."""
    with db_session_factory() as db:
        db.add_all(
            [
                Lead(**_lead_payload(company_name="Acme", industry="Technology")),
                Lead(**_lead_payload(company_name="Northwind", industry="Retail")),
                Lead(
                    **_lead_payload(
                        company_name="Contoso", industry="Retail", lead_status="qualified"
                    )
                ),
            ]
        )
        db.commit()

    page = client.get("/leads/?skip=1&limit=1")
    filtered = client.get("/leads/?industry=Retail&lead_status=qualified")

    assert page.status_code == 200
    assert len(page.json()) == 1
    assert page.json()[0]["company_name"] == "Northwind"
    assert filtered.status_code == 200
    assert [lead["company_name"] for lead in filtered.json()] == ["Contoso"]

    invalid_filter = client.get("/leads/?lead_status=prospect")
    invalid_id = client.get("/leads/0")
    assert invalid_filter.status_code == 422
    assert invalid_id.status_code == 422


def test_update_lead(client: TestClient, db_session_factory: sessionmaker[Session]) -> None:
    """A valid lifecycle stage update is persisted and returned."""
    with db_session_factory() as db:
        lead = Lead(**_lead_payload())
        db.add(lead)
        db.commit()
        db.refresh(lead)
        lead_id = lead.lead_id

    response = client.put(f"/leads/{lead_id}", json={"lead_status": "contacted"})

    assert response.status_code == 200
    assert response.json()["lead_status"] == "contacted"
    with db_session_factory() as db:
        saved_lead = db.get(Lead, lead_id)
        assert saved_lead is not None
        assert saved_lead.lead_status == "contacted"


def test_delete_lead(client: TestClient, db_session_factory: sessionmaker[Session]) -> None:
    """Deleting a lead returns 204 and subsequent reads return 404."""
    with db_session_factory() as db:
        lead = Lead(**_lead_payload())
        db.add(lead)
        db.commit()
        lead_id = lead.lead_id

    deleted = client.delete(f"/leads/{lead_id}", headers=_role_headers("manager"))
    missing = client.get(f"/leads/{lead_id}")

    assert deleted.status_code == 204
    assert deleted.content == b""
    assert missing.status_code == 404


def test_delete_lead_requires_authorization(
    client: TestClient, db_session_factory: sessionmaker[Session]
) -> None:
    """Lead deletion rejects requests without a valid bearer token."""
    with db_session_factory() as db:
        lead = Lead(**_lead_payload())
        db.add(lead)
        db.commit()
        lead_id = lead.lead_id

    response = client.delete(f"/leads/{lead_id}", headers={"Authorization": ""})

    assert response.status_code == 401


def test_csv_upload_and_deduplication(
    client: TestClient, db_session_factory: sessionmaker[Session]
) -> None:
    """CSV ingestion inserts new rows and skips case-insensitive duplicates."""
    with db_session_factory() as db:
        db.add(Lead(**_lead_payload()))
        db.commit()

    csv_buffer = io.StringIO(newline="")
    writer = csv.DictWriter(
        csv_buffer,
        fieldnames=["company_name", "industry", "contact_name", "lead_status"],
    )
    writer.writeheader()
    writer.writerows(
        [
            {
                "company_name": "Acme Corp",
                "industry": "Technology",
                "contact_name": "jordan lee",
                "lead_status": "qualified",
            },
            {
                "company_name": "Northwind",
                "industry": "Retail",
                "contact_name": "Sam Rivera",
                "lead_status": "new",
            },
            {
                "company_name": "Contoso",
                "industry": "Finance",
                "contact_name": "Taylor Morgan",
                "lead_status": "contacted",
            },
        ]
    )

    response = client.post(
        "/leads/upload-csv",
        files={"file": ("leads.csv", csv_buffer.getvalue().encode("utf-8"), "text/csv")},
    )

    assert response.status_code == 200
    assert response.json() == {
        "total_rows": 3,
        "inserted": 2,
        "duplicates_skipped": 1,
        "errors": [],
    }
    with db_session_factory() as db:
        lead_count = db.scalar(select(func.count()).select_from(Lead))
        assert lead_count == 3
        assert db.scalar(select(func.count()).select_from(Lead).where(Lead.company_name == "Northwind")) == 1


def test_csv_upload_empty_file(client: TestClient) -> None:
    """An empty upload returns a zero-count summary."""
    response = client.post(
        "/leads/upload-csv",
        files={"file": ("empty.csv", b"", "text/csv")},
    )

    assert response.status_code == 200
    assert response.json() == {
        "total_rows": 0,
        "inserted": 0,
        "duplicates_skipped": 0,
        "errors": [],
    }


def test_csv_upload_missing_required_headers(client: TestClient) -> None:
    """A CSV without required headers reports the missing columns."""
    response = client.post(
        "/leads/upload-csv",
        files={"file": ("invalid.csv", b"company_name,industry\nAcme,Technology\n", "text/csv")},
    )

    assert response.status_code == 200
    assert response.json()["inserted"] == 0
    assert response.json()["errors"] == [
        {"row": 1, "error": "Missing required columns: contact_name."}
    ]


def test_csv_upload_rejects_unknown_or_duplicate_headers(client: TestClient) -> None:
    unknown = client.post(
        "/leads/upload-csv",
        files={"file": ("bad.csv", b"company_name,industry,contact_name,contat_name\nA,Tech,B,C\n", "text/csv")},
    )
    duplicate = client.post(
        "/leads/upload-csv",
        files={"file": ("duplicate.csv", b"company_name,industry,contact_name,company_name\nA,Tech,B,C\n", "text/csv")},
    )

    assert unknown.status_code == 200
    assert "Unknown columns" in unknown.json()["errors"][0]["error"]
    assert "unique" in duplicate.json()["errors"][0]["error"]


def test_csv_upload_windows_1252_encoding(client: TestClient) -> None:
    """Windows-1252 CSV content is decoded and imported."""
    response = client.post(
        "/leads/upload-csv",
        files={
            "file": (
                "encoded.csv",
                "company_name,industry,contact_name\nCafé,Food,Renée\n".encode("cp1252"),
                "text/csv",
            )
        },
    )

    assert response.status_code == 200
    assert response.json()["inserted"] == 1
    assert response.json()["errors"] == []


def test_csv_upload_batches_insert_rows(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(leads_api, "INSERT_BATCH_SIZE", 2)
    csv_data = (
        "company_name,industry,contact_name\n"
        "Batch A,Technology,Person A\n"
        "Batch B,Technology,Person B\n"
        "Batch C,Technology,Person C\n"
    )

    response = client.post(
        "/leads/upload-csv",
        files={"file": ("batch.csv", csv_data, "text/csv")},
    )

    assert response.status_code == 200
    assert response.json()["inserted"] == 3
    assert response.json()["duplicates_skipped"] == 0


def test_csv_upload_reports_malformed_quoting(client: TestClient) -> None:
    csv_data = 'company_name,industry,contact_name\n"unterminated,Technology,Person\n'
    response = client.post(
        "/leads/upload-csv",
        files={"file": ("malformed.csv", csv_data, "text/csv")},
    )

    assert response.status_code == 200
    assert response.json()["inserted"] == 0
    assert "Invalid CSV" in response.json()["errors"][0]["error"]
