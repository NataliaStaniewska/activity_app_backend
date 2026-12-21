"""Email/password account operations using the existing Bearer sessions."""

import re
from hmac import compare_digest
from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe
from urllib.parse import parse_qs
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from limits import RateLimitItemPerHour, RateLimitItemPerMinute
from pydantic import BaseModel, EmailStr, Field, SecretStr, ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from app.api.routes.auth import (
    DB, AuthRoute, CurrentSession, _digest, _ip, _too_many_attempts, dummy_hash,
    limiter, password_hasher, register_ip_limit,
)
from app.models import AccountChallenge, AuthSession, DeviceSession, PasswordCredential, PendingRegistration, User
from app.schemas.auth import MIN_NEW_PASSWORD, RegistrationCredentials, SessionRead, predictable_password
from app.services.account_mail import deliver_account_link
from app.services.device_auth import IDLE_LIFETIME, issue_session, revoke_all

router = APIRouter(prefix="/auth", tags=["auth"], route_class=AuthRoute)
link_lifetime = timedelta(minutes=30)
registration_lifetime = timedelta(hours=24)
mail_ip_limit = RateLimitItemPerHour(20)
mail_address_limit = RateLimitItemPerHour(5)
sensitive_limit = RateLimitItemPerMinute(5)
confirm_ip_limit = RateLimitItemPerMinute(20)
registration_poll_limit = RateLimitItemPerMinute(60)
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
PURPOSE = {
    "verify": "verify_email", "verify-existing": "verify_email",
    "reset": "reset_password", "change": "change_email",
}
TITLE = {
    "verify": "Potwierdź swój adres e-mail",
    "verify-existing": "Potwierdź adres e-mail",
    "reset": "Ustaw nowe hasło",
    "change": "Potwierdź zmianę adresu e-mail",
}
WEB_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


class EmailRequest(BaseModel):
    email: EmailStr


class RegistrationAttemptRead(BaseModel):
    registration_id: UUID
    device_secret: str
    expires_at: datetime


class RegistrationProof(BaseModel):
    registration_id: UUID
    device_secret: SecretStr = Field(min_length=43, max_length=43)


class CurrentPassword(BaseModel):
    current_password: SecretStr = Field(min_length=1, max_length=128)


class PasswordChange(CurrentPassword):
    new_password: SecretStr = Field(min_length=MIN_NEW_PASSWORD, max_length=128)


class EmailChange(CurrentPassword, EmailRequest):
    pass


class NewPassword(BaseModel):
    password: SecretStr = Field(min_length=MIN_NEW_PASSWORD, max_length=128)


def _normalize(email: str) -> str:
    normalized = email.casefold()
    if len(normalized) > 254:
        raise HTTPException(422, "Invalid authentication data.")
    return normalized


def _mail_allowed(request: Request, email: str, action: str) -> bool:
    limit = register_ip_limit if action == "register" else mail_ip_limit
    if not limiter.hit(limit, action, _ip(request)):
        raise _too_many_attempts(limit.get_expiry())
    return limiter.hit(mail_address_limit, action, _digest(email))


def _send(db, tasks, email, action, **fields):
    token = token_urlsafe(32)
    db.add(AccountChallenge(
        purpose=PURPOSE[action], secret_digest=_digest(token),
        expires_at=datetime.now(timezone.utc) + link_lifetime, **fields,
    ))
    db.commit()
    tasks.add_task(deliver_account_link, email, TITLE[action], action, token)


def _lock_user(db, user_id):
    return db.scalar(select(User).where(User.id == user_id, User.status == "active")
                     .with_for_update().execution_options(populate_existing=True))


def _password_matches(user, candidate):
    credential = user.password_credential if user is not None else None
    valid = password_hasher.verify(candidate, credential.password_hash if credential else dummy_hash)
    return valid and credential is not None


def _reauthenticate(db, request, current, data):
    session, user = current
    if not limiter.hit(sensitive_limit, "account-reauth", str(user.id)):
        raise _too_many_attempts(sensitive_limit.get_expiry())
    user = _lock_user(db, user.id)
    if user is None or not _live_session(db, user.id, **_session_fields(session)):
        raise HTTPException(401, "Invalid or expired session.")
    if not _password_matches(user, data.current_password.get_secret_value()):
        raise HTTPException(403, "Incorrect current password.")
    return user


def _session_fields(session):
    if isinstance(session, DeviceSession):
        return {"session_id": session.id}
    return {"legacy_session_digest": session.token_digest}


