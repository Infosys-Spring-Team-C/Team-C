"""Adapter around the separately-reviewed AI package.

The AI layer (LangGraph agents, prompts, providers, scoring) is contributed to
this repository through its own pull request.  Until then the backend runs on
``backend.intelligence.heuristic``.  When the reviewed package is present, set::

    SALES_GENIE_AI_BACKEND=external
    SALES_GENIE_LLM_PROVIDER=groq|gemini|mock
    SALES_GENIE_LLM_MODEL=<model>

This module translates between the AI package's public interface
(``ai.graph.run_workflow``, ``ai.providers.create_provider``,
``ai.scoring.rule_based.calculate_lead_score``) and this repository's typed
contract.  No agent code is imported by the API layer and no agent code is
copied here.
"""
from __future__ import annotations

import time
from typing import Any

from backend.config import Settings
from backend.intelligence.contract import (
    ConversationSummary,
    ConversionEstimate,
    ExecutionInfo,
    IntelligenceError,
    LeadIntelligence,
    LeadScoreResult,
    OutreachDraft,
    QualificationAssessment,
    Recommendation,
    SalesInsightsResult,
)

#: Frontend ``outreach_type`` -> AI package ``channel`` literal.
_CHANNEL_BY_TYPE = {
    "cold_email": "Email",
    "follow_up": "Email",
    "linkedin_message": "LinkedIn",
    "call_script": "Call script",
    "short_message": "Short message",
}

#: The package scores eight factors; SRS FR-030 reports four dimensions.  This
#: map annotates each factor with its dimension so the richer model is kept and
#: the requirement is still satisfied (see ``docs/ai-review.md`` A-03).  The
#: package's own weights and score are left untouched.
_DIMENSION_BY_FACTOR = {
    "Company Fit": "Fit",
    "Industry Relevance": "Fit",
    "Company Size": "Fit",
    "Explicit Needs": "Intent",
    "Response Behavior": "Intent",
    "Engagement History": "Engagement",
    "Contact Role": "Decision readiness",
    "Sales Stage": "Decision readiness",
}

#: Sensible defaults when the provider is automatic and no model is supplied.
_DEFAULT_MODEL_BY_PROVIDER = {
    "groq": "openai/gpt-oss-120b",
    "openai": "gpt-4o-mini",
    "gemini": "gemini-2.5-flash",
    "mock": "deterministic-demo-v1",
}


def provider_sdk_installed(provider: str) -> bool:
    """Return ``True`` when the SDK for a concrete provider can be imported.

    The AI package's provider boundary imports its SDK lazily, so a configured
    key on an image built without ``INSTALL_AI_EXTRAS=true`` would otherwise
    make the whole engine unavailable.  ``auto`` uses this check to fall back to
    the mock provider instead; an explicit provider still fails loudly.
    """
    if provider in {"openai", "groq"}:
        try:
            import openai  # noqa: F401
        except ImportError:
            return False
    elif provider == "gemini":
        try:
            import google.genai  # noqa: F401
        except ImportError:
            return False
    return True


def resolve_provider(settings: Settings) -> tuple[str, str]:
    """Resolve ``auto`` to a concrete provider and model without any network I/O.

    A configured key wins *when its SDK is installed*.  Otherwise the package's
    deterministic mock provider is used so the full AI workflow remains
    demonstrable offline; the engine reports ``used_mock=True`` so callers never
    present it as a live model.
    """
    provider = (settings.ai_provider or "auto").strip().lower()
    if provider == "grok":
        # Historical spelling used by earlier drafts and env files.
        provider = "groq"
    if provider in {"", "auto"}:
        if settings.groq_api_key and provider_sdk_installed("groq"):
            provider = "groq"
        elif settings.openai_api_key and provider_sdk_installed("openai"):
            provider = "openai"
        elif settings.google_api_key and provider_sdk_installed("gemini"):
            provider = "gemini"
        else:
            provider = "mock"
    model = settings.ai_model.strip() or _DEFAULT_MODEL_BY_PROVIDER.get(provider, "")
    return provider, model


