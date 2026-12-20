from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
import sqlalchemy as sa
from cryptography.hazmat.primitives.asymmetric import rsa

from app.models import AccountChallenge, ExternalIdentity, User
from app.services import google_identity

CLIENT_ID = "test-client.apps.googleusercontent.com"
EMAIL = "google-user@gmail.com"
PASSWORD = "a local test password"


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "test-only")
    monkeypatch.setenv("GOOGLE_OAUTH_REDIRECT_URI", "https://oauth.example.com/auth/google/callback")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    unknown_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nonce = ""
    claims = {}
    seen = []

    def authorize(attempt, **overrides):
        nonlocal nonce, claims
        query = parse_qs(urlsplit(attempt["authorization_url"]).query)
        nonce = query["nonce"][0]
        claims = overrides
        return query["state"][0]

    def exchange(url, **kwargs):
        now = datetime.now(timezone.utc)
        seen.append(kwargs["data"])
        subject = {
            "aud": CLIENT_ID, "iss": google_identity.GOOGLE_ISSUER, "sub": "google-user-subject",
            "nonce": nonce, "email": EMAIL, "email_verified": True,
            "iat": now, "exp": now + timedelta(minutes=5),
        }
        subject.update({key: value for key, value in claims.items() if key != "wrong_signature"})
        token = jwt.encode(subject, unknown_key if claims.get("wrong_signature") else key,
                           algorithm="RS256", headers={"kid": "test-key"})
        return httpx.Response(200, json={"id_token": token}, request=httpx.Request("POST", url))

    monkeypatch.setattr(google_identity.httpx, "post", exchange)
    monkeypatch.setattr(google_identity.GOOGLE_KEYS, "get_signing_key_from_jwt",
                        lambda _: SimpleNamespace(key=key.public_key()))
    return authorize, seen


def proof(attempt, returned=None):
    query = parse_qs(urlsplit(returned.headers["location"]).query) if returned else {}
    return {"attempt_id": attempt["attempt_id"], "proof": attempt["proof"],
            "handoff": query.get("handoff", ["z" * 43])[0]}


def callback(client, state, code="synthetic-code"):
    return client.get("/auth/google/callback", params={"state": state, "code": code}, follow_redirects=False)


def login_google(client, provider, **claims):
    attempt = client.post("/auth/google/start").json()
    returned = callback(client, provider[0](attempt, **claims))
    assert returned.status_code == 303
    return client.post("/auth/google/finish", json=proof(attempt, returned))


def password_session(client, register_verified, email):
    register_verified({"email": email, "password": PASSWORD})
    login = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 200
    return {"Authorization": "Bearer " + login.json()["access_token"]}


def test_google_signup_pkce_replay_isolation_and_session(client, provider, db_session, user_session, valid_activity):
    _, other = user_session("other@example.com")
    assert client.post("/activities", headers=other, json=valid_activity).status_code == 201
    attempt = client.post("/auth/google/start").json()
    request = proof(attempt)
    state = provider[0](attempt)
    assert client.post("/auth/google/finish", json=request).status_code == 410
    assert callback(client, "x" * 43).status_code == 303
    assert client.post("/auth/google/finish", json=request).status_code == 410
    returned = callback(client, state)
    assert returned.status_code == 303
    assert "handoff=" not in callback(client, state, "second-code").headers["location"]
    assert client.post("/auth/google/finish", json=request).status_code == 410
    request = proof(attempt, returned)
    saved = db_session.scalar(sa.select(AccountChallenge).where(AccountChallenge.provider == "google"))
    assert attempt["proof"].encode() not in saved.oauth_code
    assert b"synthetic-code" not in saved.oauth_code
    assert client.post("/auth/google/finish", json={**request, "proof": "x" * 43}).status_code == 410
    response = client.post("/auth/google/finish", json=request)
    assert response.status_code == 200
    assert response.json()["user"]["interestsOnboardingCompleted"] is False
    assert provider[1][0]["code"] == "synthetic-code"
    assert provider[1][0]["code_verifier"] == attempt["proof"]
    assert client.post("/auth/google/finish", json=request).status_code == 410
    headers = {"Authorization": "Bearer " + response.json()["access_token"]}
    assert client.get("/activities", headers=headers).json() == []
    refreshed = client.post("/auth/refresh", json={
        "refresh_token": response.json()["refresh_token"], "attempt_id": "z" * 43,
    })
    assert refreshed.status_code == 200
    again = login_google(client, provider, email="changed@gmail.com")
    assert again.status_code == 200
    assert again.json()["user"]["id"] == response.json()["user"]["id"]
    assert again.json()["user"]["email"] == EMAIL


