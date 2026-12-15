"""Create the schema that existed before Day 41 hardening.

Revision ID: 20261215_0001
Revises:
Create Date: 2026-12-15
"""
from typing import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "20261215_0001"
down_revision: str | None = None
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "leads",
        sa.Column("lead_id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("company_name", sa.String(), nullable=False),
        sa.Column("industry", sa.String(), nullable=False),
        sa.Column("contact_name", sa.String(), nullable=False),
        sa.Column("lead_status", sa.String(), server_default="new", nullable=False),
        sa.Column("tech_stack", sa.Text(), nullable=True),
        sa.Column("funding_stage", sa.String(), nullable=True),
        sa.Column("company_size", sa.String(), nullable=True),
        sa.Column("revenue", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("lead_id"),
    )
    op.create_index("ix_leads_company_name", "leads", ["company_name"])
    op.create_index("ix_leads_lead_status", "leads", ["lead_status"])

    op.create_table(
        "outreach_campaigns",
        sa.Column("campaign_id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("lead_id", sa.Integer(), nullable=False),
        sa.Column("email_subject", sa.String(), nullable=False),
        sa.Column("email_content", sa.Text(), nullable=False),
        sa.Column("follow_up_strategy", sa.Text(), nullable=False),
        sa.Column("tone", sa.String(), server_default="professional", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["lead_id"], ["leads.lead_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("campaign_id"),
    )
    op.create_index("ix_outreach_campaigns_lead_id", "outreach_campaigns", ["lead_id"])

    op.create_table(
        "lead_scores",
        sa.Column("score_id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("lead_id", sa.Integer(), nullable=False),
        sa.Column("lead_score", sa.Integer(), nullable=False),
        sa.Column("conversion_probability", sa.Float(), nullable=False),
        sa.Column("priority_level", sa.String(), nullable=False),
        sa.Column("scoring_factors", sa.JSON(), nullable=False),
        sa.Column("calculated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["lead_id"], ["leads.lead_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("score_id"),
        sa.UniqueConstraint("lead_id", name="uq_lead_scores_lead_id"),
    )
    op.create_index("ix_lead_scores_lead_id", "lead_scores", ["lead_id"])
    op.create_index("ix_lead_scores_lead_score", "lead_scores", ["lead_score"])
    op.create_index("ix_lead_scores_priority_level", "lead_scores", ["priority_level"])

    op.create_table(
        "crm_sync_logs",
        sa.Column("log_id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("lead_id", sa.Integer(), nullable=False),
        sa.Column("crm_provider", sa.String(), nullable=False),
        sa.Column("sync_type", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("synced_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["lead_id"],
            ["leads.lead_id"],
            ondelete="CASCADE",
            name="fk_crm_sync_logs_lead_id_leads",
        ),
        sa.PrimaryKeyConstraint("log_id"),
    )
    op.create_index("ix_crm_sync_logs_lead_id", "crm_sync_logs", ["lead_id"])
    op.create_index("ix_crm_sync_logs_crm_provider", "crm_sync_logs", ["crm_provider"])
    op.create_index("ix_crm_sync_logs_status", "crm_sync_logs", ["status"])
    op.create_index("ix_crm_sync_logs_synced_at", "crm_sync_logs", ["synced_at"])


def downgrade() -> None:
    op.drop_index("ix_crm_sync_logs_synced_at", table_name="crm_sync_logs")
    op.drop_index("ix_crm_sync_logs_status", table_name="crm_sync_logs")
    op.drop_index("ix_crm_sync_logs_crm_provider", table_name="crm_sync_logs")
    op.drop_index("ix_crm_sync_logs_lead_id", table_name="crm_sync_logs")
    op.drop_table("crm_sync_logs")
    op.drop_index("ix_lead_scores_priority_level", table_name="lead_scores")
    op.drop_index("ix_lead_scores_lead_score", table_name="lead_scores")
    op.drop_index("ix_lead_scores_lead_id", table_name="lead_scores")
    op.drop_table("lead_scores")
    op.drop_index("ix_outreach_campaigns_lead_id", table_name="outreach_campaigns")
    op.drop_table("outreach_campaigns")
    op.drop_index("ix_leads_lead_status", table_name="leads")
    op.drop_index("ix_leads_company_name", table_name="leads")
    op.drop_table("leads")
