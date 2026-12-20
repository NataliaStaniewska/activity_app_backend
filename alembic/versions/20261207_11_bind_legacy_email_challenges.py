"""Bind email-change challenges to the existing session model."""

import sqlalchemy as sa
from alembic import op

revision = "20261207_11"
down_revision = "20261206_10"
branch_labels = None
depends_on = None

new_check = (
    "((session_id IS NOT NULL AND legacy_session_digest IS NULL) "
    "OR (session_id IS NULL AND legacy_session_digest IS NOT NULL)) AND purpose = 'change_email' "
    "OR (legacy_session_digest IS NULL AND purpose <> 'change_email' "
    "AND (session_id IS NOT NULL) = (purpose IN ('reauth', 'provider_link', 'provider_reauth')))"
)


def upgrade() -> None:
    with op.batch_alter_table("auth_sessions") as batch:
        batch.create_unique_constraint("uq_auth_sessions_digest_owner", ["token_digest", "user_id"])
    with op.batch_alter_table("account_challenges") as batch:
        batch.add_column(sa.Column("legacy_session_digest", sa.String(64)))
        batch.drop_constraint("ck_account_challenges_session", type_="check")
        batch.create_check_constraint("ck_account_challenges_session", new_check)
        batch.create_foreign_key(
            "fk_account_challenges_legacy_owner", "auth_sessions", ["legacy_session_digest", "user_id"],
            ["token_digest", "user_id"], ondelete="CASCADE",
        )
        batch.create_index("ix_account_challenges_legacy_session_digest", ["legacy_session_digest"])


def downgrade() -> None:
    raise RuntimeError("Downgrading would discard active email-change challenges.")
