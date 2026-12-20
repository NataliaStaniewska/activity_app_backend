from datetime import datetime, timedelta, timezone
from hashlib import sha256
from secrets import token_urlsafe

import pytest
import sqlalchemy as sa
from fastapi import HTTPException

from app.models import AccessToken, DeviceSession, RefreshToken
from app.services import device_auth

EMAIL = "device-test@example.com"
PASSWORD = "a local test password"


def login(client):
    response = client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 200
    return response.json()


def headers(session):
    return {"Authorization": f"Bearer {session['access_token']}"}


def proof(session):
    return {"refresh_token": session["refresh_token"], "attempt_id": token_urlsafe(32)}


@pytest.fixture
def account(register_verified):
    register_verified({"email": EMAIL, "password": PASSWORD})


def test_access_expires_after_ten_minutes_and_refresh_recovers_same_response(client, db_session, account):
    initial = login(client)
    access = db_session.scalar(sa.select(AccessToken))
    refresh = db_session.scalar(sa.select(RefreshToken))
    assert access.expires_at - refresh.issued_at == timedelta(minutes=10)
    access.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()
    assert client.get("/auth/me", headers=headers(initial)).status_code == 401
    original = proof(initial)
    first = client.post("/auth/refresh", json=original)
    second = client.post("/auth/refresh", json=original)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert first.json()["refresh_token"] != initial["refresh_token"]
    assert client.get("/auth/me", headers=headers(first.json())).status_code == 200
    db_session.refresh(refresh)
    assert refresh.successor_generation == 1
    assert refresh.recovery_until - refresh.used_at == timedelta(seconds=60)
    assert first.json()["access_token"].encode() not in refresh.recovery_response
    assert refresh.attempt_digest == sha256(original["attempt_id"].encode()).hexdigest()
    assert db_session.scalar(sa.select(sa.func.count()).select_from(RefreshToken)) == 2


@pytest.mark.parametrize("outside_window", [False, True])
def test_refresh_reuse_revokes_only_that_family(client, db_session, account, outside_window):
    first, other = login(client), login(client)
    original = proof(first)
    rotated = client.post("/auth/refresh", json=original).json()
    if outside_window:
        row = db_session.get(RefreshToken, sha256(first["refresh_token"].encode()).hexdigest())
        row.recovery_until = datetime.now(timezone.utc) - timedelta(seconds=1)
        db_session.commit()
    else:
        original["attempt_id"] = token_urlsafe(32)
    assert client.post("/auth/refresh", json=original).status_code == 401
    assert client.post("/auth/refresh", json=proof(rotated)).status_code == 401
    assert client.get("/auth/me", headers=headers(rotated)).status_code == 401
    assert client.get("/auth/me", headers=headers(other)).status_code == 200


def test_refresh_transaction_can_retry_after_rollback(client, account, monkeypatch):
    original = proof(login(client))

    def fail_before_commit(*args):
        raise HTTPException(503)

    with monkeypatch.context() as override:
        override.setattr(device_auth, "_token_pair", fail_before_commit)
        assert client.post("/auth/refresh", json=original).status_code == 503
    assert client.post("/auth/refresh", json=original).status_code == 200


def test_idle_expiry_and_no_absolute_expiry_when_recently_refreshed(client, db_session, account):
    old, active = login(client), login(client)
    now = datetime.now(timezone.utc)
    for session, idle_days in ((old, 90), (active, 89)):
        row = db_session.get(RefreshToken, sha256(session["refresh_token"].encode()).hexdigest())
        device = db_session.get(DeviceSession, row.session_id)
        device.created_at = now - timedelta(days=500)
        device.last_refreshed_at = now - timedelta(days=idle_days)
    db_session.commit()
    assert client.post("/auth/refresh", json=proof(old)).status_code == 401
    renewed = client.post("/auth/refresh", json=proof(active))
    assert renewed.status_code == 200
    assert client.post("/auth/refresh", json=proof(renewed.json())).status_code == 200


def test_logout_current_and_all_revoke_refresh_and_access(client, account):
    first, second, third = login(client), login(client), login(client)
    assert client.post("/auth/logout", headers=headers(first)).status_code == 204
    assert client.post("/auth/refresh", json=proof(first)).status_code == 401
    assert client.get("/auth/me", headers=headers(second)).status_code == 200
    assert client.post("/auth/logout-all", headers=headers(second)).status_code == 204
    for session in (second, third):
        assert client.get("/auth/me", headers=headers(session)).status_code == 401
        assert client.post("/auth/refresh", json=proof(session)).status_code == 401
