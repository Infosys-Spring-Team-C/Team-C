"""SalesGenie AI - Streamlit client.

Presentation layer only.  Every read and write goes through
``frontend/api_compat.py`` to the FastAPI backend; this file never touches the
database, holds provider keys, or invents data.

Design: warm peach-and-cream system in ``frontend/theme.py``.
"""
from __future__ import annotations

import csv
import io
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

_FRONTEND_DIR = str(Path(__file__).resolve().parent)
if _FRONTEND_DIR not in sys.path:
    sys.path.insert(0, _FRONTEND_DIR)

import api_compat  # noqa: E402
import theme  # noqa: E402
from theme import esc  # noqa: E402

# ---------------------------------------------------------------------------
# Page configuration and design system
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="SalesGenie AI - Sales Intelligence",
    layout="wide",
    # ``auto`` keeps the navigation open on desktop and collapsed on phones so
    # the overlay does not cover the whole mobile viewport.
    initial_sidebar_state="auto",
)
st.markdown(theme.css(), unsafe_allow_html=True)

NAV = [
    ("overview", "Overview", ":material/dashboard:"),
    ("leads", "Leads", ":material/groups:"),
    ("intelligence", "Lead Intelligence", ":material/psychology:"),
    ("outreach", "Outreach Studio", ":material/edit_note:"),
    ("conversations", "Conversations", ":material/forum:"),
    ("analytics", "Analytics", ":material/monitoring:"),
]

STAGE_LABELS = {
    "prospecting": "Prospecting",
    "discovery": "Discovery",
    "qualified": "Qualified",
    "proposal": "Proposal",
    "negotiation": "Negotiation",
    "converted": "Converted",
    "lost": "Lost",
}


def _backend_url() -> str:
    # An explicit environment variable wins over the checked-in secrets file so
    # a second instance (for example an empty-database render check) can point
    # at another API without editing project configuration.
    for name in ("SALES_GENIE_BACKEND_BASE_URL", "BACKEND_URL"):
        value = os.getenv(name, "").strip()
        if value:
            return value.rstrip("/")
    try:
        if hasattr(st, "secrets") and "BACKEND_URL" in st.secrets:
            return str(st.secrets["BACKEND_URL"]).strip().rstrip("/")
    except Exception:  # noqa: BLE001 - secrets file is optional
        pass
    return api_compat.resolve_base_url()


DEFAULTS = {
    "nav": "overview",
    "backend_url": _backend_url(),
    "selected_lead_id": None,
    "email_subject": "",
    "email_body": "",
    "email_tone": "professional",
    "email_draft_id": None,
    "email_status": "draft",
    "email_execution": {},
    "outreach_variant": 0,
    "outreach_flash": "",
    "leads_cache": [],
    "insights_cache": {},
    "scores_cache": {},
    "conversations_cache": {},
    "recommendation_cache": {},
    "draft_checked": {},
    "draft_lead_id": None,
    "signed_out": False,
    #: Bearer token for this browser session.  Kept in Streamlit session state
    #: rather than a module global so two sessions cannot share a login.
    "auth_token": None,
}
for _key, _value in DEFAULTS.items():
    if _key not in st.session_state:
        st.session_state[_key] = _value.copy() if isinstance(_value, (list, dict)) else _value

# The UI always authenticates through the sign-in form rather than silently
# logging in from environment credentials; the token is restored per session.
api_compat.set_env_auto_login(False)
api_compat.set_token(st.session_state.get("auth_token"))


# ---------------------------------------------------------------------------
# API helpers and short-lived caches
# ---------------------------------------------------------------------------
def api_get(endpoint: str, params: dict | None = None, timeout: float = 8.0):
    return api_compat.api_get(
        st.session_state.backend_url, endpoint, params=params, timeout=timeout
    )


#: ``meta`` from the most recent failed API call (for example the per-record
#: CRM sync attempts and their provider).  ``api_compat`` keeps only the
#: message, so its detail helper is wrapped here to retain the object the
#: backend sends alongside the error.
_ERROR_META: dict = {}
_compat_detail = api_compat._detail


def _detail_with_meta(response) -> str:
    _ERROR_META.clear()
    try:
        payload = response.json()
    except ValueError:
        return _compat_detail(response)
    if isinstance(payload, dict) and isinstance(payload.get("meta"), dict):
        _ERROR_META.update(payload["meta"])
    return _compat_detail(response)


api_compat._detail = _detail_with_meta


def api_post(endpoint: str, json_data: dict | None = None, timeout: float = 30.0):
    _ERROR_META.clear()
    ok, data = api_compat.api_post(
        st.session_state.backend_url, endpoint, json_data=json_data, timeout=timeout
    )
    if not ok and isinstance(data, dict) and _ERROR_META:
        data.setdefault("meta", dict(_ERROR_META))
    return ok, data


def crm_sync_error(result: dict) -> str:
    """Generic sync-failure text plus the first underlying record error.

    A 502 only says every record was rejected; ``meta`` names the provider
    and the real cause (for example an expired Salesforce session), so the
    user sees why instead of the transport-level message alone.
    """
    message = str(result.get("error") or "The CRM sync could not be completed.")
    meta = result.get("meta")
    if not isinstance(meta, dict):
        return message
    provider = str(meta.get("provider") or "").strip()
    records = meta.get("records") if isinstance(meta.get("records"), list) else []
    record_error = ""
    for record in records:
        if isinstance(record, dict) and str(record.get("error") or "").strip():
            record_error = str(record["error"]).strip()
            break
    cause = (
        f"{provider}: {record_error}"
        if provider and record_error
        else provider or record_error
    )
    # When the backend already embedded the cause in its message, keep it as is.
    if not cause or cause in message:
        return message
    return f"{message} {cause[:200]}"


def _fresh(stamp_key: str, ttl: float) -> bool:
    stamp = st.session_state.get(stamp_key)
    return stamp is not None and (time.time() - stamp) < ttl


def load_health(force: bool = False) -> tuple[bool, dict]:
    if not force and _fresh("_health_at", 15):
        return st.session_state.get("_health", (False, {}))
    ok, data = api_get("/health", timeout=3)
    payload = data if isinstance(data, dict) else {}
    st.session_state["_health"] = (ok, payload)
    st.session_state["_health_at"] = time.time()
    return ok, payload


def load_leads(force: bool = False) -> list[dict]:
    if not force and _fresh("_leads_at", 20) and st.session_state.leads_cache:
        return st.session_state.leads_cache
    ok, data = api_get("/leads/", timeout=8)
    if ok and isinstance(data, list):
        st.session_state.leads_cache = data
        st.session_state["_leads_at"] = time.time()
        st.session_state["_leads_error"] = None
    else:
        st.session_state["_leads_error"] = (
            (data or {}).get("error") if isinstance(data, dict) else "Unable to load leads."
        )
    return st.session_state.leads_cache


def load_analytics(force: bool = False) -> tuple[bool, dict]:
    if not force and _fresh("_analytics_at", 20):
        return st.session_state.get("_analytics", (False, {}))
    ok, data = api_get("/analytics/dashboard", timeout=12)
    result = (ok, data if isinstance(data, dict) else {})
    st.session_state["_analytics"] = result
    st.session_state["_analytics_at"] = time.time()
    return result


def load_follow_ups(force: bool = False) -> list[dict]:
    if not force and _fresh("_followups_at", 20):
        return st.session_state.get("_followups", [])
    ok, data = api_get("/follow-ups", timeout=8)
    rows = data if ok and isinstance(data, list) else []
    st.session_state["_followups"] = rows
    st.session_state["_followups_at"] = time.time()
    return rows


def load_score(lead_id):
    cache = st.session_state.scores_cache
    if lead_id in cache:
        return cache[lead_id]
    ok, data = api_get(f"/intelligence/score/{lead_id}", timeout=10)
    cache[lead_id] = data if ok else None
    return cache[lead_id]


def load_insight(lead_id):
    cache = st.session_state.insights_cache
    if lead_id in cache:
        return cache[lead_id]
    ok, data = api_get(f"/intelligence/analyze/{lead_id}", timeout=10)
    cache[lead_id] = data if ok else None
    return cache[lead_id]


def current_user():
    if "user" in st.session_state:
        return st.session_state["user"]
    ok, data = api_get("/auth/me", timeout=4)
    st.session_state["user"] = data if ok and isinstance(data, dict) else None
    return st.session_state["user"]


def _reset_session_caches() -> None:
    """Clear per-user cached data across auth transitions."""
    for key in (
        "leads_cache",
        "insights_cache",
        "scores_cache",
        "conversations_cache",
        "recommendation_cache",
        "draft_checked",
        "email_execution",
    ):
        st.session_state[key] = [] if key == "leads_cache" else {}
    for key in (
        "selected_lead_id",
        "draft_lead_id",
        "email_draft_id",
        "_leads_at",
        "_leads_error",
        "_analytics",
        "_analytics_at",
        "_followups",
        "_followups_at",
        "_crm_status",
        "_crm_status_at",
        "_crm_sync_result",
        "_delivery_status",
        "_delivery_status_at",
        "_analytics_insights",
    ):
        st.session_state.pop(key, None)
    st.session_state.email_subject = ""
    st.session_state.email_body = ""
    st.session_state.email_status = "draft"
    st.session_state.outreach_variant = 0
    st.session_state.outreach_flash = ""
    st.session_state.pop("studio_subject", None)
    st.session_state.pop("studio_body", None)
    st.session_state.pop("auth_mode", None)


def go(page: str, lead_id=None) -> None:
    st.session_state.nav = page
    if lead_id is not None:
        st.session_state.selected_lead_id = lead_id
    st.rerun()


# ---------------------------------------------------------------------------
# Small formatting helpers
# ---------------------------------------------------------------------------
def para(value) -> str:
    return esc(value).replace("\n", "<br>")


def when(value) -> str:
    if not value:
        return "-"
    text = str(value).replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
        return parsed.strftime("%d %b %Y, %H:%M")
    except ValueError:
        return str(value)[:19]


def kpi_text(value, defined: bool, pending: bool, formatter) -> str:
    """Render a KPI without ever turning missing data into a zero."""
    if pending:
        return "Not defined"
    if not defined or value is None:
        return "No data"
    return formatter(value)


def money(value) -> str:
    return f"${value:,.0f}"


def days(value) -> str:
    return f"{value:.1f} d"


def kpi_meta(defined: bool, pending: bool, when_defined: str, when_empty: str) -> str:
    if pending:
        return "Definition not agreed"
    return when_defined if defined else when_empty


def band_for(score) -> tuple[str, str]:
    try:
        value = int(score)
    except (TypeError, ValueError):
        return "Unscored", "muted"
    if value >= 70:
        return "Qualified", "success"
    if value >= 45:
        return "Nurture", "warning"
    return "Low priority", "muted"


def lead_label(lead: dict) -> str:
    return f"#{lead.get('lead_id')} - {lead.get('company_name') or 'Untitled'}"


def lead_options(leads: list[dict]) -> dict:
    return {lead["lead_id"]: lead_label(lead) for lead in leads if lead.get("lead_id")}


def pick_lead(leads: list[dict], key: str, label: str = "Prospect"):
    options = lead_options(leads)
    if not options:
        return None
    ids = list(options.keys())
    current = st.session_state.selected_lead_id
    index = ids.index(current) if current in ids else 0
    chosen = st.selectbox(
        label, ids, index=index, format_func=lambda value: options[value], key=key
    )
    st.session_state.selected_lead_id = chosen
    return next((lead for lead in leads if lead["lead_id"] == chosen), None)


def bullet_list(values) -> str:
    items = [str(value).strip() for value in values or [] if str(value).strip()]
    if not items:
        return '<span class="sg-muted">None recorded.</span>'
    return "<ul style='margin:0.2rem 0 0 1.1rem;padding:0;font-size:0.87rem;line-height:1.7;'>" + "".join(
        f"<li>{esc(item)}</li>" for item in items
    ) + "</ul>"


def status_badge(priority: str) -> str:
    mapping = {"hot": "success", "warm": "warning", "cold": "muted"}
    label = (priority or "unscored").capitalize()
    return theme.badge(label, mapping.get((priority or "").lower(), "muted"))


