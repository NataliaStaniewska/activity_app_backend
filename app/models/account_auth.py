"""Persistence for future account and session flows."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, LargeBinary,
    String, UniqueConstraint, Uuid, func, text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class PasswordCredential(Base):
    __tablename__ = "password_credentials"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ExternalIdentity(Base):
    __tablename__ = "external_identities"
    __table_args__ = (
        CheckConstraint("provider IN ('google', 'apple')", name="ck_external_identities_provider"),
        UniqueConstraint("provider", "issuer", "subject", name="uq_external_identities_identity"),
        UniqueConstraint("user_id", "provider", name="uq_external_identities_user_provider"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(16))
    issuer: Mapped[str] = mapped_column(String(255))
    subject: Mapped[str] = mapped_column(String(255))
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeviceSession(Base):
    __tablename__ = "device_sessions"
    __table_args__ = (UniqueConstraint("id", "user_id", name="uq_device_sessions_id_user"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_refreshed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    access_tokens: Mapped[list["AccessToken"]] = relationship(passive_deletes=True, cascade="all, delete-orphan")
    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(passive_deletes="all")


class AccessToken(Base):
    __tablename__ = "access_tokens"

    token_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[UUID] = mapped_column(ForeignKey("device_sessions.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    __table_args__ = (
        UniqueConstraint("session_id", "generation", name="uq_refresh_tokens_session_generation"),
        ForeignKeyConstraint(
            ["session_id", "successor_generation"], ["refresh_tokens.session_id", "refresh_tokens.generation"],
            name="fk_refresh_tokens_successor",
        ),
        CheckConstraint("generation >= 0", name="ck_refresh_tokens_generation"),
        CheckConstraint(
            "successor_generation IS NULL OR (used_at IS NOT NULL AND successor_generation = generation + 1)",
            name="ck_refresh_tokens_successor",
        ),
        CheckConstraint(
            "(attempt_digest IS NULL AND recovery_until IS NULL) OR "
            "(attempt_digest IS NOT NULL AND recovery_until IS NOT NULL AND successor_generation IS NOT NULL)",
            name="ck_refresh_tokens_recovery",
        ),
        Index(
            "uq_refresh_tokens_current_session", "session_id", unique=True,
            postgresql_where=text("used_at IS NULL"),
            sqlite_where=text("used_at IS NULL"),
        ),
    )

    token_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[UUID] = mapped_column(ForeignKey("device_sessions.id", ondelete="CASCADE"))
    generation: Mapped[int]
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    successor_generation: Mapped[int | None]
    attempt_digest: Mapped[str | None] = mapped_column(String(64))
    recovery_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recovery_response: Mapped[bytes | None] = mapped_column(LargeBinary)


class PendingRegistration(Base):
    __tablename__ = "pending_registrations"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'completed', 'cancelled')", name="ck_pending_registrations_status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(254), index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(16), server_default="pending")
    device_secret_digest: Mapped[str | None] = mapped_column(String(64))
    verified_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", name="fk_pending_registrations_verified_user", ondelete="SET NULL"), index=True,
    )
    redeemed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AccountChallenge(Base):
    __tablename__ = "account_challenges"
    __table_args__ = (
        ForeignKeyConstraint(
            ["session_id", "user_id"], ["device_sessions.id", "device_sessions.user_id"],
            name="fk_account_challenges_session_owner", ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["legacy_session_digest", "user_id"], ["auth_sessions.token_digest", "auth_sessions.user_id"],
            name="fk_account_challenges_legacy_owner", ondelete="CASCADE",
        ),
        CheckConstraint(
            "(purpose = 'verify_email' AND (user_id IS NULL) <> (registration_id IS NULL)) OR "
            "(purpose IN ('reset_password', 'change_email', 'reauth', 'provider_login', 'provider_link', 'provider_reauth') "
            "AND registration_id IS NULL AND (user_id IS NULL) = (purpose = 'provider_login'))",
            name="ck_account_challenges_owner",
        ),
        CheckConstraint(
            "((session_id IS NOT NULL AND legacy_session_digest IS NULL) "
            "OR (session_id IS NULL AND legacy_session_digest IS NOT NULL)) AND purpose = 'change_email' "
            "OR (legacy_session_digest IS NULL AND purpose <> 'change_email' "
            "AND (session_id IS NOT NULL) = (purpose IN ('reauth', 'provider_link', 'provider_reauth')))",
            name="ck_account_challenges_session",
        ),
        CheckConstraint(
            "(purpose IN ('provider_login', 'provider_link', 'provider_reauth') "
            "AND provider IS NOT NULL AND provider IN ('google', 'apple') AND nonce_digest IS NOT NULL) OR "
            "(purpose NOT IN ('provider_login', 'provider_link', 'provider_reauth') "
            "AND provider IS NULL AND nonce_digest IS NULL)",
            name="ck_account_challenges_provider",
        ),
        CheckConstraint("(target_email IS NOT NULL) = (purpose = 'change_email')", name="ck_account_challenges_email"),
        CheckConstraint(
            "(operation IS NOT NULL) = (purpose IN ('reauth', 'provider_reauth'))",
            name="ck_account_challenges_operation",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    purpose: Mapped[str] = mapped_column(String(32))
    secret_digest: Mapped[str] = mapped_column(String(64), unique=True)
    nonce_digest: Mapped[str | None] = mapped_column(String(64))
    oauth_proof_digest: Mapped[str | None] = mapped_column(String(64))
    oauth_return_digest: Mapped[str | None] = mapped_column(String(64))
    oauth_code: Mapped[bytes | None] = mapped_column(LargeBinary)
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    registration_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("pending_registrations.id", ondelete="CASCADE"), index=True,
    )
    session_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    legacy_session_digest: Mapped[str | None] = mapped_column(String(64), index=True)
    provider: Mapped[str | None] = mapped_column(String(16))
    operation: Mapped[str | None] = mapped_column(String(64))
    target_email: Mapped[str | None] = mapped_column(String(254))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AppleRevocationJob(Base):
    __tablename__ = "apple_revocation_jobs"
    __table_args__ = (CheckConstraint("attempts >= 0", name="ck_apple_revocation_jobs_attempts"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    client_id: Mapped[str] = mapped_column(String(255))
    encrypted_credential: Mapped[bytes | None] = mapped_column(LargeBinary)
    attempts: Mapped[int] = mapped_column(server_default="0")
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