def _live_session(db, user_id, session_id=None, legacy_session_digest=None):
    now = datetime.now(timezone.utc)
    if session_id is not None:
        return db.scalar(select(DeviceSession.id).where(
            DeviceSession.id == session_id, DeviceSession.user_id == user_id,
            DeviceSession.revoked_at.is_(None),
            func.coalesce(DeviceSession.last_refreshed_at, DeviceSession.created_at) > now - IDLE_LIFETIME,
        )) is not None
    return db.scalar(select(AuthSession.token_digest).where(
        AuthSession.token_digest == legacy_session_digest, AuthSession.user_id == user_id,
        AuthSession.expires_at > datetime.now(timezone.utc),
    )) is not None


def _replace_password(db, user, password):
    credential = user.password_credential
    credential.password_hash = password_hasher.hash(password)
    credential.updated_at = datetime.now(timezone.utc)
    revoke_all(db, user.id, datetime.now(timezone.utc))
    db.execute(delete(AccountChallenge).where(
        AccountChallenge.user_id == user.id,
        AccountChallenge.purpose.in_(("reset_password", "change_email")),
    ))


@router.post("/register", status_code=202, response_model=RegistrationAttemptRead)
def register(data: RegistrationCredentials, request: Request, db: DB, tasks: BackgroundTasks):
    email = _normalize(data.email)
    if predictable_password(data.password.get_secret_value(), email):
        raise HTTPException(422, "predictable_password")
    registration_id, secret = uuid4(), token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + registration_lifetime
    if _mail_allowed(request, email, "register"):
        candidate_hash = password_hasher.hash(data.password.get_secret_value())
        if db.scalar(select(User.id).where(User.email == email)) is None:
            attempt = PendingRegistration(
                id=registration_id, email=email, password_hash=candidate_hash, expires_at=expires_at,
                device_secret_digest=_digest(secret),
            )
            db.add(attempt)
            db.flush()
            _send(db, tasks, email, "verify", registration_id=attempt.id)
    # Duplicate addresses receive an indistinguishable, non-redeemable handle.
    return RegistrationAttemptRead(registration_id=registration_id, device_secret=secret, expires_at=expires_at)


def _registration_attempt(db, data, request, action):
    ip_limit = mail_ip_limit if action == "resend" else registration_poll_limit
    if not limiter.hit(ip_limit, f"registration-{action}", _ip(request)):
        raise _too_many_attempts(ip_limit.get_expiry())
    attempt = db.scalar(select(PendingRegistration).where(
        PendingRegistration.id == data.registration_id,
    ).with_for_update())
    candidate = _digest(data.device_secret.get_secret_value())
    digest = attempt.device_secret_digest if attempt is not None else None
    valid = compare_digest(candidate, digest or "0" * 64)
    return attempt if valid and digest is not None else None


@router.post("/registration/session", response_model=SessionRead, responses={202: {}, 410: {}})
def registration_session(data: RegistrationProof, request: Request, db: DB):
    attempt = _registration_attempt(db, data, request, "session")
    if attempt is None:
        return Response(status_code=202)
    current = db.scalar(select(PendingRegistration.id).where(
        PendingRegistration.id == attempt.id, PendingRegistration.expires_at > datetime.now(timezone.utc),
    ))
    if current is None or attempt.redeemed_at is not None or attempt.status == "cancelled":
        return Response(status_code=410)
    if attempt.status == "pending":
        return Response(status_code=202)
    user = _lock_user(db, attempt.verified_user_id)
    if (user is None or user.email != attempt.email or user.email_verified_at is None
            or user.password_credential is None or user.password_credential.password_hash != attempt.password_hash):
        return Response(status_code=410)
    attempt.redeemed_at = datetime.now(timezone.utc)
    return issue_session(db, user)


@router.post("/registration/resend", status_code=202, response_class=Response)
def resend_registration(data: RegistrationProof, request: Request, db: DB, tasks: BackgroundTasks):
    attempt = _registration_attempt(db, data, request, "resend")
    if attempt is not None and limiter.hit(mail_address_limit, "resend", _digest(attempt.email)):
        eligible = db.scalar(select(PendingRegistration.id).where(
            PendingRegistration.id == attempt.id, PendingRegistration.status == "pending",
            PendingRegistration.expires_at > datetime.now(timezone.utc) + link_lifetime,
        ))
        if eligible is not None:
            _send(db, tasks, attempt.email, "verify", registration_id=attempt.id)
    return Response(status_code=202)


@router.post("/email/resend", status_code=202, response_class=Response)
def resend(data: EmailRequest, request: Request, db: DB, tasks: BackgroundTasks):
    email = _normalize(data.email)
    if _mail_allowed(request, email, "resend"):
        user = db.scalar(select(User).where(User.email == email))
        if user is not None:
            if user.status == "active" and user.email_verified_at is None and user.password_credential:
                _send(db, tasks, email, "verify-existing", user_id=user.id)
        else:
            now = datetime.now(timezone.utc)
            attempt = db.scalar(select(PendingRegistration).where(
                PendingRegistration.email == email, PendingRegistration.status == "pending",
                PendingRegistration.expires_at > now + link_lifetime,
            ).order_by(PendingRegistration.expires_at.desc(), PendingRegistration.id.desc()).limit(1))
            if attempt is not None:
                _send(db, tasks, email, "verify", registration_id=attempt.id)
    return Response(status_code=202)


