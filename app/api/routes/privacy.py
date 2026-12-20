"""Owner-only decisions and atomic account erasure."""
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import delete, select

from app.api.routes import google_auth
from app.api.routes.account_email import _live_session, _lock_user, _reauthenticate, _session_fields
from app.api.routes.auth import AuthRoute, CurrentSession, DB
from app.core.privacy import PURPOSES, notice, policy
from app.models import (
    ActivityEntry, ConsentEvent, DeviceSession, PendingRegistration, RecommendationBatch, User,
)

router = APIRouter(prefix="/auth", route_class=AuthRoute, tags=["privacy"])


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope: Literal["journal", "recommendations"]
    decision: Literal["grant", "refuse", "withdraw"]
    version: str = Field(min_length=1, max_length=64)


class DeletePassword(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation: Literal["DELETE"]
    current_password: SecretStr = Field(min_length=1, max_length=128)


class DeleteGoogle(google_auth.OAuthProof):
    model_config = ConfigDict(extra="forbid")
    confirmation: Literal["DELETE"]


def _owner(db, current):
    session, account = current
    owner = _lock_user(db, account.id)
    if owner is None or not _live_session(db, owner.id, **_session_fields(session)):
        raise HTTPException(401, "Session expired")
    return owner


def _latest(db, uid, scope):
    return db.scalar(select(ConsentEvent).where(
        ConsentEvent.user_id == uid, ConsentEvent.scope == scope,
    ).order_by(ConsentEvent.id.desc()).limit(1))


def _granted(db, uid, scope, version):
    event = _latest(db, uid, scope)
    return bool(event and event.decision == "grant" and event.version == version)


def _require(db, current, scopes):
    p = policy()
    if p is None:
        return
    owner = _owner(db, current)
    if not all(_granted(db, owner.id, scope, p.version) for scope in scopes):
        raise HTTPException(403, "consent_required")


def require_journal(db: DB, current: CurrentSession):
    _require(db, current, ("journal",))


def require_personalization(db: DB, current: CurrentSession):
    _require(db, current, PURPOSES)


@router.get("/privacy")
def information():
    return notice(policy())


@router.get("/consents")
def status(db: DB, current: CurrentSession):
    p = policy()
    result = notice(p)
    result["decisions"] = {}
    if p:
        owner = _owner(db, current)
        for scope in PURPOSES:
            last = _latest(db, owner.id, scope)
            result["decisions"][scope] = {
                "active": bool(last and last.decision == "grant" and last.version == p.version),
                "decision": last.decision if last else None,
                "version": last.version if last else None,
                "at": last.created_at if last else None,
            }
    return result


@router.post("/consents", status_code=204)
def decide(data: Decision, current: CurrentSession, db: DB):
    p = policy()
    if p is None or p.version != data.version:
        raise HTTPException(409, "Read the current approved notice")
    uid = _owner(db, current).id
    scope = data.scope
    if data.decision == "grant" and scope == "recommendations" and not _granted(
        db, uid, "journal", p.version
    ):
        raise HTTPException(409, "Journal consent required first")
    last = _latest(db, uid, scope)
    previous_grant = last is not None and last.decision == "grant"
    if previous_grant and data.decision == "refuse":
        raise HTTPException(409, "Explicit withdrawal required")
    if data.decision == "withdraw":
        if not previous_grant:
            raise HTTPException(409, "No existing grant")
        db.execute(delete(RecommendationBatch).where(RecommendationBatch.user_id == uid))
        if scope == "journal":
            db.execute(delete(ActivityEntry).where(ActivityEntry.user_id == uid))
            related = _latest(db, uid, "recommendations")
            if related and related.decision == "grant":
                db.add(ConsentEvent(user_id=uid, scope="recommendations",
                                    decision="withdraw", version=p.version))
    if not last or last.version != p.version or last.decision != data.decision:
        db.add(ConsentEvent(user_id=uid, scope=scope, version=p.version, decision=data.decision))
    db.commit()
    return Response(status_code=204)


def _erase(db, owner):
    # PostgreSQL cascades the join tables, sessions, challenges and preferences.
    # Neither activities nor pending registrations have a cascading owner FK.
    uid = owner.id
    # Persist the consumed Google challenge before its owning session cascades.
    db.flush()
    db.execute(delete(ActivityEntry).where(ActivityEntry.user_id == uid))
    db.execute(delete(PendingRegistration).where(
        (PendingRegistration.verified_user_id == uid) |
        ((PendingRegistration.verified_user_id.is_(None)) &
         (PendingRegistration.email == owner.email))
    ))
    db.execute(delete(User).where(User.id == uid))
    db.commit()
    return Response(status_code=204)


@router.post("/account/delete", status_code=204)
def delete_password(data: DeletePassword, request: Request, current: CurrentSession, db: DB):
    owner = _reauthenticate(db, request, current, data)
    return _erase(db, owner)


@router.post("/google/delete/start", response_model=google_auth.OAuthStart)
def start_delete(request: Request, current: CurrentSession, db: DB):
    if not isinstance(current[0], DeviceSession):
        raise HTTPException(409, "Sign in again")
    return google_auth._begin(db, request, device=current[0], operation="delete_account")


@router.post("/google/delete/finish", status_code=204)
def finish_delete(data: DeleteGoogle, request: Request, current: CurrentSession, db: DB):
    owner = _owner(db, current)
    attempt, proof = google_auth._claim(db, data, request, "provider_reauth")
    if (attempt.operation != "delete_account" or attempt.user_id != owner.id
            or not isinstance(current[0], DeviceSession) or attempt.session_id != current[0].id):
        raise HTTPException(410, "Invalid deletion attempt")
    _, _, identity = google_auth._identity(db, attempt, proof)
    if identity is None or identity.user_id != owner.id:
        db.commit()
        raise HTTPException(403, "Wrong Google account")
    return _erase(db, owner)
