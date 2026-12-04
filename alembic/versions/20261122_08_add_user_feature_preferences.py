"""Store quiz category, location and company preferences."""

import sqlalchemy as sa
from alembic import op

revision = "20261122_08"
down_revision = "20261122_07"
branch_labels = None
depends_on = None

FEATURE_CHECK = (
    "(kind = 'category' AND value IN "
    "('physical_activity', 'relaxation', 'creativity', 'socializing', 'learning', 'other')) OR "
    "(kind = 'location' AND value IN ('indoor', 'outdoor', 'mixed')) OR "
    "(kind = 'company' AND value IN ('alone', 'withOthers'))"
)


def upgrade() -> None:
    op.create_table(
        "user_feature_preferences",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("kind", sa.String(16), primary_key=True),
        sa.Column("value", sa.String(32), primary_key=True),
        sa.CheckConstraint(
            FEATURE_CHECK,
            name="ck_user_feature_preference_value",
        ),
    )
    op.execute(
        sa.text(
            """
            INSERT INTO user_feature_preferences (user_id, kind, value)
            SELECT preference.user_id,
                   CASE tag.code
                       WHEN 'at_home' THEN 'location'
                       WHEN 'fresh_air' THEN 'location'
                       WHEN 'social' THEN 'company'
                   END,
                   CASE tag.code
                       WHEN 'at_home' THEN 'indoor'
                       WHEN 'fresh_air' THEN 'outdoor'
                       WHEN 'social' THEN 'withOthers'
                   END
            FROM user_tag_preferences AS preference
            JOIN tags AS tag ON tag.id = preference.tag_id
            WHERE tag.code IN ('at_home', 'fresh_air', 'social')
            """
        )
    )


def downgrade() -> None:
    raise RuntimeError("Downgrading would discard user feature preferences.")