@router.post("/password/reset/request", status_code=202, response_class=Response)
def request_reset(data: EmailRequest, request: Request, db: DB, tasks: BackgroundTasks):
    email = _normalize(data.email)
    if _mail_allowed(request, email, "reset"):
        user = db.scalar(select(User).where(
            User.email == email, User.status == "active", User.email_verified_at.is_not(None),
        ).with_for_update())
        if user is not None and user.password_credential:
            _send(db, tasks, email, "reset", user_id=user.id)
    return Response(status_code=202)


@router.post("/password/change", status_code=204, response_class=Response)
def change_password(data: PasswordChange, request: Request, db: DB, current: CurrentSession):
    user = _reauthenticate(db, request, current, data)
    if predictable_password(data.new_password.get_secret_value(), user.email):
        raise HTTPException(422, "predictable_password")
    _replace_password(db, user, data.new_password.get_secret_value())
    db.commit()
    return Response(status_code=204)


@router.post("/email/change/request", status_code=202, response_class=Response)
def request_email_change(data: EmailChange, request: Request, db: DB,
                         current: CurrentSession, tasks: BackgroundTasks):
    user = _reauthenticate(db, request, current, data)
    email = _normalize(data.email)
    if _mail_allowed(request, email, "change") and (
        db.scalar(select(User.id).where(User.email == email)) is None
    ):
        db.execute(delete(AccountChallenge).where(
            AccountChallenge.user_id == user.id, AccountChallenge.purpose == "change_email",
        ))
        _send(db, tasks, email, "change", user_id=user.id, target_email=email,
              **_session_fields(current[0]))
    return Response(status_code=202)


@router.get("/email/action.js", include_in_schema=False)
def action_script():
    return Response(
        "const token = location.hash.slice(1);"
        "history.replaceState(null, '', location.pathname);"
        "document.getElementById('token').value = token;",
        media_type="application/javascript", headers=WEB_HEADERS,
    )


@router.get("/email/action.css", include_in_schema=False)
def action_styles():
    return Response(
        "body{margin:0;padding:8vh 20px;background:#fff8f8;color:#604a50;"
        "font:16px/1.55 system-ui,sans-serif}main{max-width:420px;margin:auto;"
        "padding:28px;border:1px solid #f1e2e6;border-radius:22px;background:white}"
        "strong{color:#a44968}h1{font-size:24px;line-height:1.25}input,button{width:100%;"
        "box-sizing:border-box;font:inherit;border:1px solid #ddbdc8;padding:12px;"
        "border-radius:14px;margin-top:8px}button{background:#a44968;color:white;"
        "cursor:pointer;border:none}button[name]{background:#fff3f6;color:#78364b}",
        media_type="text/css", headers=WEB_HEADERS,
    )


def _page(title, content, status=200):
    return HTMLResponse(
        '<!doctype html><html lang="pl"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<link rel="stylesheet" href="/auth/email/action.css">'
        f'<title>{title} · Activity App</title><main><strong>Activity App</strong>'
        f'<h1>{title}</h1>{content}</main></html>',
        status_code=status, headers=WEB_HEADERS,
    )


@router.get("/email/action/{action}", response_class=HTMLResponse)
def action_page(action: str):
    if action not in PURPOSE:
        return _invalid_link()
    if action == "verify":
        field = "<p>Jeśli to Ty zakładasz konto, potwierdź adres i wróć do aplikacji.</p>"
    else:
        label = f"Nowe hasło ({MIN_NEW_PASSWORD}–128 znaków)" if action == "reset" else "Obecne hasło"
        autocomplete = "new-password" if action == "reset" else "current-password"
        field = (
            f'<p><label>{label} <input name="password" type="password" '
            f'autocomplete="{autocomplete}" required></label></p>'
        )
    decline = '<button type="submit" name="decision" value="decline">Odrzuć rejestrację</button>' if action == "verify" else ""
    return _page(TITLE[action], (
        '<form method="post"><input type="hidden" name="token" id="token">'
        f'{field}<button type="submit">{TITLE[action]}</button>{decline}</form>'
        '<noscript>Włącz JavaScript i otwórz link z wiadomości ponownie.</noscript>'
        '<script src="/auth/email/action.js" defer></script>'
    ))


def _invalid_link(action=None):
    instruction = "Otwórz link ponownie." if action == "verify" else "Sprawdź hasło i otwórz link ponownie."
    return _page("Nie udało się potwierdzić operacji", (
        f"<p>{instruction} Jeśli link wygasł lub został użyty, "
        "poproś w aplikacji o nową wiadomość.</p>"
    ), 400)


