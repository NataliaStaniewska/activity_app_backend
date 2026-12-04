from datetime import datetime, timedelta, timezone
from hashlib import sha256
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
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.user import AuthSession, User
from app.schemas.auth import LoginCredentials, RegistrationCredentials, SessionRead, UserRead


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
session_lifetime = timedelta(hours=24)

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


def _digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(401, detail, headers={"WWW-Authenticate": "Bearer"})


def _too_many_attempts(retry_after: int) -> HTTPException:
    return HTTPException(
        429, "Too many attempts. Try again later.",
        headers={"Retry-After": str(retry_after)},
    )


def _active_session(credentials: Credentials, db: DB) -> tuple[AuthSession, User]:
    if credentials is None or len(credentials.credentials) != 43:
        raise _unauthorized("Invalid or expired session.")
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


CurrentSession = Annotated[tuple[AuthSession, User], Depends(_active_session)]


def _current_user(current: CurrentSession, response: Response) -> User:
    response.headers["Cache-Control"] = "private, no-store"
    return current[1]


CurrentUser = Annotated[User, Depends(_current_user)]


@router.post("/register", status_code=202, response_class=Response)
def register(data: RegistrationCredentials, request: Request, db: DB) -> Response:
    if not limiter.hit(register_ip_limit, "register", _ip(request)):
        raise _too_many_attempts(register_ip_limit.get_expiry())
    email = data.email.casefold()
    user = User(email=email, password_hash=password_hasher.hash(data.password.get_secret_value()))
    try:
        db.add(user)
        db.commit()
    except IntegrityError:
        db.rollback()
        if db.scalar(select(User.id).where(User.email == email)) is None:
            raise
    # Both a new registration and an existing email get the same response.
    return Response(status_code=202)


@router.post("/login", response_model=SessionRead)
def login(data: LoginCredentials, request: Request, db: DB) -> SessionRead:
    email = data.email.casefold()
    ip = _ip(request)
    if not limiter.hit(login_ip_limit, "login-ip", ip) or not limiter.hit(
        login_pair_limit, "login-pair", ip, _digest(email)
    ):
        raise _too_many_attempts(login_ip_limit.get_expiry())

    user = db.scalar(select(User).where(User.email == email))
    password_hash = user.password_hash if user is not None else dummy_hash
    valid = password_hasher.verify(data.password.get_secret_value(), password_hash)
    if not valid or user is None or user.status != "active":
        raise _unauthorized("Invalid email or password.")

    token = token_urlsafe(32)
    now = datetime.now(timezone.utc)
    db.execute(delete(AuthSession).where(
        AuthSession.user_id == user.id, AuthSession.expires_at <= now,
    ))
    db.add(AuthSession(token_digest=_digest(token), user_id=user.id, expires_at=now + session_lifetime))
    db.commit()
    return SessionRead(access_token=token, user=UserRead.model_validate(user))


@router.get("/me", response_model=UserRead)
def me(current: CurrentSession) -> User:
    return current[1]


@router.post("/logout", status_code=204, response_class=Response)
def logout(current: CurrentSession, db: DB) -> Response:
    db.execute(delete(AuthSession).where(AuthSession.token_digest == current[0].token_digest))
    db.commit()
    return Response(status_code=204)
