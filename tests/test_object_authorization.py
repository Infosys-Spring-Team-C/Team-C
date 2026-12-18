"""Object-level authorization tests (BAC-03 SEC-01 / SEC-02).

Before this round ``owner_id`` was written on create but never enforced, so any
authenticated ``rep`` could read, edit, re-score, append to and CRM-sync any
other rep's leads simply by changing the id in the URL.  ``BAC-03`` recorded 11
such failures (tests 6-14 and 16).  Each is re-asserted here as a *pass*, plus
the sub-resource paths the audit called out (conversation ids, campaign ids,
sync-log retry) and the two roles whose behaviour must not change.

The intended model:

* ``admin`` / ``manager`` - organisation-wide (they can already delete any
  lead), ``viewer`` - read-only across the workspace.  ``READ_ALL_ROLES``.
* ``rep`` - its own leads plus **unowned** leads (the shared pool), because
  ``ON DELETE SET NULL`` and the demo seed both leave ``owner_id`` NULL.
* A cross-owner answer is **404**, never 403, so ids cannot be enumerated.
"""
from __future__ import annotations

import pytest

from backend.db import Lead


@pytest.fixture()
def rep2(client, admin) -> dict[str, str]:
    """A second, independent ``rep`` - the attacker in these scenarios."""
    created = client.post(
        "/api/v1/auth/users",
        headers=admin,
        json={
            "email": "rep.two@test.local",
            "password": "rep-two-password",
            "role": "rep",
            "full_name": "Rep Two",
        },
    )
    assert created.status_code == 201, created.text
    token = client.post(
        "/api/v1/auth/token",
        data={"username": "rep.two@test.local", "password": "rep-two-password"},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# BAC-03 tests 6-9: read / write / score / read-scores
# ---------------------------------------------------------------------------
def test_rep_cannot_read_another_owners_lead(client, lead, rep2):
    response = client.get(f"/api/v1/leads/{lead['id']}", headers=rep2)
    assert response.status_code == 404
    assert response.json()["code"] == "lead_not_found"


def test_rep_cannot_edit_another_owners_lead(client, lead, rep, rep2):
    response = client.patch(
        f"/api/v1/leads/{lead['id']}", headers=rep2, json={"company_name": "Tampered By Rep2"}
    )
    assert response.status_code == 404

    # The owner re-reads and confirms nothing changed.
    owner_view = client.get(f"/api/v1/leads/{lead['id']}", headers=rep)
    assert owner_view.status_code == 200
    assert owner_view.json()["company_name"] == "Acme Systems"


def test_rep_cannot_score_another_owners_lead(client, lead, rep, rep2):
    assert client.post(f"/api/v1/leads/{lead['id']}/scores", headers=rep2).status_code == 404
    assert client.get(f"/api/v1/leads/{lead['id']}/scores", headers=rep2).status_code == 404
    assert (
        client.get(f"/api/v1/leads/{lead['id']}/scores/latest", headers=rep2).status_code == 404
    )

    # The owner still can, so the control is not accidentally global.
    assert client.post(f"/api/v1/leads/{lead['id']}/scores", headers=rep).status_code == 200


# ---------------------------------------------------------------------------
# BAC-03 tests 12-14: lead-scoped sub-resources
# ---------------------------------------------------------------------------
def test_rep_cannot_read_insights_conversations_or_drafts_of_another_owner(
    client, lead, rep, rep2
):
    assert client.get(f"/api/v1/leads/{lead['id']}/insights", headers=rep2).status_code == 404
    assert (
        client.get(f"/api/v1/leads/{lead['id']}/conversations", headers=rep2).status_code == 404
    )
    assert (
        client.get(f"/api/v1/leads/{lead['id']}/outreach-drafts", headers=rep2).status_code == 404
    )
    assert (
        client.get(f"/api/v1/recommendations/{lead['id']}", headers=rep2).status_code == 404
    )

    # The owner's own reads still work.
    assert client.get(f"/api/v1/leads/{lead['id']}/insights", headers=rep).status_code == 200


def test_rep_cannot_append_to_another_owners_lead(client, lead, rep2):
    response = client.post(
        f"/api/v1/leads/{lead['id']}/conversations",
        headers=rep2,
        json={"summary": {"executive_summary": "Should be rejected"}, "transcript": "hi"},
    )
    assert response.status_code == 404

    response = client.post(
        f"/api/v1/leads/{lead['id']}/outreach-drafts",
        headers=rep2,
        json={"subject": "nope", "body": "nope", "tone": "friendly"},
    )
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# BAC-03 tests 10-11: CRM preview and sync are bulk exfiltration paths
# ---------------------------------------------------------------------------
def test_rep_cannot_preview_another_owners_lead(client, lead, rep2):
    response = client.post(
        "/api/v1/crm/sync/preview",
        headers=rep2,
        json={"provider": "salesforce", "lead_ids": [lead["id"]]},
    )
    assert response.status_code == 200
    record = response.json()["records"][0]
    # Reported exactly like a missing lead: no field dump, no existence leak.
    assert record["valid"] is False
    assert record["error"] == "Lead not found"
    assert "fields" not in record


def test_rep_cannot_sync_another_owners_lead(client, lead, rep2):
    response = client.post(
        "/api/v1/crm/sync",
        headers=rep2,
        json={"provider": "salesforce", "lead_ids": [lead["id"]], "simulate": True},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["records"][0]["status"] == "failed"
    assert body["records"][0]["error"] == "Lead not found"
    assert body["sync_log_ids"] == []


# ---------------------------------------------------------------------------
# BAC-03 test 16: the list endpoint must not leak other owners' rows
# ---------------------------------------------------------------------------
def test_rep_list_excludes_other_owners(client, lead, rep, rep2):
    mine = client.post(
        "/api/v1/leads",
        headers=rep2,
        json={"company_name": "Rep Two Own Co", "email": "own@rep2.test"},
    )
    assert mine.status_code == 201, mine.text

    listed = client.get("/api/v1/leads?page_size=500", headers=rep2)
    assert listed.status_code == 200
    names = {row["company_name"] for row in listed.json()}
    assert "Rep Two Own Co" in names
    assert "Acme Systems" not in names  # rep's lead
    # The count header agrees with the body, so paging cannot reveal more.
    assert listed.headers["X-Total-Count"] == str(len(listed.json()))


def test_rep_export_excludes_other_owners(client, lead, rep2):
    response = client.get("/api/v1/leads/export", headers=rep2)
    assert response.status_code == 200
    assert "Acme Systems" not in response.text


def test_manager_and_admin_keep_workspace_visibility(client, lead, manager, admin):
    for headers in (manager, admin):
        assert client.get(f"/api/v1/leads/{lead['id']}", headers=headers).status_code == 200
        listed = client.get("/api/v1/leads?page_size=500", headers=headers)
        assert "Acme Systems" in {row["company_name"] for row in listed.json()}


def test_unowned_leads_stay_in_the_shared_pool(client, rep, rep2, db):
    """``owner_id IS NULL`` means shared, not invisible.

    The demo seed and ``ON DELETE SET NULL`` both leave leads unowned; hiding
    them from every ``rep`` would blank the demo dashboard while still not
    protecting anybody.
    """
    orphan = Lead(
        company_name="Unowned Pool Co",
        email="pool@unowned.test",
        email_key="pool@unowned.test",
    )
    db.add(orphan)
    db.commit()

    for headers in (rep, rep2):
        response = client.get(f"/api/v1/leads/{orphan.id}", headers=headers)
        assert response.status_code == 200, response.text


# ---------------------------------------------------------------------------
# SEC-02: second-order ids (interaction / campaign / sync log)
# ---------------------------------------------------------------------------
def test_interaction_ids_are_scoped_to_their_lead(client, lead, rep, rep2):
    created = client.post(
        f"/api/v1/leads/{lead['id']}/conversations",
        headers=rep,
        json={"summary": {"executive_summary": "Owner transcript"}, "transcript": "hello"},
    )
    assert created.status_code == 201, created.text
    interaction_id = created.json()["id"]

    assert client.get(f"/api/v1/conversations/{interaction_id}", headers=rep).status_code == 200
    denied = client.get(f"/api/v1/conversations/{interaction_id}", headers=rep2)
    assert denied.status_code == 404
    assert denied.json()["code"] == "interaction_not_found"


def test_campaign_ids_are_scoped_to_their_lead(client, lead, rep, rep2):
    created = client.post(
        f"/api/v1/leads/{lead['id']}/outreach-drafts",
        headers=rep,
        json={"subject": "Owner draft", "body": "Body", "tone": "friendly"},
    )
    assert created.status_code == 201, created.text
    campaign_id = created.json()["id"]

    assert (
        client.get(f"/api/v1/outreach/campaigns/{campaign_id}", headers=rep).status_code == 200
    )
    denied = client.get(f"/api/v1/outreach/campaigns/{campaign_id}", headers=rep2)
    assert denied.status_code == 404
    assert denied.json()["code"] == "campaign_not_found"

    # Mutating someone else's campaign is refused too.
    patched = client.patch(
        f"/api/v1/outreach/campaigns/{campaign_id}",
        headers=rep2,
        json={"subject": "stolen", "body": "stolen", "tone": "friendly"},
    )
    assert patched.status_code == 404


def test_audit_only_sync_logs_are_scoped_to_their_requester(client, rep, rep2, admin):
    """A ``501 crm_not_configured`` row carries no lead id, so it falls back to
    the requester recorded at creation time.

    Without that rule any writer could replay (and churn the ``attempt_count``
    of) another writer's audit rows just by guessing a log id.
    """
    refused = client.post(
        "/api/v1/crm/sync",
        headers=rep,
        json={"provider": "hubspot", "lead_ids": [1]},
    )
    assert refused.status_code == 501, refused.text
    log_id = refused.json()["meta"]["sync_log_id"]

    denied = client.post(f"/api/v1/crm/sync-logs/{log_id}/retry", headers=rep2)
    assert denied.status_code == 404
    assert denied.json()["code"] == "sync_log_not_found"

    # The requester keeps the replay path the audit trail promises.
    allowed = client.post(f"/api/v1/crm/sync-logs/{log_id}/retry", headers=rep)
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["attempt_count"] == 2

    # ...and an admin can still repair any row.
    assert (
        client.post(f"/api/v1/crm/sync-logs/{log_id}/retry", headers=admin).status_code == 200
    )
