"""Add an optional catalog, activity tags and user tag preferences."""

import sqlalchemy as sa
from alembic import op

revision = "20261122_06"
down_revision = "20261121_05"
branch_labels = None
depends_on = None

# This revision freezes the supported feature values independently of live code.
FEATURE_CHECK = (
    "(kind = 'category' AND value IN "
    "('physical_activity', 'relaxation', 'creativity', 'socializing', 'learning', 'other')) OR "
    "(kind = 'location' AND value IN ('indoor', 'outdoor', 'mixed')) OR "
    "(kind = 'company' AND value IN ('alone', 'withOthers'))"
)


def upgrade() -> None:
    op.create_table(
        "catalog_activity_groups",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(100), unique=True, nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
    )
    op.create_table(
        "catalog_activities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(100), unique=True, nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column(
            "group_id", sa.Integer(),
            sa.ForeignKey("catalog_activity_groups.id", ondelete="SET NULL"),
        ),
        sa.Column("duration_minutes", sa.Integer()),
        sa.Column("is_active", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.CheckConstraint("duration_minutes IS NULL OR duration_minutes > 0", name="ck_catalog_duration"),
    )
    op.create_index("ix_catalog_activities_group_id", "catalog_activities", ["group_id"])
    op.create_table(
        "catalog_activity_features",
        sa.Column(
            "catalog_activity_id", sa.Integer(),
            sa.ForeignKey("catalog_activities.id", ondelete="CASCADE"), primary_key=True,
        ),
        sa.Column("kind", sa.String(16), primary_key=True),
        sa.Column("value", sa.String(32), primary_key=True),
        sa.CheckConstraint(FEATURE_CHECK, name="ck_catalog_feature_value"),
    )
    op.create_table(
        "tags",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(64), unique=True, nullable=False),
        sa.Column("label", sa.String(100), nullable=False),
    )
    with op.batch_alter_table("activities") as batch:
        batch.add_column(sa.Column("catalog_activity_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_activities_catalog_activity_id",
            "catalog_activities", ["catalog_activity_id"], ["id"], ondelete="SET NULL",
        )
        batch.create_index("ix_activities_catalog_activity_id", ["catalog_activity_id"])

    for table, key, target in (
        ("catalog_activity_tags", "catalog_activity_id", "catalog_activities.id"),
        ("activity_tags", "activity_id", "activities.id"),
        ("user_tag_preferences", "user_id", "users.id"),
    ):
        key_type = sa.Uuid() if key == "user_id" else sa.Integer()
        op.create_table(
            table,
            sa.Column(key, key_type, sa.ForeignKey(target, ondelete="CASCADE"), primary_key=True),
            sa.Column(
                "tag_id", sa.Integer(),
                sa.ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True,
            ),
        )


def downgrade() -> None:
    raise RuntimeError("Downgrading would discard catalog data, tags and user preferences.")
