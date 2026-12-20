from datetime import datetime
from uuid import UUID

from sqlalchemy import JSON, DateTime, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RecommendationBatch(Base):
    __tablename__ = "recommendation_batches"
    __table_args__ = (
        Index("ix_recommendation_batches_user_created", "user_id", "created_at"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    request_id: Mapped[UUID] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recommendations: Mapped[list[dict]] = mapped_column(JSON, nullable=False)
    reused_previous: Mapped[bool] = mapped_column(nullable=False)
