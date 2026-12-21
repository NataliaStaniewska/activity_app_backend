import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa

from app.api.routes.auth import rate_storage
from app.models import AccountChallenge, AuthSession, PendingRegistration, User
from app.services import account_mail

EMAIL = "new-account@example.com"
PASSWORD = "a local test password"
NEW_PASSWORD = "another local test password"


def credentials(email=EMAIL, password=PASSWORD):
    return {"email": email, "password": password}


def sign_in(client, email=EMAIL, password=PASSWORD):
    response = client.post("/auth/login", json=credentials(email, password))
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def link_token(message):
    return message[2].split("#")[1].splitlines()[0]


def confirm(client, action, token, password=None):
    data = {"token": token}
    if password is not None:
        data["password"] = password
    elif action not in {"verify", "verify-existing"}:
        data["password"] = PASSWORD
    return client.post(f"/auth/email/action/{action}", data=data)


def test_registration_resend_expiry_replay_and_account_disclosure(client, db_session, captured_account_mail):
    sign_up = client.post("/auth/register", json=credentials())
    assert sign_up.status_code == 202
    assert client.post("/auth/login", json=credentials()).status_code == 401
    assert db_session.scalar(sa.select(User.id)) is None
    original = link_token(captured_account_mail[-1])
    page = client.get("/auth/email/action/verify")
    assert page.status_code == 200 and 'method="post"' in page.text
    assert 'name="password"' not in page.text
    assert '<button type="submit">Potwierdź swój adres e-mail</button>' in page.text
    assert db_session.scalar(sa.select(User.id)) is None
    assert page.headers["referrer-policy"] == "no-referrer"
    assert client.get("/auth/email/action.js").status_code == 200
    challenge = db_session.scalar(sa.select(AccountChallenge))
    assert timedelta(minutes=29, seconds=55) < (
        challenge.expires_at.replace(tzinfo=timezone.utc) - datetime.now(timezone.utc)
    ) <= timedelta(minutes=30)
    assert challenge.used_at is None and challenge.secret_digest != original
    challenge.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()
    assert confirm(client, "verify", original).status_code == 400
    assert confirm(client, "verify", "z" * 43).status_code == 400
    resend = client.post("/auth/email/resend", json={"email": EMAIL})
    unknown = client.post("/auth/email/resend", json={"email": "unknown@example.com"})
    assert resend.status_code == unknown.status_code == 202
    assert resend.content == unknown.content == b""
    token = link_token(captured_account_mail[-1])
    assert confirm(client, "verify-existing", token, PASSWORD).status_code == 400
    assert confirm(client, "reset", token, NEW_PASSWORD).status_code == 400
    response = confirm(client, "verify", token)
    assert response.status_code == 200 and "set-cookie" not in response.headers
    assert db_session.scalar(sa.select(AuthSession.token_digest)) is None
    assert confirm(client, "verify", token).status_code == 400
    assert sign_in(client)
    duplicate = client.post("/auth/register", json=credentials(password=NEW_PASSWORD))
    assert duplicate.status_code == sign_up.status_code and set(duplicate.json()) == set(sign_up.json())
    assert len(captured_account_mail) == 2


def test_separate_registration_attempts_never_replace_an_earlier_password(
    client, db_session, captured_account_mail,
):
    for password in (PASSWORD, NEW_PASSWORD):
        assert client.post("/auth/register", json=credentials(password=password)).status_code == 202
    original, second = map(link_token, captured_account_mail)
    assert db_session.scalar(sa.select(sa.func.count()).select_from(PendingRegistration)) == 2
    assert confirm(client, "verify", original).status_code == 200
    assert confirm(client, "verify", second).status_code == 400
    assert client.post("/auth/login", json=credentials(password=NEW_PASSWORD)).status_code == 401
    assert sign_in(client)