async def _form(request):
    if request.headers.get("content-type", "").split(";")[0] != "application/x-www-form-urlencoded":
        return {}
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 8192:
            return {}
        body.extend(chunk)
    try:
        values = parse_qs(body.decode(), max_num_fields=4)
    except ValueError:
        return {}
    return {key: items[0] for key, items in values.items() if len(items) == 1}


def _claim(db, action, token):
    query = select(AccountChallenge).where(
        AccountChallenge.secret_digest == _digest(token),
        AccountChallenge.purpose == PURPOSE[action],
    )
    if action == "verify":
        query = query.where(AccountChallenge.registration_id.is_not(None))
    elif action == "verify-existing":
        query = query.where(AccountChallenge.registration_id.is_(None))
    proposed = db.scalar(query)
    if proposed is None:
        return None, None
    if proposed.registration_id is not None:
        owner = db.scalar(select(PendingRegistration).where(
            PendingRegistration.id == proposed.registration_id,
            PendingRegistration.status == "pending",
            PendingRegistration.expires_at > datetime.now(timezone.utc),
        ).with_for_update())
    else:
        owner = _lock_user(db, proposed.user_id)
    if owner is None:
        return None, None

    challenge = db.scalar(query.where(
        AccountChallenge.used_at.is_(None),
        AccountChallenge.expires_at > datetime.now(timezone.utc),
    ).with_for_update().execution_options(populate_existing=True))
    return owner, challenge


def _confirm(db, action, token, password, decline):
    owner, challenge = _claim(db, action, token)
    if challenge is None:
        return _invalid_link(action)
    now = datetime.now(timezone.utc)
    try:
        if decline:
            owner.status = "cancelled"
            challenge.used_at = now
            db.commit()
            return _page("Rejestracja odrzucona", "<p>Nie utworzono konta Activity App.</p>")
        if action == "verify":
            user = User(
                email=owner.email, email_verified_at=now,
                password_credential=PasswordCredential(password_hash=owner.password_hash),
            )
            db.add(user)
            db.flush()
            owner.verified_user_id = user.id
            owner.status = "completed"
        elif action == "verify-existing":
            if owner.email_verified_at is not None or not _password_matches(owner, password):
                return _invalid_link()
            owner.email_verified_at = now
        elif action == "reset":
            if not owner.email_verified_at or owner.password_credential is None:
                return _invalid_link()
            if predictable_password(password, owner.email):
                return _page("Wybierz mniej przewidywalne hasło",
                             "<p>Otwórz link ponownie i użyj kilku niezwiązanych ze sobą słów.</p>", 400)
            _replace_password(db, owner, password)
        else:
            if (not _live_session(db, owner.id, challenge.session_id, challenge.legacy_session_digest)
                    or not _password_matches(owner, password)):
                return _invalid_link()
            owner.email = challenge.target_email
            owner.email_verified_at = now
            db.execute(delete(AccountChallenge).where(
                AccountChallenge.user_id == owner.id,
                AccountChallenge.id != challenge.id,
                AccountChallenge.purpose.in_(("verify_email", "reset_password", "change_email")),
            ))
        if action != "reset":  # Password replacement removes all outstanding reset challenges.
            challenge.used_at = now
        db.commit()
    except IntegrityError:
        db.rollback()
        return _invalid_link(action)
    if action == "verify":
        return _page("Adres e-mail potwierdzony!", "<p>Wróć do aplikacji Activity App.</p>")
    return _page("Gotowe", "<p>Operacja została zapisana. Wróć do aplikacji Activity App.</p>")


@router.post("/email/action/{action}", response_class=HTMLResponse)
async def confirm_action(action: str, request: Request, db: DB):
    values = await _form(request)
    token, password = values.get("token", ""), values.get("password", "")
    if action not in PURPOSE or not TOKEN.fullmatch(token):
        return _invalid_link(action)
    if action not in {"verify", "reset"} and not 1 <= len(password) <= 128:
        return _invalid_link(action)
    if not limiter.hit(confirm_ip_limit, "account-confirm", _ip(request)) or not limiter.hit(
        sensitive_limit, "account-link", _digest(token),
    ):
        return _page("Za dużo prób", "<p>Spróbuj ponownie później.</p>", 429)
    if action == "reset":
        try:
            NewPassword(password=password)
        except ValidationError:
            return _page("Sprawdź długość hasła",
                         f"<p>Otwórz link ponownie i wpisz od {MIN_NEW_PASSWORD} do 128 znaków.</p>", 400)
    # Database operations and Argon2id are blocking.
    decline = action == "verify" and values.get("decision") == "decline"
    return await run_in_threadpool(_confirm, db, action, token, password, decline)
