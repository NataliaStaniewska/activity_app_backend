"""Assign activity ownership and archive existing entries."""

import sqlalchemy as sa
from alembic import op

revision = "20261121_05"
down_revision = "20261120_04"
branch_labels = None
depends_on = None

ownership_check = (
    "(is_archived AND user_id IS NULL) OR (NOT is_archived AND user_id IS NOT NULL)"
)


def upgrade() -> None:
    op.add_column(
        "activities",
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    with op.batch_alter_table("activities") as batch:
        batch.add_column(sa.Column("user_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key(
            "fk_activities_user_id", "users", ["user_id"], ["id"],
        )
        batch.create_check_constraint("ck_activities_ownership", ownership_check)
        batch.create_index("ix_activities_owner_date_id", ["user_id", "date", "id"])
        batch.alter_column("is_archived", existing_type=sa.Boolean(), server_default=sa.false())


def downgrade() -> None:
    raise RuntimeError("Removing activity ownership could expose private records.")
