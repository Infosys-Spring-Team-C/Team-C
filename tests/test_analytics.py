"""Unit tests for the Module 6 KPI maths (SRS FR-046 .. FR-049)."""
from __future__ import annotations

from backend.services.analytics import parse_revenue_amount


def test_parse_revenue_amount_handles_symbols_and_suffixes():
    assert parse_revenue_amount("$1.2M") == 1_200_000
    assert parse_revenue_amount("1,200,000") == 1_200_000
    assert parse_revenue_amount("2.5 million") == 2_500_000
    assert parse_revenue_amount("1.5B") == 1_500_000_000
    assert parse_revenue_amount("250k") == 250_000
    assert parse_revenue_amount("£10M") == 10_000_000


def test_parse_revenue_amount_uses_the_midpoint_of_a_range():
    assert parse_revenue_amount("$50M-$100M") == 75_000_000
    assert parse_revenue_amount("$10M - $25M") == 17_500_000
    assert parse_revenue_amount("10-20") == 15


def test_parse_revenue_amount_returns_none_rather_than_guessing():
    assert parse_revenue_amount("") is None
    assert parse_revenue_amount(None) is None
    assert parse_revenue_amount("unknown") is None
    assert parse_revenue_amount(True) is None
    assert parse_revenue_amount(-5) is None
