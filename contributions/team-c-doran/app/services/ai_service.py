"""Local fallback and configurable Gemini/Grok inference service."""

import asyncio
import inspect
import json
import os
from collections.abc import Callable
from typing import Any, TypeVar

import httpx

_Result = TypeVar("_Result")
AI_CALL_TIMEOUT_SECONDS = 5.0
AI_HTTP_TIMEOUT_SECONDS = 4.5
_AI_HTTP_TRANSPORT: httpx.AsyncBaseTransport | None = None


async def invoke_with_timeout(
    service_function: Callable[..., _Result], *args: Any
) -> _Result:
    """Run a sync or async AI service function with a five-second deadline.

    Synchronous service functions run in a worker thread so they cannot block
    the event loop. A timed-out thread may finish in the background, but the
    HTTP request stops waiting and returns control within the deadline.
    """
    async def call_service() -> _Result:
        if inspect.iscoroutinefunction(service_function):
            result = await service_function(*args)  # type: ignore[misc]
        else:
            result = await asyncio.to_thread(service_function, *args)
        if inspect.isawaitable(result):
            return await result  # type: ignore[misc, no-any-return]
        return result

    return await asyncio.wait_for(call_service(), timeout=AI_CALL_TIMEOUT_SECONDS)


def _provider_configuration() -> tuple[str, str, str]:
    provider = os.getenv("AI_PROVIDER", "local").strip().lower()
    if provider == "local":
        return provider, "", ""
    if provider == "gemini":
        return provider, os.getenv("GEMINI_API_KEY", "").strip(), os.getenv(
            "GEMINI_MODEL", "gemini-2.5-flash"
        ).strip()
    if provider == "grok":
        return provider, os.getenv("XAI_API_KEY", "").strip(), os.getenv(
            "XAI_MODEL", "grok-4.6"
        ).strip()
    raise ValueError("AI_PROVIDER must be one of: local, gemini, grok.")


def _extract_grok_text(response_data: dict[str, Any]) -> str:
    output_text = response_data.get("output_text")
    if isinstance(output_text, str):
        return output_text
    output = response_data.get("output")
    if isinstance(output, list):
        for item in output:
            if not isinstance(item, dict) or item.get("type") != "message":
                continue
            content = item.get("content")
            if isinstance(content, list):
                for part in content:
                    if isinstance(part, dict) and part.get("type") in {"output_text", "text"}:
                        text = part.get("text")
                        if isinstance(text, str):
                            return text
    raise ValueError("Grok response did not contain generated text.")


async def _generate_model_json(prompt: str) -> dict[str, Any]:
    provider, api_key, model = _provider_configuration()
    if provider == "local":
        raise RuntimeError("Model generation was requested while AI_PROVIDER is local.")
    if not api_key:
        raise RuntimeError(f"The API key for configured provider '{provider}' is not set.")
    if not model:
        raise RuntimeError(f"The model for configured provider '{provider}' is not set.")

    timeout = httpx.Timeout(AI_HTTP_TIMEOUT_SECONDS)
    async with httpx.AsyncClient(timeout=timeout, transport=_AI_HTTP_TRANSPORT) as client:
        if provider == "gemini":
            response = await client.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                headers={"x-goog-api-key": api_key},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json"},
                },
            )
            response.raise_for_status()
            data = response.json()
            try:
                generated_text = data["candidates"][0]["content"]["parts"][0]["text"]
            except (KeyError, IndexError, TypeError) as exc:
                raise ValueError("Gemini response did not contain generated text.") from exc
        else:
            response = await client.post(
                "https://api.x.ai/v1/responses",
                headers={"Authorization": f"Bearer {api_key}"},
                json={"model": model, "input": prompt},
            )
            response.raise_for_status()
            generated_text = _extract_grok_text(response.json())

    try:
        result = json.loads(generated_text)
    except (json.JSONDecodeError, TypeError) as exc:
        raise ValueError("Configured AI provider returned invalid JSON.") from exc
    if not isinstance(result, dict):
        raise ValueError("Configured AI provider must return a JSON object.")
    return result


