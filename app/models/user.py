from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint, Uuid, false, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.account_auth import DeviceSession, ExternalIdentity, PasswordCredential
from app.models.catalog import FEATURE_CHECK

if TYPE_CHECKING:
    from app.models.catalog import Tag


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'disabled')", name="ck_users_status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(16), server_default="active", nullable=False
    )

    interests_onboarding_completed: Mapped[bool] = mapped_column(
        Boolean, server_default=false(), nullable=False,
    )

    password_credential: Mapped[PasswordCredential | None] = relationship(
        cascade="all, delete-orphan", passive_deletes=True,
    )
    external_identities: Mapped[list[ExternalIdentity]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True,
    )
    device_sessions: Mapped[list[DeviceSession]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True,
    )
    tag_preferences: Mapped[list["UserTagPreference"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True,
    )
    feature_preferences: Mapped[list["UserFeaturePreference"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True,
    )


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    __table_args__ = (UniqueConstraint("token_digest", "user_id", name="uq_auth_sessions_digest_owner"),)

    token_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

class UserTagPreference(Base):
    __tablename__ = "user_tag_preferences"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True,
    )
    tag_id: Mapped[int] = mapped_column(
        ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True,
    )
    tag: Mapped["Tag"] = relationship()


class UserFeaturePreference(Base):
    __tablename__ = "user_feature_preferences"
    __table_args__ = (
        CheckConstraint(FEATURE_CHECK, name="ck_user_feature_preference_value"),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True,
    )
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    value: Mapped[str] = mapped_column(String(32), primary_key=True)