def test_reset_and_password_change_revoke_every_session(client, register_verified, captured_account_mail):
    register_verified(credentials())
    first, second = sign_in(client), sign_in(client)
    endpoint = "/auth/password/reset/request"
    assert client.post(endpoint, json={"email": "unknown@example.com"}).content == b""
    for _ in range(2):
        response = client.post(endpoint, json={"email": EMAIL})
        assert response.status_code == 202 and response.content == b""
    old, token = map(link_token, captured_account_mail[-2:])
    for invalid in ("short", "a" * 129):
        response = confirm(client, "reset", token, invalid)
        assert response.status_code == 400 and "Sprawdź długość hasła" in response.text
    assert confirm(client, "reset", token, NEW_PASSWORD).status_code == 200
    for used in (old, token):
        assert confirm(client, "reset", used, PASSWORD).status_code == 400
    for headers in (first, second):
        assert client.get("/auth/me", headers=headers).status_code == 401
    assert client.post("/auth/login", json=credentials()).status_code == 401
    first, second = sign_in(client, password=NEW_PASSWORD), sign_in(client, password=NEW_PASSWORD)
    change = "/auth/password/change"
    data = {"current_password": "wrong", "new_password": PASSWORD}
    assert client.post(change, json=data, headers=first).status_code == 403
    assert client.get("/auth/me", headers=first).status_code == 200
    assert client.post(change, json={**data, "current_password": NEW_PASSWORD}, headers=first).status_code == 204
    for headers in (first, second):
        assert client.get("/auth/me", headers=headers).status_code == 401
    rate_storage.reset()  # A separate login window after exercising the existing limit.
    assert sign_in(client)


def test_change_email_binds_link_to_session_and_preserves_account(
    client, register_verified, captured_account_mail,
):
    register_verified(credentials())
    headers = sign_in(client)
    original = client.get("/auth/me", headers=headers).json()
    new_email = "changed@example.com"
    request = "/auth/email/change/request"
    data = {"email": new_email, "current_password": PASSWORD}
    assert client.post(request, json=data, headers=headers).status_code == 202
    old_link = link_token(captured_account_mail[-1])
    assert client.post("/auth/logout", headers=headers).status_code == 204
    assert confirm(client, "change", old_link).status_code == 400
    headers = sign_in(client)
    assert client.post(request, json=data, headers=headers).status_code == 202
    token = link_token(captured_account_mail[-1])
    assert client.get("/auth/me", headers=headers).json()["email"] == EMAIL
    assert client.post("/auth/login", json=credentials(new_email)).status_code == 401
    assert confirm(client, "change", token, "incorrect").status_code == 400
    assert confirm(client, "change", token).status_code == 200
    assert confirm(client, "change", token).status_code == 400
    assert client.get("/auth/me", headers=headers).json() == {**original, "email": new_email}
    assert client.post("/auth/login", json=credentials()).status_code == 401
    assert sign_in(client, new_email)


def test_delivery_failure_stays_generic_and_resend_can_recover(client, monkeypatch, caplog, captured_account_mail):
    def fail(*args):
        raise OSError("private SMTP details")

    with monkeypatch.context() as override:
        override.setattr(account_mail, "send_mail", fail)
        assert client.post("/auth/register", json=credentials()).status_code == 202
    assert "Account email delivery failed" in caplog.text
    assert "private SMTP details" not in caplog.text and EMAIL not in caplog.text
    assert client.post("/auth/email/resend", json={"email": EMAIL}).status_code == 202
    assert confirm(client, "verify", link_token(captured_account_mail[-1])).status_code == 200