def top_status(health_ok: bool, payload: dict) -> str:
    engine = str(payload.get("ai_backend") or "unavailable").replace("_", " ").title()
    provider = str(payload.get("ai_provider") or "unknown")
    model = str(payload.get("ai_model") or "unspecified")
    used_mock = bool(payload.get("ai_used_mock"))
    ai_note = str(payload.get("ai_note") or "").strip()
    if health_ok:
        if used_mock:
            reason = (
                esc(ai_note)
                if ai_note
                else "AI package running with the deterministic demo provider."
            )
            detail = (
                f'<div class="sg-muted" style="margin-top:4px;">Scoring engine: {esc(engine)}</div>'
                f'<div class="sg-muted">Demo provider: {esc(provider)} · {esc(model)}</div>'
                '<div style="margin-top:4px;color:#B45309;font-size:0.78rem;font-weight:600;">'
                f"{reason}"
                "</div>"
            )
        else:
            detail = (
                f'<div class="sg-muted" style="margin-top:4px;">Scoring engine: {esc(engine)}</div>'
                f'<div class="sg-muted">Model: {esc(provider)} · {esc(model)}</div>'
            )
        return (
            '<div class="sg-card-cream sg-status-card">'
            + theme.status_dot("Backend online", "success")
            + detail
            + "</div>"
        )
    return (
        '<div class="sg-card-cream sg-status-card">'
        + theme.status_dot("Backend offline", "error")
        + '<div class="sg-muted" style="margin-top:4px;">Actions are disabled until it reconnects</div>'
        + "</div>"
    )


