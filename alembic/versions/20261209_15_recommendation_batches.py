"""Store bounded recommendation batches per account."""

import sqlalchemy as sa
from alembic import op

revision = "20261209_15"
down_revision = "20261209_14"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "recommendation_batches",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("request_id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recommendations", sa.JSON(), nullable=False),
        sa.Column("reused_previous", sa.Boolean(), nullable=False),
    )
    op.create_index(
        "ix_recommendation_batches_user_created", "recommendation_batches", ["user_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("recommendation_batches")
