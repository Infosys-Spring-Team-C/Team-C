"""Integration and failure-handling tests (QA-04).

Extends the suite with the failure paths the product must survive:

* CRM transport failures at the *network* layer (DNS/refusal, timeout,
  HTTP 429 with ``Retry-After``, HTTP 400) are wrapped into typed
  ``CRMTransportError``s with correct retry semantics - no raw ``URLError``
  can escape to a 500;
* bulk CRM synchronisation with mixed outcomes - partial success, total
  failure, missing leads - audits *every* record instead of failing blind;
* AI engine failures at the HTTP level (502 ``ai_failed``,
  503 ``ai_unavailable``), with recovery on the next request and no poisoned
  state between requests;
* the automatic heuristic fallback when the AI package is unavailable
  (``SALES_GENIE_AI_BACKEND=auto``);
* bulk-import failure modes and the full import -> score -> CRM chain.

The transport is always a scripted fake: no test opens a socket or contacts a
real Salesforce org, HubSpot portal or model provider.
"""
from __future__ import annotations

import io
import urllib.error

from sqlalchemy import select

from backend.config import Settings, get_settings
from backend.db import CRMSyncLog, Lead, User
from backend.intelligence import IntelligenceError, reset_engine_cache
from backend.services.crm_transport import CRMTransportError, http_json

#: One scripted "success" response from a CRM transport.
SUCCESS = {"external_record_id": "00Q-ext-1", "http_status": 200, "attempts": 1}


class FakeTransport:
    """A transport that returns or raises a scripted sequence of results."""

    provider = "salesforce"
    max_attempts = 3
    backoff_seconds = 0.0

    def __init__(self, results):
        self.results = list(results)
        self.calls: list[tuple[str, dict]] = []

    def send(self, record_type: str, payload: dict) -> dict:
        self.calls.append((record_type, payload))
        item = self.results.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _create_leads(client, headers, count: int) -> list[int]:
    ids: list[int] = []
    for index in range(count):
        response = client.post(
            "/api/v1/leads",
            headers=headers,
            json={
                "company_name": f"Bulk Co {index}",
                "contact_name": f"Bulk Contact {index}",
                "email": f"bulk{index}@example.test",
                "industry": "Software",
            },
        )
        assert response.status_code == 201, response.text
        ids.append(response.json()["id"])
    return ids


# ---------------------------------------------------------------------------
# CRM transport: network-layer failures become typed errors
# ---------------------------------------------------------------------------


def test_connection_failures_become_retryable_transport_errors(monkeypatch):
    def refused(request, timeout=None):
        raise urllib.error.URLError("name or service not known")

    monkeypatch.setattr("urllib.request.urlopen", refused)
    try:
        http_json("POST", "https://crm.invalid/x", headers={}, body={}, timeout=1.0)
    except CRMTransportError as exc:
        assert exc.retryable is True
        assert exc.status_code is None
        assert "URLError" in str(exc)
    else:  # pragma: no cover - guard
        raise AssertionError("URLError must be wrapped as CRMTransportError")


def test_timeouts_become_retryable_transport_errors(monkeypatch):
    def timed_out(request, timeout=None):
        raise TimeoutError("timed out")

    monkeypatch.setattr("urllib.request.urlopen", timed_out)
    try:
        http_json("GET", "https://crm.invalid/x", headers={}, body=None, timeout=0.1)
    except CRMTransportError as exc:
        assert exc.retryable is True
        assert "TimeoutError" in str(exc)
    else:  # pragma: no cover - guard
        raise AssertionError("TimeoutError must be wrapped as CRMTransportError")


