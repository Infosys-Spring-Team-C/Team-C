from __future__ import annotations
from typing import Any
from ai.schemas import ConversionEstimate
from ai.providers import BaseLLMProvider
from ._base import structured_task


def estimate_conversion_probability(request: dict[str, Any], provider: BaseLLMProvider) -> ConversionEstimate:
    """Ask the configured model for its conversion judgment on one lead.

    The lead record plus the explainable score are the only context: the model
    judges the same evidence a rep would see, and returns a grounded rationale
    alongside the estimate so the UI can show why, not just what.
    """
    lead = request.get("lead", request)
    score = request.get("score") or {}

    def mock() -> ConversionEstimate:
        # Deterministic offline stand-in so the operation stays demonstrable
        # without a key. The backend only accepts estimates from a live
        # provider, so this value is never surfaced as a conversion number.
        try:
            value = max(0.0, min(1.0, float(score.get("score", 50)) / 100.0))
        except (TypeError, ValueError):
            value = 0.5
        return ConversionEstimate(
            probability=round(value, 2),
            rationale="Deterministic offline stand-in; no model was called.",
            confidence="low",
        )

    return structured_task(
        provider,
        "conversion_probability",
        {"lead": lead, "score": score},
        ConversionEstimate,
        mock,
    )
