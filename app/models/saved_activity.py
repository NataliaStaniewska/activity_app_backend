from uuid import UUID

from sqlalchemy import Boolean, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class SavedActivity(Base):
    __tablename__ = "saved_activities"
    __table_args__ = (
        UniqueConstraint("user_id", "catalog_activity_id", name="uq_saved_activities_owner_catalog"),
        UniqueConstraint("user_id", "manual_name_key", name="uq_saved_activities_owner_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    catalog_activity_id: Mapped[int | None] = mapped_column(
        ForeignKey("catalog_activities.id", ondelete="SET NULL"), index=True,
    )
    name: Mapped[str] = mapped_column(String(100))
    category: Mapped[str | None] = mapped_column(String(32))
    from_recommendation: Mapped[bool] = mapped_column(Boolean)
    manual_name_key: Mapped[str | None] = mapped_column(String)