def test_http_error_statuses_map_to_retry_flags_and_retry_after(monkeypatch):
    def rate_limited(request, timeout=None):
        raise urllib.error.HTTPError(
            "https://crm.invalid/x",
            429,
            "Too Many Requests",
            {"Retry-After": "7"},
            io.BytesIO(b'{"message":"slow down"}'),
        )

    monkeypatch.setattr("urllib.request.urlopen", rate_limited)
    try:
        http_json("POST", "https://crm.invalid/x", headers={}, body={}, timeout=1.0)
    except CRMTransportError as exc:
        assert exc.status_code == 429
        assert exc.retryable is True
        assert exc.retry_after == 7.0
    else:  # pragma: no cover - guard
        raise AssertionError("HTTP 429 must be wrapped as CRMTransportError")

    def bad_request(request, timeout=None):
        raise urllib.error.HTTPError(
            "https://crm.invalid/x",
            400,
            "Bad Request",
            {},
            io.BytesIO(b'{"message":"invalid field"}'),
        )

    monkeypatch.setattr("urllib.request.urlopen", bad_request)
    try:
        http_json("POST", "https://crm.invalid/x", headers={}, body={}, timeout=1.0)
    except CRMTransportError as exc:
        assert exc.status_code == 400
        assert exc.retryable is False  # a 400 will not succeed on retry
    else:  # pragma: no cover - guard
        raise AssertionError("HTTP 400 must be wrapped as CRMTransportError")


# ---------------------------------------------------------------------------
# CRM sync: bulk outcomes are audited record by record
# ---------------------------------------------------------------------------


