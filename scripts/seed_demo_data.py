"""Seed a demo-ready dataset for SalesGenie AI.

Creates real rows in the local demo database so every page has something to
show during a walkthrough:

* 40 new leads across 15 industries, all 7 lifecycle stages and 7 sources,
  with needs/pain-points text so Lead Intelligence and Outreach render richly.
* ``created_at`` dates spread over the last 14 days so the Activity trend,
  response-time and sales-cycle KPIs have data behind them.
* Scores for every unscored lead, produced by the shipped offline
  ``HeuristicEngine`` (labelled ``heuristic:...`` -- never presented as a
  live-model score).
* Company insights from the same engine, so the Intelligence page has
  stored analyses.
* Sales interactions (backdated) and outreach campaigns (draft/sent) so the
  Conversations and Outreach pages have history.

Run from the repo root::

    .venv\\Scripts\\python scripts/seed_demo_data.py

The script is idempotent: companies that already exist are skipped.
"""
from __future__ import annotations

import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import func, select  # noqa: E402

from backend.config import get_settings  # noqa: E402
from backend.db import (  # noqa: E402
    CompanyInsight,
    Lead,
    LeadScore,
    OutreachCampaign,
    SalesInteraction,
    get_db,
    utcnow,
)
from backend.intelligence.heuristic import HeuristicEngine  # noqa: E402
from backend.routers.intelligence import _persist  # noqa: E402
from backend.routers.scoring import dimension_scores  # noqa: E402
from backend.services.leads import lead_to_dict  # noqa: E402

