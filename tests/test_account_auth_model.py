from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
import sqlalchemy as sa

from app.models import (
    AccessToken, AccountChallenge, DeviceSession, ExternalIdentity, PendingRegistration,
    RefreshToken, User,
)


def test_user_without_local_password_cannot_log_in(client, db_session):
    user = User(email="provider-only@example.com")
    db_session.add(user)
    db_session.commit()

    assert user.password_credential is None
    response = client.post("/auth/login", json={"email": user.email, "password": "unrelated password"})
    assert response.status_code == 401


def test_external_identities_allow_two_providers_but_reject_duplicates(db_session):
    first = User(email="first@example.com")
    second = User(email="second@example.com")
    first.external_identities = [
        ExternalIdentity(provider="google", issuer="https://accounts.google.com", subject="google-a"),
        ExternalIdentity(provider="apple", issuer="https://appleid.apple.com", subject="apple-a"),
    ]
    db_session.add_all([first, second])
    db_session.commit()
    assert {identity.provider for identity in first.external_identities} == {"google", "apple"}

    for user_id, subject in ((second.id, "google-a"), (first.id, "google-b")):
        db_session.add(ExternalIdentity(
            user_id=user_id, provider="google", issuer="https://accounts.google.com", subject=subject,
        ))
        with pytest.raises(sa.exc.IntegrityError):
            db_session.flush()
        db_session.rollback()


def test_session_and_registration_attempts_are_independently_addressable(db_session):
    owner = User(email="sessions@example.com")
    device = DeviceSession()
    owner.device_sessions.append(device)
    expires = datetime.now(timezone.utc) + timedelta(minutes=10)
    device.access_tokens.append(AccessToken(token_digest="a" * 64, expires_at=expires))
    device.refresh_tokens.append(RefreshToken(token_digest="b" * 64, generation=0))
    db_session.add(owner)

    attempts = [
        PendingRegistration(email=owner.email, password_hash=f"synthetic-hash-{i}", expires_at=expires)
        for i in range(2)
    ]
    db_session.add_all(attempts)
    db_session.flush()
    challenges = [
        AccountChallenge(purpose="verify_email", secret_digest=str(i) * 64, registration_id=attempt.id,
                         expires_at=expires)
        for i, attempt in enumerate(attempts)
    ]
    db_session.add_all(challenges)
    db_session.commit()
    assert device.user_id == owner.id
    assert device.access_tokens[0].session_id == device.id
    assert device.refresh_tokens[0].session_id == device.id
    assert challenges[0].registration_id != challenges[1].registration_id

    db_session.add(AccountChallenge(
        purpose="reauth", user_id=owner.id, secret_digest="c" * 64,
        operation="delete_account", expires_at=expires,
    ))
    with pytest.raises(sa.exc.IntegrityError):
        db_session.flush()
    db_session.rollback()


@pytest.mark.parametrize("generation", [0, 1])
def test_session_allows_only_one_current_refresh_token(db_session, generation):
    device = DeviceSession(id=uuid4())
    owner = User(email="rotation@example.com", device_sessions=[device])
    device.refresh_tokens.append(RefreshToken(token_digest="a" * 64, generation=0))
    db_session.add(owner)
    db_session.commit()
    device.refresh_tokens.append(RefreshToken(token_digest="b" * 64, generation=generation))
    with pytest.raises(sa.exc.IntegrityError):
        db_session.flush()
    db_session.rollback()
