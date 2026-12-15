"""Locust load test for the SalesGenie AI API (QA-02).

Runs against a *running* API - local development or the Docker staging build:

    python -m locust -f scripts/qa_load_test.py --headless \\
        -u 10 --spawn-rate 5 -t 45s \\
        --host http://127.0.0.1:8000 --csv <output-prefix>

Each simulated user logs in once (OAuth2 password flow) and then drives a
realistic read-only mix: list and search leads, analytics aggregate,
follow-ups, CRM status and the sync audit log, plus one lead detail with its
score list.  Nothing mutates - a load test must not change the demo dataset.

Email defaults to the local demo account; the password must be supplied at run time
with ``LOADTEST_PASSWORD`` - no credential values are stored in this repository.
"""
from __future__ import annotations

import os
import random

from locust import HttpUser, between, task

EMAIL = os.environ.get("LOADTEST_EMAIL", "demo.qa@example.com")
# No default on purpose: supplied at run time, never committed.
PASSWORD = os.environ["LOADTEST_PASSWORD"]


class SalesGenieReader(HttpUser):
    """One authenticated reader of the pipeline dashboard."""

    wait_time = between(0.1, 0.5)

    def on_start(self) -> None:
        response = self.client.post(
            "/api/v1/auth/token",
            data={"username": EMAIL, "password": PASSWORD},
            name="POST /api/v1/auth/token [login]",
        )
        if response.status_code != 200:
            self.stop()
            return
        self.headers = {
            "Authorization": f"Bearer {response.json()['access_token']}"
        }
        listing = self.client.get(
            "/api/v1/leads",
            params={"page_size": 50},
            headers=self.headers,
            name="GET /api/v1/leads [warmup]",
        )
        try:
            leads = listing.json()
            self.lead_ids = [item["id"] for item in leads[:10]] or [1]
        except Exception:
            self.lead_ids = [1]

    @task(5)
    def list_leads(self) -> None:
        self.client.get(
            "/api/v1/leads",
            params={"page": 1, "page_size": 50},
            headers=self.headers,
            name="GET /api/v1/leads",
        )

    @task(4)
    def search_leads(self) -> None:
        self.client.get(
            "/api/v1/leads",
            params={"query": "a", "page_size": 50},
            headers=self.headers,
            name="GET /api/v1/leads?query=a",
        )

    @task(3)
    def analytics(self) -> None:
        self.client.get(
            "/api/v1/analytics",
            headers=self.headers,
            name="GET /api/v1/analytics",
        )

    @task(2)
    def follow_ups(self) -> None:
        self.client.get(
            "/api/v1/follow-ups",
            headers=self.headers,
            name="GET /api/v1/follow-ups",
        )

    @task(2)
    def crm_status(self) -> None:
        self.client.get(
            "/api/v1/crm/status",
            headers=self.headers,
            name="GET /api/v1/crm/status",
        )

    @task(2)
    def sync_logs(self) -> None:
        self.client.get(
            "/api/v1/crm/sync-logs",
            headers=self.headers,
            name="GET /api/v1/crm/sync-logs",
        )

    @task(2)
    def lead_detail_and_scores(self) -> None:
        lead_id = random.choice(self.lead_ids)
        self.client.get(
            f"/api/v1/leads/{lead_id}",
            headers=self.headers,
            name="GET /api/v1/leads/{id}",
        )
        self.client.get(
            f"/api/v1/leads/{lead_id}/scores",
            headers=self.headers,
            name="GET /api/v1/leads/{id}/scores",
        )

    @task(1)
    def health(self) -> None:
        self.client.get("/health", name="GET /health")