def test_resend_adapter_uses_api_without_real_network(monkeypatch):
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(account_mail.httpx, "post", post)
    monkeypatch.setattr(account_mail, "send_mail", real_send_mail)
    monkeypatch.setenv("MAIL_PROVIDER", "resend")
    monkeypatch.setenv("MAIL_FROM", "Activity App <no-reply@example.com>")
    monkeypatch.setenv("ACCOUNT_LINK_ORIGIN", "https://activity.example.com")
    monkeypatch.setenv("RESEND_API_KEY", "synthetic-key-for-test")
    account_mail.deliver_account_link(EMAIL, "Verify", "verify", "a" * 43)
    [(url, options)] = calls
    assert url == "https://api.resend.com/emails"
    assert options["json"]["to"] == [EMAIL]
    assert f'verify#{"a" * 43}"' in options["json"]["html"]
    assert "30 minut" in options["json"]["html"]
    assert "https://activity.example.com/auth/email/action/verify#" in options["json"]["text"]


def test_real_local_mailpit_register_and_reset(client, monkeypatch):
    smtp_port, web_url = os.getenv("ACCOUNT_TEST_SMTP_PORT"), os.getenv("ACCOUNT_TEST_MAILPIT_URL")
    if not smtp_port or not web_url:
        pytest.skip("Requires the dedicated local Mailpit test container.")
    assert web_url.startswith("http://127.0.0.1:")
    monkeypatch.setenv("MAILPIT_SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("MAILPIT_SMTP_PORT", smtp_port)

    # The autouse fake is bypassed only for the test-owned SMTP server.
    monkeypatch.setattr(account_mail, "send_mail", real_send_mail)
    email = f"mailpit-{uuid4().hex}@example.com"

    def newest_token():
        response = httpx.get(f"{web_url}/api/v1/messages", timeout=5)
        response.raise_for_status()
        message = next(item for item in response.json()["messages"] if item["To"][0]["Address"] == email)
        detail = httpx.get(f'{web_url}/api/v1/message/{message["ID"]}', timeout=5)
        detail.raise_for_status()
        content = detail.json()
        token = link_token((None, None, content["Text"]))
        if "/verify#" in content["Text"]:
            assert "Potwierdź swój adres e-mail" in content["HTML"]
            assert f"/verify#{token}" in content["HTML"]
        return token

    assert client.post("/auth/register", json=credentials(email)).status_code == 202
    assert confirm(client, "verify", newest_token()).status_code == 200
    assert sign_in(client, email)
    assert client.post("/auth/password/reset/request", json={"email": email}).status_code == 202
    assert confirm(client, "reset", newest_token(), NEW_PASSWORD).status_code == 200
    assert sign_in(client, email, NEW_PASSWORD)


real_send_mail = account_mail.send_mail


def test_legacy_account_verification_still_requires_its_password(client, db_session, captured_account_mail):
    from app.api.routes.auth import password_hasher
    from app.models import PasswordCredential

    user = User(email=EMAIL, password_credential=PasswordCredential(password_hash=password_hasher.hash(PASSWORD)))
    db_session.add(user)
    db_session.commit()
    assert client.post("/auth/email/resend", json={"email": EMAIL}).status_code == 202
    message = captured_account_mail[-1]
    assert "/auth/email/action/verify-existing#" in message[2]
    token = link_token(message)
    assert confirm(client, "verify", token).status_code == 400
    assert confirm(client, "verify-existing", token).status_code == 400
    assert confirm(client, "verify-existing", token, PASSWORD).status_code == 200

def test_device_proof_waits_for_browser_then_issues_one_session(client, db_session, captured_account_mail):
    start = client.post("/auth/register", json=credentials())
    assert start.status_code == 202
    attempt = start.json()
    proof = {key: attempt[key] for key in ("registration_id", "device_secret")}
    exchange = "/auth/registration/session"
    assert client.post(exchange, json=proof).status_code == 202
    assert client.post(exchange, json={"registration_id": proof["registration_id"]}).status_code == 422
    registration = db_session.scalar(sa.select(PendingRegistration))
    assert registration.device_secret_digest != proof["device_secret"]
    assert proof["device_secret"] not in captured_account_mail[-1][2]
    assert client.post("/auth/registration/resend", json=proof).status_code == 202
    assert len(captured_account_mail) == 2

    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as browser:
        browser.get("/auth/email/action/verify")
        result = confirm(browser, "verify", link_token(captured_account_mail[-1]))
        assert result.status_code == 200 and "Adres e-mail potwierdzony!" in result.text
    assert db_session.scalar(sa.select(AuthSession.token_digest)) is None
    wrong = {**proof, "device_secret": "z" * 43}
    assert client.post(exchange, json=wrong).status_code == 202
    result = client.post(exchange, json=proof)
    assert result.status_code == 200
    assert result.json()["user"]["email"] == EMAIL
    assert result.json()["user"]["interestsOnboardingCompleted"] is False
    assert client.post(exchange, json=proof).status_code == 410
    assert client.post("/auth/register", json=credentials()).status_code == 202


def test_registration_proofs_cannot_cross_accounts_or_activate_after_expiry(client, db_session, captured_account_mail):
    def begin(email):
        data = client.post("/auth/register", json=credentials(email)).json()
        return {key: data[key] for key in ("registration_id", "device_secret")}

    first = begin(EMAIL)
    token = link_token(captured_account_mail[-1])
    second = begin("other-register@example.com")
    assert confirm(client, "verify", token).status_code == 200
    exchange = "/auth/registration/session"
    assert client.post(exchange, json=second).status_code == 202
    assert client.post(exchange, json={**first, "device_secret": second["device_secret"]}).status_code == 202
    db_session.execute(sa.update(PendingRegistration).where(
        PendingRegistration.email == EMAIL,
    ).values(expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)))
    db_session.commit()
    assert client.post(exchange, json=first).status_code == 410
    assert sign_in(client)


