from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, JSON, String, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.catalog import activity_tags

if TYPE_CHECKING:
    from app.models.catalog import CatalogActivity, Tag


class ActivityEntry(Base):
    __tablename__ = "activities"
    __table_args__ = (
        CheckConstraint(
            "(is_archived AND user_id IS NULL) OR (NOT is_archived AND user_id IS NOT NULL)",
            name="ck_activities_ownership",
        ),
        Index("ix_activities_owner_date_id", "user_id", "date", "id"),
        CheckConstraint("rating BETWEEN 1 AND 5", name="ck_activities_rating"),
        CheckConstraint(
            "mood_before IS NULL OR mood_before BETWEEN 1 AND 5",
            name="ck_activities_mood_before",
        ),
        CheckConstraint(
            "mood_after BETWEEN 1 AND 5",
            name="ck_activities_mood_after",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", name="fk_activities_user_id"), nullable=True
    )
    is_archived: Mapped[bool] = mapped_column(
        Boolean, server_default=false(), nullable=False
    )
    catalog_activity_id: Mapped[int | None] = mapped_column(
        ForeignKey("catalog_activities.id", name="fk_activities_catalog_activity_id", ondelete="SET NULL"),
        index=True,
    )
    activity_name: Mapped[str] = mapped_column(String(100), nullable=False)
    date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    categories: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    location_type: Mapped[str] = mapped_column(String(20), nullable=False)
    company_type: Mapped[str] = mapped_column(String(20), nullable=False)
    mood_before: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mood_after: Mapped[int] = mapped_column(Integer, nullable=False)
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    emotions: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    likes: Mapped[str | None] = mapped_column(String(200), nullable=True)
    dislikes: Mapped[str | None] = mapped_column(String(200), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(300), nullable=True)

    catalog_activity: Mapped["CatalogActivity | None"] = relationship()
    tags: Mapped[list["Tag"]] = relationship(secondary=activity_tags, passive_deletes=True)
