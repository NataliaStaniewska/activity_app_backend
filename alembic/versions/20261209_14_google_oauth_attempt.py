"""Store device proof and encrypted callback code for Google OAuth."""

import sqlalchemy as sa
from alembic import op

revision = "20261209_14"
down_revision = "20261207_13"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("account_challenges", sa.Column("oauth_proof_digest", sa.String(64)))
    op.add_column("account_challenges", sa.Column("oauth_return_digest", sa.String(64)))
    op.add_column("account_challenges", sa.Column("oauth_code", sa.LargeBinary()))


def downgrade() -> None:
    op.drop_column("account_challenges", "oauth_code")
    op.drop_column("account_challenges", "oauth_return_digest")
    op.drop_column("account_challenges", "oauth_proof_digest")
