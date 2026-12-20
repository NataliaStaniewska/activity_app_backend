"""Device-bound Google login and reauthenticated account linking."""

from base64 import urlsafe_b64encode
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from hmac import compare_digest
from secrets import token_urlsafe
from urllib.parse import urlencode
from uuid import UUID

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from limits import RateLimitItemPerMinute
from pydantic import BaseModel, EmailStr, Field, SecretStr, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.routes.account_email import CurrentPassword, _live_session, _lock_user, _reauthenticate
from app.api.routes.auth import AuthRoute, CurrentSession, DB, _ip, _too_many_attempts, limiter
from app.models import AccountChallenge, DeviceSession, ExternalIdentity, User
from app.schemas.auth import SessionRead
from app.services.device_auth import digest, issue_session, recovery_cipher
from app.services.google_identity import GOOGLE_ISSUER, exchange_google_code, google_config

router = APIRouter(prefix="/auth/google", tags=["auth"], route_class=AuthRoute)
start_limit = RateLimitItemPerMinute(10)
poll_limit = RateLimitItemPerMinute(60)
email_type = TypeAdapter(EmailStr)
LIFETIME = timedelta(minutes=5)
APP_CALLBACK = "com.natalia.myactivityapp2026.oauth://google"


class OAuthStart(BaseModel):
    attempt_id: UUID
    proof: str
    authorization_url: str


class OAuthProof(BaseModel):
    attempt_id: UUID
    proof: SecretStr = Field(min_length=43, max_length=43)
    handoff: SecretStr = Field(min_length=43, max_length=43)


def _rate(request, limit, action):
    if not limiter.hit(limit, action, _ip(request)):
        raise _too_many_attempts(limit.get_expiry())


def _begin(db, request, *, device=None, operation=None):
    config = google_config()
    recovery_cipher()
    _rate(request, start_limit, "google-start")
    state, nonce, proof = (token_urlsafe(32) for _ in range(3))
    challenge = urlsafe_b64encode(sha256(proof.encode()).digest()).decode().rstrip("=")
    attempt = AccountChallenge(
        provider="google", purpose="provider_reauth" if operation else ("provider_link" if device else "provider_login"),
        operation=operation,
        user_id=device.user_id if device else None, session_id=device.id if device else None,
        secret_digest=digest(state), nonce_digest=digest(nonce), oauth_proof_digest=digest(proof),
        expires_at=datetime.now(timezone.utc) + LIFETIME,
    )
    db.add(attempt)
    db.commit()
    return OAuthStart(attempt_id=attempt.id, proof=proof, authorization_url=config.authorization_url(
        state=state, nonce=nonce, challenge=challenge,
    ))


@router.post("/start", response_model=OAuthStart)
def start(request: Request, db: DB):
    return _begin(db, request)


@router.post("/link/start", response_model=OAuthStart)
def start_link(data: CurrentPassword, request: Request, current: CurrentSession, db: DB):
    google_config()
    if not isinstance(current[0], DeviceSession):
        raise HTTPException(409, "Sign in again before linking Google.")
    _reauthenticate(db, request, current, data)
    return _begin(db, request, device=current[0])


@router.get("/callback", include_in_schema=False)
def callback(request: Request, db: DB, state: str = "", code: str = "", error: str = ""):
    _rate(request, poll_limit, "google-callback")
    result = {"error": "cancelled" if error == "access_denied" else "invalid"}
    if len(state) == 43 and (0 < len(code) <= 4096 or error == "access_denied"):
        attempt = db.scalar(select(AccountChallenge).where(
            AccountChallenge.secret_digest == digest(state), AccountChallenge.provider == "google",
            AccountChallenge.oauth_proof_digest.is_not(None), AccountChallenge.used_at.is_(None),
            AccountChallenge.oauth_code.is_(None),
            AccountChallenge.expires_at > datetime.now(timezone.utc),
        ).with_for_update())
        if attempt:
            if error == "access_denied":
                attempt.used_at = datetime.now(timezone.utc)
            elif not error:
                handoff = token_urlsafe(32)
                attempt.oauth_code = recovery_cipher().encrypt(code.encode())
                attempt.oauth_return_digest = digest(handoff)
                result = {"attempt_id": str(attempt.id), "handoff": handoff}
            db.commit()
    return RedirectResponse(
        APP_CALLBACK + "?" + urlencode(result), status_code=303,
        headers={"Referrer-Policy": "no-referrer"},
    )