def test_declined_registration_never_creates_account_or_session(client, db_session, captured_account_mail):
    attempt = client.post("/auth/register", json=credentials()).json()
    token = link_token(captured_account_mail[-1])
    response = client.post("/auth/email/action/verify", data={"token": token, "decision": "decline"})
    assert response.status_code == 200 and "Rejestracja odrzucona" in response.text
    assert confirm(client, "verify", token).status_code == 400
    proof = {key: attempt[key] for key in ("registration_id", "device_secret")}
    assert client.post("/auth/registration/session", json=proof).status_code == 410
    assert db_session.scalar(sa.select(User.id)) is None


def test_new_password_boundaries_and_screening(client, captured_account_mail):
    for password in ("ą" * 13 + "b", "a" * 129, "123456789012345", EMAIL, " " * 16):
        response = client.post("/auth/register", json=credentials(password=password))
        assert response.status_code == 422 and password not in response.text
    for password in ("łąka słońce las", "🌿" * 127 + "a"):
        assert client.post("/auth/register", json=credentials(password=password)).status_code == 202
    assert len(captured_account_mail) == 2


def test_legacy_login_and_new_secret_policy(client, db_session, captured_account_mail):
    from app.api.routes.auth import password_hasher
    from app.models import PasswordCredential

    old = "stare hasło!"
    db_session.add(User(email=EMAIL, email_verified_at=datetime.now(timezone.utc),
                        password_credential=PasswordCredential(password_hash=password_hasher.hash(old))))
    db_session.commit()
    h = sign_in(client, password=old)
    assert client.post("/auth/password/change", headers=h,
                       json={"new_password": NEW_PASSWORD}).status_code == 422
    client.post("/auth/password/reset/request", json={"email": EMAIL})
    token = link_token(captured_account_mail[-1])
    for weak in ("krótkie hasło", "123456789012345", EMAIL):
        r = client.post("/auth/password/change", headers=h,
                        json={"current_password": old, "new_password": weak})
        assert r.status_code == 422 and weak not in r.text
        assert confirm(client, "reset", token, weak).status_code == 400
    assert client.get("/auth/me", headers=h).status_code == 200
    assert confirm(client, "reset", token, NEW_PASSWORD).status_code == 200
    assert client.get("/auth/me", headers=h).status_code == 401
    assert sign_in(client, password=NEW_PASSWORD)