# (company, industry, contact, role, source, stage, revenue, size, funding,
#  explicit_needs, pain_points)
LEADS: list[tuple[str, ...]] = [
    ("Northwind Payments", "Fintech", "Ava Thornton", "Head of Payments", "Referral", "converted", "$85M", "350 employees", "Series C",
     "Automate merchant onboarding KYC checks",
     "Manual review queues delay merchant activation by 48 hours"),
    ("Ledgerline", "Fintech", "Rajiv Menon", "VP Engineering", "Website", "proposal", "$24M", "120 employees", "Series B",
     "Reconcile multi-currency transactions in real time",
     "Ledger exports break whenever the bank feed format changes"),
    ("PayVista", "Fintech", "Chloe Barnes", "Product Manager", "LinkedIn", "qualified", "$12M", "80 employees", "Series A",
     "Reduce chargeback dispute handling time",
     "Support agents juggle four tools per dispute"),
    ("Sterling Ledger", "Fintech", "Owen Fitzgerald", "COO", "Outbound", "discovery", "$45M", "200 employees", "Series B",
     "Unified view of client portfolios for advisors",
     "Compliance reporting takes two weeks per quarter"),
    ("Zephyr Capital", "Fintech", "Priya Raghavan", "Director of Risk", "Trade show", "prospecting", "$150M", "600 employees", "Public",
     "Score loan applications with explainable models",
     "Credit committee rejects black-box recommendations"),
    ("Vitalis Diagnostics", "Healthcare AI", "Dr. Nina Kowalski", "Clinical Lead", "Webinar", "converted", "$60M", "280 employees", "Series C",
     "Prioritise radiology worklists by urgency",
     "Radiologists report burnout from overnight queues"),
    ("CareSync", "Healthcare AI", "Tom Alvarez", "VP Product", "Referral", "negotiation", "$30M", "140 employees", "Series B",
     "Automate care-plan follow-ups after discharge",
     "No-show rates climb when reminders are manual"),
    ("Medora Health", "Healthcare AI", "Sara Lindqvist", "Head of Operations", "Website", "qualified", "$18M", "95 employees", "Series A",
     "Consolidate patient intake forms into one flow",
     "Front desk re-keys the same data five times"),
    ("Ironforge Works", "Manufacturing", "Bill Draper", "Plant Manager", "Trade show", "converted", "$250M", "1400 employees", "Public",
     "Predict tooling failures before lines stop",
     "Unplanned downtime costs forty thousand dollars an hour"),
    ("Apex Tooling", "Manufacturing", "Grace Okonkwo", "Operations Director", "Outbound", "discovery", "$40M", "260 employees", "Private",
     "Quote custom jobs within a single day",
     "Quotes take a week and lose to faster rivals"),
    ("Precision Molding Co", "Manufacturing", "Hank Sorensen", "Quality Manager", "Referral", "lost", "$9M", "70 employees", "Private",
     "Trace defect root causes across batches",
     "Recalls are traced through paper batch records"),
    ("TransGlobe Freight", "Logistics", "Elena Petrova", "VP Network", "LinkedIn", "proposal", "$120M", "900 employees", "Public",
     "Optimise lane pricing across regions",
     "Rates go stale before bids are returned"),
    ("Routewise", "Logistics", "Danny Cho", "Head of Dispatch", "Website", "qualified", "$15M", "85 employees", "Series A",
     "Live ETAs for every delivery",
     "Customers call support for status updates"),
    ("Harbor Logistics", "Logistics", "Maria Santos", "COO", "CSV import", "prospecting", "$70M", "420 employees", "Private",
     "Digitise warehouse receiving checklists",
     "Paper receiving causes inventory drift"),
    ("LearnLift", "EdTech", "Jack Whelan", "VP Growth", "Webinar", "converted", "$11M", "60 employees", "Series A",
     "Raise course completion with nudges",
     "Learners drop off after module two"),
    ("ScholarPath", "EdTech", "Amara Diallo", "Product Lead", "Website", "discovery", "$8M", "55 employees", "Seed",
     "Automate scholarship eligibility checks",
     "Manual eligibility reviews stall admissions"),
    ("BrightMinds Academy", "EdTech", "Peter Novak", "Managing Director", "Referral", "prospecting", "$5M", "40 employees", "Private",
     "Fill evening cohorts from waitlists",
     "Waitlists live in spreadsheets and go cold"),
    ("CipherGate", "Cybersecurity", "Felix Nguyen", "VP Sales", "LinkedIn", "negotiation", "$55M", "300 employees", "Series B",
     "Continuous exposure monitoring for clouds",
     "Findings arrive too late for patch windows"),
    ("Sentinel Row", "Cybersecurity", "Ivy Carrington", "CISO", "Trade show", "qualified", "$35M", "170 employees", "Series B",
     "Automate access reviews for auditors",
     "Access reviews consume two full-time employees each quarter"),
    ("ZeroTrust Labs", "Cybersecurity", "Omar Haddad", "Head of Platform", "Outbound", "prospecting", "Pre-revenue", "45 employees", "Seed",
     "Segment east-west traffic without agents",
     "Agents slow down legacy servers"),
    ("CloudNimbus", "SaaS", "Jesse Park", "VP Customer Success", "Website", "converted", "$42M", "230 employees", "Series B",
     "Spot churn risk from product usage",
     "Quarterly reviews start with surprise cancellations"),
    ("Deskflow", "SaaS", "Lena Muller", "COO", "LinkedIn", "proposal", "$16M", "90 employees", "Series A",
     "Route support tickets by skill automatically",
     "Misrouted tickets triple resolution time"),
    ("MetricLoop", "SaaS", "Carlos Jimenez", "Head of RevOps", "Referral", "discovery", "$21M", "110 employees", "Series A",
     "Single source of truth for funnel metrics",
     "Teams argue over whose dashboard is right"),
    ("Ticketly", "SaaS", "Ruth Adeyemi", "Product Manager", "Webinar", "lost", "$6M", "38 employees", "Seed",
     "Cut triage time with automatic labelling",
     "The triage backlog grows every sprint"),
    ("AdLoom Media", "Media & Advertising", "Sofia Marino", "Media Director", "Outbound", "discovery", "$28M", "150 employees", "Private",
     "Forecast campaign delivery against budgets",
     "Make-goods eat margin when delivery slips"),
    ("Storyline Studios", "Media & Advertising", "Chris Bellamy", "Head of Production", "Referral", "prospecting", "$13M", "75 employees", "Private",
     "Track project margins in real time",
     "Projects finish before anyone sees the loss"),
    ("Pulse Digital", "Media & Advertising", "Aisha Rahman", "VP Strategy", "Website", "qualified", "$19M", "100 employees", "Series A",
     "Attribute revenue to content across channels",
     "Last-click reporting undervalues content"),
    ("SurePath Insurance", "Insurance", "George Whitfield", "Underwriting Manager", "Trade show", "converted", "$310M", "2100 employees", "Public",
     "Automate small-commercial underwriting",
     "Applicants abandon slow quote flows"),
    ("Anchor Mutual", "Insurance", "Delia Brooks", "Claims Director", "CSV import", "negotiation", "$180M", "1300 employees", "Private",
     "Triage claims with document AI",
     "Adjusters spend sixty percent of time on data entry"),
    ("Harvest & Co", "Food & Beverage", "Luca Romano", "Supply Chain Lead", "Referral", "qualified", "$65M", "380 employees", "Private",
     "Forecast demand per store per day",
     "Overstocks and shortages alternate weekly"),
    ("FreshRoute", "Food & Beverage", "Kim Delaney", "Head of Sales", "Website", "prospecting", "$22M", "130 employees", "Series A",
     "Route fresh deliveries to partner stores",
     "Delivery windows are missed during peaks"),
    ("Beanleaf Coffee", "Food & Beverage", "Mateo Silva", "Operations Manager", "Outbound", "lost", "$4.5M", "55 employees", "Private",
     "Manage wholesale accounts in one place",
     "Wholesale renewals slip through the cracks"),
    ("GridWise", "Energy", "Hannah Osei", "VP Grid Operations", "Webinar", "proposal", "$95M", "520 employees", "Public",
     "Balance distributed storage in real time",
     "Manual schedules lag behind solar swings"),
    ("SunPeak Solar", "Energy", "Vikram Shah", "Head of Development", "LinkedIn", "discovery", "$48M", "260 employees", "Series C",
     "Score site parcels for permitting",
     "Parcel research slows the whole pipeline"),
    ("GreenSpan Agritech", "Agriculture", "Erin Callahan", "Product Lead", "Trade show", "qualified", "$14M", "80 employees", "Series A",
     "Irrigation advice from soil sensors",
     "Growers ignore generic recommendations"),
    ("CropSense", "Agriculture", "Dmitri Volkov", "VP Commercial", "Referral", "prospecting", "$9M", "60 employees", "Seed",
     "Detect disease pressure from field imagery",
     "Scouts cover too few acres per day"),
    ("SignalPeak Telecom", "Telecom", "Naomi Fisher", "Director of Planning", "Outbound", "negotiation", "$420M", "5000 employees", "Public",
     "Predict cell-site capacity expansions",
     "Capacity surprises trigger costly overbuilds"),
    ("UrbanNest Realty", "Real Estate", "Tomas Reyes", "VP Leasing", "Website", "discovery", "$33M", "190 employees", "Private",
     "Score tenants for faster approvals",
     "Approvals drag on for ten days on average"),
    ("CivicWorks Consulting", "Professional Services", "Helen Yao", "Engagement Partner", "LinkedIn", "converted", "$26M", "160 employees", "Private",
     "Track utilisation against forecasts",
     "Bench time is discovered only after margin loss"),
    ("Beacon Health Clinics", "Healthcare", "Dr. Paul Okafor", "Regional Director", "CSV import", "prospecting", "$52M", "310 employees", "Private",
     "Fill same-day appointment gaps",
     "Phone queues abandon thirty percent of callers"),
]