def test_conflicting_email_requires_authenticated_link_and_cannot_take_over(
    client, provider, register_verified, db_session,
):
    owner = password_session(client, register_verified, EMAIL)
    other = password_session(client, register_verified, "other-account@example.com")
    owner_id = client.get("/auth/me", headers=owner).json()["id"]
    rejected = login_google(client, provider)
    assert rejected.status_code == 409 and rejected.json()["detail"] == "google_email_conflict"
    assert db_session.scalar(sa.select(ExternalIdentity.id)) is None
    assert client.post("/auth/google/link/start", json={"current_password": PASSWORD}).status_code == 401
    assert client.post("/auth/google/link/start", headers=owner,
                       json={"current_password": "wrong"}).status_code == 403
    attempt = client.post("/auth/google/link/start", headers=owner,
                          json={"current_password": PASSWORD}).json()
    from uuid import UUID

    pending = db_session.get(AccountChallenge, UUID(attempt["attempt_id"]))
    assert pending.purpose == "provider_link"
    assert pending.user_id == UUID(owner_id)
    assert pending.session_id is not None
    assert pending.oauth_return_digest is None
    returned = callback(client, provider[0](attempt))
    assert client.post("/auth/google/finish", json=proof(attempt, returned)).status_code == 410
    assert client.post("/auth/google/link/finish", headers=other, json=proof(attempt, returned)).status_code == 410
    assert client.post("/auth/google/link/finish", headers=owner, json=proof(attempt, returned)).status_code == 204
    assert client.post("/auth/google/link/finish", headers=owner, json=proof(attempt, returned)).status_code == 410
    assert login_google(client, provider).json()["user"]["id"] == owner_id
    attempt = client.post("/auth/google/link/start", headers=other,
                          json={"current_password": PASSWORD}).json()
    returned = callback(client, provider[0](attempt))
    assert client.post("/auth/google/link/finish", headers=other, json=proof(attempt, returned)).status_code == 409


@pytest.mark.parametrize("override", [
    {"wrong_signature": True}, {"nonce": "incorrect"}, {"aud": "foreign-client"},
    {"iss": "https://foreign.example"}, {"exp": 1}, {"iat": 4102444800}, {"azp": "foreign-client"},
])
def test_bad_google_tokens_are_rejected(client, provider, db_session, override):
    assert login_google(client, provider, **override).status_code == 400
    assert db_session.scalar(sa.select(User.id)) is None


def test_untrusted_or_unverified_email_requires_local_confirmation(client, provider):
    assert login_google(client, provider, email="external@example.com").status_code == 409
    assert login_google(client, provider, email_verified=False).status_code == 409


def test_callback_cancellation_and_expiry(client, provider, db_session):
    attempt = client.post("/auth/google/start").json()
    state = provider[0](attempt)
    assert client.get("/auth/google/callback", params={"state": state, "error": "access_denied"},
                      follow_redirects=False).status_code == 303
    assert client.post("/auth/google/finish", json=proof(attempt)).status_code == 410
    next_attempt = client.post("/auth/google/start").json()
    state = provider[0](next_attempt)
    row = db_session.scalar(sa.select(AccountChallenge).where(AccountChallenge.used_at.is_(None)))
    row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()
    assert callback(client, state).status_code == 303
    assert client.post("/auth/google/finish", json=proof(next_attempt)).status_code == 410
    assert provider[1] == []


def test_disabled_without_configuration(client, monkeypatch):
    monkeypatch.delenv("GOOGLE_OAUTH_CLIENT_ID", raising=False)
    assert client.post("/auth/google/start").status_code == 503
