from __future__ import annotations

from sqlalchemy import Boolean, CheckConstraint, Column, ForeignKey, Integer, String, Table, Text, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.activity_vocabulary import CATEGORY_LABELS
from app.db.base import Base


catalog_activity_tags = Table(
    "catalog_activity_tags",
    Base.metadata,
    Column("catalog_activity_id", ForeignKey("catalog_activities.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)

activity_tags = Table(
    "activity_tags",
    Base.metadata,
    Column("activity_id", ForeignKey("activities.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(100), nullable=False)


class CatalogActivityGroup(Base):
    """Groups alternative variants of the same activity."""

    __tablename__ = "catalog_activity_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    variants: Mapped[list[CatalogActivity]] = relationship(back_populates="group")


class CatalogActivity(Base):
    __tablename__ = "catalog_activities"
    __table_args__ = (
        CheckConstraint("duration_minutes IS NULL OR duration_minutes > 0", name="ck_catalog_duration"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    group_id: Mapped[int | None] = mapped_column(
        ForeignKey("catalog_activity_groups.id", ondelete="SET NULL"), index=True,
    )
    duration_minutes: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=false(), nullable=False)

    group: Mapped[CatalogActivityGroup | None] = relationship(back_populates="variants")
    features: Mapped[list[CatalogActivityFeature]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True,
    )
    tags: Mapped[list[Tag]] = relationship(secondary=catalog_activity_tags, passive_deletes=True)


_category_values = ", ".join(f"'{code}'" for code in CATEGORY_LABELS)
FEATURE_CHECK = (
    f"(kind = 'category' AND value IN ({_category_values})) OR "
    "(kind = 'location' AND value IN ('indoor', 'outdoor', 'mixed')) OR "
    "(kind = 'company' AND value IN ('alone', 'withOthers'))"
)


class CatalogActivityFeature(Base):
    __tablename__ = "catalog_activity_features"
    __table_args__ = (CheckConstraint(FEATURE_CHECK, name="ck_catalog_feature_value"),)

    catalog_activity_id: Mapped[int] = mapped_column(
        ForeignKey("catalog_activities.id", ondelete="CASCADE"), primary_key=True,
    )
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    value: Mapped[str] = mapped_column(String(32), primary_key=True)
