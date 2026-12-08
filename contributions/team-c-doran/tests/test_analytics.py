"""Integration tests for Module 6 analytics endpoints and response tuning."""

import os
from collections.abc import Generator

os.environ.setdefault("DATABASE_URL", "sqlite://")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import get_db
from database.models import Base, Lead, LeadScore
from main import app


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
) -> Generator[TestClient, None, None]:
    """Override the API database dependency with the isolated test database."""
    def override_get_db() -> Generator[Session, None, None]:
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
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