def test_bulk_live_sync_partial_failure_audits_every_record(
    client, rep, db, monkeypatch
):
    from backend.routers import analytics

    ids = _create_leads(client, rep, 3)
    transport = FakeTransport(
        [
            dict(SUCCESS, external_record_id="ext-1"),
            CRMTransportError(
                "invalid custom field", provider="salesforce", status_code=400,
                retryable=False,
            ),
            dict(SUCCESS, external_record_id="ext-3"),
        ]
    )
    monkeypatch.setattr(analytics, "transport_for", lambda provider: transport)

    response = client.post(
        "/api/v1/crm/sync",
        headers=rep,
        json={"provider": "salesforce", "operation": "upsert", "lead_ids": ids},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "partial"
    assert [record["status"] for record in body["records"]] == [
        "success",
        "failed",
        "success",
    ]
    assert body["records"][1]["http_status"] == 400
    assert len(body["sync_log_ids"]) == 3

    logs = db.scalars(
        select(CRMSyncLog)
        .where(CRMSyncLog.lead_id.in_(ids))
        .order_by(CRMSyncLog.id)
    ).all()
    assert len(logs) == 3
    assert [log.status for log in logs] == ["success", "failed", "success"]
    assert logs[1].response_metadata["mode"] == "live"
    assert "invalid custom field" in logs[1].error_message
    assert len(transport.calls) == 3  # every record attempted exactly once


def test_bulk_live_sync_total_failure_returns_502_but_keeps_audit_trail(
    client, rep, db, monkeypatch
):
    from backend.routers import analytics

    ids = _create_leads(client, rep, 2)
    transport = FakeTransport(
        [
            CRMTransportError(
                "gateway exploded", provider="salesforce", status_code=502,
                retryable=False,
            ),
            CRMTransportError(
                "gateway exploded", provider="salesforce", status_code=502,
                retryable=False,
            ),
        ]
    )
    monkeypatch.setattr(analytics, "transport_for", lambda provider: transport)

    response = client.post(
        "/api/v1/crm/sync",
        headers=rep,
        json={"provider": "salesforce", "operation": "upsert", "lead_ids": ids},
    )
    assert response.status_code == 502, response.text
    body = response.json()
    assert body["code"] == "crm_sync_failed"
    assert body["meta"]["provider"] == "salesforce"
    # Every attempt is still on the audit trail, even though the call failed.
    logs = db.scalars(select(CRMSyncLog).where(CRMSyncLog.lead_id.in_(ids))).all()
    assert len(logs) == 2
    assert all(log.status == "failed" for log in logs)
    assert all(log.response_metadata["mode"] == "live" for log in logs)


def test_simulated_bulk_sync_marks_missing_leads_failed_and_keeps_valid_ones(
    client, rep, db
):
    ids = _create_leads(client, rep, 1)
    response = client.post(
        "/api/v1/crm/sync",
        headers=rep,
        json={
            "provider": "salesforce",
            "operation": "upsert",
            "lead_ids": [ids[0], 999999],
            "simulate": True,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "simulated"
    assert body["status"] == "partial"
    assert body["records"][0]["status"] == "success"
    assert body["records"][1]["status"] == "failed"
    assert "not found" in body["records"][1]["error"].lower()
    # Only real leads receive audit rows.
    assert len(body["sync_log_ids"]) == 1
    logs = db.scalars(select(CRMSyncLog).where(CRMSyncLog.lead_id.in_(ids))).all()
    assert len(logs) == 1
    assert logs[0].response_metadata["mode"] == "simulated"


# ---------------------------------------------------------------------------
# AI engine: HTTP-level failure handling and recovery
# ---------------------------------------------------------------------------


def test_scoring_engine_failure_is_502_ai_failed(client, lead, rep, monkeypatch):
    from backend.routers import scoring

    class BrokenEngine:
        name = "broken"

        def score_lead(self, lead_dict):
            raise IntelligenceError("model provider timed out")

    monkeypatch.setattr(scoring, "get_engine", lambda: BrokenEngine())
    response = client.post(f"/api/v1/leads/{lead['id']}/scores", headers=rep)
    assert response.status_code == 502, response.text
    body = response.json()
    assert body["code"] == "ai_failed"
    assert "timed out" in body["detail"]
    assert "Traceback" not in response.text  # no internals leak to the client


def test_insights_engine_failure_is_502_ai_failed(client, lead, rep, monkeypatch):
    from backend.routers import intelligence

    class BrokenEngine:
        name = "broken"

        def analyze_lead(self, lead_dict):
            raise IntelligenceError("model provider unavailable")

    monkeypatch.setattr(intelligence, "get_engine", lambda: BrokenEngine())
    response = client.post(
        f"/api/v1/leads/{lead['id']}/insights", headers=rep, json={}
    )
    assert response.status_code == 502, response.text
    assert response.json()["code"] == "ai_failed"
    assert "Traceback" not in response.text


def test_engine_construction_failure_is_503_and_api_keeps_serving(
    client, lead, rep, monkeypatch
):
    """A misconfigured provider key must degrade to 503, not take the API down."""
    from backend.routers import intelligence

    def unavailable():
        raise IntelligenceError("GROQ_API_KEY is not configured for provider 'groq'")

    monkeypatch.setattr(intelligence, "get_engine", unavailable)
    response = client.post(
        f"/api/v1/leads/{lead['id']}/insights", headers=rep, json={}
    )
    assert response.status_code == 503, response.text
    assert response.json()["code"] == "ai_unavailable"

    # The outage is contained: health, reads and the scoring endpoint (which
    # resolves its own engine) keep working.
    assert client.get("/health").status_code == 200
    assert client.get("/api/v1/leads", headers=rep).status_code == 200
    scores = client.post(f"/api/v1/leads/{lead['id']}/scores", headers=rep)
    assert scores.status_code == 200, scores.text


def test_flaky_engine_failure_does_not_poison_later_requests(
    client, lead, rep, monkeypatch
):
    """One failed AI call must not break the next request (no cached failure)."""
    from backend.intelligence.heuristic import HeuristicEngine
    from backend.routers import scoring

    real = HeuristicEngine(get_settings())

    class FlakyEngine:
        name = "flaky"

        def __init__(self):
            self.calls = 0

        def score_lead(self, lead_dict):
            self.calls += 1
            if self.calls == 1:
                raise IntelligenceError("transient provider error")
            return real.score_lead(lead_dict)

    flaky = FlakyEngine()
    monkeypatch.setattr(scoring, "get_engine", lambda: flaky)

    first = client.post(f"/api/v1/leads/{lead['id']}/scores", headers=rep)
    assert first.status_code == 502
    assert first.json()["code"] == "ai_failed"

    second = client.post(f"/api/v1/leads/{lead['id']}/scores", headers=rep)
    assert second.status_code == 200, second.text
    assert isinstance(second.json()["score"], (int, float))
    assert flaky.calls == 2


def test_auto_backend_falls_back_to_heuristic_when_package_is_missing(
    client, lead, rep, monkeypatch
):
    """``auto`` must keep serving scores from the heuristic if the AI package
    cannot be imported - the API never goes down because of a missing package."""
    import backend.intelligence as intelligence

    monkeypatch.setattr(
        intelligence,
        "get_settings",
        lambda: Settings(ai_backend="auto", ai_provider="auto", jwt_secret="x" * 40),
    )
    monkeypatch.setattr(intelligence, "external_package_available", lambda: False)
    reset_engine_cache()
    try:
        response = client.post(f"/api/v1/leads/{lead['id']}/scores", headers=rep)
        assert response.status_code == 200, response.text
        assert "heuristic" in response.json()["model_version"]
    finally:
        reset_engine_cache()


# ---------------------------------------------------------------------------
# Bulk import: failure modes and the full chain
# ---------------------------------------------------------------------------


def test_all_invalid_import_rows_leave_existing_data_untouched(client, rep, lead):
    csv_content = (
        b"company_name,email\n"
        b"Bad Row One,not-an-email\n"
        b"Bad Row Two,also-not-an-email\n"
        b"Bad Row Three,missing-at-sign\n"
    )
    response = client.post(
        "/api/v1/leads/import",
        headers=rep,
        files={"file": ("all-bad.csv", csv_content, "text/csv")},
    )
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["imported"] == 0
    assert report["invalid"] == 3
    assert report["total_rows"] == 3

    # Nothing pre-existing was disturbed.
    leads = client.get("/api/v1/leads", headers=rep).json()
    assert len(leads) == 1
    assert client.get(f"/api/v1/leads/{lead['id']}", headers=rep).status_code == 200


def test_import_score_and_crm_chain_end_to_end(client, rep, db, monkeypatch):
    """The full pipeline: CSV import -> AI scoring -> live CRM sync."""
    from backend.routers import analytics

    csv_content = (
        b"company_name,email,industry\n"
        b"Chain Alpha,alpha@example.test,Software\n"
        b"Chain Beta,beta@example.test,Manufacturing\n"
        b"Chain Gamma,gamma@example.test,Finance\n"
    )
    imported = client.post(
        "/api/v1/leads/import",
        headers=rep,
        files={"file": ("chain.csv", csv_content, "text/csv")},
    )
    assert imported.status_code == 200, imported.text
    assert imported.json()["imported"] == 3

    leads = client.get(
        "/api/v1/leads", headers=rep, params={"page_size": 100}
    ).json()
    chain = [item for item in leads if item["company_name"].startswith("Chain ")]
    assert len(chain) == 3
    ids = [item["id"] for item in chain]

    for lead_id in ids:
        scored = client.post(f"/api/v1/leads/{lead_id}/scores", headers=rep)
        assert scored.status_code == 200, scored.text
        # Honest scoring: never a fabricated probability (SRS D-10).
        assert scored.json()["conversion_probability"] is None

    transport = FakeTransport(
        [dict(SUCCESS, external_record_id=f"ext-{index}") for index in range(3)]
    )
    monkeypatch.setattr(analytics, "transport_for", lambda provider: transport)
    synced = client.post(
        "/api/v1/crm/sync",
        headers=rep,
        json={"provider": "salesforce", "operation": "upsert", "lead_ids": ids},
    )
    assert synced.status_code == 200, synced.text
    assert synced.json()["status"] == "success"

    logs = db.scalars(select(CRMSyncLog).where(CRMSyncLog.lead_id.in_(ids))).all()
    assert len(logs) == 3
    assert all(log.response_metadata["mode"] == "live" for log in logs)
    # Import created exactly the three chain leads; users untouched.
    assert db.query(User).count() == 4
    assert db.query(Lead).count() == 3
