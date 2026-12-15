"""Add soft deletes, audit retention, constraints, and analytics persistence.

Revision ID: 20261215_0002
Revises: 20261215_0001
Create Date: 2026-12-15
"""
from typing import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "20261215_0002"
down_revision: str | None = "20261215_0001"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def _validate_existing_rows() -> None:
    """Fail with an actionable message rather than discard inconsistent data."""
    connection = op.get_bind()
    checks = {
        "leads with invalid status or negative revenue": """
            SELECT COUNT(*) FROM leads
            WHERE lead_status NOT IN ('new', 'contacted', 'qualified', 'closed')
               OR (revenue IS NOT NULL AND (revenue < 0 OR revenue >= 1.7976931348623157e308))
        """,
        "lead scores outside supported ranges": """
            SELECT COUNT(*) FROM lead_scores
            WHERE lead_score NOT BETWEEN 0 AND 100
               OR conversion_probability NOT BETWEEN 0 AND 1
               OR priority_level NOT IN ('high', 'medium', 'low')
        """,
        "CRM logs with unsupported status": """
            SELECT COUNT(*) FROM crm_sync_logs
            WHERE status NOT IN ('success', 'failed', 'simulated')
        """,
    }
    for description, query in checks.items():
        if connection.scalar(sa.text(query)):
            raise RuntimeError(f"Migration stopped: clean {description} before upgrading.")

    duplicate = connection.execute(
        sa.text(
            """
            SELECT lower(trim(company_name)), lower(trim(contact_name)), COUNT(*)
            FROM leads
            GROUP BY lower(trim(company_name)), lower(trim(contact_name))
            HAVING COUNT(*) > 1
            LIMIT 1
            """
        )
    ).first()
    if duplicate:
        raise RuntimeError(
            "Migration stopped: resolve duplicate active company/contact pairs before upgrading."
        )