def header(eyebrow: str, title: str, description: str, health_ok: bool, payload: dict) -> None:
    left, right = st.columns([3, 1.1], gap="large")
    with left:
        theme.page_head(eyebrow, title, description)
    with right:
        st.markdown(top_status(health_ok, payload), unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Authentication gate
# ---------------------------------------------------------------------------
def render_login() -> None:
    _, middle, _ = st.columns([1, 1.15, 1])
    with middle:
        st.markdown(theme.brand(), unsafe_allow_html=True)
        st.markdown(
            '<div class="sg-card" style="margin-top:1rem;">'
            '<div class="sg-eyebrow">Account</div>'
            '<div style="font-size:1.35rem;font-weight:700;margin-bottom:0.2rem;">'
            "Welcome to SalesGenie</div>"
            '<div class="sg-muted" style="margin-bottom:1rem;">'
            "Sign in, or create an account to start working. Passwords are hashed by the "
            "backend and never stored in the browser."
            "</div></div>",
            unsafe_allow_html=True,
        )

        mode = "Sign in"
        if registration_enabled:
            mode = st.radio(
                "Account action",
                ["Sign in", "Create account"],
                horizontal=True,
                label_visibility="collapsed",
                key="auth_mode",
            )

        if mode == "Create account":
            with st.form("register"):
                full_name = st.text_input("Full name", placeholder="Your name (optional)")
                email = st.text_input("Email", placeholder="you@company.com")
                password = st.text_input(
                    "Password", type="password", help="At least 8 characters."
                )
                confirm = st.text_input("Confirm password", type="password")
                submitted = st.form_submit_button(
                    "Create account", type="primary", width="stretch"
                )
            if submitted:
                problems: list[str] = []
                if "@" not in email or "." not in email.split("@")[-1]:
                    problems.append("Enter a valid email address.")
                if len(password) < 8 or not password.strip():
                    problems.append("The password must be at least 8 non-blank characters.")
                if password != confirm:
                    problems.append("The two passwords do not match.")
                if problems:
                    for message in problems:
                        theme.error_note(message)
                else:
                    ok, message = api_compat.register(
                        st.session_state.backend_url,
                        email.strip(),
                        password,
                        full_name.strip(),
                    )
                    if ok:
                        st.session_state.auth_token = api_compat.get_token()
                        st.session_state.signed_out = False
                        st.session_state.pop("user", None)
                        _reset_session_caches()
                        st.toast("Account created. Welcome to SalesGenie.")
                        st.rerun()
                    else:
                        theme.error_note(message)
        else:
            with st.form("signin"):
                email = st.text_input("Email", placeholder="you@company.com")
                password = st.text_input("Password", type="password")
                submitted = st.form_submit_button("Sign in", type="primary", width="stretch")
            if submitted:
                ok, message = api_compat.login(
                    st.session_state.backend_url, email.strip(), password
                )
                if ok:
                    st.session_state.auth_token = api_compat.get_token()
                    st.session_state.signed_out = False
                    st.session_state.pop("user", None)
                    _reset_session_caches()
                    st.rerun()
                else:
                    theme.error_note(message)

        if registration_enabled:
            st.caption(
                "New accounts start with the rep role; an administrator can change roles later."
            )
        else:
            st.caption(
                "Self-service registration is disabled. Ask the backend administrator to "
                "create your account."
            )


health_ok, health_payload = load_health()

# Whether the sign-in screen offers self-service registration.
registration_enabled = True
if health_ok and isinstance(health_payload, dict):
    registration_enabled = bool(health_payload.get("registration_enabled", True))

# The backend owns the authentication policy.  It is treated as required unless
# it explicitly reports ``auth_enabled: false``.
auth_required = True
if health_ok and isinstance(health_payload, dict):
    auth_required = bool(health_payload.get("auth_enabled", True))

if auth_required and not st.session_state.get("auth_token"):
    render_login()
    st.stop()

user = current_user() if health_ok else None

if auth_required and user is None:
    # The stored token is missing, expired or rejected: return to sign-in.
    api_compat.clear_token()
    st.session_state.auth_token = None
    st.session_state.pop("user", None)
    st.session_state.signed_out = True
    render_login()
    st.stop()

# ---------------------------------------------------------------------------
# Sidebar: brand, navigation, active prospect, connection, account
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown(theme.brand(), unsafe_allow_html=True)
    st.markdown('<div class="sg-divider"></div>', unsafe_allow_html=True)

    for key, label, icon in NAV:
        if st.button(
            label,
            key=f"nav_{key}",
            icon=icon,
            width="stretch",
            type="primary" if st.session_state.nav == key else "secondary",
        ):
            st.session_state.nav = key
            st.rerun()

    st.markdown('<div class="sg-divider"></div>', unsafe_allow_html=True)

    leads = load_leads()
    st.markdown('<div class="sg-kpi-label">Active prospect</div>', unsafe_allow_html=True)
    if leads:
        options = lead_options(leads)
        ids = list(options.keys())
        current = st.session_state.selected_lead_id
        index = ids.index(current) if current in ids else 0
        chosen = st.selectbox(
            "Active prospect",
            ids,
            index=index,
            format_func=lambda value: options[value],
            label_visibility="collapsed",
        )
        st.session_state.selected_lead_id = chosen
        active = next((lead for lead in leads if lead["lead_id"] == chosen), None)
        if active:
            st.markdown(
                f'<div class="sg-muted" style="margin-top:2px;">'
                f'{esc(active.get("contact_name") or "No contact")} · '
                f'{esc(active.get("industry") or "No industry")}</div>',
                unsafe_allow_html=True,
            )
    else:
        st.markdown('<div class="sg-muted">No prospects yet.</div>', unsafe_allow_html=True)

    if st.button("Refresh data", icon=":material/refresh:", width="stretch"):
        load_leads(force=True)
        load_health(force=True)
        load_analytics(force=True)
        load_follow_ups(force=True)
        st.session_state["_leads_at"] = time.time()
        st.toast("Data refreshed.")
        st.rerun()

    st.markdown('<div class="sg-divider"></div>', unsafe_allow_html=True)

    if health_ok:
        st.markdown(theme.status_dot("Backend connected", "success"), unsafe_allow_html=True)
        _provider = str(health_payload.get("ai_provider") or "unknown")
        _model = str(health_payload.get("ai_model") or "unspecified")
        if health_payload.get("ai_used_mock"):
            st.markdown(
                '<div class="sg-muted" style="margin-top:4px;">AI demo provider · '
                f'{esc(_provider)} · {esc(_model)}<br>'
                "Output is labelled <code>used_mock</code>.</div>",
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                f'<div class="sg-muted" style="margin-top:4px;">AI model · '
                f'{esc(_provider)} · {esc(_model)}</div>',
                unsafe_allow_html=True,
            )
    else:
        st.markdown(theme.status_dot("Backend offline", "error"), unsafe_allow_html=True)
    st.markdown(
        f'<div class="sg-muted" style="margin-top:4px;">'
        f'{esc(st.session_state.backend_url)}</div>',
        unsafe_allow_html=True,
    )

    with st.expander("Connection", expanded=False):
        backend_input = st.text_input(
            "API base URL",
            value=st.session_state.backend_url,
            help="Base URL of the FastAPI service, for example http://127.0.0.1:8000",
        )
        if backend_input.strip().rstrip("/") != st.session_state.backend_url:
            if st.button("Apply URL", width="stretch"):
                st.session_state.backend_url = backend_input.strip().rstrip("/")
                st.session_state.pop("_health_at", None)
                st.rerun()

    st.markdown('<div class="sg-divider"></div>', unsafe_allow_html=True)

    if user:
        st.markdown(
            f'<div style="font-size:0.86rem;font-weight:650;">{esc(user.get("full_name") or user.get("email"))}</div>'
            f'<div class="sg-muted">{esc(user.get("role", ""))} · {esc(user.get("email", ""))}</div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown('<div class="sg-muted">Local session</div>', unsafe_allow_html=True)

    if st.button("Sign out", icon=":material/logout:", width="stretch"):
        api_compat.clear_token()
        st.session_state.auth_token = None
        st.session_state.signed_out = True
        st.session_state.pop("user", None)
        _reset_session_caches()
        st.rerun()


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------
def page_overview() -> None:
    header(
        "SalesGenie / Overview",
        "Pipeline overview",
        "A single view of prospect volume, qualification health and the work waiting for you.",
        health_ok,
        health_payload,
    )

    if not health_ok:
        theme.empty_state(
            "Backend unavailable",
            "The interface is running, but no data can be loaded until the API responds.",
            "Start the API or update the connection URL in the sidebar.",
        )
        return

    ok, analytics = load_analytics()
    follow_ups = load_follow_ups()
    leads = st.session_state.leads_cache

    total = analytics.get("total_leads", len(leads)) if ok else len(leads)
    qualified = analytics.get("qualified_leads") if ok else None
    average = analytics.get("average_lead_score") if ok else None
    conversion = analytics.get("conversion_rate") if ok else None
    conversion_defined = analytics.get("conversion_rate_defined", False) if ok else False
    pipeline_value = analytics.get("pipeline_value") if ok else None
    pipeline_defined = analytics.get("pipeline_value_defined", False) if ok else False
    pipeline_pending = analytics.get("pipeline_value_pending", False) if ok else False

    if not ok:
        theme.warning_note(
            "Live analytics could not be loaded. Only the lead directory is shown; "
            "qualification figures stay blank rather than guessing.",
            "Partial data",
        )

    cards = [
        theme.kpi("Total prospects", total, "All stored leads"),
        theme.kpi(
            "Qualified",
            qualified if qualified is not None else "n/a",
            "Stage qualified or later",
            "success" if qualified is not None else "muted",
        ),
        theme.kpi(
            "Average score",
            f"{average:.0f}" if isinstance(average, (int, float)) else "n/a",
            "Latest score per lead",
            "accent",
        ),
        theme.kpi(
            "Conversion rate",
            f"{conversion:.1f}%" if conversion_defined else "n/a",
            "Converted / total leads",
            "accent" if conversion_defined else "muted",
        ),
        theme.kpi(
            "Pipeline value",
            kpi_text(pipeline_value, pipeline_defined, pipeline_pending, money),
            kpi_meta(
                pipeline_defined,
                pipeline_pending,
                "Open leads' annual revenue",
                "No parseable annual revenue",
            ),
            "accent" if pipeline_defined else "muted",
        ),
    ]
    st.markdown(theme.kpi_row(cards), unsafe_allow_html=True)

    st.write("")
    left, right = st.columns([1.35, 1], gap="large")

    with left:
        theme.section("Pipeline by stage", "Lead count in each lifecycle stage")
        distribution = analytics.get("pipeline_distribution") or []
        if distribution:
            frame = pd.DataFrame(distribution)
            frame["stage"] = frame["stage"].map(lambda value: STAGE_LABELS.get(value, str(value).title()))
            st.bar_chart(frame, x="stage", y="count", color="#E08D57", height=250)
        else:
            theme.empty_state("No pipeline data", "Stage distribution appears once leads exist.")

    with right:
        theme.section("Qualification bands", "Latest score per lead")
        hot = analytics.get("hot_leads", 0)
        warm = analytics.get("warm_leads", 0)
        cold = analytics.get("cold_leads", 0)
        if hot + warm + cold:
            frame = pd.DataFrame(
                {
                    "Band": ["Qualified (70+)", "Nurture (45-69)", "Low (<45)"],
                    "Leads": [hot, warm, cold],
                }
            )
            st.bar_chart(frame, x="Band", y="Leads", color="#F4B98F", height=250)
        else:
            theme.empty_state("No scores yet", "Score a lead in Lead Intelligence to populate this chart.")

    st.write("")
    left, right = st.columns([1.35, 1], gap="large")

    with left:
        theme.section("Recent prospects", "Newest records in the directory")
        if leads:
            frame = pd.DataFrame(
                [
                    {
                        "Company": lead.get("company_name"),
                        "Contact": lead.get("contact_name"),
                        "Industry": lead.get("industry"),
                        "Stage": STAGE_LABELS.get(lead.get("lead_status", ""), lead.get("lead_status")),
                    }
                    for lead in leads[:6]
                ]
            )
            st.dataframe(frame, width="stretch", hide_index=True)
            if st.button("Open leads workspace", icon=":material/arrow_forward:"):
                go("leads")
        else:
            theme.empty_state(
                "No prospects yet",
                "Add a lead manually or import a CSV to start building the pipeline.",
            )
            if st.button("Add the first lead", type="primary", icon=":material/add:"):
                go("leads")

    with right:
        theme.section("Follow-ups", "Open recommendations from stored scores")
        if follow_ups:
            for item in follow_ups[:4]:
                st.markdown(
                    '<div class="sg-card" style="margin-bottom:0.6rem;">'
                    f'<div style="display:flex;flex-wrap:wrap;justify-content:space-between;gap:0.6rem;">'
                    f'<span style="font-weight:650;font-size:0.9rem;">{esc(item.get("company_name"))}</span>'
                    f'{status_badge(item.get("priority", ""))}</div>'
                    f'<div class="sg-muted" style="margin-top:0.3rem;">{esc(item.get("action"))}</div>'
                    "</div>",
                    unsafe_allow_html=True,
                )
        else:
            theme.empty_state(
                "Nothing pending",
                "Follow-ups appear here when a stored score recommends an action.",
            )

    trend = analytics.get("activity_trend") or []
    if ok and trend:
        st.write("")
        theme.section("Recent activity", "Leads created per day over the last 14 days")
        st.line_chart(
            pd.DataFrame(trend),
            x="date",
            y="activity",
            color="#E08D57",
            height=200,
        )


def leads_to_csv(rows: list[dict]) -> str:
    """Directory rows -> CSV text for the Leads export button (BAC-05).

    Column names mirror the backend ``GET /api/v1/leads/export`` download so
    both files open in the same shape.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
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
        ]
    )
    for lead in rows:
        writer.writerow(
            [
                lead.get("lead_id", ""),
                lead.get("company_name", ""),
                lead.get("contact_name", ""),
                lead.get("email", ""),
                lead.get("phone", ""),
                lead.get("industry", ""),
                lead.get("lifecycle_stage") or lead.get("lead_status", ""),
                lead.get("lead_source", ""),
                lead.get("website", ""),
                lead.get("company_size", ""),
                lead.get("annual_revenue", ""),
                lead.get("funding_stage", ""),
            ]
        )
    return buffer.getvalue()


def page_leads() -> None:
    header(
        "SalesGenie / Leads",
        "Leads",
        "Capture prospects, import datasets and keep the directory clean.",
        health_ok,
        health_payload,
    )

    leads = st.session_state.leads_cache
    directory, add_tab, import_tab = st.tabs(["Directory", "Add lead", "Import CSV"])

    with directory:
        if not leads:
            theme.empty_state(
                "The directory is empty",
                "Create a lead with the form or import a CSV, then return here to filter and open it.",
            )
        else:
            filter_col, industry_col, stage_col = st.columns([2.2, 1, 1], gap="medium")
            with filter_col:
                query = st.text_input(
                    "Search", placeholder="Search company or contact", label_visibility="collapsed"
                )
            with industry_col:
                industries = sorted({lead.get("industry") for lead in leads if lead.get("industry")})
                industry = st.selectbox(
                    "Industry", ["All industries"] + industries, label_visibility="collapsed"
                )
            with stage_col:
                stages = sorted({lead.get("lead_status") for lead in leads if lead.get("lead_status")})
                stage = st.selectbox(
                    "Stage", ["All stages"] + stages, label_visibility="collapsed"
                )

            filtered = leads
            if query:
                needle = query.lower()
                filtered = [
                    lead
                    for lead in filtered
                    if needle in str(lead.get("company_name", "")).lower()
                    or needle in str(lead.get("contact_name", "")).lower()
                    or needle in str(lead.get("email", "")).lower()
                ]
            if industry != "All industries":
                filtered = [lead for lead in filtered if lead.get("industry") == industry]
            if stage != "All stages":
                filtered = [lead for lead in filtered if lead.get("lead_status") == stage]

            caption_col, export_col = st.columns([4, 1], gap="small")
            caption_col.caption(f"{len(filtered)} of {len(leads)} prospects")
            export_col.download_button(
                "Export CSV",
                data=leads_to_csv(filtered),
                file_name="salesgenie_leads.csv",
                mime="text/csv",
                icon=":material/download:",
                key="export_leads_csv",
                help="Download the prospects currently shown as a CSV file.",
            )

            if not filtered:
                theme.empty_state("No matching prospects", "Adjust the filters to widen the search.")
            else:
                frame = pd.DataFrame(
                    [
                        {
                            "Company": lead.get("company_name"),
                            "Contact": lead.get("contact_name"),
                            "Industry": lead.get("industry"),
                            "Email": lead.get("email"),
                            "Stage": STAGE_LABELS.get(lead.get("lead_status", ""), lead.get("lead_status")),
                        }
                        for lead in filtered
                    ]
                )
                event = st.dataframe(
                    frame,
                    width="stretch",
                    hide_index=True,
                    on_select="rerun",
                    selection_mode="single-row",
                    key="lead_directory",
                )
                rows = getattr(getattr(event, "selection", None), "rows", []) or []
                if rows:
                    selected = filtered[rows[0]]
                    st.session_state.selected_lead_id = selected["lead_id"]
                    score = load_score(selected["lead_id"])
                    score_value = score.get("lead_score") if score else None
                    label, tone = band_for(score_value)
                    st.markdown(
                        '<div class="sg-card" style="margin-top:0.8rem;">'
                        f'<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:1rem;flex-wrap:wrap;">'
                        f'<div><div style="font-weight:700;font-size:1.05rem;">{esc(selected.get("company_name"))}</div>'
                        f'<div class="sg-muted">{esc(selected.get("contact_name") or "No contact")} · '
                        f'{esc(selected.get("email") or "No email")}</div></div>'
                        f'<div>{theme.badge(label, tone)}</div></div>'
                        '<div style="height:0.8rem;"></div>'
                        + theme.meta_row(
                            [
                                ("Industry", selected.get("industry") or "-"),
                                ("Company size", selected.get("company_size") or "-"),
                                ("Funding", selected.get("funding_stage") or "-"),
                                ("Stage", STAGE_LABELS.get(selected.get("lead_status", ""), selected.get("lead_status") or "-")),
                            ]
                        )
                        + "</div>",
                        unsafe_allow_html=True,
                    )
                    action_one, action_two, action_three = st.columns(3, gap="medium")
                    if action_one.button("Open intelligence", icon=":material/psychology:", width="stretch"):
                        go("intelligence", selected["lead_id"])
                    if action_two.button("Write outreach", icon=":material/edit_note:", width="stretch"):
                        go("outreach", selected["lead_id"])
                    if action_three.button("Summarise a call", icon=":material/forum:", width="stretch"):
                        go("conversations", selected["lead_id"])

    with add_tab:
        with st.form("add_lead"):
            left, right = st.columns(2, gap="large")
            with left:
                theme.section("Company and contact")
                company = st.text_input("Company name *", placeholder="Apex Global Solutions")
                contact = st.text_input("Contact name *", placeholder="Sarah Jenkins")
                email = st.text_input("Business email *", placeholder="sarah@apex.com")
                phone = st.text_input("Phone", placeholder="+1 415 555 0192")
            with right:
                theme.section("Firmographics")
                industry = st.selectbox(
                    "Industry",
                    [
                        "Enterprise Software",
                        "Artificial Intelligence",
                        "Cloud Computing",
                        "Fintech",
                        "Healthcare AI",
                        "Cybersecurity",
                        "E-Commerce",
                        "Other",
                    ],
                )
                size = st.selectbox(
                    "Company size",
                    [
                        "1-50 employees",
                        "50-100 employees",
                        "100-250 employees",
                        "250-500 employees",
                        "500+ employees",
                    ],
                    index=3,
                )
                funding = st.selectbox(
                    "Funding stage",
                    ["Seed", "Series A", "Series B", "Series C", "Series D", "Growth", "Bootstrapped", "Public / IPO"],
                    index=3,
                )
                status = st.selectbox("Pipeline stage", ["New", "Contacted", "Qualified", "Proposal Sent"])
            need = st.text_area(
                "Core need",
                placeholder="What is the prospect trying to change, and why now?",
                height=100,
            )
            submitted = st.form_submit_button(
                "Save prospect", type="primary", width="stretch"
            )

        if submitted:
            errors = []
            if len(company.strip()) < 2:
                errors.append("Company name is required.")
            if len(contact.strip()) < 2:
                errors.append("Contact name is required.")
            if "@" not in email or "." not in email:
                errors.append("A valid business email is required.")
            if errors:
                for message in errors:
                    theme.error_note(message)
            else:
                payload = {
                    "company_name": company.strip(),
                    "industry": industry,
                    "contact_name": contact.strip(),
                    "email": email.strip(),
                    "phone": phone.strip(),
                    "company_size": size,
                    "funding_stage": funding,
                    "business_need": need.strip(),
                    "lead_status": status,
                }
                with st.spinner("Saving prospect..."):
                    ok, response = api_post("/leads/", json_data=payload)
                if ok:
                    new_id = (response.get("lead") or {}).get("lead_id")
                    st.session_state.selected_lead_id = new_id
                    load_leads(force=True)
                    st.toast("Prospect saved.")
                    st.rerun()
                else:
                    theme.error_note(response.get("error", "The prospect could not be saved."))

    with import_tab:
        left, right = st.columns([2, 1], gap="large")
        with left:
            uploaded = st.file_uploader(
                "Prospect dataset (.csv)",
                type=["csv"],
                help="Required column: company_name. Optional: industry, contact_name, email, phone, company_size, funding_stage, business_need.",
            )
        with right:
            template = (
                "company_name,industry,contact_name,email,phone,company_size,funding_stage,business_need\n"
                "TechCorp Solutions,Enterprise Software,Sarah Johnson,sarah@techcorp.com,+1234567890,250-500 employees,Series C,Scaling data operations\n"
                "InnovateAI Labs,Artificial Intelligence,Mark Chen,mark@innovateai.com,+9876543210,50-100 employees,Series A,Building AI pipelines\n"
            )
            st.download_button(
                "Download template",
                data=template,
                file_name="salesgenie_prospect_template.csv",
                mime="text/csv",
                icon=":material/download:",
                width="stretch",
            )

        if uploaded is not None:
            try:
                frame = pd.read_csv(uploaded)
            except Exception as exc:  # noqa: BLE001 - shown to the user
                theme.error_note(f"The file could not be parsed: {exc}")
            else:
                st.caption(f"{len(frame)} rows parsed")
                st.dataframe(frame.head(6), width="stretch", hide_index=True)
                if "company_name" not in frame.columns:
                    theme.error_note("The file must contain a company_name column.")
                elif st.button(
                    "Import valid rows", type="primary", icon=":material/upload_file:"
                ):
                    records = []
                    for _, row in frame.iterrows():
                        record = {
                            "company_name": str(row.get("company_name", "")).strip(),
                            "industry": str(row.get("industry", "Other")).strip()
                            if pd.notna(row.get("industry"))
                            else "Other",
                            "contact_name": str(row.get("contact_name", "")).strip()
                            if pd.notna(row.get("contact_name"))
                            else "",
                            "email": str(row.get("email", "")).strip()
                            if pd.notna(row.get("email"))
                            else "",
                            "phone": str(row.get("phone", "")).strip()
                            if pd.notna(row.get("phone"))
                            else "",
                            "company_size": str(row.get("company_size", "100-250 employees")).strip()
                            if pd.notna(row.get("company_size"))
                            else "100-250 employees",
                            "funding_stage": str(row.get("funding_stage", "Growth")).strip()
                            if pd.notna(row.get("funding_stage"))
                            else "Growth",
                            "business_need": str(row.get("business_need", "")).strip()
                            if pd.notna(row.get("business_need"))
                            else "",
                            "lead_status": "New",
                        }
                        if record["company_name"]:
                            records.append(record)

                    if not records:
                        theme.error_note("No row has a company name, so nothing was imported.")
                    else:
                        with st.spinner(f"Importing {len(records)} rows..."):
                            ok, response = api_post("/leads/bulk", json_data=records, timeout=60)
                        if ok:
                            theme.success_note(response.get("message", "Import completed."))
                            report = response.get("report") or {}
                            if report.get("errors"):
                                st.dataframe(
                                    pd.DataFrame(report["errors"]),
                                    width="stretch",
                                    hide_index=True,
                                )
                            load_leads(force=True)
                            st.toast("Import completed.")
                        else:
                            theme.error_note(response.get("error", "The import failed."))


def page_intelligence() -> None:
    header(
        "SalesGenie / Lead Intelligence",
        "Lead intelligence",
        "Company research, qualification and an explainable score for the selected prospect.",
        health_ok,
        health_payload,
    )

    leads = st.session_state.leads_cache
    if not leads:
        theme.empty_state(
            "No prospects to analyse",
            "Add or import a lead first; intelligence runs against a stored prospect record.",
        )
        return

    lead = pick_lead(leads, key="intel_lead", label="Prospect to analyse")
    if not lead:
        return
    lead_id = lead["lead_id"]

    left, right = st.columns([1, 1], gap="medium")
    analyse = left.button(
        "Analyse company", type="primary", icon=":material/search:", width="stretch"
    )
    score_btn = right.button(
        "Compute score", icon=":material/calculate:", width="stretch"
    )

    if analyse:
        with st.spinner("Analysing the company..."):
            ok, response = api_post(f"/intelligence/analyze/{lead_id}", timeout=60)
        if ok:
            st.session_state.insights_cache[lead_id] = response
            st.toast("Analysis ready.")
            st.rerun()
        else:
            theme.error_note(response.get("error", "Analysis failed."))

    if score_btn:
        with st.spinner("Computing the qualification score..."):
            ok, response = api_post(f"/intelligence/score/{lead_id}", timeout=60)
        if ok:
            st.session_state.scores_cache[lead_id] = response
            st.toast("Score computed.")
            st.rerun()
        else:
            theme.error_note(response.get("error", "Scoring failed."))

    score = load_score(lead_id)
    insight = load_insight(lead_id)

    st.write("")
    theme.section("Qualification", "Deterministic score with its factor breakdown")
    if not score:
        theme.empty_state(
            "No score yet",
            "Compute a score to see the qualification band, the factors and the next best action.",
        )
    else:
        value = score.get("lead_score", 0)
        label, tone = band_for(value)
        color = theme.TONE[tone] if tone in theme.TONE else theme.PALETTE["text"]
        probability = score.get("conversion_probability")
        band = str(score.get("probability_band") or "").strip().lower()
        band_titles = {"high": "High", "medium": "Medium", "low": "Low"}
        if probability is not None:
            numeric = float(probability)
            probability_label = "Conversion probability"
            probability_display = f"{numeric * 100:.1f}%" if numeric <= 1 else f"{numeric:.1f}%"
            # Attribute the estimate to the model that produced it; the API
            # supplies the full note (provider, rationale, confidence).
            probability_note = (
                str(score.get("probability_note") or "").strip()
                or "Model estimate reported by the backend"
            )
            probability_color = theme.PALETTE["accent"]
        elif band in band_titles:
            # No calibrated model exists (SRS D-10), so show the engine's
            # uncalibrated band instead of a bare "n/a" - labelled as what
            # it is, never as a statistical probability.
            probability_label = "Conversion outlook"
            probability_display = f"{band_titles[band]} band"
            probability_note = "Uncalibrated heuristic band, not a statistical probability"
            probability_color = (
                theme.PALETTE["success"]
                if band == "high"
                else theme.PALETTE["warning"]
                if band == "medium"
                else theme.PALETTE["muted"]
            )
        else:
            probability_label = "Conversion probability"
            probability_display = "n/a"
            probability_note = "No calibrated model configured"
            probability_color = theme.PALETTE["text"]

        st.markdown(
            '<div class="sg-card" style="display:flex;gap:2.2rem;flex-wrap:wrap;align-items:flex-start;">'
            f'<div><div class="sg-kpi-label">Score</div>'
            f'<div style="font-size:2.9rem;font-weight:700;line-height:1;color:{color};">'
            f'{esc(value)}<span style="font-size:1rem;color:#777487;">/100</span></div>'
            f'<div style="margin-top:0.4rem;">{theme.badge(label, tone)}</div></div>'
            f'<div><div class="sg-kpi-label">{esc(probability_label)}</div>'
            f'<div style="font-size:1.5rem;font-weight:700;margin-top:0.2rem;color:{probability_color};">'
            f'{esc(probability_display)}</div>'
            f'<div class="sg-muted">{esc(probability_note)}</div></div>'
            f'<div style="flex:1;min-width:220px;"><div class="sg-kpi-label">Recommended next action</div>'
            f'<div style="font-size:0.92rem;font-weight:550;margin-top:0.25rem;line-height:1.55;">'
            f'{para(score.get("next_action") or "-")}</div>'
            f'<div class="sg-muted" style="margin-top:0.4rem;">Model: '
            f'{esc(score.get("model_version") or "heuristic")}</div></div>'
            "</div>",
            unsafe_allow_html=True,
        )

        # The reason mirrors probability_note when a model estimate was
        # stored; skip the duplicate line in that case.  Rows written before
        # the model existed still carry the stale default disclaimer - that
        # pre-model text is suppressed rather than rendered as a caption.
        reason = str(score.get("reason") or "").strip()
        if (
            reason
            and reason != probability_note
            and "No calibrated conversion model" not in reason
        ):
            st.caption(reason)

        factors = score.get("factors_detail") or []
        if factors:
            theme.section("Score factors", "Weight, contribution and evidence for each factor")
            frame = pd.DataFrame(
                [
                    {
                        "Factor": factor.get("name"),
                        "Dimension": factor.get("dimension") or "-",
                        "Weight": factor.get("weight"),
                        "Value": factor.get("value"),
                        "Points": factor.get("points"),
                        "Signal": factor.get("signal") or "-",
                    }
                    for factor in factors
                ]
            )
            st.dataframe(frame, width="stretch", hide_index=True)
            with st.expander("Why each factor scored this way"):
                for factor in factors:
                    st.markdown(
                        f"**{esc(factor.get('name'))}** - {esc(factor.get('explanation') or 'No explanation supplied.')}"
                    )

        positive = score.get("positive_signals") or []
        negative = score.get("negative_signals") or []
        missing = score.get("missing_information") or []
        if positive or negative or missing:
            with st.expander("Signals and gaps"):
                columns = st.columns(3, gap="medium")
                columns[0].markdown("**Positive**" + bullet_list(positive), unsafe_allow_html=True)
                columns[1].markdown("**Negative**" + bullet_list(negative), unsafe_allow_html=True)
                columns[2].markdown("**Missing**" + bullet_list(missing), unsafe_allow_html=True)

    st.write("")
    theme.section("Company intelligence", "Supplied facts are separated from generated hypotheses")
    if not insight:
        theme.empty_state(
            "No analysis yet",
            "Run an analysis to see the company overview, needs, opportunities and open questions.",
        )
        return

    st.markdown(
        theme.card("Company overview", para(insight.get("industry_situation")), "neutral"),
        unsafe_allow_html=True,
    )

    left, right = st.columns(2, gap="large")
    with left:
        st.markdown(
            '<div class="sg-card"><div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:0.4rem;">'
            '<div class="sg-kpi-label">Supplied facts</div>'
            + theme.badge("Backend record", "success")
            + "</div>"
            + bullet_list(insight.get("supported_facts"))
            + "</div>",
            unsafe_allow_html=True,
        )
    with right:
        st.markdown(
            '<div class="sg-card"><div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:0.4rem;">'
            '<div class="sg-kpi-label">Generated hypotheses</div>'
            + theme.badge("Validate in discovery", "warning")
            + "</div>"
            + bullet_list(
                (insight.get("needs_detail") or [])
                + (insight.get("opportunities_detail") or [])
                + (insight.get("potential_challenges") or [])
            )
            + "</div>",
            unsafe_allow_html=True,
        )

    left, right = st.columns(2, gap="large")
    with left:
        st.markdown(
            theme.card("Product and industry fit", para(insight.get("product_industry_fit") or "-")),
            unsafe_allow_html=True,
        )
    with right:
        st.markdown(
            theme.card("Buyer relevance", para(insight.get("buyer_role_relevance") or "-")),
            unsafe_allow_html=True,
        )

    questions = insight.get("discovery_questions") or []
    missing = insight.get("missing_information") or []
    if questions or missing:
        with st.expander("Discovery questions and missing information"):
            st.markdown("**Questions to ask**" + bullet_list(questions), unsafe_allow_html=True)
            st.markdown("**Still missing**" + bullet_list(missing), unsafe_allow_html=True)

    st.caption(
        f"Qualification: {insight.get('qualification_category') or 'not assessed'} · "
        f"Confidence: {insight.get('confidence') or 'low'}"
    )


def page_outreach() -> None:
    header(
        "SalesGenie / Outreach Studio",
        "Outreach studio",
        "Generate, edit and review a personalised message. Generation and delivery are separate.",
        health_ok,
        health_payload,
    )

    if st.session_state.outreach_flash:
        st.success(st.session_state.outreach_flash)
        st.session_state.outreach_flash = ""

    leads = st.session_state.leads_cache
    if not leads:
        theme.empty_state(
            "No prospects to write to",
            "Add a lead first; outreach is generated from a stored prospect record.",
        )
        return

    lead = pick_lead(leads, key="outreach_lead", label="Prospect")
    if not lead:
        return
    lead_id = lead["lead_id"]

    # A draft belongs to one prospect.  Switching prospects clears the editor
    # instead of leaving the previous message in place.
    if st.session_state.draft_lead_id != lead_id:
        st.session_state.draft_lead_id = lead_id
        st.session_state.email_subject = ""
        st.session_state.email_body = ""
        st.session_state.email_draft_id = None
        st.session_state.email_status = "draft"
        st.session_state.email_execution = {}
        st.session_state.outreach_variant = 0
        st.session_state.pop("studio_subject", None)
        st.session_state.pop("studio_body", None)

    # Read the newest stored draft once per prospect rather than on every rerun.
    if lead_id not in st.session_state.draft_checked:
        st.session_state.draft_checked[lead_id] = True
        saved_ok, saved = api_get(f"/intelligence/outreach/{lead_id}", timeout=10)
        if saved_ok:
            st.session_state.email_subject = saved.get("email_subject", "")
            st.session_state.email_body = saved.get("email_content", "")
            st.session_state.email_draft_id = saved.get("id")
            st.session_state.email_status = saved.get("status", "draft")
            st.session_state.email_execution = saved.get("execution") or {}

    st.markdown(
        '<div class="sg-card-cream">'
        + theme.meta_row(
            [
                ("Company", lead.get("company_name") or "-"),
                ("Contact", lead.get("contact_name") or "-"),
                ("Email", lead.get("email") or "No email on record"),
                ("Industry", lead.get("industry") or "-"),
            ]
        )
        + "</div>",
        unsafe_allow_html=True,
    )

    st.write("")
    left, right = st.columns([1, 2], gap="large")

    with left:
        theme.section("Lead score", "Stored score, priority band and SRS dimensions")
        score = load_score(lead_id)
        if not score:
            theme.empty_state(
                "No score yet",
                "Score this prospect in Lead Intelligence to see the priority band and "
                "dimensions alongside outreach.",
            )
        else:
            value = score.get("lead_score", 0)
            label, tone = band_for(value)
            color = theme.TONE.get(tone, theme.PALETTE["text"])
            probability = score.get("conversion_probability")
            band = str(score.get("probability_band") or "").strip().lower()
            band_titles = {"high": "High", "medium": "Medium", "low": "Low"}
            if probability is not None:
                numeric = float(probability)
                probability_label = "Conversion probability"
                probability_display = (
                    f"{numeric * 100:.1f}%" if numeric <= 1 else f"{numeric:.1f}%"
                )
                # Attribute the estimate to the model that produced it; the
                # API supplies the full note (provider, rationale, confidence).
                probability_note = (
                    str(score.get("probability_note") or "").strip()
                    or "Model estimate reported by the backend"
                )
                probability_color = theme.PALETTE["accent"]
            elif band in band_titles:
                # Honest stand-in: the uncalibrated band, clearly labelled
                # (SRS D-10 - never a fabricated percentage).
                probability_label = "Conversion outlook"
                probability_display = f"{band_titles[band]} band"
                probability_note = "Uncalibrated heuristic band, not a statistical probability"
                probability_color = (
                    theme.PALETTE["success"]
                    if band == "high"
                    else theme.PALETTE["warning"]
                    if band == "medium"
                    else theme.PALETTE["muted"]
                )
            else:
                probability_label = "Conversion probability"
                probability_display = "n/a"
                probability_note = "No calibrated model configured"
                probability_color = theme.PALETTE["text"]

            dimensions = score.get("dimensions") or {}
            bars = ""
            for dimension in ("Fit", "Intent", "Engagement", "Decision readiness"):
                if dimension not in dimensions:
                    continue
                pct = max(0, min(100, int(dimensions[dimension])))
                bars += (
                    '<div style="margin-top:0.55rem;">'
                    '<div style="display:flex;justify-content:space-between;font-size:0.78rem;">'
                    f'<span class="sg-muted">{esc(dimension)}</span>'
                    f'<span style="font-weight:650;">{pct}</span></div>'
                    '<div style="height:6px;border-radius:999px;background:#F6EDE5;'
                    'margin-top:0.25rem;overflow:hidden;">'
                    f'<div style="height:100%;width:{pct}%;'
                    f'background:{theme.PALETTE["accent_strong"]};"></div></div></div>'
                )
            if not bars:
                bars = (
                    '<div class="sg-muted" style="margin-top:0.6rem;">'
                    "Dimension breakdown is unavailable for this score.</div>"
                )

            st.markdown(
                '<div class="sg-card">'
                '<div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-start;gap:0.8rem;">'
                '<div><div class="sg-kpi-label">Score</div>'
                f'<div style="font-size:2.4rem;font-weight:700;line-height:1;color:{color};">'
                f'{esc(value)}<span style="font-size:0.95rem;color:#777487;">/100</span></div>'
                f'<div style="margin-top:0.35rem;">{theme.badge(label, tone)}</div></div>'
                '<div style="text-align:right;"><div class="sg-kpi-label">'
                f"{esc(probability_label)}</div>"
                f'<div style="font-size:1.15rem;font-weight:700;margin-top:0.15rem;'
                f'color:{probability_color};">'
                f"{esc(probability_display)}</div>"
                f'<div class="sg-muted" style="font-size:0.72rem;">{esc(probability_note)}</div></div>'
                "</div>"
                f"{bars}"
                f'<div class="sg-muted" style="margin-top:0.7rem;">Model: '
                f'{esc(score.get("model_version") or "heuristic")}</div>'
                "</div>",
                unsafe_allow_html=True,
            )

        st.write("")
        theme.section("Outreach strategy", "Priority, timing, channel and content strategy")
        if st.button("Load strategy", icon=":material/lightbulb:", width="stretch"):
            ok, data = api_get(f"/recommendations/{lead_id}", timeout=20)
            st.session_state.recommendation_cache[lead_id] = data if ok else None
            if not ok:
                theme.error_note(data.get("error", "No recommendation available."))

        recommendation = st.session_state.recommendation_cache.get(lead_id)
        if recommendation:
            priority = str(recommendation.get("priority") or "").lower()
            tone = {"high": "success", "medium": "warning", "low": "muted"}.get(priority, "muted")
            content_strategy = recommendation.get("follow_up_draft") or ""
            content_html = (
                para(content_strategy)
                if content_strategy
                else '<span class="sg-muted">No content strategy returned.</span>'
            )
            st.markdown(
                '<div class="sg-card">'
                f'<div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:0.4rem;">'
                f'<span class="sg-kpi-label">Priority</span>'
                f'{theme.badge(priority.capitalize() or "Unknown", tone)}</div>'
                f'<div style="margin-top:0.6rem;font-weight:600;font-size:0.9rem;">'
                f'{para(recommendation.get("recommended_action") or "-")}</div>'
                '<div style="display:flex;flex-wrap:wrap;gap:0.5rem 1.4rem;margin-top:0.65rem;">'
                f'<div><div class="sg-kpi-label">Timing</div>'
                f'<div style="font-size:0.85rem;">{esc(recommendation.get("suggested_timing") or "Not set")}</div></div>'
                f'<div><div class="sg-kpi-label">Channel</div>'
                f'<div style="font-size:0.85rem;">{esc(recommendation.get("suggested_channel") or "Not set")}</div></div>'
                "</div>"
                '<div style="margin-top:0.65rem;"><div class="sg-kpi-label">Content strategy</div>'
                f'<div style="font-size:0.85rem;line-height:1.55;">'
                f"{content_html}"
                "</div></div>"
                f'<div class="sg-muted" style="margin-top:0.6rem;">{para(recommendation.get("reason") or "")}</div>'
                "</div>",
                unsafe_allow_html=True,
            )
        else:
            st.caption("Load the strategy to see priority, timing, channel and content.")

    with right:
        theme.section("Draft", "Tone, length, channel and context are sent to the backend")
        with st.form("outreach_form"):
            row_one, row_two, row_three = st.columns(3, gap="medium")
            tone_label = row_one.selectbox("Tone", ["Professional", "Friendly", "Direct", "Formal"])
            length = row_two.selectbox("Length", ["short", "medium", "long"], index=1)
            channel = row_three.selectbox(
                "Channel",
                ["cold_email", "follow_up", "linkedin_message", "call_script", "short_message"],
                format_func=lambda value: value.replace("_", " ").title(),
            )
            goal = st.text_input("Goal", value="start a discovery conversation")
            product = st.text_input(
                "Product / service",
                value="SalesGenie AI - AI sales assistant and lead-intelligence platform",
            )
            row_four, row_five = st.columns(2, gap="medium")
            industry_context = row_four.text_input(
                "Industry context", value=lead.get("industry") or ""
            )
            cta = row_five.text_input(
                "Call to action", value="Would a short conversation next week be useful?"
            )
            pain_points = st.text_area(
                "Known pain points (one per line)",
                value=lead.get("pain_points") or "",
                height=80,
                placeholder="Manual reporting\nSlow onboarding",
            )
            generate = st.form_submit_button(
                "Generate draft", type="primary", icon=":material/auto_awesome:", width="stretch"
            )

        regenerate = st.button(
            "Regenerate variation", icon=":material/refresh:", width="stretch"
        )

        if generate or regenerate:
            variant = (
                0
                if generate
                else int(st.session_state.get("outreach_variant", 0)) + 1
            )
            payload = {
                "lead_id": lead_id,
                "tone": tone_label.lower(),
                "length": length,
                "outreach_type": channel,
                "goal": goal.strip(),
                "product_service": product.strip(),
                "call_to_action": cta.strip(),
                "pain_points": [line.strip() for line in pain_points.splitlines() if line.strip()],
                "industry": industry_context.strip() or lead.get("industry") or "",
                "variant": variant,
            }
            with st.spinner("Running the AI outreach agent..."):
                ok, response = api_post("/intelligence/outreach", json_data=payload, timeout=60)
            if ok:
                st.session_state.outreach_variant = variant
                st.session_state.email_subject = response.get("email_subject", "")
                st.session_state.email_body = response.get("email_content", "")
                st.session_state.email_tone = tone_label.lower()
                st.session_state.email_draft_id = response.get("id")
                st.session_state.email_status = response.get("status", "draft")
                st.session_state.email_execution = response.get("execution") or {}
                st.session_state["studio_subject"] = st.session_state.email_subject
                st.session_state["studio_body"] = st.session_state.email_body
                st.toast("Draft generated." if generate else "Variation generated.")
                st.rerun()
            else:
                theme.error_note(response.get("error", "Draft generation failed."))

        st.session_state.setdefault("studio_subject", st.session_state.email_subject)
        st.session_state.setdefault("studio_body", st.session_state.email_body)

        subject = st.text_input("Subject", key="studio_subject")
        body = st.text_area(
            "Message",
            key="studio_body",
            height=260,
            placeholder="Generate a draft, or write the message here.",
        )
        st.session_state.email_subject = subject
        st.session_state.email_body = body

        words = len(body.split()) if body else 0
        st.caption(f"{words} words · {len(body)} characters · tone {tone_label.lower()}")

        if st.session_state.email_execution:
            execution = st.session_state.email_execution
            draft_state = st.session_state.email_status or "draft"
            st.caption(
                f"Draft #{st.session_state.email_draft_id or '-'} · status **{draft_state}** · "
                f"engine **{execution.get('engine', 'unknown')}** · provider "
                f"**{execution.get('provider', 'unknown')}** · model "
                f"**{execution.get('model', 'unknown')}**"
            )
            if execution.get("used_mock"):
                theme.warning_note(
                    "This draft was produced by the deterministic demo provider. Set a "
                    "Groq, OpenAI or Gemini key for a live model; the engine reports used_mock "
                    "so demo output is never presented as a real model call.",
                    "Demo provider",
                )
        elif st.session_state.email_draft_id:
            st.caption(
                f"Draft #{st.session_state.email_draft_id} · status "
                f"**{st.session_state.email_status or 'draft'}**"
            )

        if "_delivery_status" not in st.session_state or not _fresh("_delivery_status_at", 30):
            ok_deliv, deliv_data = api_get("/outreach/delivery-status", timeout=5)
            st.session_state["_delivery_status"] = (
                deliv_data if ok_deliv and isinstance(deliv_data, dict) else {}
            )
            st.session_state["_delivery_status_at"] = time.time()
        deliv_info = st.session_state.get("_delivery_status") or {}
        deliv_mode = str(deliv_info.get("mode") or "disabled")

        action_one, action_two, action_three = st.columns(3, gap="medium")
        with action_one:
            with st.expander("Copy message"):
                st.code(f"Subject: {subject}\n\n{body}" if (subject or body) else "Nothing to copy yet.")
        with action_two:
            save_draft = st.button("Save draft", icon=":material/save:", width="stretch")
            record_sent = st.button("Record as sent", icon=":material/task_alt:", width="stretch")
        with action_three:
            send = st.button(
                "Send email", icon=":material/send:", width="stretch", disabled=not (subject and body)
            )
            if deliv_mode == "smtp" and deliv_info.get("configured"):
                st.caption(f"Delivery: live SMTP ({deliv_info.get('smtp_host')}).")
            elif deliv_mode == "file" and deliv_info.get("configured"):
                st.caption("Delivery: local .eml file outbox (no external SMTP relay).")
            else:
                st.caption(
                    "Delivery is disabled; sending will be refused until SMTP or file outbox "
                    "is configured."
                )

        if save_draft or record_sent:
            if not body.strip():
                theme.error_note("Cannot save an empty draft.")
            else:
                draft_body = {
                    "subject": subject,
                    "body": body,
                    "tone": tone_label.lower(),
                    "status": "draft",
                }
                campaign_id = st.session_state.email_draft_id
                if campaign_id:
                    ok, response = api_post(
                        f"/outreach/campaigns/{campaign_id}/save", json_data=draft_body
                    )
                else:
                    ok, response = api_post(
                        "/outreach/save", json_data={"lead_id": lead_id, **draft_body}
                    )
                if not ok:
                    theme.error_note(
                        response.get("error") or response.get("message") or "Could not save the draft."
                    )
                else:
                    campaign_id = response.get("id")
                    st.session_state.email_draft_id = campaign_id
                    st.session_state.email_status = response.get("status", "draft")
                    if record_sent and campaign_id:
                        ok, response = api_post(
                            f"/outreach/campaigns/{campaign_id}/mark-sent"
                        )
                        if ok:
                            st.session_state.email_status = "sent"
                            st.session_state.outreach_flash = (
                                "Recorded as sent. No e-mail was transmitted by this build."
                            )
                            st.rerun()
                        else:
                            theme.error_note(
                                response.get("error") or response.get("message") or "Could not record the send."
                            )
                    else:
                        st.session_state.outreach_flash = f"Draft #{campaign_id} saved."
                        st.rerun()

        if send:
            recipient = (lead.get("email") or "").strip()
            if not recipient:
                theme.error_note("This prospect has no email address on record.")
            else:
                # Build mailto: URL with encodeURIComponent so the browser
                # opens the user's default email client pre-filled.
                import urllib.parse
                enc_subject = urllib.parse.quote_plus(subject or "")
                enc_body = urllib.parse.quote_plus(body or "")
                recipient = recipient or ""
                mailto_url = f"mailto:{urllib.parse.quote(recipient)}?subject={enc_subject}&body={enc_body}"
                # Record the campaign as sent in the backend first.
                with st.spinner("Recording send..."):
                    ok, response = api_post(
                        "/outreach/send-email",
                        json_data={
                            "lead_id": lead_id,
                            "recipient_email": recipient,
                            "subject": subject,
                            "body": body,
                            "campaign_id": st.session_state.email_draft_id,
                        },
                        timeout=30,
                    )
                if ok and response.get("success", True):
                    # Redirect the browser to the mailto: URL so the user's
                    # own email client handles the send.
                    st.components.v1.html(
                        f'<script>window.location.href="{mailto_url}"</script>',
                        height=0,
                    )
                    theme.success_note(
                        f"Opening your email client for: {recipient}"
                    )
                    st.session_state.email_status = "sent"
                    st.session_state.outreach_flash = (
                        f"Mailto redirect prepared. Your email client is now open."
                    )
                    st.toast("Opening email client...")
                elif response.get("configured"):
                    theme.error_note(f"Delivery failed. {response.get('message')}")
                else:
                    theme.warning_note(
                        f"Not sent. {response.get('message')}", "Delivery is not configured"
                    )


def page_conversations() -> None:
    header(
        "SalesGenie / Conversations",
        "Conversations",
        "Turn a call transcript into a summary, action items and a clear next step.",
        health_ok,
        health_payload,
    )

    leads = st.session_state.leads_cache
    if not leads:
        theme.empty_state(
            "No prospects yet",
            "Add a lead before summarising a conversation.",
        )
        return

    lead = pick_lead(leads, key="conversation_lead", label="Prospect")
    if not lead:
        return
    lead_id = lead["lead_id"]

    left, right = st.columns([1.15, 1], gap="large")

    with left:
        theme.section("New summary", "The backend extracts only what the transcript contains")
        with st.form("conversation_form"):
            interaction_type = st.selectbox(
                "Interaction type",
                ["call", "meeting", "demo", "email", "note"],
                format_func=lambda value: value.capitalize(),
            )
            transcript = st.text_area(
                "Transcript", height=220, placeholder="Paste the call transcript here..."
            )
            notes = st.text_area(
                "Notes", height=90, placeholder="Optional notes or context..."
            )
            submitted = st.form_submit_button(
                "Summarise", type="primary", icon=":material/summarize:", width="stretch"
            )

        if submitted:
            if not transcript.strip() and not notes.strip():
                theme.error_note("Provide a transcript or notes to summarise.")
            else:
                with st.spinner("Summarising the conversation..."):
                    ok, response = api_post(
                        "/conversations/summarize",
                        json_data={
                            "lead_id": lead_id,
                            "transcript": transcript,
                            "notes": notes,
                            "interaction_type": interaction_type,
                        },
                        timeout=60,
                    )
                if ok:
                    st.session_state.conversations_cache[lead_id] = response
                    st.session_state.pop(f"_conversation_history_at_{lead_id}", None)
                    st.session_state.pop(f"_conversation_history_{lead_id}", None)
                    st.toast("Summary saved.")
                    st.rerun()
                else:
                    theme.error_note(response.get("error", "The conversation could not be summarised."))

    history_key = f"_conversation_history_{lead_id}"
    history_stamp = f"_conversation_history_at_{lead_id}"
    if history_key not in st.session_state or not _fresh(history_stamp, 20):
        ok, rows = api_get(f"/leads/{lead_id}/conversations", timeout=10)
        st.session_state[history_key] = rows if ok and isinstance(rows, list) else []
        st.session_state[history_stamp] = time.time()
    history = st.session_state.get(history_key) or []

    with right:
        theme.section("Latest summary", "Stored against the prospect")
        # Prefer the summary generated in this session, then fall back to the
        # newest stored one so a reload still shows the real AI output.
        summary = st.session_state.conversations_cache.get(lead_id)
        if not summary and history:
            summary = history[0]
        if not summary:
            theme.empty_state(
                "No summary yet",
                "Paste a transcript and summarise it to see key points and action items.",
            )
        else:
            st.markdown(
                theme.card("Summary", para(summary.get("summary") or "-")),
                unsafe_allow_html=True,
            )
            key_points = summary.get("key_points") or []
            if key_points:
                st.markdown(
                    theme.card("Key points", bullet_list(key_points)),
                    unsafe_allow_html=True,
                )
            action_items = summary.get("action_items") or []
            if action_items:
                rows = []
                for item in action_items:
                    if isinstance(item, dict):
                        rows.append(
                            {
                                "Action": item.get("action", ""),
                                "Owner": item.get("owner") or "Unassigned",
                                "Due": item.get("due_date") or "No date",
                            }
                        )
                    else:
                        rows.append({"Action": str(item), "Owner": "Unassigned", "Due": "No date"})
                st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
            if summary.get("suggested_follow_up"):
                st.markdown(
                    theme.card(
                        "Suggested follow-up",
                        para(summary["suggested_follow_up"]),
                        "accent",
                    ),
                    unsafe_allow_html=True,
                )

    st.write("")
    status_key, status_stamp = "_crm_status", "_crm_status_at"
    if status_key not in st.session_state or not _fresh(status_stamp, 20):
        ok_status, status = api_get("/crm/status", timeout=8)
        st.session_state[status_key] = status if ok_status and isinstance(status, dict) else {}
        st.session_state[status_stamp] = time.time()
    crm_status = st.session_state.get(status_key) or {}
    live_crm = bool(crm_status.get("live_transport_available"))
    theme.section(
        "CRM sync status",
        "Live transport enabled: records are sent to Salesforce or HubSpot."
        if live_crm
        else "Simulated transport: no Salesforce or HubSpot request is made (SRS D-06)",
    )
    if crm_status:
        failure_rate = crm_status.get("failure_rate", 0) or 0
        cards = [
            theme.kpi(
                "Connectivity",
                str(crm_status.get("connectivity") or "unknown").capitalize(),
                "Live transport available" if live_crm else "Live transport unavailable",
                "success" if live_crm else "warning",
            ),
            theme.kpi("Syncs (24h)", crm_status.get("recent_syncs", 0), "Recorded attempts"),
            theme.kpi(
                "Failures (24h)",
                crm_status.get("recent_failures", 0),
                f"{failure_rate * 100:.1f}% failure rate",
                "accent" if crm_status.get("recent_failures") else "success",
            ),
        ]
        st.markdown(theme.kpi_row(cards), unsafe_allow_html=True)
        providers = crm_status.get("providers") or {}
        if providers:
            st.caption(
                "Providers: "
                + " · ".join(
                    f"{str(name).title()}: {state.replace('_', ' ')}"
                    for name, state in providers.items()
                )
            )
        if crm_status.get("note"):
            st.caption(crm_status["note"])

    sync_left, sync_right = st.columns([1, 1], gap="large")
    operation_labels = {
        "sync_contact": "Contact added / updated",
        "activity_log": "Activity logged",
        "update_stage": "Deal stage moved",
        "upsert": "Upsert contact",
    }
    with sync_left:
        theme.section("Run a sync", "Contact, activity or deal-stage record")
        provider = st.selectbox(
            "CRM provider",
            ["salesforce", "hubspot"],
            format_func=lambda value: value.title(),
            key="crm_provider_select",
        )
        operation = st.selectbox(
            "Workflow",
            list(operation_labels),
            format_func=lambda value: operation_labels[value],
            key="crm_operation_select",
        )
        provider_live = (crm_status.get("providers") or {}).get(provider) == "live"
        if provider_live:
            simulate_sync = st.checkbox(
                "Simulate sync (local audit only)",
                value=False,
                key="crm_simulate_override",
                help="Run the deterministic local simulator instead of calling the live CRM API.",
            )
        else:
            simulate_sync = True
            st.caption("Live credentials are not active for this provider; sync runs in simulated mode.")

        run_sync = st.button(
            "Run simulated sync" if simulate_sync else "Run live sync",
            type="primary",
            icon=":material/sync:",
            width="stretch",
        )
        if run_sync:
            with st.spinner(
                "Recording the simulated CRM sync..."
                if simulate_sync
                else "Sending the record to the CRM..."
            ):
                ok, result = api_post(
                    "/crm/sync",
                    json_data={
                        "provider": provider,
                        "operation": operation,
                        "lead_ids": [lead_id],
                        "simulate": simulate_sync,
                    },
                    timeout=30 if simulate_sync else 60,
                )
            if ok:
                st.session_state["_crm_sync_result"] = result
                st.session_state.pop(status_key, None)
                st.session_state.pop(f"_crm_logs_{lead_id}", None)
                st.toast(
                    "CRM sync complete." if provider_live else "Simulated CRM sync recorded."
                )
                st.rerun()
            else:
                theme.error_note(crm_sync_error(result))
        sync_result = st.session_state.get("_crm_sync_result")
        if sync_result:
            record = (sync_result.get("records") or [{}])[0]
            simulated = sync_result.get("simulated")
            if simulated is None:
                simulated = sync_result.get("mode") == "simulated"
            record_id = record.get("external_record_id")
            st.markdown(
                theme.card(
                    "Last simulated sync" if simulated else "Last live sync",
                    para(sync_result.get("note") or ""),
                    "accent",
                    footer=(
                        f"Provider: {sync_result.get('provider')} · "
                        f"Operation: {sync_result.get('operation')} · "
                        f"Status: {record.get('status', sync_result.get('status'))}"
                        + (f" · Record: {esc(str(record_id))}" if record_id else "")
                    ),
                ),
                unsafe_allow_html=True,
            )

    with sync_right:
        theme.section("Field mapping", "Canonical field → CRM field")
        ok_map, mapping = api_get("/crm/field-mappings", timeout=8)
        if ok_map and isinstance(mapping, dict):
            entity = (
                "deal"
                if operation == "update_stage"
                else "activity"
                if operation == "activity_log"
                else "contact"
            )
            fields = ((mapping.get("mappings") or {}).get(provider) or {}).get(entity) or {}
            if fields:
                st.dataframe(
                    pd.DataFrame(
                        [
                            {"SalesGenie field": key, "CRM field": value}
                            for key, value in fields.items()
                        ]
                    ),
                    width="stretch",
                    hide_index=True,
                )
            else:
                theme.empty_state(
                    "No mapping",
                    "This provider and record combination has no documented mapping.",
                )
            supported = mapping.get("supported_operations") or []
            if supported:
                st.caption("Supported operations: " + ", ".join(supported))
        else:
            theme.empty_state(
                "Field map unavailable",
                "The backend did not return the CRM field map.",
            )

    st.write("")
    theme.section(
        "Recent activity",
        "CRM sync attempts and stored conversation summaries for this prospect",
    )
    logs_key, logs_stamp = f"_crm_logs_{lead_id}", f"_crm_logs_at_{lead_id}"
    if logs_key not in st.session_state or not _fresh(logs_stamp, 20):
        ok_logs, rows = api_get("/crm/sync-logs", timeout=10)
        all_logs = rows if ok_logs and isinstance(rows, list) else []
        st.session_state[logs_key] = [
            row for row in all_logs if str(row.get("lead_id")) == str(lead_id)
        ][:10]
        st.session_state[logs_stamp] = time.time()
    crm_logs = st.session_state.get(logs_key) or []

    feed: list[dict] = []
    for item in history[:10]:
        feed.append(
            {
                "at": item.get("created_at"),
                "kind": "Conversation",
                "title": f"{str(item.get('interaction_type') or 'interaction').capitalize()} summary",
                "detail": item.get("summary") or "",
                "tone": "success",
            }
        )
    for row in crm_logs:
        detail = f"{row.get('entity_type') or 'record'} · {row.get('status') or 'unknown'}"
        if row.get("error_message"):
            detail += f" · {row['error_message']}"
        feed.append(
            {
                "at": row.get("created_at"),
                "kind": "CRM",
                "title": (
                    f"{str(row.get('provider') or '').title()} "
                    f"{str(row.get('operation') or '').replace('_', ' ')}"
                ),
                "detail": detail,
                "tone": "success" if row.get("status") == "success" else "warning",
            }
        )
    feed.sort(key=lambda item: str(item.get("at") or ""), reverse=True)
    if not feed:
        theme.empty_state(
            "No recent activity",
            "Summarise a conversation or run a CRM sync to populate this feed.",
        )
    else:
        for item in feed[:10]:
            st.markdown(
                theme.card(
                    f"{item['kind']} · {when(item['at'])}",
                    f"<strong>{esc(item['title'])}</strong><br>{para(item['detail'])}",
                    item["tone"],
                ),
                unsafe_allow_html=True,
            )

    st.write("")
    theme.section("History", "Previous summaries for this prospect")
    if not history:
        theme.empty_state("No stored conversations", "Summaries are saved against the prospect automatically.")
    else:
        for index, item in enumerate(history[:10]):
            with st.expander(
                f"{when(item.get('created_at'))} · {str(item.get('interaction_type') or 'interaction').capitalize()}"
            ):
                st.write(item.get("summary") or "No summary text.")
                if item.get("key_points"):
                    st.markdown("**Key points**" + bullet_list(item["key_points"]), unsafe_allow_html=True)

    follow_ups = [item for item in load_follow_ups() if str(item.get("lead_id")) == str(lead_id)]
    if follow_ups:
        st.write("")
        theme.section("Follow-ups for this prospect")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Priority": item.get("priority", "").capitalize(),
                        "Action": item.get("action"),
                        "Score": item.get("score"),
                        "Reason": item.get("reason"),
                    }
                    for item in follow_ups
                ]
            ),
            width="stretch",
            hide_index=True,
        )


def page_analytics() -> None:
    header(
        "SalesGenie / Analytics",
        "Sales analytics",
        "The four Module 6 KPIs, a Kanban view of the pipeline and the follow-ups that need attention.",
        health_ok,
        health_payload,
    )

    ok, analytics = load_analytics()
    if not ok:
        theme.empty_state(
            "Analytics unavailable",
            "The backend did not return analytics. Check the connection and try again.",
        )
        return

    total = analytics.get("total_leads", 0)
    qualified = analytics.get("qualified_leads", 0)
    converted = analytics.get("converted_leads", 0)
    average = analytics.get("average_lead_score")
    conversion_defined = analytics.get("conversion_rate_defined", False)

    pipeline_value = analytics.get("pipeline_value")
    pipeline_defined = analytics.get("pipeline_value_defined", False)
    pipeline_pending = analytics.get("pipeline_value_pending", False)

    response_value = analytics.get("average_response_time_days")
    response_defined = analytics.get("average_response_time_defined", False)
    response_pending = analytics.get("average_response_time_pending", False)

    cycle_value = analytics.get("average_sales_cycle_days")
    cycle_defined = analytics.get("average_sales_cycle_defined", False)
    cycle_pending = analytics.get("average_sales_cycle_pending", False)

    cards = [
        theme.kpi("Total prospects", total, "All stored leads"),
        theme.kpi("Qualified", qualified, f"{converted} converted", "success"),
        theme.kpi(
            "Average score",
            f"{average:.0f}" if isinstance(average, (int, float)) else "No data",
            "Latest score per lead",
            "accent" if isinstance(average, (int, float)) else "muted",
        ),
        theme.kpi(
            "Conversion rate",
            f"{analytics.get('conversion_rate', 0):.1f}%" if conversion_defined else "No data",
            "Converted / total leads",
            "accent" if conversion_defined else "muted",
        ),
        theme.kpi(
            "Pipeline value",
            kpi_text(pipeline_value, pipeline_defined, pipeline_pending, money),
            kpi_meta(
                pipeline_defined,
                pipeline_pending,
                "Open leads' annual revenue",
                "No parseable annual revenue",
            ),
            "accent" if pipeline_defined else "muted",
        ),
        theme.kpi(
            "Avg response time",
            kpi_text(response_value, response_defined, response_pending, days),
            kpi_meta(
                response_defined,
                response_pending,
                "Creation to first interaction",
                "No interactions logged",
            ),
            "accent" if response_defined else "muted",
        ),
        theme.kpi(
            "Avg sales cycle",
            kpi_text(cycle_value, cycle_defined, cycle_pending, days),
            kpi_meta(
                cycle_defined,
                cycle_pending,
                "Creation to conversion",
                "No converted leads",
            ),
            "accent" if cycle_defined else "muted",
        ),
    ]
    st.markdown(theme.kpi_row(cards), unsafe_allow_html=True)

    with st.expander("KPI definitions (SRS decision D-10)"):
        st.markdown(
            "\n".join(
                f"- **{label}** — {definition or 'No definition supplied.'}"
                for label, definition in (
                    ("Conversion rate", analytics.get("conversion_rate_definition")),
                    ("Pipeline value", analytics.get("pipeline_value_definition")),
                    (
                        "Average response time",
                        analytics.get("average_response_time_definition"),
                    ),
                    ("Average sales cycle", analytics.get("average_sales_cycle_definition")),
                )
            )
        )

    if total == 0:
        st.write("")
        theme.empty_state(
            "No analytics yet",
            "The dashboard is rendering correctly with an empty dataset. Add or import "
            "leads to populate the pipeline and KPI values.",
        )

    st.write("")
    theme.section("Sales pipeline", "Kanban view by lifecycle stage; scroll sideways if needed")
    leads = st.session_state.leads_cache or []
    by_stage: dict[str, list[dict]] = {stage: [] for stage in STAGE_LABELS}
    for lead in leads:
        stage = str(lead.get("lifecycle_stage") or "")
        if stage in by_stage:
            by_stage[stage].append(lead)

    columns = []
    tones = {"converted": "success", "lost": "error"}
    for stage, label in STAGE_LABELS.items():
        stage_leads = by_stage[stage]
        stage_cards = []
        for lead in stage_leads[:3]:
            meta_bits = [
                str(value)
                for value in (lead.get("industry"), lead.get("annual_revenue"))
                if value
            ]
            stage_cards.append(
                {
                    "title": lead.get("company_name") or "Unnamed prospect",
                    "subtitle": lead.get("contact_name") or "No contact",
                    "meta": " · ".join(meta_bits),
                }
            )
        if len(stage_leads) > 3:
            stage_cards.append(
                {
                    "title": f"+{len(stage_leads) - 3} more",
                    "subtitle": "Open the Leads workspace",
                }
            )
        columns.append(
            {
                "label": label,
                "count": len(stage_leads),
                "tone": tones.get(stage, "accent"),
                "cards": stage_cards,
            }
        )
    st.markdown(theme.kanban_board(columns, empty="No prospects"), unsafe_allow_html=True)

    st.write("")
    left, right = st.columns(2, gap="large")
    with left:
        theme.section("Qualification bands")
        frame = pd.DataFrame(
            {
                "Band": ["Qualified (70+)", "Nurture (45-69)", "Low (<45)"],
                "Leads": [
                    analytics.get("hot_leads", 0),
                    analytics.get("warm_leads", 0),
                    analytics.get("cold_leads", 0),
                ],
            }
        )
        if frame["Leads"].sum():
            st.bar_chart(frame, x="Band", y="Leads", color="#F4B98F", height=260)
        else:
            theme.empty_state("No scores yet", "Score a lead to populate this chart.")

    with right:
        theme.section("Activity, last 14 days", "Leads created per day")
        trend = analytics.get("activity_trend") or []
        if trend:
            st.line_chart(
                pd.DataFrame(trend), x="date", y="activity", color="#E08D57", height=260
            )
        else:
            theme.empty_state("No activity data", "The trend appears once leads exist.")

    st.write("")
    left, right = st.columns(2, gap="large")
    with left:
        theme.section("Leads by industry", "Where the directory is concentrated")
        industries = analytics.get("industry_distribution") or {}
        if isinstance(industries, dict) and industries:
            ordered = sorted(industries.items(), key=lambda item: item[1], reverse=True)
            rows = ordered[:8]
            other = sum(count for _, count in ordered[8:])
            if other:
                rows = rows + [("Other", other)]
            frame = pd.DataFrame(rows, columns=["Industry", "Leads"])
            st.bar_chart(frame, x="Industry", y="Leads", color="#E08D57", height=260)
        else:
            theme.empty_state(
                "No industry data", "The breakdown appears once leads exist."
            )

    with right:
        theme.section("Leads by source", "How prospects entered the pipeline")
        sources = analytics.get("source_distribution") or {}
        if isinstance(sources, dict) and sources:
            ordered = sorted(sources.items(), key=lambda item: item[1], reverse=True)
            frame = pd.DataFrame(ordered, columns=["Source", "Leads"])
            st.bar_chart(frame, x="Source", y="Leads", color="#F4B98F", height=260)
        else:
            theme.empty_state(
                "No source data", "The breakdown appears once leads exist."
            )

    st.write("")
    left, right = st.columns(2, gap="large")
    with left:
        theme.section(
            "Pipeline value by stage",
            "Open stages only; same parsing as the headline KPI",
        )
        value_rows = analytics.get("pipeline_value_by_stage") or []
        if value_rows:
            frame = pd.DataFrame(value_rows)
            frame["stage"] = frame["stage"].map(
                lambda value: STAGE_LABELS.get(value, str(value).title())
            )
            st.bar_chart(frame, x="stage", y="value", color="#398568", height=260)
        else:
            theme.empty_state(
                "No parseable revenue",
                "Add annual-revenue amounts to open leads to populate this chart.",
            )

    with right:
        theme.section("Engagement activity", "Stored campaigns, interactions and tasks")
        engagement = pd.DataFrame(
            {
                "Activity": ["Campaigns", "Sent", "Interactions", "Follow-ups"],
                "Count": [
                    analytics.get("emails_generated", 0),
                    analytics.get("emails_sent", 0),
                    analytics.get("calls_done", 0),
                    analytics.get("follow_up_tasks", 0),
                ],
            }
        )
        if engagement["Count"].sum():
            st.bar_chart(
                engagement, x="Activity", y="Count", color="#B77935", height=260
            )
        else:
            theme.empty_state(
                "No engagement yet",
                "Campaigns, interactions and tasks appear here once logged.",
            )

    # ------------------------------------------------------------------
    # Score profiles: five charts that answer questions the bar charts
    # above cannot - whether score tracks revenue, how spread the scores
    # are inside each stage, the shape of the distribution against the
    # 45/70 cuts, how the pipeline splits by stage, and which leads sit
    # in which fit x intent quadrant.  Each chart degrades to an honest
    # empty state when its inputs are missing; nothing is invented.
    # ------------------------------------------------------------------
    stage_order = list(STAGE_LABELS.values())
    stage_palette = ["#F4B98F", "#EBA77A", "#E08D57", "#B77935", "#398568", "#29263A", "#C45454"]
    priority_palette = {"hot": "#E08D57", "warm": "#B77935", "cold": "#777487"}
    profile = pd.DataFrame(analytics.get("scored_leads") or [])

    def _profile_has(*columns: str) -> bool:
        # An empty list yields a frame with no columns, so ``dropna`` on it
        # would raise; guard on emptiness and column presence first.
        return not profile.empty and all(col in profile.columns for col in columns)

    def _stage_labels(frame: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
        mapped = frame["stage"].map(
            lambda value: STAGE_LABELS.get(str(value), str(value).title())
        )
        frame = frame.assign(stage_label=mapped)
        present = {label for label in frame["stage_label"]}
        return frame, [label for label in stage_order if label in present]

    def _stage_colors(labels: list[str]) -> list[str]:
        return [stage_palette[stage_order.index(label)] for label in labels]

    st.write("")
    left, right = st.columns(2, gap="large")

    with left:
        theme.section(
            "Score vs. revenue",
            "Each dot is a scored lead; log scale so small and large deals both show",
        )
        if _profile_has("score", "revenue", "stage"):
            # NB: not named ``money`` - that is the module-level currency
            # formatter used by the KPI row above, and a local assignment
            # here would shadow it for the whole function.
            scatter_frame = profile.dropna(subset=["score", "revenue", "stage"])
            scatter_frame = scatter_frame[scatter_frame["revenue"] > 0]
            if not scatter_frame.empty:
                scatter_frame, present = _stage_labels(scatter_frame)
                chart = (
                    alt.Chart(scatter_frame)
                    .mark_circle(size=90, opacity=0.85)
                    .encode(
                        x=alt.X(
                            "revenue:Q",
                            title="Annual revenue (log)",
                            scale=alt.Scale(type="log"),
                        ),
                        y=alt.Y(
                            "score:Q",
                            title="Lead score",
                            scale=alt.Scale(domain=[0, 100]),
                        ),
                        color=alt.Color(
                            "stage_label:N",
                            title="Stage",
                            scale=alt.Scale(
                                domain=present, range=_stage_colors(present)
                            ),
                            # 7 stages do not fit one row in a half-width
                            # column; wrap instead of paginating.
                            legend=alt.Legend(orient="bottom", columns=4),
                        ),
                        tooltip=[
                            "company_name:N",
                            "stage_label:N",
                            "score:Q",
                            "revenue:Q",
                        ],
                    )
                    .properties(height=320)
                )
                st.altair_chart(chart, width="stretch")
            else:
                theme.empty_state(
                    "No parseable revenue",
                    "Add annual-revenue amounts to scored leads to plot them here.",
                )
        else:
            theme.empty_state(
                "No scored leads",
                "Score prospects in Lead Intelligence to compare score with deal size.",
            )

    with right:
        theme.section(
            "Score spread by stage",
            "Median, quartiles and range - how consistent scoring is per stage",
        )
        if _profile_has("score", "stage"):
            spread, present = _stage_labels(profile.dropna(subset=["score", "stage"]))
            if not spread.empty:
                chart = (
                    alt.Chart(spread)
                    .mark_boxplot()
                    .encode(
                        x=alt.X("stage_label:N", title=None, sort=present),
                        y=alt.Y(
                            "score:Q",
                            title="Lead score",
                            scale=alt.Scale(domain=[0, 100]),
                        ),
                        color=alt.Color(
                            "stage_label:N",
                            title=None,
                            scale=alt.Scale(
                                domain=present, range=_stage_colors(present)
                            ),
                            legend=None,
                        ),
                    )
                    .properties(height=320)
                )
                st.altair_chart(chart, width="stretch")
            else:
                theme.empty_state(
                    "No scored leads",
                    "Score prospects to see how scores spread across stages.",
                )
        else:
            theme.empty_state(
                "No scored leads",
                "Score prospects to see how scores spread across stages.",
            )

    st.write("")
    left, right = st.columns(2, gap="large")

    with left:
        theme.section(
            "Score distribution",
            "10-point bins; dashed rules mark the 45 and 70 thresholds",
        )
        if _profile_has("score"):
            scores = profile.dropna(subset=["score"])
            if not scores.empty:
                bars = (
                    alt.Chart(scores)
                    .mark_bar(color="#E08D57", opacity=0.85)
                    .encode(
                        x=alt.X(
                            "score:Q",
                            bin=alt.Bin(step=10, anchor=0),
                            title="Lead score",
                        ),
                        y=alt.Y("count():Q", title="Leads"),
                        tooltip=[alt.Tooltip("count():Q", title="Leads")],
                    )
                )
                cuts = (
                    alt.Chart(pd.DataFrame({"cut": [45, 70]}))
                    .mark_rule(color="#29263A", strokeDash=[5, 4], strokeWidth=1.5)
                    .encode(x="cut:Q")
                )
                chart = (bars + cuts).properties(height=320)
                st.altair_chart(chart, width="stretch")
            else:
                theme.empty_state(
                    "No scored leads",
                    "Score prospects to see where the pipeline sits against the cuts.",
                )
        else:
            theme.empty_state(
                "No scored leads",
                "Score prospects to see where the pipeline sits against the cuts.",
            )

    with right:
        theme.section(
            "Pipeline composition",
            "Share of leads per lifecycle stage",
        )
        pipeline_rows = analytics.get("pipeline_distribution") or []
        share = pd.DataFrame(pipeline_rows)
        if not share.empty and "count" in share.columns and share["count"].sum() > 0:
            share = share[share["count"] > 0]
            share, present = _stage_labels(share)
            chart = (
                alt.Chart(share)
                .mark_arc(innerRadius=50, outerRadius=90)
                .encode(
                    theta=alt.Theta("count:Q", title="Leads"),
                    color=alt.Color(
                        "stage_label:N",
                        title="Stage",
                        scale=alt.Scale(domain=present, range=_stage_colors(present)),
                        legend=alt.Legend(orient="bottom", columns=4),
                    ),
                    tooltip=["stage_label:N", "count:Q"],
                )
                .properties(height=320)
            )
            st.altair_chart(chart, width="stretch")
        else:
            theme.empty_state(
                "No leads yet",
                "The composition appears once leads exist in the pipeline.",
            )

    st.write("")
    theme.section(
        "Fit x intent matrix",
        "Each dot is a scored lead; dashed lines mark the 70 threshold on both axes",
    )
    if _profile_has("fit", "intent"):
        matrix = profile.dropna(subset=["fit", "intent"]).copy()
        known = {"hot": "Hot", "warm": "Warm", "cold": "Cold"}
        matrix["priority_label"] = matrix["priority"].map(
            lambda value: known.get(str(value).lower(), "Unknown")
        )
        if not matrix.empty:
            points = (
                alt.Chart(matrix)
                .mark_circle(size=90, opacity=0.85)
                .encode(
                    x=alt.X(
                        "fit:Q",
                        title="Fit score",
                        scale=alt.Scale(domain=[0, 100]),
                    ),
                    y=alt.Y(
                        "intent:Q",
                        title="Intent score",
                        scale=alt.Scale(domain=[0, 100]),
                    ),
                    color=alt.Color(
                        "priority_label:N",
                        title="Priority",
                        scale=alt.Scale(
                            domain=["Hot", "Warm", "Cold"],
                            range=[
                                priority_palette["hot"],
                                priority_palette["warm"],
                                priority_palette["cold"],
                            ],
                        ),
                        legend=alt.Legend(orient="bottom"),
                    ),
                    tooltip=[
                        "company_name:N",
                        "fit:Q",
                        "intent:Q",
                        "score:Q",
                        "priority_label:N",
                    ],
                )
            )
            threshold = alt.Chart(pd.DataFrame({"cut": [70]}))
            vline = (
                threshold.mark_rule(color="#777487", strokeDash=[5, 4], strokeWidth=1.5)
                .encode(x="cut:Q")
            )
            hline = (
                threshold.mark_rule(color="#777487", strokeDash=[5, 4], strokeWidth=1.5)
                .encode(y="cut:Q")
            )
            chart = (points + vline + hline).properties(height=380)
            st.altair_chart(chart, width="stretch")
        else:
            theme.empty_state(
                "No dimension scores",
                "Score prospects to place them on the fit and intent axes.",
            )
    else:
        theme.empty_state(
            "No dimension scores",
            "Score prospects to place them on the fit and intent axes.",
        )

    st.write("")
    theme.section("Follow-ups", "Derived from stored scores; read-only by design")
    follow_ups = load_follow_ups()
    if follow_ups:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Company": item.get("company_name"),
                        "Priority": item.get("priority", "").capitalize(),
                        "Score": item.get("score"),
                        "Recommended action": item.get("action"),
                        "Reason": item.get("reason"),
                    }
                    for item in follow_ups
                ]
            ),
            width="stretch",
            hide_index=True,
        )
    else:
        theme.empty_state("Nothing pending", "Follow-ups appear when a stored score recommends an action.")

    st.write("")
    theme.section("Narrative insights", "Observations over the supplied aggregates only")
    if st.button("Generate insights", icon=":material/insights:"):
        with st.spinner("Reading the aggregates..."):
            ok, response = api_post("/analytics/insights", json_data={}, timeout=40)
        if ok:
            st.session_state["_analytics_insights"] = response
        else:
            theme.error_note(response.get("error", "Insights could not be generated."))

    insights = st.session_state.get("_analytics_insights")
    if insights:
        for item in insights.get("insights") or []:
            st.markdown(
                theme.card(
                    item.get("title") or "Observation",
                    para(item.get("observation") or ""),
                    "neutral",
                    footer=f"Evidence: {esc(item.get('evidence') or '-')}",
                ),
                unsafe_allow_html=True,
            )
        if insights.get("caveat"):
            st.caption(insights["caveat"])


PAGES = {
    "overview": page_overview,
    "leads": page_leads,
    "intelligence": page_intelligence,
    "outreach": page_outreach,
    "conversations": page_conversations,
    "analytics": page_analytics,
}

# Narrow screens hide the sidebar and Streamlit's collapsed-sidebar control has
# no visible hit area at phone widths.  This selector is the mobile navigation;
# CSS hides it again from 769px upwards, where Streamlit keeps the sidebar open.
_MOBILE_KEYS = [key for key, _label, _icon in NAV]
_MOBILE_LABELS = {key: label for key, label, _icon in NAV}
# Keep the selector in step only when the page changed elsewhere (a sidebar
# click on desktop).  Comparing against the widget's own value would undo the
# user's selection on the rerun it triggers.
if st.session_state.get("_nav_synced") != st.session_state.nav:
    st.session_state["_nav_synced"] = st.session_state.nav
    st.session_state.mobile_page = st.session_state.nav
with st.container(key="mobile_nav"):
    _mobile_choice = st.selectbox(
        "Page",
        _MOBILE_KEYS,
        format_func=lambda key: _MOBILE_LABELS[key],
        label_visibility="collapsed",
        key="mobile_page",
    )
    with st.expander("Account & actions", expanded=False):
        if user:
            st.caption(
                f"Signed in as {user.get('full_name') or user.get('email')} ({user.get('role', '')})"
            )
        if st.button("Refresh data", key="mobile_refresh", icon=":material/refresh:", width="stretch"):
            load_leads(force=True)
            load_health(force=True)
            load_analytics(force=True)
            load_follow_ups(force=True)
            st.session_state["_leads_at"] = time.time()
            st.toast("Data refreshed.")
            st.rerun()
        if st.button("Sign out", key="mobile_signout", icon=":material/logout:", width="stretch"):
            api_compat.clear_token()
            st.session_state.auth_token = None
            st.session_state.signed_out = True
            st.session_state.pop("user", None)
            _reset_session_caches()
            st.rerun()
if _mobile_choice != st.session_state.nav:
    st.session_state.nav = _mobile_choice
    st.rerun()

PAGES.get(st.session_state.nav, page_overview)()

st.markdown('<div class="sg-divider"></div>', unsafe_allow_html=True)
st.markdown(
    '<div style="display:flex;justify-content:space-between;gap:1rem;flex-wrap:wrap;'
    'color:#777487;font-size:0.76rem;padding-bottom:1rem;">'
    "<span>SalesGenie AI · Sales intelligence platform</span>"
    "<span>Streamlit · FastAPI · PostgreSQL</span></div>",
    unsafe_allow_html=True,
)
