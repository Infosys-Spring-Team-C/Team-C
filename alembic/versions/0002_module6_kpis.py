"""Module 6 KPI support: lead conversion timestamp and analytics columns.

Revision ID: 0002_module6_kpis
Revises: 0001_canonical_schema

The sales-cycle KPI needs to know *when* a lead became ``converted``; the
original schema only stored ``updated_at``, which changes on every edit.  This
migration adds ``leads.converted_at`` and backfills existing converted leads
from ``updated_at`` as a documented best effort.

It also stores the two newly defined KPI values on ``sales_analytics`` so a
snapshot preserves every Module 6 metric, not only conversion rate and pipeline
value.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0002_module6_kpis"
down_revision = "0001_canonical_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("leads") as batch:
        batch.add_column(sa.Column("converted_at", sa.DateTime(timezone=True), nullable=True))

    with op.batch_alter_table("sales_analytics") as batch:
        batch.add_column(sa.Column("average_response_time_days", sa.Float(), nullable=True))
        batch.add_column(sa.Column("average_sales_cycle_days", sa.Float(), nullable=True))

    # Best-effort backfill.  For leads converted before this column existed the
    # last update is the closest available proxy for the conversion date.
    op.execute(
        "UPDATE leads SET converted_at = updated_at "
        "WHERE lifecycle_stage = 'converted' AND converted_at IS NULL"
    )


def downgrade() -> None:
    with op.batch_alter_table("sales_analytics") as batch:
        batch.drop_column("average_sales_cycle_days")
        batch.drop_column("average_response_time_days")

    with op.batch_alter_table("leads") as batch:
        batch.drop_column("converted_at")