def upgrade() -> None:
    if not op.get_context().as_sql:
        _validate_existing_rows()

    with op.batch_alter_table("leads") as batch:
        batch.add_column(sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
        batch.create_check_constraint(
            "ck_leads_status",
            "lead_status IN ('new', 'contacted', 'qualified', 'closed')",
        )
        batch.create_check_constraint(
            "ck_leads_revenue_nonnegative",
            "revenue IS NULL OR revenue >= 0",
        )
        batch.create_check_constraint(
            "ck_leads_revenue_finite",
            "revenue IS NULL OR revenue < 1.7976931348623157e308",
        )
    op.create_index("ix_leads_deleted_at", "leads", ["deleted_at"])
    op.create_index(
        "uq_leads_active_normalized_contact",
        "leads",
        [sa.text("lower(trim(company_name))"), sa.text("lower(trim(contact_name))")],
        unique=True,
        sqlite_where=sa.text("deleted_at IS NULL"),
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    with op.batch_alter_table("lead_scores") as batch:
        batch.create_check_constraint("ck_lead_scores_range", "lead_score BETWEEN 0 AND 100")
        batch.create_check_constraint(
            "ck_lead_scores_probability", "conversion_probability BETWEEN 0 AND 1"
        )
        batch.create_check_constraint(
            "ck_lead_scores_priority", "priority_level IN ('high', 'medium', 'low')"
        )

    with op.batch_alter_table(
        "crm_sync_logs",
        naming_convention={
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"
        },
    ) as batch:
        if op.get_context().as_sql:
            old_name = "fk_crm_sync_logs_lead_id_leads"
        else:
            inspector = sa.inspect(op.get_bind())
            foreign_keys = inspector.get_foreign_keys("crm_sync_logs")
            old_name = next(
                (
                    fk.get("name") or "fk_crm_sync_logs_lead_id_leads"
                    for fk in foreign_keys
                    if fk.get("constrained_columns") == ["lead_id"]
                ),
                "fk_crm_sync_logs_lead_id_leads",
            )
        batch.drop_constraint(old_name, type_="foreignkey")
        batch.create_foreign_key(
            "fk_crm_sync_logs_lead_id_leads",
            "leads",
            ["lead_id"],
            ["lead_id"],
            ondelete="RESTRICT",
        )
        batch.create_check_constraint(
            "ck_crm_sync_logs_status", "status IN ('success', 'failed', 'simulated')"
        )

    op.create_table(
        "sales_interactions",
        sa.Column("interaction_id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("lead_id", sa.Integer(), nullable=False),
        sa.Column("interaction_type", sa.String(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "interaction_type IN ('response_received', 'closed_won')",
            name="ck_sales_interactions_type",
        ),
        sa.ForeignKeyConstraint(["lead_id"], ["leads.lead_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("interaction_id"),
    )
    op.create_index("ix_sales_interactions_lead_id", "sales_interactions", ["lead_id"])
    op.create_index("ix_sales_interactions_interaction_type", "sales_interactions", ["interaction_type"])
    op.create_index("ix_sales_interactions_occurred_at", "sales_interactions", ["occurred_at"])

    op.create_table(
        "sales_analytics",
        sa.Column("snapshot_id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("total_leads", sa.Integer(), nullable=False),
        sa.Column("conversion_rate_percent", sa.Float(), nullable=False),
        sa.Column("total_pipeline_value", sa.Float(), nullable=False),
        sa.Column("avg_response_time_seconds", sa.Float(), nullable=True),
        sa.Column("avg_sales_cycle_days", sa.Float(), nullable=True),
        sa.Column("calculated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("total_leads >= 0", name="ck_sales_analytics_total_leads"),
        sa.CheckConstraint("conversion_rate_percent BETWEEN 0 AND 100", name="ck_sales_analytics_conversion_rate"),
        sa.CheckConstraint("total_pipeline_value >= 0", name="ck_sales_analytics_pipeline_value"),
        sa.CheckConstraint("avg_response_time_seconds IS NULL OR avg_response_time_seconds >= 0", name="ck_sales_analytics_response_time"),
        sa.CheckConstraint("avg_sales_cycle_days IS NULL OR avg_sales_cycle_days >= 0", name="ck_sales_analytics_sales_cycle"),
        sa.PrimaryKeyConstraint("snapshot_id"),
    )
    op.create_index("ix_sales_analytics_calculated_at", "sales_analytics", ["calculated_at"])


def downgrade() -> None:
    op.drop_index("ix_sales_analytics_calculated_at", table_name="sales_analytics")
    op.drop_table("sales_analytics")
    op.drop_index("ix_sales_interactions_occurred_at", table_name="sales_interactions")
    op.drop_index("ix_sales_interactions_interaction_type", table_name="sales_interactions")
    op.drop_index("ix_sales_interactions_lead_id", table_name="sales_interactions")
    op.drop_table("sales_interactions")

    with op.batch_alter_table(
        "crm_sync_logs",
        naming_convention={
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"
        },
    ) as batch:
        batch.drop_constraint("ck_crm_sync_logs_status", type_="check")
        batch.drop_constraint("fk_crm_sync_logs_lead_id_leads", type_="foreignkey")
        batch.create_foreign_key(
            "fk_crm_sync_logs_lead_id_leads",
            "leads",
            ["lead_id"],
            ["lead_id"],
            ondelete="CASCADE",
        )

    with op.batch_alter_table("lead_scores") as batch:
        batch.drop_constraint("ck_lead_scores_priority", type_="check")
        batch.drop_constraint("ck_lead_scores_probability", type_="check")
        batch.drop_constraint("ck_lead_scores_range", type_="check")

    op.drop_index("uq_leads_active_normalized_contact", table_name="leads")
    op.drop_index("ix_leads_deleted_at", table_name="leads")
    with op.batch_alter_table("leads") as batch:
        batch.drop_constraint("ck_leads_revenue_finite", type_="check")
        batch.drop_constraint("ck_leads_revenue_nonnegative", type_="check")
        batch.drop_constraint("ck_leads_status", type_="check")
        batch.drop_column("deleted_at")
