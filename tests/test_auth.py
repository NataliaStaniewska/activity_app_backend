from datetime import datetime, timedelta, timezone
from hashlib import sha256
from uuid import UUID

import pytest
from sqlalchemy import select

from app.api.routes.auth import rate_storage
from app.models import AccessToken, DeviceSession, RefreshToken, User

PASSWORD = "długie lokalne hasło testowe"
EMAIL = "konto@example.com"


@pytest.fixture(autouse=True)
def clear_auth_limits():
    rate_storage.reset()
    yield
    rate_storage.reset()


def _register(register_verified, email=EMAIL, password=PASSWORD):
    return register_verified({"email": email, "password": password})


def _login(client, email=EMAIL, password=PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_register_login_me_logout_and_backend_storage(register_verified, client, db_session):
    registration = _register(register_verified, " KONTO@EXAMPLE.COM ")
    assert registration.status_code == 202
    assert set(registration.json()) == {"registration_id", "device_secret", "expires_at"}
    duplicate = _register(register_verified, password="Inne długie hasło testowe")
    assert duplicate.status_code == registration.status_code
    assert set(duplicate.json()) == set(registration.json())

    user = db_session.scalars(select(User)).one()
    assert user.email == EMAIL
    assert user.password_credential.password_hash.startswith("$argon2id$")
    assert PASSWORD not in user.password_credential.password_hash
    assert _login(client, password="Inne długie hasło testowe").status_code == 401

    login = _login(client)
    assert login.status_code == 200
    assert login.headers["Cache-Control"] == "no-store"
    session = login.json()
    token = session["access_token"]
    assert session["token_type"] == "bearer"
    assert UUID(session["user"]["id"]) == user.id
    assert set(session["user"]) == {"id", "email", "created_at", "status", "interestsOnboardingCompleted"}
    assert session["user"]["status"] == "active"
    assert session["user"]["interestsOnboardingCompleted"] is False

    stored = db_session.scalars(select(AccessToken)).one()
    assert stored.token_digest == sha256(token.encode()).hexdigest()
    assert stored.token_digest != token

    headers = _bearer(token)
    assert client.get("/auth/me", headers=headers).json() == session["user"]
    assert client.post("/auth/logout", headers=headers).status_code == 204
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_invalid_credentials_do_not_distinguish_unknown_or_disabled_users(register_verified, client, db_session):
    assert _register(register_verified).status_code == 202
    wrong = _login(client, password="złe hasło")
    unknown = _login(client, email="unknown@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()

    user = db_session.scalars(select(User)).one()
    user.status = "disabled"
    db_session.commit()
    disabled = _login(client)
    assert disabled.status_code == 401
    assert disabled.json() == wrong.json()


def test_missing_forged_and_expired_sessions(register_verified, client, db_session):
    assert client.get("/auth/me").status_code == 401
    assert client.post("/auth/logout").status_code == 401
    assert client.get("/auth/me", headers=_bearer("a" * 43)).status_code == 401

    assert _register(register_verified).status_code == 202
    token = _login(client).json()["access_token"]
    session = db_session.scalars(select(AccessToken)).one()
    session.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.commit()
    assert client.get("/auth/me", headers=_bearer(token)).status_code == 401


def test_disabling_account_blocks_existing_session(register_verified, client, db_session):
    assert _register(register_verified).status_code == 202
    headers = _bearer(_login(client).json()["access_token"])
    assert client.get("/auth/me", headers=headers).status_code == 200
    user = db_session.scalars(select(User)).one()
    user.status = "disabled"
    db_session.commit()
    assert client.get("/auth/me", headers=headers).status_code == 401


@pytest.mark.parametrize("email", [EMAIL, "unknown@example.com"])
def test_login_rate_limits_existing_and_unknown_accounts(register_verified, client, email):
    assert _register(register_verified).status_code == 202
    for _ in range(5):
        assert _login(client, email=email, password="złe hasło").status_code == 401
    response = _login(client, email=email, password="złe hasło")
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0


def test_validation_does_not_echo_secrets(register_verified, client):
    response = _register(register_verified, password="krótkie")
    assert response.status_code == 422
    assert "krótkie" not in response.text
    assert response.json() == {"detail": "Invalid authentication data."}
    invalid_json = client.post(
        "/auth/login",
        content=b'{"password":"secret-should-not-leak"',
        headers={"Content-Type": "application/json"},
    )
    assert invalid_json.status_code == 422
    assert "secret-should-not-leak" not in invalid_json.text
