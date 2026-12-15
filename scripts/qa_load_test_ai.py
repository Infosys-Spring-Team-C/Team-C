"""Locust load test for the SalesGenie AI endpoints (QA-02 supplementary profile).

Runs against a *running* API - local development or the Docker staging build:

    python -m locust -f scripts/qa_load_test_ai.py --headless \\
        -u 3 --spawn-rate 1 -t 60s \\
        --host http://127.0.0.1:8000 --csv <output-prefix>

While ``qa_load_test.py`` proves the *read* path at 10 / 25 / 50 users, this
profile exercises the live model path that the read mix deliberately skipped:

* ``POST /api/v1/leads/{id}/insights``     - company intelligence (persisted)
* ``POST /api/v1/outreach/generate``       - outreach draft (persisted)
* ``GET  /api/v1/recommendations/{id}``    - next-best-action
* ``POST /api/v1/conversations/summarize`` - conversation summary (persisted)
* ``POST /api/v1/analytics/insights``      - KPI interpretation

It is deliberately small and slow: every task reaches the configured model
provider (live Groq in staging), which is both the point of the profile and a
rate-limit constraint - so concurrency stays low and think time stays long.
Unlike the read-only profile this one *writes* to the dataset (insights,
drafts, interactions), which is acceptable on staging and must never be run
against production data.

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

TRANSCRIPT = (
    "Call with the prospect, 15 Dec 2026.\n"
    "Discussed dispatch backlog and driver turnover.\n"
    "They will send the current routing spreadsheet by Friday.\n"
    "Agreed to prepare a pilot proposal for 50 vehicles.\n"
)


class SalesGenieAiCaller(HttpUser):
    """One authenticated driver of the live model endpoints."""

    # Every task reaches the model provider; think time keeps us well inside
    # the provider's rate limit instead of hammering it.
    wait_time = between(2.0, 5.0)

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

    @task(2)
    def recommendation(self) -> None:
        lead_id = random.choice(self.lead_ids)
        self.client.get(
            f"/api/v1/recommendations/{lead_id}",
            headers=self.headers,
            name="GET /api/v1/recommendations/{id} [ai]",
        )

    @task(3)
    def company_intelligence(self) -> None:
        lead_id = random.choice(self.lead_ids)
        self.client.post(
            f"/api/v1/leads/{lead_id}/insights",
            json={"product_service": "Dispatch automation suite"},
            headers=self.headers,
            name="POST /api/v1/leads/{id}/insights [ai]",
        )

    @task(2)
    def outreach_draft(self) -> None:
        lead_id = random.choice(self.lead_ids)
        self.client.post(
            "/api/v1/outreach/generate",
            json={
                "lead_id": lead_id,
                "tone": "consultative",
                "length": "short",
                "outreach_type": "cold_email",
                "goal": "book a 20 minute discovery call",
                "industry": "Logistics",
                "pain_points": ["manual dispatch planning", "driver turnover"],
            },
            headers=self.headers,
            name="POST /api/v1/outreach/generate [ai]",
        )

    @task(2)
    def conversation_summary(self) -> None:
        lead_id = random.choice(self.lead_ids)
        self.client.post(
            "/api/v1/conversations/summarize",
            json={"lead_id": lead_id, "transcript": TRANSCRIPT,
                  "interaction_type": "call"},
            headers=self.headers,
            name="POST /api/v1/conversations/summarize [ai]",
        )

    @task(2)
    def analytics_interpretation(self) -> None:
        self.client.post(
            "/api/v1/analytics/insights",
            headers=self.headers,
            name="POST /api/v1/analytics/insights [ai]",
        )
