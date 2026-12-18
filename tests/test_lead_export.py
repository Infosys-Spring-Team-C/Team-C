"""Regression tests for the CSV lead export (BAC-05).

The endpoint was verified with throwaway scripts when it shipped but had no
committed coverage, so these tests pin the contract: authentication, the exact
column set, filtering, route ordering (``/export`` must never be parsed as an
integer lead id) and the reader-level RBAC it shares with ``GET /api/v1/leads``.
"""
from __future__ import annotations

import csv
import io


def _csv_bytes(rows: list[dict[str, str]], header: list[str]) -> bytes:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=header, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue().encode("utf-8")


def _create_lead(client, headers, **overrides) -> int:
    """Create a lead and return its id as an int.

    ``LeadRead`` serialises ``id`` as a *string* (JavaScript cannot represent
    every int64 exactly), so it has to be normalised before comparing against
    the integer ids parsed out of the CSV.
    """
    payload = {
        "company_name": "Export Corp",
        "industry": "Fintech",
        "contact_name": "Export Contact",
        "email": "contact@export.test",
        "company_size": "11-50",
        "stage": "prospecting",
    }
    payload.update(overrides)
    response = client.post("/api/v1/leads", headers=headers, json=payload)
    assert response.status_code in (201, 409), response.text
    if response.status_code == 409:
        return int(response.json()["meta"]["matched_lead_id"])
    return int(response.json()["id"])


def _export_rows(client, headers, **params) -> tuple[list[str], list[dict[str, str]]]:
    response = client.get("/api/v1/leads/export", headers=headers, params=params)
    assert response.status_code == 200, response.text
    reader = csv.DictReader(io.StringIO(response.text))
    return list(reader.fieldnames or []), list(reader)


def test_export_requires_authentication(client):
    response = client.get("/api/v1/leads/export")
    assert response.status_code == 401
    assert response.json()["code"] == "not_authenticated"


def test_export_returns_csv_with_the_documented_columns(client, rep, lead):
    response = client.get("/api/v1/leads/export", headers=rep)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    disposition = response.headers["content-disposition"]
    assert "attachment" in disposition and "salesgenie_leads.csv" in disposition

    reader = csv.DictReader(io.StringIO(response.text))
    assert reader.fieldnames == [
        "id",
        "company_name",
        "contact_name",
        "email",
        "phone",
        "industry",
        "lifecycle_stage",
        "lead_source",
        "website",
        "company_size",
        "annual_revenue",
        "funding_stage",
        "owner_id",
        "created_at",
        "updated_at",
    ]
    rows = list(reader)
    assert len(rows) == 1
    assert rows[0]["company_name"] == "Acme Systems"
    assert rows[0]["lifecycle_stage"] == "qualified"
    # The export carries the real model fields, so a file round-trips.
    assert rows[0]["email"] == "dana@acme.test"


def test_export_contains_every_lead_in_the_database(client, rep):
    _create_lead(client, rep, company_name="Alpha Export", email="alpha@export.test")
    _create_lead(client, rep, company_name="Beta Export", email="beta@export.test")

    _, rows = _export_rows(client, rep)
    names = {row["company_name"] for row in rows}
    assert {"Alpha Export", "Beta Export"} <= names


def test_export_filters_by_industry(client, rep):
    _create_lead(client, rep, company_name="Fin One", email="fin1@export.test", industry="Fintech")
    _create_lead(
        client, rep, company_name="Health One", email="health1@export.test", industry="Healthcare"
    )

    _, rows = _export_rows(client, rep, industry="fintech")
    assert [row["company_name"] for row in rows] == ["Fin One"]


def test_export_filters_by_query(client, rep):
    _create_lead(client, rep, company_name="Query Target Ltd", email="target@export.test")
    _create_lead(client, rep, company_name="Unrelated Vendor", email="other@export.test")

    _, rows = _export_rows(client, rep, query="query target")
    assert [row["company_name"] for row in rows] == ["Query Target Ltd"]


def test_export_is_not_captured_by_the_lead_id_path_param(client, rep):
    """"export" must route to the CSV handler, not fail int parsing as an id."""
    response = client.get("/api/v1/leads/export", headers=rep)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")


def test_export_is_available_to_the_read_only_viewer_role(client, viewer, rep):
    """Same reader dependency as ``GET /api/v1/leads``: any authenticated user."""
    _create_lead(client, rep, company_name="Viewer Visible", email="viewer@export.test")

    response = client.get("/api/v1/leads/export", headers=viewer)
    assert response.status_code == 200, response.text
    assert "Viewer Visible" in response.text


def test_export_rows_are_ordered_newest_first(client, rep):
    first_id = _create_lead(client, rep, company_name="First Created", email="first@export.test")
    second_id = _create_lead(client, rep, company_name="Second Created", email="second@export.test")

    _, rows = _export_rows(client, rep, query="Created")
    exported_ids = [int(row["id"]) for row in rows]
    assert exported_ids == sorted(exported_ids, reverse=True)
    assert second_id in exported_ids and first_id in exported_ids
