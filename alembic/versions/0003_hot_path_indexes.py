"""Hot-path indexes identified by the BAC-02 performance audit.

Revision ID: 0003_hot_path_indexes
Revises: 0002_module6_kpis

BAC-02 profiled the API and found three read paths that sort or scan a column
with no index behind it:

1. ``leads (created_at, id)`` -- ``GET /api/v1/leads`` and the CSV export both
   ``ORDER BY created_at DESC, id DESC`` with no filter, so every call paid for
   a full sort.  ``TimestampMixin.created_at`` was unindexed and the existing
   composite ``ix_leads_stage_created`` cannot serve an unfiltered sort.
2. ``crm_sync_logs (created_at)`` -- the 24 h sync-health window on
   ``GET /api/v1/analytics`` filters on ``created_at`` alone, and this is the
   highest-churn table in the schema.
3. ``leads (converted_at) WHERE converted_at IS NOT NULL`` -- the sales-cycle
   KPI only looks at converted leads, which are a small minority, so a partial
   index stays narrow.

All three are read-only additions: no data is rewritten, and the downgrade
drops exactly these three indexes.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_hot_path_indexes"
down_revision = "0002_module6_kpis"
branch_labels = None
depends_on = None

# SQLite and PostgreSQL both honour ``WHERE`` on ``CREATE INDEX``; without an
# explicit dialect clause Alembic omits it and the index would cover NULLs too.
_PARTIAL = {"postgresql_where": sa.text("converted_at IS NOT NULL"),
            "sqlite_where": sa.text("converted_at IS NOT NULL")}


def upgrade() -> None:
    op.create_index(
        "ix_leads_created_at", "leads", ["created_at", "id"], unique=False
    )
    op.create_index(
        "ix_crm_sync_logs_created_at", "crm_sync_logs", ["created_at"], unique=False
    )
    op.create_index(
        "ix_leads_converted_at",
        "leads",
        ["converted_at"],
        unique=False,
        **_PARTIAL,
    )


def downgrade() -> None:
    op.drop_index("ix_leads_converted_at", table_name="leads")
    op.drop_index("ix_crm_sync_logs_created_at", table_name="crm_sync_logs")
    op.drop_index("ix_leads_created_at", table_name="leads")
