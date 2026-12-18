"""Security hardening tests: 401, 403, IDOR and injection (QA-03).

These tests are deliberately adversarial: they send the payloads an attacker
would try - missing and forged tokens, privilege-escalation attempts,
cross-user access, SQL injection and upload path traversal - and assert the
documented behaviour for each.  Nothing opens a socket or touches a real CRM.

What this file adds beyond the existing suites (``test_api_auth``,
``test_api_import``):

* a sweep proving *every* protected endpoint rejects anonymous callers,
  including endpoints the older tests never exercised;
* forged-token families (``alg=none``, claim tampering, malformed headers);
* the full RBAC matrix (viewer / rep / manager / admin) per endpoint tier;
* cross-user (IDOR) attempts, including the single-workspace read model the
  product deliberately uses - documented here so a future tenant boundary
  cannot regress silently (see ``docs/qa/coverage-gap-list.md``);
* SQL injection through query parameters *and* JSON bodies, followed by a
  "did the tables survive?" assertion;
* upload filename traversal and active-content (HTML / spreadsheet formula)
  handling.
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

from backend.db import Lead, User

#: Minimal valid CSV used for upload probes.
CSV_IMPORT = b"company_name,email\nQA03 Import Co,qa03.import@example.test\n"

#: Classic injection payloads, sent through every filter parameter.
SQLI_PAYLOADS = [
    "' OR '1'='1",
    "'; DROP TABLE leads; --",
    '"; DELETE FROM users; --',
    "%' UNION SELECT password_hash FROM users --",
    "1; ATTACH DATABASE '/tmp/evil.db' AS pwn --",
]


def _b64url(data: dict) -> str:
    raw = json.dumps(data, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _create_lead(client, headers, company: str, email: str) -> dict:
    response = client.post(
        "/api/v1/leads",
        headers=headers,
        json={"company_name": company, "email": email, "industry": "Software"},
    )
    assert response.status_code == 201, response.text
    return response.json()


# ---------------------------------------------------------------------------
# 401 - authentication boundary
# ---------------------------------------------------------------------------


def test_every_protected_endpoint_rejects_anonymous_callers(client, lead):
    """401 on every protected route, not just the ones older tests cover."""
    lead_id = lead["id"]
    probes = [
        ("GET", "/api/v1/leads", {}),
        ("GET", f"/api/v1/leads/{lead_id}", {}),
        ("GET", f"/api/v1/leads/{lead_id}/scores", {}),
        ("GET", f"/api/v1/leads/{lead_id}/scores/latest", {}),
        ("GET", f"/api/v1/leads/{lead_id}/insights", {}),
        ("GET", "/api/v1/analytics", {}),
        ("GET", "/api/v1/follow-ups", {}),
        ("GET", "/api/v1/crm/status", {}),
        ("GET", "/api/v1/crm/providers", {}),
        ("GET", "/api/v1/crm/sync-logs", {}),
        ("GET", "/api/v1/outreach/delivery-status", {}),
        ("GET", "/api/v1/outreach/campaigns/1", {}),
        ("GET", "/api/v1/auth/me", {}),
        ("GET", "/api/v1/auth/users", {}),
        ("POST", "/api/v1/leads", {"json": {"company_name": "Anon Corp"}}),
        (
            "POST",
            "/api/v1/leads/duplicate-check",
            {"json": {"company_name": "Anon Corp"}},
        ),
        ("POST", f"/api/v1/leads/{lead_id}/scores", {}),
        ("POST", f"/api/v1/leads/{lead_id}/insights", {"json": {}}),
        (
            "POST",
            "/api/v1/crm/sync",
            {"json": {"provider": "salesforce", "lead_ids": [lead_id]}},
        ),
        ("POST", "/api/v1/analytics/snapshot", {"json": {}}),
        ("POST", "/api/v1/conversations/summarize", {"json": {}}),
        ("POST", "/api/v1/outreach/generate", {"json": {}}),
        ("POST", "/api/v1/outreach/send", {"json": {}}),
        (
            "POST",
            "/api/v1/leads/import",
            {"files": {"file": ("anon.csv", CSV_IMPORT, "text/csv")}},
        ),
    ]
    for method, path, kwargs in probes:
        response = client.request(method, path, **kwargs)
        assert response.status_code == 401, (
            f"{method} {path} -> {response.status_code}: {response.text[:200]}"
        )
        assert response.json().get("code") in {"not_authenticated", "invalid_credentials"}


def test_health_and_root_remain_public(client):
    """The anonymous health probes must stay open - they gate the deploy."""
    for path in ("/health", "/api/v1/health", "/"):
        response = client.get(path)
        assert response.status_code == 200, f"{path} should be public"


def test_malformed_authorization_headers_are_rejected(client):
    bad_headers = [
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer "},
        {"Authorization": "Bearer not.a.jwt"},
        {"Authorization": "Basic dXNlcjpwYXNz"},
        {"Authorization": "Token abc123"},
        {"Authorization": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJyZXVAZGVzdC5sb2MifQ."},
    ]
    for headers in bad_headers:
        response = client.get("/api/v1/leads", headers=headers)
        assert response.status_code == 401, (headers, response.text)


def test_alg_none_token_is_rejected(client):
    """A token that disables signature verification must never be accepted."""
    payload = {"sub": "rep@test.local", "role": "admin", "iat": 0, "exp": 4102444800}
    unsigned = f"{_b64url({'alg': 'none', 'typ': 'JWT'})}.{_b64url(payload)}."
    response = client.get(
        "/api/v1/leads", headers={"Authorization": f"Bearer {unsigned}"}
    )
    assert response.status_code == 401


def test_token_with_tampered_role_claim_is_rejected(client, rep):
    """Flipping ``role`` to admin inside a real token must fail verification."""
    token = rep["Authorization"].split()[1]
    header_b64, claims_b64, signature = token.split(".")
    claims = json.loads(
        base64.urlsafe_b64decode(claims_b64 + "=" * (-len(claims_b64) % 4))
    )
    claims["role"] = "admin"
    forged = f"{header_b64}.{_b64url(claims)}.{signature}"

    response = client.get(
        "/api/v1/auth/users", headers={"Authorization": f"Bearer {forged}"}
    )
    assert response.status_code == 401

    # Control: the untampered token authenticates, and is correctly refused
    # user administration because a rep is not an admin (403, not 401).
    control = client.get(
        "/api/v1/auth/users", headers={"Authorization": f"Bearer {token}"}
    )
    assert control.status_code == 403


# ---------------------------------------------------------------------------
# 403 - authorization tiers
# ---------------------------------------------------------------------------


def test_viewer_is_forbidden_on_every_mutating_endpoint(client, viewer, lead, seeded_users):
    lead_id = lead["id"]
    viewer_id = seeded_users["viewer"].id
    probes = [
        ("POST", "/api/v1/leads", {"json": {"company_name": "Viewer Corp"}}),
        ("PATCH", f"/api/v1/leads/{lead_id}", {"json": {"stage": "qualified"}}),
        ("DELETE", f"/api/v1/leads/{lead_id}", {}),
        ("POST", f"/api/v1/leads/{lead_id}/scores", {}),
        ("POST", f"/api/v1/leads/{lead_id}/insights", {"json": {}}),
        (
            "POST",
            "/api/v1/leads/import",
            {"files": {"file": ("viewer.csv", CSV_IMPORT, "text/csv")}},
        ),
        (
            "POST",
            "/api/v1/crm/sync",
            {"json": {"provider": "salesforce", "lead_ids": [lead_id]}},
        ),
        (
            "POST",
            "/api/v1/crm/sync/preview",
            {"json": {"provider": "salesforce", "lead_ids": [lead_id], "simulate": True}},
        ),
        (
            "POST",
            "/api/v1/crm/mappings/validate",
            {"json": {"provider": "salesforce"}},
        ),
        ("POST", "/api/v1/crm/sync-logs/1/retry", {"json": {}}),
        ("POST", "/api/v1/analytics/snapshot", {"json": {}}),
        ("POST", "/api/v1/conversations/summarize", {"json": {}}),
        ("POST", "/api/v1/outreach/generate", {"json": {}}),
        ("POST", "/api/v1/outreach/send", {"json": {}}),
        ("GET", "/api/v1/auth/users", {}),
        (
            "POST",
            "/api/v1/auth/users",
            {
                "json": {
                    "email": "viewer.created@test.local",
                    "password": "password123",
                    "role": "rep",
                }
            },
        ),
        # privilege escalation attempt: viewer promotes itself to admin
        ("PATCH", f"/api/v1/auth/users/{viewer_id}", {"json": {"role": "admin"}}),
    ]
    for method, path, kwargs in probes:
        response = client.request(method, path, headers=viewer, **kwargs)
        assert response.status_code == 403, (
            f"viewer {method} {path} -> {response.status_code}: {response.text[:200]}"
        )
        assert response.json()["code"] == "forbidden"


def test_rep_cannot_delete_leads_or_administer_users(client, rep, lead, seeded_users, db):
    """The writer tier (rep) must not reach manager/admin capabilities."""
    response = client.delete(f"/api/v1/leads/{lead['id']}", headers=rep)
    assert response.status_code == 403

    response = client.get("/api/v1/auth/users", headers=rep)
    assert response.status_code == 403

    response = client.post(
        "/api/v1/auth/users",
        headers=rep,
        json={"email": "rep.created@test.local", "password": "password123", "role": "admin"},
    )
    assert response.status_code == 403

    # horizontal escalation attempt: rep demotes the admin account
    response = client.patch(
        f"/api/v1/auth/users/{seeded_users['admin'].id}",
        headers=rep,
        json={"role": "viewer"},
    )
    assert response.status_code == 403
    db.expire_all()
    assert db.get(User, seeded_users["admin"].id).role == "admin"


def test_manager_can_write_and_delete_but_cannot_administer_users(client, manager, lead):
    """Manager sits between rep and admin: delete yes, user directory no."""
    response = client.delete(f"/api/v1/leads/{lead['id']}", headers=manager)
    assert response.status_code == 204

    response = client.get("/api/v1/auth/users", headers=manager)
    assert response.status_code == 403

    response = client.post(
        "/api/v1/auth/users",
        headers=manager,
        json={"email": "mgr.created@test.local", "password": "password123", "role": "rep"},
    )
    assert response.status_code == 403


# ---------------------------------------------------------------------------
# IDOR - cross-user access
# ---------------------------------------------------------------------------


def test_leads_are_scoped_to_their_owner_and_authentication_is_the_boundary(
    client, rep, lead, admin
):
    """Object-level access: a rep sees its own leads, never another rep's.

    Rewritten for **BAC-03 SEC-01**.  The product is still single-workspace by
    design (no tenant column - see ``docs/qa/coverage-gap-list.md`` GAP-11),
    but ``leads.owner_id`` is now *enforced*: a second ``rep`` who changes the
    id in the URL gets **404**, byte-identical to the answer for a lead that
    does not exist, so ids cannot be enumerated.  ``admin``/``manager`` stay
    organisation-wide and ``viewer`` keeps read-only workspace visibility; both
    are listed in ``READ_ALL_ROLES`` in ``backend/deps.py``.
    """
    created = client.post(
        "/api/v1/auth/users",
        headers=admin,
        json={
            "email": "rep2@test.local",
            "password": "rep2-password",
            "role": "rep",
            "full_name": "Rep Two",
        },
    )
    assert created.status_code == 201, created.text
    token2 = client.post(
        "/api/v1/auth/token",
        data={"username": "rep2@test.local", "password": "rep2-password"},
    ).json()["access_token"]
    rep2 = {"Authorization": f"Bearer {token2}"}

    # Cross-owner read is denied...
    response = client.get(f"/api/v1/leads/{lead['id']}", headers=rep2)
    assert response.status_code == 404
    assert response.json()["code"] == "lead_not_found"
    # ...and the response is indistinguishable from a genuinely missing lead,
    # so the 404 cannot be used to probe which ids exist.  ``detail`` only
    # echoes the id the caller already supplied, which reveals nothing.
    missing = client.get("/api/v1/leads/999999", headers=rep2)
    assert missing.status_code == 404
    assert response.json()["code"] == missing.json()["code"] == "lead_not_found"
    assert response.json()["meta"] == missing.json()["meta"] is None

    # Anonymous callers learn nothing - not even whether the lead exists.
    assert client.get(f"/api/v1/leads/{lead['id']}").status_code == 401

    # ...and the second member still holds only the rep role.
    assert client.get("/api/v1/auth/users", headers=rep2).status_code == 403

    # The owner and an administrator are unaffected.
    assert client.get(f"/api/v1/leads/{lead['id']}", headers=rep).status_code == 200
    assert client.get(f"/api/v1/leads/{lead['id']}", headers=admin).status_code == 200


def test_unknown_ids_return_404_without_leaking_existence(client, viewer, rep):
    for headers in (viewer, rep):
        response = client.get("/api/v1/leads/999999", headers=headers)
        assert response.status_code == 404
        assert response.json()["code"] == "lead_not_found"
    # Anonymous callers cannot even probe for existence (401, not 404).
    assert client.get("/api/v1/leads/999999").status_code == 401


def test_mass_assignment_of_owner_or_id_is_ignored(client, rep, seeded_users, db):
    """A caller must not be able to choose the owner or primary key."""
    response = client.post(
        "/api/v1/leads",
        headers=rep,
        json={
            "company_name": "Ownership Test",
            "email": "owner.test@example.test",
            "id": 999999,
            "owner_id": seeded_users["admin"].id,
            "role": "admin",
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["id"] != 999999
    assert db.get(Lead, 999999) is None

    row = db.get(Lead, body["id"])
    assert row is not None
    assert row.owner_id == seeded_users["rep"].id


# ---------------------------------------------------------------------------
# Injection
# ---------------------------------------------------------------------------


def test_sql_injection_through_filters_neither_errors_nor_drops_data(
    client, rep, lead, db
):
    baseline = len(client.get("/api/v1/leads", headers=rep).json())
    assert baseline >= 1
    for payload in SQLI_PAYLOADS:
        for params in ({"query": payload}, {"stage": payload}, {"industry": payload}):
            response = client.get("/api/v1/leads", headers=rep, params=params)
            # Safe outcomes only: 200 (parameterised query, no match) or 422
            # (the stage enum validator rejects the payload outright).  A 5xx
            # would mean the payload reached the database engine raw.
            assert response.status_code in (200, 422), (params, response.text)
            assert response.status_code < 500, (params, response.text)
            if response.status_code == 200:
                assert isinstance(response.json(), list)

    # The tables survived: same lead count, all user accounts intact.
    assert len(client.get("/api/v1/leads", headers=rep).json()) == baseline
    assert db.query(User).count() == 4  # admin / manager / rep / viewer


def test_like_wildcards_in_filters_are_handled_without_errors(client, rep):
    """``%`` and ``_`` are LIKE metacharacters; they may act as wildcards
    (cosmetic at most - every authenticated member already lists all leads),
    but they must never raise a server error or change data."""
    for payload in ("%", "_", "%%%", "%_%"):
        response = client.get("/api/v1/leads", headers=rep, params={"query": payload})
        assert response.status_code == 200, payload
        assert isinstance(response.json(), list)


def test_sql_injection_through_json_body_is_stored_as_plain_data(client, rep, db):
    evil = "'; DROP TABLE leads; --"
    response = client.post(
        "/api/v1/leads",
        headers=rep,
        json={"company_name": evil, "email": "sqli.body@example.test"},
    )
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["company_name"] == evil  # stored verbatim as data

    fetched = client.get(f"/api/v1/leads/{created['id']}", headers=rep)
    assert fetched.json()["company_name"] == evil
    assert db.query(User).count() == 4  # users table untouched
    assert db.query(Lead).count() == 1  # no rows vanished


def test_upload_filename_traversal_never_writes_outside_the_upload(client, rep):
    variants = [
        (
            "..\\..\\..\\..\\tmp\\pwned_qa03_a.csv",
            b"company_name,email\nTraversal A,trav.a@example.test\n",
        ),
        (
            "../../../../tmp/pwned_qa03_b.csv",
            b"company_name,email\nTraversal B,trav.b@example.test\n",
        ),
    ]
    for name, content in variants:
        response = client.post(
            "/api/v1/leads/import",
            headers=rep,
            files={"file": (name, content, "text/csv")},
        )
        assert response.status_code == 200, response.text
        report = response.json()
        assert report["filename"] == name  # echoed as data, never used as a path
        assert report["imported"] == 1

    # The names were never used as filesystem paths.
    for name, _ in variants:
        assert not (Path.cwd() / name).resolve().exists()

    # A traversal name that is not even a .csv is refused outright.
    response = client.post(
        "/api/v1/leads/import",
        headers=rep,
        files={"file": ("../../../../etc/passwd", b"root:x:0:0\n", "text/csv")},
    )
    assert response.status_code == 415


def test_active_content_is_kept_as_inert_data_and_served_as_json(client, rep):
    """HTML and spreadsheet formulas are stored as text and served as JSON.

    The API never renders a document (the Streamlit UI escapes on render), and
    no server-side CSV export exists, so formula strings stay inert data.
    """
    payloads = [
        ("<script>alert('qa03')</script>", "xss@example.test"),
        ('=HYPERLINK("http://evil.example","click")', "formula@example.test"),
    ]
    for company, email in payloads:
        created = client.post(
            "/api/v1/leads", headers=rep, json={"company_name": company, "email": email}
        )
        assert created.status_code == 201, created.text
        fetched = client.get(f"/api/v1/leads/{created.json()['id']}", headers=rep)
        assert fetched.headers["content-type"].startswith("application/json")
        assert fetched.json()["company_name"] == company