def auto_provider_note(settings: Settings) -> str:
    """Explain an ``auto`` fallback caused by a missing provider SDK, if any."""
    if (settings.ai_provider or "auto").strip().lower() not in {"", "auto"}:
        return ""
    wanted = (
        "groq"
        if settings.groq_api_key
        else "openai"
        if settings.openai_api_key
        else "gemini"
        if settings.google_api_key
        else ""
    )
    if wanted and not provider_sdk_installed(wanted):
        return (
            f"A {wanted} key is configured but its SDK is not installed in this image; "
            "the deterministic mock provider is used. Rebuild with "
            "--build-arg INSTALL_AI_EXTRAS=true for live model calls."
        )
    return ""


class ExternalAIEngine:
    """Thin, validating adapter; it performs no AI work itself."""

    name = "external"

    def __init__(self, settings: Settings):
        self.settings = settings
        try:
            from ai.graph import run_workflow  # type: ignore
            from ai.providers import ProviderError, create_provider  # type: ignore
            from utils.config import get_settings as ai_settings  # type: ignore
        except ImportError as exc:  # pragma: no cover - depends on external PR
            raise IntelligenceError(
                "SALES_GENIE_AI_BACKEND=external was requested but the reviewed AI "
                "package (ai.* / utils.*) is not installed in this checkout. Merge the "
                "AI pull request or set SALES_GENIE_AI_BACKEND=heuristic."
            ) from exc

        self._run_workflow = run_workflow
        self._provider_error = ProviderError
        provider, model = resolve_provider(settings)
        overrides: dict[str, Any] = {
            "demo_mode": provider == "mock",
            "llm_provider": provider,
            "llm_model": model,
            "llm_temperature": settings.ai_temperature,
            "request_timeout_seconds": settings.ai_timeout_seconds,
            "groq_api_key": settings.groq_api_key,
            "groq_base_url": settings.groq_base_url,
            "google_api_key": settings.google_api_key,
            "openai_api_key": settings.openai_api_key,
        }
        try:
            self._provider = create_provider(ai_settings(overrides=overrides))
        except Exception as exc:  # pragma: no cover - provider configuration error
            raise IntelligenceError(f"Could not initialise the AI provider: {exc}") from exc

        self.provider = getattr(self._provider, "name", provider)
        self.model = model or "unspecified"
        self.used_mock = bool(getattr(self._provider, "is_mock", provider == "mock"))
        self.note = auto_provider_note(settings)

    # -- helpers ---------------------------------------------------------
    def _run(self, operation: str, request: dict[str, Any]):
        started = time.perf_counter()
        response = self._run_workflow(operation, request, self._provider)
        if response.errors:
            raise IntelligenceError("; ".join(response.errors))
        info = ExecutionInfo(
            engine=self.name,
            provider=getattr(response.execution, "provider", self.provider),
            model=getattr(response.execution, "model", self.model) or self.model,
            duration_ms=int((time.perf_counter() - started) * 1000),
            used_mock=bool(getattr(response.execution, "used_mock", False)),
        )
        return response, info

    @staticmethod
    def _dump(value: Any) -> dict[str, Any]:
        if hasattr(value, "model_dump"):
            return value.model_dump()
        try:
            return dict(value)
        except (TypeError, ValueError) as exc:
            raise IntelligenceError(
                f"AI package returned an unsupported payload type: {type(value).__name__}"
            ) from exc

    @staticmethod
    def _validate(model: Any, payload: Any, what: str) -> Any:
        """Validate package output against the backend contract.

        A schema mismatch must surface as ``IntelligenceError`` (HTTP 502), not
        as an unhandled ``ValidationError`` (HTTP 500).
        """
        try:
            return model.model_validate(payload)
        except ValueError as exc:
            raise IntelligenceError(
                f"AI package returned {what} that does not match the backend contract: {exc}"
            ) from exc

    # -- engine interface ------------------------------------------------
    def analyze_lead(self, lead: dict[str, Any]) -> tuple[LeadIntelligence, ExecutionInfo]:
        response, info = self._run("lead_intelligence", {"lead": lead})
        if response.research is None or response.qualification is None:
            raise IntelligenceError("AI package returned no research/qualification output.")
        research = self._dump(response.research)
        qualification = self._validate(
            QualificationAssessment,
            self._dump(response.qualification),
            "a qualification assessment",
        )
        research["qualification"] = qualification.model_dump()
        return self._validate(LeadIntelligence, research, "lead intelligence"), info

    def generate_outreach(
        self, lead: dict[str, Any], request: dict[str, Any]
    ) -> tuple[OutreachDraft, ExecutionInfo]:
        response, info = self._run("outreach", self._outreach_payload(lead, request))
        if response.result is None:
            raise IntelligenceError("AI package returned no outreach draft.")
        draft = self._validate(OutreachDraft, self._dump(response.result), "an outreach draft")
        # The prompt asks the model for a subject line on Email drafts, but an
        # open-weight model can still return null. A blank subject makes the
        # draft unusable, so fill it from the supplied company name and record
        # the substitution as an assumption instead of hiding it.
        if draft.channel == "Email" and not (draft.subject_line or "").strip():
            company = str(lead.get("company_name") or "").strip()
            subject = (
                f"A question about {company}'s priorities"
                if company
                else "A question about your priorities"
            )
            draft = draft.model_copy(
                update={
                    "subject_line": subject,
                    "assumptions": [
                        *draft.assumptions,
                        "The model omitted the subject line; the adapter filled a neutral "
                        "subject from the supplied lead record.",
                    ],
                }
            )
        return draft, info

    @staticmethod
    def _outreach_payload(lead: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
        """Translate the frontend request into the AI package's outreach request.

        The API speaks ``outreach_type``/``goal``/``pain_points``; the reviewed
        package reads ``channel``/``campaign_objective``/``company_insights``.
        Without this mapping those choices would be silently dropped and every
        external draft would use the package defaults.

        ``length`` is forwarded as an instruction and honoured by the package's
        outreach prompt (AI review A-11, closed).
        """
        payload: dict[str, Any] = {"lead": lead, **request}
        channel = _CHANNEL_BY_TYPE.get(str(request.get("outreach_type", "")).strip().lower())
        if channel:
            payload["channel"] = channel
        if request.get("goal"):
            payload["campaign_objective"] = request["goal"]

        context: list[str] = []
        if request.get("industry"):
            context.append(f"Industry: {request['industry']}")
        pain_points = [str(item) for item in request.get("pain_points") or [] if str(item).strip()]
        if pain_points:
            context.append("Pain points: " + "; ".join(pain_points))
        # The package falls back to the lead's research only when this is empty,
        # so include it to avoid losing context.
        research = str(lead.get("user_research") or "").strip()
        if research:
            context.append(f"User research: {research}")
        if context:
            payload["company_insights"] = " | ".join(context)

        for key in ("outreach_type", "goal", "pain_points"):
            payload.pop(key, None)

        # Regeneration: rotate which section the deterministic provider rewrites
        # so the Refresh control is not a no-op in an offline demo.
        try:
            variant = int(request.get("variant") or 0)
        except (TypeError, ValueError):
            variant = 0
        if variant > 0:
            sections = ("Opening", "Value proposition", "Call to action", "Subject line")
            payload["variation_label"] = f"alternative-{variant}"
            payload["section_to_regenerate"] = sections[(variant - 1) % len(sections)]
        return payload

    def summarize_conversation(
        self, transcript: str, notes: str
    ) -> tuple[ConversationSummary, ExecutionInfo]:
        response, info = self._run(
            "conversation", {"transcript": transcript, "notes": notes}
        )
        if response.result is None:
            raise IntelligenceError("AI package returned no conversation summary.")
        return self._validate(
            ConversationSummary, self._dump(response.result), "a conversation summary"
        ), info

    def recommend(self, lead: dict[str, Any]) -> tuple[Recommendation, ExecutionInfo]:
        response, info = self._run("follow_up", {"lead": lead})
        if response.result is None:
            raise IntelligenceError("AI package returned no recommendation.")
        result = self._validate(
            Recommendation, self._dump(response.result), "a recommendation"
        )
        # The package's Recommendation has no channel field (FR-032).  Derive one
        # only when the package also produced a follow-up draft, so the channel
        # always matches content the user can actually send.
        channel = "email" if result.follow_up_draft and result.priority != "Low" else None
        if channel is not None:
            result = result.model_copy(update={"suggested_channel": channel})
        return result, info

    def score_lead(self, lead: dict[str, Any]) -> tuple[LeadScoreResult, ExecutionInfo]:
        started = time.perf_counter()
        try:
            from ai.scoring.rule_based import calculate_lead_score  # type: ignore
        except ImportError as exc:  # pragma: no cover
            raise IntelligenceError("The AI package does not expose ai.scoring.rule_based.") from exc
        result = self._validate(
            LeadScoreResult,
            self._dump(
                calculate_lead_score(
                    lead,
                    qualified_threshold=self.settings.score_threshold_qualified,
                    nurture_threshold=self.settings.score_threshold_nurture,
                )
            ),
            "a lead score",
        )
        # The AI package computes the category from the same 70/45 thresholds
        # but its schema carries no band, so validation would leave the
        # contract default ("low") even for a score of 82.  Map the category
        # onto the uncalibrated band here, where AI output is translated to
        # the backend contract.
        band = (
            "high"
            if result.qualification_category == "Qualified"
            else "medium"
            if result.qualification_category == "Nurture"
            else "low"
        )
        result = result.model_copy(
            update={
                "factors": [
                    factor.model_copy(
                        update={
                            "dimension": _DIMENSION_BY_FACTOR.get(factor.name),
                        }
                    )
                    for factor in result.factors
                ],
                "probability_band": band,
            }
        )
        # Live-model conversion estimate (SRS D-10).  When a real provider is
        # configured, the model is asked for its conversion judgment on this
        # same lead and the estimate is surfaced attributed to the provider
        # and model that produced it.  The mock provider's deterministic
        # stand-in is never surfaced (it is not a model judgment), and a
        # failed estimate never fails the score: the uncalibrated band
        # remains the honest fallback.
        estimate_suffix = ""
        if not self.used_mock:
            try:
                response, _estimate_info = self._run(
                    "conversion_probability",
                    {
                        "lead": lead,
                        "score": {
                            "score": result.score,
                            "qualification_category": result.qualification_category,
                            "probability_band": band,
                        },
                    },
                )
                if response.result is not None:
                    estimate = self._validate(
                        ConversionEstimate,
                        self._dump(response.result),
                        "a conversion estimate",
                    )
                    result = result.model_copy(
                        update={
                            "conversion_probability": max(
                                0.0, min(1.0, float(estimate.probability))
                            ),
                            "probability_note": (
                                f"Model estimate by {self.provider} "
                                f"({self.model}): {estimate.rationale} "
                                f"Confidence: {estimate.confidence}. A model "
                                "judgment, not a calibrated statistic - it must "
                                "not be read as a statistical probability "
                                "(SRS D-10)."
                            ),
                        }
                    )
                    estimate_suffix = f"+{self.provider}"
            except Exception:  # noqa: BLE001 - the optional estimate must never break scoring
                estimate_suffix = ""
        info = ExecutionInfo(
            engine=self.name,
            provider=self.provider,
            model=f"rule-based{estimate_suffix}",
            duration_ms=int((time.perf_counter() - started) * 1000),
            used_mock=False,
        )
        return result, info

    def interpret_analytics(
        self, analytics: dict[str, Any]
    ) -> tuple[SalesInsightsResult, ExecutionInfo]:
        response, info = self._run("sales_insights", {"analytics": analytics})
        if response.result is None:
            raise IntelligenceError("AI package returned no analytics interpretation.")
        return self._validate(
            SalesInsightsResult, self._dump(response.result), "an analytics interpretation"
        ), info
