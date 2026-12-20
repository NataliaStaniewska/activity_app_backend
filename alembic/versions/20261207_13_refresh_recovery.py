"""Store the encrypted response for refresh recovery."""

import sqlalchemy as sa
from alembic import op

revision = "20261207_13"
down_revision = "20261207_12"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("refresh_tokens", sa.Column("recovery_response", sa.LargeBinary()))


def downgrade() -> None:
    op.drop_column("refresh_tokens", "recovery_response")
