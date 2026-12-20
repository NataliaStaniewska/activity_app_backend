"""Token issuance and rotation for a single Activity App device session."""

import os
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.models import AccessToken, AuthSession, DeviceSession, RefreshToken, User
from app.schemas.auth import SessionRead, UserRead

ACCESS_LIFETIME = timedelta(minutes=10)
IDLE_LIFETIME = timedelta(days=90)
RECOVERY_WINDOW = timedelta(seconds=60)


def digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()


@lru_cache(maxsize=1)
def _configured_cipher(key: str) -> Fernet:
    return Fernet(key)


def recovery_cipher() -> Fernet:
    try:
        key = os.environ.get("AUTH_RECOVERY_KEY")
        if not key:
            key = Path(os.environ["AUTH_RECOVERY_KEY_FILE"]).read_text().strip()
        return _configured_cipher(key)
    except (KeyError, OSError, ValueError):
        raise HTTPException(503, "Session renewal is temporarily unavailable.") from None


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _token_pair(db: Session, user: User, device: DeviceSession, generation: int, now: datetime):
    access, refresh = token_urlsafe(32), token_urlsafe(32)
    expires = now + ACCESS_LIFETIME
    db.add(AccessToken(token_digest=digest(access), session_id=device.id, expires_at=expires))
    db.add(RefreshToken(token_digest=digest(refresh), session_id=device.id, generation=generation, issued_at=now))
    return SessionRead(
        access_token=access, refresh_token=refresh, access_expires_at=expires,
        user=UserRead.model_validate(user),
    )


def issue_session(db: Session, user: User) -> SessionRead:
    recovery_cipher()
    now = datetime.now(timezone.utc)
    device = DeviceSession(user_id=user.id, created_at=now)
    db.add(device)
    db.flush()
    response = _token_pair(db, user, device, 0, now)
    db.commit()
    return response


def revoke_all(db: Session, user_id, now: datetime) -> None:
    db.execute(delete(AuthSession).where(AuthSession.user_id == user_id))
    db.execute(update(DeviceSession).where(
        DeviceSession.user_id == user_id, DeviceSession.revoked_at.is_(None),
    ).values(revoked_at=now))
    db.execute(update(RefreshToken).where(
        RefreshToken.session_id.in_(select(DeviceSession.id).where(DeviceSession.user_id == user_id)),
        RefreshToken.recovery_response.is_not(None),
    ).values(recovery_response=None))


def _denied() -> HTTPException:
    return HTTPException(401, "Invalid or expired session.", headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"})


def rotate(db: Session, refresh: str, attempt: str) -> SessionRead:
    cipher = recovery_cipher()
    token_digest = digest(refresh)
    owner = db.execute(select(DeviceSession.id, DeviceSession.user_id).join(
        RefreshToken, RefreshToken.session_id == DeviceSession.id,
    ).where(RefreshToken.token_digest == token_digest)).one_or_none()
    if owner is None:
        raise _denied()
    # All credential changes, login and revocations lock the account before the family.
    user = db.scalar(select(User).where(User.id == owner.user_id).with_for_update())
    if user is None or user.status != "active":
        raise _denied()
    device = db.scalar(select(DeviceSession).where(DeviceSession.id == owner.id).with_for_update())
    token = db.get(RefreshToken, token_digest)
    now = datetime.now(timezone.utc)
    if device is None or token is None or device.revoked_at is not None:
        raise _denied()
    if _utc(device.last_refreshed_at or device.created_at) <= now - IDLE_LIFETIME:
        revoke_family(db, device, now)
        db.commit()
        raise _denied()

    attempt_digest = digest(attempt)
    if token.used_at is not None:
        if (token.attempt_digest == attempt_digest and token.recovery_response is not None
                and token.recovery_until is not None and _utc(token.recovery_until) > now):
            successor = db.scalar(select(RefreshToken).where(
                RefreshToken.session_id == device.id, RefreshToken.generation == token.successor_generation,
                RefreshToken.used_at.is_(None),
            ))
            if successor is not None:
                try:
                    result = SessionRead.model_validate_json(cipher.decrypt(token.recovery_response))
                    if digest(result.refresh_token) == successor.token_digest:
                        return result
                except (InvalidToken, ValueError):
                    pass
        revoke_family(db, device, now)
        db.commit()
        raise _denied()

    token.used_at = now
    db.flush()  # Release the partial unique index before inserting the successor.
    db.execute(update(RefreshToken).where(
        RefreshToken.session_id == device.id, RefreshToken.recovery_response.is_not(None),
    ).values(recovery_response=None))
    result = _token_pair(db, user, device, token.generation + 1, now)
    db.flush()  # The self-referencing FK requires the successor to exist first.
    token.successor_generation = token.generation + 1
    token.attempt_digest = attempt_digest
    token.recovery_until = now + RECOVERY_WINDOW
    token.recovery_response = cipher.encrypt(result.model_dump_json().encode())
    device.last_refreshed_at = now
    db.commit()
    return result


def revoke_family(db: Session, device: DeviceSession, now: datetime) -> None:
    device.revoked_at = now
    db.execute(update(RefreshToken).where(
        RefreshToken.session_id == device.id, RefreshToken.recovery_response.is_not(None),
    ).values(recovery_response=None))
