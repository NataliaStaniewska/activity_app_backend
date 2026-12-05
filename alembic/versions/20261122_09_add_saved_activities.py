"""Store saved activity ideas per account."""

import sqlalchemy as sa
from alembic import op

revision = "20261122_09"
down_revision = "20261122_08"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "saved_activities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("catalog_activity_id", sa.Integer(), sa.ForeignKey("catalog_activities.id", ondelete="SET NULL")),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("category", sa.String(32)),
        sa.Column("from_recommendation", sa.Boolean(), nullable=False),
        sa.Column("manual_name_key", sa.String()),
        sa.UniqueConstraint("user_id", "catalog_activity_id", name="uq_saved_activities_owner_catalog"),
        sa.UniqueConstraint("user_id", "manual_name_key", name="uq_saved_activities_owner_name"),
    )
    op.create_index("ix_saved_activities_catalog_activity_id", "saved_activities", ["catalog_activity_id"])


def downgrade() -> None:
    raise RuntimeError("Downgrading would discard saved activity ideas.")
