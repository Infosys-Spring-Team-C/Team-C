"""Unit tests for the frontend compatibility layer.

These tests exercise the translation only: no server, no database and no AI
call. A fake transport records the request that would have been sent.
"""
from __future__ import annotations

import pytest

from frontend import api_compat


class FakeResponse:
    def __init__(self, status_code: int, payload=None, text: str = ""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


@pytest.fixture(autouse=True)
def _no_ambient_token(monkeypatch):
    for name in (
        "SALES_GENIE_BACKEND_TOKEN",
        "SALES_GENIE_BACKEND_EMAIL",
        "SALES_GENIE_BACKEND_PASSWORD",
        "SALES_GENIE_BACKEND_BASE_URL",
        "BACKEND_URL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(api_compat, "_TOKEN", None)
    monkeypatch.setattr(api_compat, "_ALLOW_ENV_AUTO_LOGIN", True)


@pytest.fixture
def transport(monkeypatch):
    calls: list[dict] = []

    def fake_request(method, url, **kwargs):
        calls.append({"method": method, "url": url, **kwargs})
        return fake_request.response

    fake_request.response = FakeResponse(200, {})
    fake_request.calls = calls
    monkeypatch.setattr(api_compat.requests, "request", fake_request)
    return fake_request


def test_base_url_defaults_and_environment(monkeypatch):
    assert api_compat.resolve_base_url() == "http://127.0.0.1:8000"
    monkeypatch.setenv("SALES_GENIE_BACKEND_BASE_URL", "http://api.local:9000/")
    assert api_compat.resolve_base_url() == "http://api.local:9000"


def test_lead_is_normalised_for_the_ui():
    lead = api_compat.normalise_lead(
        {
            "id": "7",
            "company_name": "Acme",
            "explicit_needs": "Reduce manual reporting",
            "status": "prospecting",
            "stage": "prospecting",
            "funding_stage": "Series B",
        }
    )
    assert lead["lead_id"] == "7"
    assert lead["business_need"] == "Reduce manual reporting"
    assert lead["lead_status"] == "prospecting"
    assert lead["lifecycle_stage"] == "prospecting"
    assert lead["funding_stage"] == "Series B"


def test_create_payload_maps_ui_fields_and_stage_alias():
    payload = api_compat.lead_payload(
        {
            "company_name": "Acme",
            "business_need": "Scale ETL",
            "lead_status": "Proposal Sent",
        }
    )
    assert payload["explicit_needs"] == "Scale ETL"
    assert payload["stage"] == "proposal"
    assert "lead_status" not in payload


def test_score_keeps_missing_probability_and_labels_dimensions():
    score = api_compat.normalise_score(
        {
            "lead_id": 3,
            "score": 82,
            "priority_level": "hot",
            "conversion_probability": None,
            "explanation": "No calibrated model is configured.",
            "recommended_next_action": "Schedule discovery.",
            "factors": [
                {"name": "Company Fit", "dimension": "Fit"},
                {"name": "Intent", "dimension": "Intent"},
            ],
        }
    )
    assert score["lead_score"] == 82
    assert score["conversion_probability"] is None
    assert score["scoring_factors"] == ["Company Fit (Fit)", "Intent"]
    assert score["next_action"] == "Schedule discovery."


def test_insight_post_shape_is_flat_and_joins_hypotheses():
    # POST /leads/{id}/insights returns a flat LeadIntelligence.
    insight = api_compat.normalise_insight(
        {
            "company_overview": "A logistics operator.",
            "possible_needs": [{"statement": "Automate exceptions", "rationale": "x"}],
            "opportunities": [{"statement": "Reduce handling cost", "rationale": "y"}],
            "product_industry_fit": "Strong fit.",
            "qualification": {"category": "Qualified", "confidence": "medium"},
            "confidence": "medium",
        }
    )
    assert insight["business_needs"] == "Automate exceptions"
    assert insight["opportunities"] == "Reduce handling cost"
    assert insight["industry_situation"] == "A logistics operator."
    assert insight["qualification_category"] == "Qualified"
    assert insight["confidence"] == "medium"


def test_insight_persisted_row_shape_is_supported():
    # GET /leads/{id}/insights returns stored rows with different key names.
    insight = api_compat.normalise_insight(
        {
            "industry_context": "A retail chain.",
            "business_needs": [{"statement": "Unify stock data"}],
            "opportunities": [{"statement": "Cut stockouts"}],
            "recommended_value_proposition": "Good fit.",
            "qualification": {"category": "Nurture"},
        }
    )
    assert insight["business_needs"] == "Unify stock data"
    assert insight["opportunities"] == "Cut stockouts"
    assert insight["industry_situation"] == "A retail chain."
    assert insight["product_industry_fit"] == "Good fit."
    assert insight["qualification_category"] == "Nurture"


def test_insight_with_no_context_says_so():
    insight = api_compat.normalise_insight({})
    assert "No explicit need" in insight["business_needs"]
    assert "No opportunity" in insight["opportunities"]
    assert "No company overview" in insight["industry_situation"]


def test_saved_analysis_list_returns_newest_and_handles_empty(transport):
    transport.response = FakeResponse(
        200,
        [
            {"industry_context": "Newest.", "business_needs": [{"statement": "A"}]},
            {"industry_context": "Older.", "business_needs": [{"statement": "B"}]},
        ],
    )
    ok, data = api_compat.api_get("http://api.local", "/intelligence/analyze/4")
    assert ok is True
    assert data["industry_situation"] == "Newest."

    transport.response = FakeResponse(200, [])
    ok, data = api_compat.api_get("http://api.local", "/intelligence/analyze/4")
    assert ok is False
    assert data["status_code"] == 404
    assert "No saved analysis" in data["error"]


def test_draft_maps_subject_and_body():
    draft = api_compat.normalise_draft(
        {"subject_line": "Quick question", "body": "Hello", "channel": "Email"}
    )
    assert draft["email_subject"] == "Quick question"
    assert draft["email_content"] == "Hello"


def test_analytics_derives_bands_and_industries():
    dashboard = api_compat.normalise_analytics(
        {
            "total_leads": 5,
            "conversion_rate": {"value": 0.2},
            "outreach_activity": 4,
            "interactions_logged": 2,
            "lead_score_distribution": [
                {"band": "70-100", "count": 2},
                {"band": "45-69", "count": 1},
                {"band": "0-44", "count": 1},
            ],
        },
        [{"industry": "Software"}, {"industry": "Software"}, {"industry": ""}],
    )
    assert dashboard["hot_leads"] == 2
    assert dashboard["warm_leads"] == 1
    assert dashboard["cold_leads"] == 1
    assert dashboard["conversion_rate"] == 20.0
    assert dashboard["emails_generated"] == 4
    assert dashboard["emails_sent"] == 0
    assert dashboard["industry_distribution"] == {"Software": 2, "Unknown": 1}


def test_bulk_records_become_importable_csv():
    content = api_compat.records_to_csv(
        [
            {
                "company_name": "Acme",
                "business_need": "Scale ETL",
                "lead_status": "Qualified",
                "email": "a@acme.test",
            }
        ]
    ).decode("utf-8")
    assert "company_name" in content
    assert "business_need" in content
    assert "Scale ETL" in content
    assert "qualified" in content


def test_get_leads_calls_canonical_path_and_normalises(transport):
    transport.response = FakeResponse(200, [{"id": "1", "company_name": "Acme"}])
    ok, data = api_compat.api_get("http://api.local", "/leads/")
    assert ok is True
    assert data[0]["lead_id"] == "1"
    call = transport.calls[0]
    assert call["method"] == "GET"
    assert call["url"] == "http://api.local/api/v1/leads"
    assert call["params"] == {"page_size": 500}


def test_create_lead_wraps_response_for_the_ui(transport):
    transport.response = FakeResponse(201, {"id": "9", "company_name": "Acme"})
    ok, data = api_compat.api_post(
        "http://api.local", "/leads/", json_data={"company_name": "Acme"}
    )
    assert ok is True
    assert data["lead"]["lead_id"] == "9"
    assert data["message"]
    assert transport.calls[0]["url"] == "http://api.local/api/v1/leads"


def test_bulk_import_sends_a_csv_file(transport):
    transport.response = FakeResponse(
        200, {"imported": 2, "duplicates": 1, "invalid": 0}
    )
    ok, data = api_compat.api_post(
        "http://api.local",
        "/leads/bulk",
        json_data=[{"company_name": "Acme"}, {"company_name": "Globex"}],
    )
    assert ok is True
    assert data["message"] == "2 imported, 1 duplicates, 0 invalid."
    call = transport.calls[0]
    assert call["url"] == "http://api.local/api/v1/leads/import"
    assert call["files"]["file"][0] == "leads.csv"


def test_send_email_always_succeeds_with_mailto_info(transport):
    """Send now always succeeds and returns mailto: info for the frontend."""
    transport.response = FakeResponse(
        200,
        {
            "configured": True,
            "success": True,
            "message": "Mailto redirect prepared; your email client will send the message.",
            "campaign_id": None,
            "status": "sent",
            "recipient": "dana@acme.test",
            "subject": "Hi",
        },
    )
    ok, data = api_compat.api_post(
        "http://api.local",
        "/outreach/send-email",
        json_data={
            "lead_id": "1",
            "recipient_email": "dana@acme.test",
            "subject": "Hi",
            "body": "Hello",
        },
    )
    assert ok is True
    assert data["success"] is True
    assert data["status"] == "sent"
    assert "recipient" in data
    assert "subject" in data


def test_send_email_maps_a_successful_delivery(transport):
    transport.response = FakeResponse(
        200,
        {
            "configured": True,
            "success": True,
            "message": "E-mail sent to dana@acme.test via smtp.",
            "campaign_id": 7,
            "status": "sent",
        },
    )
    ok, data = api_compat.api_post(
        "http://api.local",
        "/outreach/send-email",
        json_data={
            "lead_id": "1",
            "recipient_email": "dana@acme.test",
            "subject": "Hi",
            "body": "Hello",
            "campaign_id": 7,
        },
    )
    assert ok is True
    assert data["success"] is True
    assert data["campaign_id"] == 7
    assert "sent" in data["message"]
    assert transport.calls[0]["json"]["campaign_id"] == 7


def test_delivery_status_is_forwarded(transport):
    transport.response = FakeResponse(
        200, {"mode": "smtp", "configured": True, "from_address": "a@b.test"}
    )
    ok, data = api_compat.api_get("http://api.local", "/outreach/delivery-status")
    assert ok is True
    assert data["mode"] == "smtp"
    assert transport.calls[0]["url"].endswith("/api/v1/outreach/delivery-status")


def test_session_token_helpers_roundtrip():
    api_compat.set_token("session-token")
    assert api_compat.get_token() == "session-token"
    assert api_compat.has_token() is True
    api_compat.clear_token()
    assert api_compat.get_token() is None
    assert api_compat.has_token() is False


def test_env_auto_login_can_be_disabled(monkeypatch, transport):
    monkeypatch.setenv("SALES_GENIE_BACKEND_TOKEN", "env-token")
    transport.response = FakeResponse(401, {"detail": "Not authenticated"})
    api_compat.set_env_auto_login(False)
    assert api_compat.get_token() is None
    ok, data = api_compat.api_get("http://api.local", "/leads/")
    assert ok is False
    assert data["status_code"] == 401

    api_compat.set_env_auto_login(True)
    transport.response = FakeResponse(200, [])
    ok, _ = api_compat.api_get("http://api.local", "/leads/")
    assert ok is True
    assert transport.calls[-1]["headers"]["Authorization"] == "Bearer env-token"


def test_missing_draft_is_reported_not_faked(transport):
    transport.response = FakeResponse(200, [])
    ok, data = api_compat.api_get("http://api.local", "/intelligence/outreach/4")
    assert ok is False
    assert data["status_code"] == 404


def test_auth_error_is_actionable(transport):
    transport.response = FakeResponse(401, {"detail": "Not authenticated"})
    ok, data = api_compat.api_get("http://api.local", "/leads/")
    assert ok is False
    assert "SALES_GENIE_BACKEND_TOKEN" in data["error"]


def test_sign_in_stores_the_token_and_sign_out_forgets_it(monkeypatch):
    calls: list[dict] = []

    def fake_post(url, **kwargs):
        calls.append({"url": url, **kwargs})
        return FakeResponse(200, {"access_token": "abc123", "token_type": "bearer"})

    monkeypatch.setattr(api_compat.requests, "post", fake_post)
    ok, message = api_compat.login("http://api.local/", "a@b.test", "secret")
    assert ok is True
    assert message == ""
    assert api_compat.has_token() is True
    assert calls[0]["url"] == "http://api.local/api/v1/auth/token"
    assert calls[0]["data"] == {"username": "a@b.test", "password": "secret"}

    api_compat.clear_token()
    assert api_compat.has_token() is False


def test_sign_in_failure_keeps_no_token(monkeypatch):
    monkeypatch.setattr(
        api_compat.requests,
        "post",
        lambda url, **kwargs: FakeResponse(401, {"detail": "Incorrect username or password"}),
    )
    ok, message = api_compat.login("http://api.local", "a@b.test", "wrong")
    assert ok is False
    assert "Incorrect username or password" in message
    assert api_compat.has_token() is False


def test_register_posts_details_stores_token_and_never_sends_a_role(monkeypatch):
    calls: list[dict] = []

    def fake_post(url, **kwargs):
        calls.append({"url": url, **kwargs})
        return FakeResponse(201, {"access_token": "reg-token", "token_type": "bearer"})

    monkeypatch.setattr(api_compat.requests, "post", fake_post)
    ok, message = api_compat.register(
        "http://api.local/", "new@user.test", "longpassword", "New User"
    )
    assert ok is True
    assert message == ""
    assert api_compat.get_token() == "reg-token"
    assert calls[0]["url"] == "http://api.local/api/v1/auth/register"
    assert calls[0]["json"] == {
        "email": "new@user.test",
        "password": "longpassword",
        "full_name": "New User",
    }
    assert "role" not in calls[0]["json"]


def test_register_failure_surfaces_detail_and_keeps_no_token(monkeypatch):
    monkeypatch.setattr(
        api_compat.requests,
        "post",
        lambda url, **kwargs: FakeResponse(
            409,
            {
                "detail": "A user with this email already exists.",
                "code": "user_exists",
            },
        ),
    )
    ok, message = api_compat.register("http://api.local", "dup@user.test", "longpassword")
    assert ok is False
    assert "already exists" in message
    assert api_compat.has_token() is False


def test_register_validation_errors_are_readable(monkeypatch):
    payload = {
        "detail": [
            {
                "loc": ["body", "email"],
                "msg": "Enter a valid email address.",
                "type": "value_error",
            }
        ]
    }
    monkeypatch.setattr(
        api_compat.requests, "post", lambda url, **kwargs: FakeResponse(422, payload)
    )
    ok, message = api_compat.register("http://api.local", "bad", "longpassword")
    assert ok is False
    assert "email" in message
    assert "Enter a valid email address." in message


def test_undefined_conversion_and_pipeline_are_flagged():
    dashboard = api_compat.normalise_analytics(
        {
            "total_leads": 3,
            "qualified_leads": 1,
            "converted_leads": 0,
            "conversion_rate": {"value": None},
            "pipeline_value": {"value": None, "pending_definition": True},
        },
        [],
    )
    assert dashboard["conversion_rate"] == 0.0
    assert dashboard["conversion_rate_defined"] is False
    assert dashboard["pipeline_value"] is None
    assert dashboard["pipeline_value_defined"] is False


def test_analytics_carries_real_aggregates_through():
    dashboard = api_compat.normalise_analytics(
        {
            "total_leads": 4,
            "qualified_leads": 2,
            "converted_leads": 1,
            "conversion_rate": {"value": 0.25},
            "pipeline_value": {"value": 120000, "pending_definition": False},
            "follow_up_tasks": 2,
            "activity_trend": [{"date": "2026-10-01", "activity": 1}],
            "source": "postgres",
            "generated_at": "2026-10-01T00:00:00Z",
        },
        [],
    )
    assert dashboard["qualified_leads"] == 2
    assert dashboard["converted_leads"] == 1
    assert dashboard["conversion_rate"] == 25.0
    assert dashboard["conversion_rate_defined"] is True
    assert dashboard["pipeline_value"] == 120000
    assert dashboard["pipeline_value_defined"] is True
    assert dashboard["follow_up_tasks"] == 2
    assert dashboard["activity_trend"][0]["activity"] == 1
    assert dashboard["source"] == "postgres"


def test_response_time_and_sales_cycle_pass_through_with_definitions():
    dashboard = api_compat.normalise_analytics(
        {
            "total_leads": 4,
            "qualified_leads": 2,
            "converted_leads": 1,
            "conversion_rate": {
                "value": 0.25,
                "definition": "converted / total",
                "pending_definition": False,
            },
            "pipeline_value": {
                "value": 120000,
                "definition": "open leads' revenue",
                "pending_definition": False,
            },
            "average_response_time_days": {
                "value": 2.4,
                "definition": "creation to first interaction",
                "pending_definition": False,
            },
            "average_sales_cycle_days": {
                "value": 15.0,
                "definition": "creation to conversion",
                "pending_definition": False,
            },
        },
        [],
    )
    assert dashboard["average_response_time_days"] == 2.4
    assert dashboard["average_response_time_defined"] is True
    assert dashboard["average_sales_cycle_days"] == 15.0
    assert dashboard["average_sales_cycle_defined"] is True
    assert dashboard["pipeline_value_definition"] == "open leads' revenue"
    assert dashboard["conversion_rate_definition"] == "converted / total"


def test_missing_kpi_values_are_not_reported_as_defined():
    dashboard = api_compat.normalise_analytics(
        {
            "pipeline_value": {
                "value": None,
                "definition": "open leads' revenue",
                "pending_definition": False,
            },
            "average_response_time_days": {
                "value": None,
                "definition": "creation to first interaction",
                "pending_definition": False,
            },
        },
        [],
    )
    assert dashboard["pipeline_value"] is None
    assert dashboard["pipeline_value_defined"] is False
    assert dashboard["pipeline_value_pending"] is False
    assert dashboard["average_response_time_defined"] is False


def test_conversation_summary_and_stored_row_are_normalised():
    summary = api_compat.normalise_conversation(
        {
            "executive_summary": "They want faster onboarding.",
            "key_discussion_points": ["Onboarding takes six weeks"],
            "action_items": [{"action": "Send onboarding plan", "owner": "AE"}],
            "suggested_follow_up": "Book a technical review.",
        }
    )
    assert summary["summary"] == "They want faster onboarding."
    assert summary["key_points"] == ["Onboarding takes six weeks"]
    assert summary["action_items"][0]["action"] == "Send onboarding plan"
    assert summary["suggested_follow_up"] == "Book a technical review."

    stored = api_compat.normalise_conversation(
        {
            "id": 11,
            "lead_id": 3,
            "interaction_date": "2026-10-02T09:30:00Z",
            "interaction_type": "call",
            "summary": "Stored summary.",
            "key_points": ["Budget approved"],
        }
    )
    assert stored["id"] == 11
    assert stored["created_at"].startswith("2026-10-02")
    assert stored["summary"] == "Stored summary."


def test_follow_up_row_is_normalised(transport):
    transport.response = FakeResponse(
        200,
        [
            {
                "lead_id": 3,
                "company_name": "Fabrikam",
                "priority": "high",
                "recommended_action": "Call today",
                "score": 88,
                "reason": "No contact for 9 days",
            }
        ],
    )
    ok, rows = api_compat.api_get("http://api.local", "/follow-ups")
    assert ok is True
    assert rows[0]["company_name"] == "Fabrikam"
    assert rows[0]["action"] == "Call today"
    assert rows[0]["priority"] == "high"
    assert transport.calls[0]["url"] == "http://api.local/api/v1/follow-ups"


def test_score_factors_expose_detail_for_the_breakdown_table():
    score = api_compat.normalise_score(
        {
            "lead_id": 3,
            "score": 61,
            "qualification_category": "Nurture",
            "model_version": "heuristic:deterministic-heuristic-v1",
            "factors": [
                {
                    "name": "Company Fit",
                    "dimension": "Fit",
                    "weight": 0.3,
                    "normalized_value": 0.8,
                    "points": 24,
                    "signal": "positive",
                    "explanation": "Industry matches the ICP.",
                }
            ],
        }
    )
    assert score["category"] == "Nurture"
    assert score["model_version"].startswith("heuristic:")
    assert score["factors_detail"][0]["points"] == 24
    assert score["factors_detail"][0]["signal"] == "positive"


def test_crm_endpoints_are_mapped_to_the_canonical_api(transport):
    transport.response = FakeResponse(200, {"connectivity": "simulated"})
    ok, status = api_compat.api_get("http://api.local", "/crm/status")
    assert ok is True
    assert status["connectivity"] == "simulated"
    assert transport.calls[-1]["url"] == "http://api.local/api/v1/crm/status"

    transport.response = FakeResponse(200, [])
    api_compat.api_get("http://api.local", "/crm/sync-logs")
    assert transport.calls[-1]["url"] == "http://api.local/api/v1/crm/sync-logs"

    transport.response = FakeResponse(200, {"mappings": {}})
    api_compat.api_get(
        "http://api.local", "/crm/field-mappings", params={"provider": "hubspot"}
    )
    assert transport.calls[-1]["url"] == "http://api.local/api/v1/crm/field-mappings"
    assert transport.calls[-1]["params"] == {"provider": "hubspot"}

    transport.response = FakeResponse(
        200, {"provider": "salesforce", "mode": "simulated"}
    )
    ok, result = api_compat.api_post(
        "http://api.local",
        "/crm/sync",
        json_data={
            "provider": "salesforce",
            "operation": "sync_contact",
            "lead_ids": [1],
            "simulate": True,
        },
    )
    assert ok is True
    assert result["mode"] == "simulated"
    assert transport.calls[-1]["url"] == "http://api.local/api/v1/crm/sync"


def test_frontend_does_not_claim_a_fabricated_accuracy():
    """The UI must not present a made-up accuracy figure (SRS D-10, D-13)."""
    from pathlib import Path

    source = (Path(__file__).resolve().parents[1] / "frontend" / "app.py").read_text(
        encoding="utf-8"
    )
    assert "Scoring Accuracy" not in source
    assert "98.4%" not in source
