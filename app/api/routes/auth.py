from datetime import datetime, timezone
from secrets import token_urlsafe
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from limits import RateLimitItemPerHour, RateLimitItemPerMinute
from limits.storage import MemoryStorage
from limits.strategies import MovingWindowRateLimiter
from pwdlib import PasswordHash
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import AccessToken, AuthSession, DeviceSession, User
from app.schemas.auth import LoginCredentials, RefreshCredentials, SessionRead, UserRead
from app.services.device_auth import IDLE_LIFETIME, digest as _digest, issue_session, revoke_all, revoke_family, rotate


class AuthRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                response = await handler(request)
            except RequestValidationError:
                # Validation errors must never echo credentials from the request body.
                response = JSONResponse({"detail": "Invalid authentication data."}, 422)
            response.headers["Cache-Control"] = "no-store"
            return response

        return handle


router = APIRouter(prefix="/auth", tags=["auth"], route_class=AuthRoute)
password_hasher = PasswordHash.recommended()
dummy_hash = password_hasher.hash(token_urlsafe(32))

# Suitable for one local process. Use shared storage before running multiple workers.
rate_storage = MemoryStorage()
limiter = MovingWindowRateLimiter(rate_storage)
login_ip_limit = RateLimitItemPerMinute(20)
login_pair_limit = RateLimitItemPerMinute(5)
register_ip_limit = RateLimitItemPerHour(10)

DB = Annotated[Session, Depends(get_db)]
bearer = HTTPBearer(auto_error=False)
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(401, detail, headers={"WWW-Authenticate": "Bearer"})


def _too_many_attempts(retry_after: int) -> HTTPException:
    return HTTPException(
        429, "Too many attempts. Try again later.",
        headers={"Retry-After": str(retry_after)},
    )


def _active_session(credentials: Credentials, db: DB) -> tuple[DeviceSession | AuthSession, User]:
    if credentials is None or len(credentials.credentials) != 43:
        raise _unauthorized("Invalid or expired session.")
    token_digest = _digest(credentials.credentials)
    now = datetime.now(timezone.utc)
    device = db.execute(select(DeviceSession, User)
        .join(AccessToken, AccessToken.session_id == DeviceSession.id)
        .join(User, User.id == DeviceSession.user_id)
        .where(
            AccessToken.token_digest == token_digest, AccessToken.expires_at > now,
            DeviceSession.revoked_at.is_(None), User.status == "active",
            func.coalesce(DeviceSession.last_refreshed_at, DeviceSession.created_at) > now - IDLE_LIFETIME,
        )).first()
    if device is not None:
        return device[0], device[1]

    # Device sessions replace legacy issuance. Existing Bearer sessions can expire naturally.
    session = db.execute(
        select(AuthSession, User)
        .join(User, User.id == AuthSession.user_id)
        .where(
            AuthSession.token_digest == _digest(credentials.credentials),
            AuthSession.expires_at > datetime.now(timezone.utc),
            User.status == "active",
        )
    ).first()
    if session is None:
        raise _unauthorized("Invalid or expired session.")
    return session[0], session[1]


CurrentSession = Annotated[tuple[DeviceSession | AuthSession, User], Depends(_active_session)]


def _current_user(current: CurrentSession, response: Response) -> User:
    response.headers["Cache-Control"] = "private, no-store"
    return current[1]


CurrentUser = Annotated[User, Depends(_current_user)]


@router.post("/login", response_model=SessionRead)
def login(data: LoginCredentials, request: Request, db: DB) -> SessionRead:
    email = data.email.casefold()
    ip = _ip(request)
    if not limiter.hit(login_ip_limit, "login-ip", ip) or not limiter.hit(
        login_pair_limit, "login-pair", ip, _digest(email)
    ):
        raise _too_many_attempts(login_ip_limit.get_expiry())

    user = db.scalar(select(User).where(User.email == email).with_for_update())
    credential = user.password_credential if user is not None else None
    password_hash = credential.password_hash if credential is not None else dummy_hash
    valid = password_hasher.verify(data.password.get_secret_value(), password_hash)
    if not valid or user is None or credential is None or user.status != "active":
        raise _unauthorized("Invalid email or password.")

    return issue_session(db, user)


@router.post("/refresh", response_model=SessionRead)
def refresh(data: RefreshCredentials, request: Request, db: DB) -> SessionRead:
    limit = RateLimitItemPerMinute(120)
    if not limiter.hit(limit, "refresh-ip", _ip(request)):
        raise _too_many_attempts(limit.get_expiry())
    return rotate(db, data.refresh_token.get_secret_value(), data.attempt_id.get_secret_value())


@router.get("/me", response_model=UserRead)
def me(current: CurrentSession) -> User:
    return current[1]


@router.post("/logout", status_code=204, response_class=Response)
def logout(current: CurrentSession, db: DB) -> Response:
    db.execute(select(User.id).where(User.id == current[1].id).with_for_update())
    session = current[0]
    if isinstance(session, DeviceSession):
        device = db.scalar(select(DeviceSession).where(DeviceSession.id == session.id)
                           .with_for_update().execution_options(populate_existing=True))
        if device is not None and device.revoked_at is None:
            revoke_family(db, device, datetime.now(timezone.utc))
    else:
        db.execute(delete(AuthSession).where(AuthSession.token_digest == session.token_digest))
    db.commit()
    return Response(status_code=204)


@router.post("/logout-all", status_code=204, response_class=Response)
def logout_all(current: CurrentSession, db: DB) -> Response:
    db.execute(select(User.id).where(User.id == current[1].id).with_for_update())
    session = current[0]
    if isinstance(session, DeviceSession):
        live = db.scalar(select(DeviceSession.id).where(
            DeviceSession.id == session.id, DeviceSession.revoked_at.is_(None),
        ))
    else:
        live = db.get(AuthSession, session.token_digest, populate_existing=True)
    if live is None:
        raise _unauthorized("Invalid or expired session.")
    revoke_all(db, current[1].id, datetime.now(timezone.utc))
    db.commit()
    return Response(status_code=204)