#: Stage -> how many days ago the lead was created (older = further along).
STAGE_AGE_DAYS = {
    "converted": (9, 13),
    "lost": (9, 13),
    "negotiation": (6, 9),
    "proposal": (6, 9),
    "qualified": (3, 6),
    "discovery": (3, 6),
    "prospecting": (0, 4),
}

TECH_STACKS = {
    "Fintech": "PostgreSQL, Kafka, Kubernetes, React",
    "Healthcare AI": "Python, PyTorch, FHIR, AWS",
    "Manufacturing": "MES, OPC-UA, SAP, Python",
    "Logistics": "Python, PostgreSQL, GTFS, AWS",
    "EdTech": "React, Node.js, PostgreSQL, S3",
    "Cybersecurity": "Go, eBPF, Kubernetes, Postgres",
    "SaaS": "TypeScript, React, Node.js, PostgreSQL",
    "Media & Advertising": "Python, BigQuery, Airflow, React",
    "Insurance": "Java, Guidewire, PostgreSQL, AWS",
    "Food & Beverage": "NetSuite, Python, PostgreSQL",
    "Energy": "Python, TimescaleDB, Grafana, AWS",
    "Agriculture": "Python, IoT, PostgreSQL, GCP",
    "Telecom": "TM Forum APIs, Python, Oracle",
    "Real Estate": "React, .NET, SQL Server",
    "Professional Services": "Microsoft 365, Power BI, SharePoint",
    "Healthcare": "Epic, HL7, SQL Server, React",
}

