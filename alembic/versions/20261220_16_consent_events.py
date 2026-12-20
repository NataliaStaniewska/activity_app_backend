"""Record explicit decisions per account, purpose and notice version."""
from alembic import op
import sqlalchemy as sa

revision = "20261220_16"
down_revision = "20261209_15"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "consent_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("scope", sa.String(32), nullable=False),
        sa.Column("version", sa.String(64), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_consent_owner_scope_id", "consent_events", ["user_id", "scope", "id"])


def downgrade():
    op.drop_table("consent_events")