async def generate_outreach_email(
    lead_data: dict[str, Any], tone: str
) -> dict[str, Any]:
    """Generate an outreach draft using only the lead profile and supplied focus.

    ``AI_PROVIDER=local`` uses the deterministic fallback. ``gemini`` and
    ``grok`` use their configured remote inference API and return the same
    validated JSON contract consumed by the API router.
    """
    provider, _, _ = _provider_configuration()
    if provider != "local":
        prompt = (
            "Return only a JSON object with string fields email_subject, email_content, "
            "and follow_up_strategy. Write a concise, truthful sales email. Do not invent "
            "facts absent from the lead data. Respect the requested tone and focus points.\n"
            f"Tone: {tone}\nLead data: {json.dumps(lead_data, ensure_ascii=False)}"
        )
        return await _generate_model_json(prompt)

    return _generate_local_outreach(lead_data, tone)


def _generate_local_outreach(lead_data: dict[str, Any], tone: str) -> dict[str, str]:
    contact_name = str(lead_data.get("contact_name") or "there").strip()
    company_name = str(lead_data.get("company_name") or "your team").strip()
    industry = str(lead_data.get("industry") or "your industry").strip()
    focus_points = str(lead_data.get("focus_points") or "").strip()
    focus_sentence = (
        f"I would be glad to discuss {focus_points}."
        if focus_points
        else f"I would be glad to learn about your priorities at {company_name}."
    )
    tone_label = tone.strip().lower()

    subject = f"A conversation about {company_name}'s priorities"
    content = (
        f"Hi {contact_name},\n\n"
        f"I’m reaching out to connect with {company_name} in the {industry} space. "
        f"{focus_sentence}\n\n"
        "Would you be open to a brief conversation this week?\n\n"
        "Best,\nSalesGenie"
    )
    follow_up = (
        f"If there is no reply, send a brief, {tone_label} follow-up after 3 business days. "
        "If there is still no response, make one final follow-up a week later with a concise "
        "summary of the proposed conversation."
    )
    return {
        "email_subject": subject,
        "email_content": content,
        "follow_up_strategy": follow_up,
    }


async def score_lead(lead_dict: dict[str, Any]) -> dict[str, Any]:
    """Calculate a transparent baseline lead score from available profile data.

    Select a remote model with ``AI_PROVIDER=gemini`` or ``AI_PROVIDER=grok``.
    The local deterministic score remains available as an explicit fallback.
    """
    provider, _, _ = _provider_configuration()
    if provider != "local":
        prompt = (
            "Score this sales lead using profile fit, buying intent, engagement, and decision "
            "readiness. Return only a JSON object with integer lead_score 0..100, numeric "
            "conversion_probability 0..1, priority_level high|medium|low, and object "
            "scoring_factors. Base the score only on supplied data and explain factors.\n"
            f"Lead data: {json.dumps(lead_dict, ensure_ascii=False)}"
        )
        return await _generate_model_json(prompt)

    return _score_lead_locally(lead_dict)


def _score_lead_locally(lead_dict: dict[str, Any]) -> dict[str, Any]:
    score = 25
    factors: dict[str, object] = {"baseline": {"points": 25}}

    funding_stage = str(lead_dict.get("funding_stage") or "").strip().lower()
    funding_points = (
        15
        if funding_stage and funding_stage not in {"bootstrapped", "pre-seed"}
        else 5
        if funding_stage
        else 0
    )
    score += funding_points
    factors["funding_stage"] = {"value": funding_stage or None, "points": funding_points}

    tech_stack = str(lead_dict.get("tech_stack") or "").strip()
    tech_points = 15 if tech_stack else 0
    score += tech_points
    factors["tech_stack"] = {"present": bool(tech_stack), "points": tech_points}

    company_size = str(lead_dict.get("company_size") or "").strip()
    size_points = 15 if company_size else 0
    score += size_points
    factors["company_size"] = {"value": company_size or None, "points": size_points}

    revenue = lead_dict.get("revenue")
    revenue_points = 20 if isinstance(revenue, (int, float)) and revenue > 0 else 0
    score += revenue_points
    factors["revenue"] = {"provided": revenue is not None, "points": revenue_points}

    lead_status = str(lead_dict.get("status") or "new").lower()
    status_points = {"new": 0, "contacted": 5, "qualified": 10, "closed": 15}.get(
        lead_status, 0
    )
    score += status_points
    factors["status"] = {"value": lead_status, "points": status_points}

    score = min(score, 100)
    priority = "high" if score >= 70 else "medium" if score >= 40 else "low"
    return {
        "lead_score": score,
        "conversion_probability": round(score / 100, 2),
        "priority_level": priority,
        "scoring_factors": factors,
    }
