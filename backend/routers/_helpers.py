"""Shared router helpers, including object-level lead authorisation (BAC-03)."""
from __future__ import annotations

from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.db import Lead, OutreachCampaign, SalesInteraction
from backend.deps import READ_ALL_ROLES, Principal
from backend.errors import ApiError


def can_access_lead(principal: Principal, lead: Lead) -> bool:
    """Does ``principal`` have object-level access to ``lead``?

    This is the SEC-01 control: ``leads.owner_id`` is written on create but was
    never enforced, so any authenticated ``rep`` could read, edit, re-score or
    CRM-sync any other rep's leads by changing the id in the URL.

    Rules:

    * ``admin``, ``manager``, ``viewer`` - see :data:`READ_ALL_ROLES`.
    * ``rep`` - its own leads, plus **unowned** leads.  Leads created before an
      owner existed (or whose owner was deleted, ``ON DELETE SET NULL``) belong
      to no one, so they stay in the shared pool rather than becoming invisible
      to everyone but an admin.
    """
    if principal.role in READ_ALL_ROLES:
        return True
    return lead.owner_id is None or lead.owner_id == principal.id


def get_lead_or_404(db: Session, lead_id: int, principal: Principal) -> Lead:
    """Load a lead, or raise 404 when it does not exist **or is not visible**.

    ``principal`` is required on purpose: making it optional would let a future
    call site forget the check and silently reintroduce SEC-01.  A cross-owner
    read answers **404, not 403**, so a rep cannot use the response to
    enumerate ids that exist but belong to someone else.
    """
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise ApiError(404, "lead_not_found", f"Lead {lead_id} was not found.")
    if not can_access_lead(principal, lead):
        raise ApiError(404, "lead_not_found", f"Lead {lead_id} was not found.")
    return lead


def lead_visibility_filter(principal: Principal):
    """SQL predicate restricting a query to the leads ``principal`` may see.

    Returns ``None`` for roles in :data:`READ_ALL_ROLES` (no restriction).
    It mirrors :func:`can_access_lead` exactly, so a list response and a detail
    read can never disagree about what exists - which is what made the original
    ``GET /api/v1/leads?page_size=500`` a bulk-exfiltration path (BAC-03 test
    16) even though individual ids were meant to be protected.
    """
    if principal.role in READ_ALL_ROLES:
        return None
    return or_(Lead.owner_id.is_(None), Lead.owner_id == principal.id)


def require_lead_visible(
    db: Session, principal: Principal, lead_id: int | None, code: str, label: str
) -> None:
    """Raise 404 unless the lead behind a sub-resource is visible to the caller.

    A sub-resource id (interaction, campaign, sync log) is a second-order way to
    reach someone else's lead, so it is checked through the same rule as the
    lead itself.  When the owning lead has been deleted (``ON DELETE SET NULL``)
    only the roles in :data:`READ_ALL_ROLES` may still see the orphan.
    """
    if lead_id is None:
        visible = principal.role in READ_ALL_ROLES
    else:
        lead = db.get(Lead, lead_id)
        visible = lead is not None and can_access_lead(principal, lead)
    if not visible:
        raise ApiError(404, code, f"{label} was not found.")


def get_interaction_or_404(
    db: Session, interaction_id: int, principal: Principal
) -> SalesInteraction:
    """Load a conversation/interaction after checking its owning lead (SEC-02)."""
    row = db.get(SalesInteraction, interaction_id)
    if row is None:
        raise ApiError(
            404, "interaction_not_found", f"Interaction {interaction_id} was not found."
        )
    require_lead_visible(
        db, principal, row.lead_id, "interaction_not_found", f"Interaction {interaction_id}"
    )
    return row


def get_campaign_or_404(
    db: Session, campaign_id: int, principal: Principal
) -> OutreachCampaign:
    """Load an outreach campaign after checking its owning lead (SEC-02)."""
    row = db.get(OutreachCampaign, campaign_id)
    if row is None:
        raise ApiError(404, "campaign_not_found", f"Campaign {campaign_id} was not found.")
    require_lead_visible(
        db, principal, row.lead_id, "campaign_not_found", f"Campaign {campaign_id}"
    )
    return row