def _claim(db, data, request, purpose):
    google_config()
    _rate(request, poll_limit, "google-finish")
    proof = data.proof.get_secret_value()
    attempt = db.scalar(select(AccountChallenge).where(
        AccountChallenge.id == data.attempt_id, AccountChallenge.provider == "google",
        AccountChallenge.purpose == purpose, AccountChallenge.used_at.is_(None),
        AccountChallenge.expires_at > datetime.now(timezone.utc),
    ).with_for_update())
    if (not attempt or attempt.oauth_code is None
            or not compare_digest(attempt.oauth_proof_digest or "", digest(proof))
            or not compare_digest(attempt.oauth_return_digest or "", digest(data.handoff.get_secret_value()))):
        raise HTTPException(410, "Google sign-in attempt is unavailable.")
    return attempt, proof


def _identity(db, attempt, proof):
    config = google_config()
    try:
        code = recovery_cipher().decrypt(attempt.oauth_code).decode()
        claims = exchange_google_code(config, code, proof)
        nonce, subject = claims.get("nonce"), claims.get("sub")
        if (not isinstance(nonce, str) or not compare_digest(digest(nonce), attempt.nonce_digest)
                or not isinstance(subject, str) or not 1 <= len(subject) <= 255):
            raise HTTPException(400, "Invalid Google credentials.")
    except (InvalidToken, UnicodeDecodeError):
        attempt.used_at = datetime.now(timezone.utc)
        attempt.oauth_code = None
        db.commit()
        raise HTTPException(400, "Invalid Google credentials.") from None
    except HTTPException as error:
        if error.status_code != 503:
            attempt.used_at = datetime.now(timezone.utc)
            attempt.oauth_code = None
            db.commit()
        raise
    attempt.used_at = datetime.now(timezone.utc)
    attempt.oauth_code = None
    identity = db.scalar(select(ExternalIdentity).where(
        ExternalIdentity.provider == "google", ExternalIdentity.issuer == GOOGLE_ISSUER,
        ExternalIdentity.subject == subject,
    ))
    return claims, subject, identity


def _new_email(claims):
    try:
        email = email_type.validate_python(claims.get("email")).casefold()
    except ValidationError:
        return None
    # Google only vouches for current ownership of Gmail and Workspace addresses.
    hosted_domain = claims.get("hd")
    authoritative = email.endswith("@gmail.com") or (isinstance(hosted_domain, str) and bool(hosted_domain))
    return email if len(email) <= 254 and authoritative and claims.get("email_verified") is True else None


def _reject_conflict(db, detail):
    db.commit()
    raise HTTPException(409, detail)


@router.post("/finish", response_model=SessionRead, responses={410: {}})
def finish(data: OAuthProof, request: Request, db: DB):
    attempt, proof = _claim(db, data, request, "provider_login")
    claims, subject, identity = _identity(db, attempt, proof)
    now = datetime.now(timezone.utc)
    try:
        if identity:
            user = _lock_user(db, identity.user_id)
            if user is None:
                db.commit()
                raise HTTPException(403, "Google sign-in is unavailable for this account.")
            identity.last_used_at = now
        else:
            email = _new_email(claims)
            if email is None:
                _reject_conflict(db, "google_email_requires_verified_contact")
            if db.scalar(select(User.id).where(User.email == email)):
                _reject_conflict(db, "google_email_conflict")
            user = User(email=email, email_verified_at=now)
            db.add(user)
            db.flush()
            db.add(ExternalIdentity(user_id=user.id, provider="google", issuer=GOOGLE_ISSUER,
                                    subject=subject, last_used_at=now))
        # A completed login challenge has no user FK. Consume it in the same transaction.
        db.delete(attempt)
        return issue_session(db, user)
    except IntegrityError:
        db.rollback()
        # A concurrent creation won. This code has already been exchanged by Google.
        raise HTTPException(409, "google_identity_conflict") from None


@router.post("/link/finish", status_code=204, response_class=Response, responses={410: {}})
def finish_link(data: OAuthProof, request: Request, current: CurrentSession, db: DB):
    attempt, proof = _claim(db, data, request, "provider_link")
    device, account = current
    if (not isinstance(device, DeviceSession) or device.id != attempt.session_id
            or account.id != attempt.user_id):
        raise HTTPException(410, "Google sign-in attempt is unavailable.")
    user = _lock_user(db, account.id)
    if user is None or not _live_session(db, user.id, session_id=device.id):
        raise HTTPException(401, "Invalid or expired session.")
    _, subject, identity = _identity(db, attempt, proof)
    if identity and identity.user_id != user.id:
        _reject_conflict(db, "google_identity_conflict")
    if identity is None:
        if db.scalar(select(ExternalIdentity.id).where(
            ExternalIdentity.provider == "google", ExternalIdentity.user_id == user.id,
        )):
            _reject_conflict(db, "google_identity_conflict")
        db.add(ExternalIdentity(user_id=user.id, provider="google", issuer=GOOGLE_ISSUER, subject=subject))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "google_identity_conflict") from None
    return Response(status_code=204)