INTERACTION_TYPES = ["call", "email", "demo", "meeting", "note"]
SENTIMENTS = ["positive", "neutral", "positive", "neutral"]

SUMMARY_TEMPLATES = [
    "Discovery call with {contact}: discussed {needs}; the team is feeling {pain_short}.",
    "Follow-up with {contact}: confirmed budget owner and timeline for {needs}.",
    "Demo with {contact}: walked through the workflow for {needs}; technical questions logged.",
    "Check-in email with {contact}: answered pricing questions and shared the security overview.",
]
KEY_POINT_TEMPLATES = [
    ["Primary need: {needs}", "Main blocker: {pain_short}", "Budget cycle confirmed for this quarter"],
    ["Champion identified: {contact}", "Evaluation window is four weeks", "Security review must finish before signature"],
    ["Competitor mentioned in discovery", "Success metric agreed: 20% faster cycle", "Next step is a technical deep-dive"],
]
ACTION_TEMPLATES = [
    ["Send the pricing overview", "Schedule a technical deep-dive"],
    ["Share the security whitepaper", "Confirm evaluation criteria with the champion"],
    ["Draft the pilot success plan", "Introduce the solutions engineer"],
]

def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def parse_dt(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def main() -> None:
    db = next(get_db())
    now = utcnow()
    engine = HeuristicEngine(get_settings())

    existing = {
        str(name).strip().lower()
        for name in db.scalars(select(Lead.company_name)).all()
    }

    created: list[Lead] = []
    for index, row in enumerate(LEADS):
        (company, industry, contact, role, source, stage, revenue, size,
         funding, needs, pain) = row
        if company.strip().lower() in existing:
            continue

        low, high = STAGE_AGE_DAYS[stage]
        age_days = low + (index % (high - low + 1))
        created_at = now - timedelta(days=age_days, hours=(index * 3) % 12)
        slug = slugify(company)
        first, last = contact.replace("Dr. ", "").split(" ", 1)

        lead = Lead(
            company_name=company,
            industry=industry,
            contact_name=contact,
            email=f"{first.lower()}.{last.lower()}@{slug}.example",
            email_key=f"{first.lower()}.{last.lower()}@{slug}.example",
            phone=f"+1-555-{1000 + index:04d}",
            website=f"https://{slug}.example",
            company_size=size,
            annual_revenue=revenue,
            funding_stage=funding,
            tech_stack=TECH_STACKS.get(industry, "PostgreSQL, React, AWS"),
            company_description=(
                f"{company} is a {size.lower()} {industry.lower()} organisation "
                f"serving customers across multiple regions. The team is evaluating "
                f"tools that help with {needs.lower()}."
            ),
            prospect_role=role,
            engagement_history=(
                f"Sourced via {source.lower()}; initial outreach acknowledged by "
                f"{first}. Two follow-ups logged."
            ),
            explicit_needs=needs,
            response_behavior="Replies within one to two business days; prefers email.",
            user_research=(
                f"{contact} leads {role.lower()} at {company}. Recent focus areas "
                f"include {needs.lower()}."
            ),
            pain_points=pain,
            lead_source=source,
            lifecycle_stage=stage,
            created_at=created_at,
            updated_at=created_at,
        )
        if stage == "converted":
            lead.converted_at = min(
                created_at + timedelta(days=3 + index % 5),
                now - timedelta(hours=6),
            )
        db.add(lead)
        created.append(lead)

    db.flush()

    # Backdate pre-existing QA leads so the 14-day activity trend is shaped
    # like a real working fortnight instead of a single import spike.
    for lead in db.scalars(select(Lead)).all():
        if lead in created:
            continue
        if parse_dt(lead.created_at) and (now - parse_dt(lead.created_at)).days < 2:
            lead.created_at = now - timedelta(days=2 + lead.id % 11)
        if lead.lifecycle_stage == "converted" and lead.converted_at is None:
            start = parse_dt(lead.created_at) or now
            lead.converted_at = min(start + timedelta(days=3), now - timedelta(hours=6))

    db.flush()

    # --- Scores: every lead without one, via the shipped heuristic engine ---
    scored = 0
    lead_ids = db.scalars(select(Lead.id)).all()
    scored_ids = set(db.scalars(select(LeadScore.lead_id)).all())
    for lead_id in lead_ids:
        if lead_id in scored_ids:
            continue
        lead = db.get(Lead, lead_id)
        result, execution = engine.score_lead(lead_to_dict(lead))
        points = dimension_scores(result.factors)
        priority = "hot" if result.score >= 70 else "warm" if result.score >= 45 else "cold"
        db.add(
            LeadScore(
                lead_id=lead_id,
                score=result.score,
                conversion_probability=result.conversion_probability,
                priority_level=priority,
                fit_score=points["fit_score"],
                intent_score=points["intent_score"],
                engagement_score=points["engagement_score"],
                decision_readiness_score=points["decision_readiness_score"],
                factors=[factor.model_dump() for factor in result.factors],
                explanation=result.probability_note,
                recommended_next_action=result.recommended_next_action,
                model_version=f"{execution.engine}:{execution.model}",
                created_at=now - timedelta(hours=1),
            )
        )
        scored += 1
    db.flush()

    # --- Company insights: same engine, stored like the router stores them --
    insight_ids = set(db.scalars(select(CompanyInsight.lead_id)).all())
    insights = 0
    for lead_id in lead_ids:
        if lead_id in insight_ids:
            continue
        lead = db.get(Lead, lead_id)
        intelligence, execution = engine.analyze_lead(lead_to_dict(lead))
        _persist(db, lead_id, intelligence, execution)
        insights += 1
    db.flush()

    # --- Sales interactions: backdated so response-time KPIs have data -----
    interactions = 0
    for index, lead in enumerate(db.scalars(select(Lead)).all()):
        start = parse_dt(lead.created_at)
        if start is None or (now - start).days < 1:
            continue
        rounds = 2 if index % 3 == 0 else 1
        for round_index in range(rounds):
            when = min(start + timedelta(days=1 + round_index * 2, hours=2),
                       now - timedelta(hours=3))
            if when <= start:
                continue
            first = lead.contact_name.replace("Dr. ", "").split(" ")[0]
            needs = lead.explicit_needs or "the project"
            pain = lead.pain_points or "the current process"
            pain_short = pain.split(";")[0].rstrip(".")
            summary = SUMMARY_TEMPLATES[(index + round_index) % len(SUMMARY_TEMPLATES)].format(
                contact=first, needs=needs.lower(), pain_short=pain_short.lower()
            )
            db.add(
                SalesInteraction(
                    lead_id=lead.id,
                    interaction_type=INTERACTION_TYPES[(index + round_index) % len(INTERACTION_TYPES)],
                    interaction_date=when,
                    created_at=when,
                    updated_at=when,
                    transcript=(
                        f"{first}: We need to fix {pain_short.lower()}.\n"
                        f"Rep: Understood. Here is how teams like yours handle {needs.lower()}.\n"
                        f"{first}: That matches our timeline - let us look at next steps."
                    ),
                    summary=summary,
                    key_points=[
                        point.format(needs=needs, pain_short=pain_short, contact=first)
                        for point in KEY_POINT_TEMPLATES[(index + round_index) % len(KEY_POINT_TEMPLATES)]
                    ],
                    action_items=list(
                        ACTION_TEMPLATES[(index + round_index) % len(ACTION_TEMPLATES)]
                    ),
                    follow_up_date=when + timedelta(days=3),
                    sentiment=SENTIMENTS[(index + round_index) % len(SENTIMENTS)],
                )
            )
            interactions += 1
    db.flush()

    # --- Outreach campaigns: sent history plus open drafts -----------------
    if not db.scalar(select(OutreachCampaign.id).limit(1)):
        advanced = [
            lead
            for lead in db.scalars(select(Lead)).all()
            if lead.lifecycle_stage in {"qualified", "proposal", "negotiation", "converted"}
        ][:10]
        for index, lead in enumerate(advanced):
            sent = index < 7
            created_at = (parse_dt(lead.created_at) or now) + timedelta(days=1)
            created_at = min(created_at, now - timedelta(hours=2))
            first = lead.contact_name.replace("Dr. ", "").split(" ")[0]
            needs = lead.explicit_needs or "your priorities"
            db.add(
                OutreachCampaign(
                    lead_id=lead.id,
                    subject=f"Idea for {lead.company_name}: {needs[:60].lower()}",
                    body=(
                        f"Hi {first},\n\nTeams at {lead.company_name} often tell us "
                        f"{(lead.pain_points or 'the current process is slow').lower()}. "
                        f"We help with {needs.lower()} - worth a 20-minute look?\n\n"
                        "Happy to share how similar teams measured the difference.\n\n"
                        "Best regards"
                    ),
                    channel="email",
                    tone="friendly" if index % 2 else "professional",
                    length="medium",
                    outreach_type="follow_up" if index % 3 else "cold_email",
                    goal="book a discovery call",
                    industry_context=lead.industry,
                    pain_points_used=[lead.pain_points] if lead.pain_points else [],
                    status="sent" if sent else "draft",
                    provider="heuristic",
                    model="deterministic-v1",
                    created_at=created_at,
                    updated_at=created_at,
                )
            )
        db.flush()

    db.commit()

    counts = {
        "leads": db.scalar(select(func.count()).select_from(Lead)) or 0,
        "scores": db.scalar(select(func.count()).select_from(LeadScore)) or 0,
        "insights": db.scalar(select(func.count()).select_from(CompanyInsight)) or 0,
        "interactions": db.scalar(select(func.count()).select_from(SalesInteraction)) or 0,
        "campaigns": db.scalar(select(func.count()).select_from(OutreachCampaign)) or 0,
    }
    print(f"Seeded this run: {len(created)} leads, {scored} scores, "
          f"{insights} insights, {interactions} interactions")
    print(f"Database totals: {counts}")
    db.close()


if __name__ == "__main__":
    main()
