"""Bind a confirmed registration to its initiating device."""

import sqlalchemy as sa
from alembic import op

revision = "20261207_12"
down_revision = "20261207_11"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("pending_registrations") as batch:
        batch.add_column(sa.Column("device_secret_digest", sa.String(64)))
        batch.add_column(sa.Column("verified_user_id", sa.Uuid()))
        batch.add_column(sa.Column("redeemed_at", sa.DateTime(timezone=True)))
        batch.create_foreign_key(
            "fk_pending_registrations_verified_user", "users", ["verified_user_id"], ["id"], ondelete="SET NULL",
        )
        batch.create_index("ix_pending_registrations_verified_user_id", ["verified_user_id"])


def downgrade() -> None:
    with op.batch_alter_table("pending_registrations") as batch:
        batch.drop_index("ix_pending_registrations_verified_user_id")
        batch.drop_constraint("fk_pending_registrations_verified_user", type_="foreignkey")
        batch.drop_column("redeemed_at")
        batch.drop_column("verified_user_id")
        batch.drop_column("device_secret_digest")
