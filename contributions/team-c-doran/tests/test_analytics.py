"""Integration tests for Module 6 analytics endpoints and response tuning."""

import os
from collections.abc import Generator
from datetime import datetime, timedelta, timezone

os.environ.setdefault("DATABASE_URL", "sqlite://")

import pytest
import jwt
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import get_db
from database.models import Base, Lead, LeadScore, SalesAnalytics, SalesInteraction
from main import app

TEST_SECRET = "analytics-test-secret-key-that-is-at-least-32-bytes"


def _auth(role: str = "manager") -> dict[str, str]:
    token = jwt.encode(
        {
            "sub": f"test-{role}",
            "role": role,
            "iss": "salesgenie-test-auth",
            "aud": "salesgenie-test-api",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        TEST_SECRET,
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def db_session_factory() -> Generator[sessionmaker[Session], None, None]:
    """Create an isolated in-memory SQLite database for analytics tests."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()


@pytest.fixture
def client(
    db_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    """Override the API database dependency with the isolated test database."""
    def override_get_db() -> Generator[Session, None, None]:
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setenv("JWT_SECRET_KEY", TEST_SECRET)
    monkeypatch.setenv("JWT_ISSUER", "salesgenie-test-auth")
    monkeypatch.setenv("JWT_AUDIENCE", "salesgenie-test-api")
    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app, headers=_auth()) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_db, None)


def _add_lead_with_score(
    db_session_factory: sessionmaker[Session],
    *,
    company_name: str,
    lead_status: str,
    revenue: float,
    score: int,
    probability: float,
    priority: str,
) -> int:
    """Persist a lead and score card and return the lead ID."""
    with db_session_factory() as db:
        lead = Lead(
            company_name=company_name,
            industry="Technology",
            contact_name=f"Contact {company_name}",
            lead_status=lead_status,
            revenue=revenue,
        )
        db.add(lead)
        db.flush()
        db.add(
            LeadScore(
                lead_id=lead.lead_id,
                lead_score=score,
                conversion_probability=probability,
                priority_level=priority,
                scoring_factors={"test": {"points": score}},
            )
        )
        db.commit()
        return lead.lead_id


def test_overview_counts_lifecycle_and_conversion_rate(
    client: TestClient, db_session_factory: sessionmaker[Session]
) -> None:
    """Count four lifecycle stages and compute converted leads as qualified + closed."""
    for status in ("new", "contacted", "qualified", "closed"):
        _add_lead_with_score(
            db_session_factory,
            company_name=f"Overview {status}",
            lead_status=status,
            revenue=1000,
            score=50,
            probability=0.5,
            priority="medium",
        )

    response = client.get("/analytics/overview")

    assert response.status_code == 200
    assert response.json() == {
        "total_leads": 4,
        "status_breakdown": {
            "new": 1,
            "contacted": 1,
            "qualified": 1,
            "closed": 1,
        },
        "conversion_rate_percent": 50.0,
    }


def test_overview_empty_database_returns_zero_metrics(client: TestClient) -> None:
    response = client.get("/analytics/overview")

    assert response.status_code == 200
    assert response.json() == {
        "total_leads": 0,
        "status_breakdown": {"new": 0, "contacted": 0, "qualified": 0, "closed": 0},
        "conversion_rate_percent": 0.0,
    }


def test_pipeline_value_groups_by_priority_and_excludes_closed_leads(
    client: TestClient, db_session_factory: sessionmaker[Session]
) -> None:
    leads = (
        ("High open", "qualified", 100_000, 80, 0.8, "high"),
        ("Medium open", "contacted", 100_000, 40, 0.4, "medium"),
        ("Low open", "new", 200_000, 25, 0.25, "low"),
        ("Closed excluded", "closed", 500_000, 100, 1.0, "high"),
    )
    for company, status, revenue, score, probability, priority in leads:
        _add_lead_with_score(
            db_session_factory,
            company_name=company,
            lead_status=status,
            revenue=revenue,
            score=score,
            probability=probability,
            priority=priority,
        )

    response = client.get("/analytics/pipeline-value")

    assert response.status_code == 200
    result = response.json()
    assert result["total_pipeline_value"] == 170_000.0
    assert result["by_priority"] == {
        "high": {"lead_count": 1, "estimated_value": 80_000.0},
        "medium": {"lead_count": 1, "estimated_value": 40_000.0},
        "low": {"lead_count": 1, "estimated_value": 50_000.0},
    }


def test_top_leads_returns_ten_records_in_descending_score_order(
    client: TestClient, db_session_factory: sessionmaker[Session]
) -> None:
    for score in range(60, 72):
        _add_lead_with_score(
            db_session_factory,
            company_name=f"Ranked {score}",
            lead_status="qualified",
            revenue=score * 1000,
            score=score,
            probability=score / 100,
            priority="high" if score >= 70 else "medium",
        )

    response = client.get("/analytics/top-leads")

    assert response.status_code == 200
    results = response.json()
    assert len(results) == 10
    assert [row["lead_score"] for row in results] == list(range(71, 61, -1))
    assert results[0]["company_name"] == "Ranked 71"


def test_analytics_responses_include_process_time_and_gzip(
    client: TestClient, db_session_factory: sessionmaker[Session]
) -> None:
    for index in range(10):
        _add_lead_with_score(
            db_session_factory,
            company_name=f"Compressed analytics company {index} " + ("X" * 80),
            lead_status="qualified",
            revenue=100_000,
            score=90 - index,
            probability=0.9,
            priority="high",
        )

    response = client.get("/analytics/top-leads", headers={"Accept-Encoding": "gzip"})

    assert response.status_code == 200
    assert float(response.headers["X-Process-Time"]) >= 0
    assert response.headers.get("content-encoding") == "gzip"


def test_analytics_requires_authentication(client: TestClient) -> None:
    response = client.get("/analytics/overview", headers={"Authorization": ""})
    assert response.status_code == 401


def test_response_and_sales_cycle_metrics_are_persisted(
    client: TestClient, db_session_factory: sessionmaker[Session]
) -> None:
    lead_id = _add_lead_with_score(
        db_session_factory,
        company_name="Timed Prospect",
        lead_status="qualified",
        revenue=50_000,
        score=70,
        probability=0.7,
        priority="high",
    )
    with db_session_factory() as db:
        lead = db.get(Lead, lead_id)
        assert lead is not None
        created_at = datetime.now(timezone.utc) - timedelta(days=30)
        lead.created_at = created_at
        db.commit()
    response_at = created_at + timedelta(hours=3)
    closed_at = created_at + timedelta(days=12)

    response_event = client.post(
        f"/analytics/interactions/{lead_id}",
        json={"interaction_type": "response_received", "occurred_at": response_at.isoformat()},
    )
    close_event = client.post(
        f"/analytics/interactions/{lead_id}",
        json={"interaction_type": "closed_won", "occurred_at": closed_at.isoformat()},
    )
    summary = client.get("/analytics/summary")
    snapshot = client.post("/analytics/snapshots/refresh")
    latest = client.get("/analytics/snapshots/latest")

    assert response_event.status_code == 201
    assert close_event.status_code == 201
    assert summary.status_code == 200
    assert summary.json()["avg_response_time_seconds"] == pytest.approx(10_800, abs=1)
    assert summary.json()["avg_sales_cycle_days"] == pytest.approx(12, abs=0.001)
    assert snapshot.status_code == 201
    assert snapshot.json()["avg_sales_cycle_days"] == pytest.approx(12, abs=0.001)
    assert latest.json()["snapshot_id"] == snapshot.json()["snapshot_id"]
    with db_session_factory() as db:
        assert db.query(SalesInteraction).filter_by(lead_id=lead_id).count() == 2
        assert db.query(SalesAnalytics).count() == 1


def test_snapshot_refresh_is_manager_only(
    client: TestClient,
) -> None:
    response = client.post(
        "/analytics/snapshots/refresh",
        headers=_auth("sales_rep"),
    )
    assert response.status_code == 403


def test_interaction_rejects_events_before_lead_creation(
    client: TestClient,
    db_session_factory: sessionmaker[Session],
) -> None:
    lead_id = _add_lead_with_score(
        db_session_factory,
        company_name="New Prospect",
        lead_status="new",
        revenue=10_000,
        score=30,
        probability=0.3,
        priority="low",
    )
    response = client.post(
        f"/analytics/interactions/{lead_id}",
        json={"interaction_type": "response_received", "occurred_at": "2000-01-01T00:00:00Z"},
    )
    assert response.status_code == 422


def test_interaction_rejects_events_far_in_the_future(
    client: TestClient,
    db_session_factory: sessionmaker[Session],
) -> None:
    lead_id = _add_lead_with_score(
        db_session_factory,
        company_name="Future Event Prospect",
        lead_status="new",
        revenue=10_000,
        score=30,
        probability=0.3,
        priority="low",
    )
    future_time = datetime.now(timezone.utc) + timedelta(days=30)

    response = client.post(
        f"/analytics/interactions/{lead_id}",
        json={"interaction_type": "response_received", "occurred_at": future_time.isoformat()},
    )

    assert response.status_code == 422
    assert "future" in response.json()["detail"]


def test_score_constraints_reject_out_of_range_values(
    db_session_factory: sessionmaker[Session],
) -> None:
    with db_session_factory() as db:
        lead = Lead(company_name="Constraint Co", industry="Technology", contact_name="Casey")
        db.add(lead)
        db.flush()
        db.add(
            LeadScore(
                lead_id=lead.lead_id,
                lead_score=101,
                conversion_probability=0.5,
                priority_level="high",
                scoring_factors={},
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
