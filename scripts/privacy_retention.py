"""Dry run by default. No retention period is implied by expiry."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from sqlalchemy import delete, func, or_, select, update

from app.models import (
    AccessToken, AccountChallenge, AuthSession, DeviceSession, PendingRegistration,
    RecommendationBatch, RefreshToken,
)
from app.services.device_auth import IDLE_LIFETIME
from app.api.routes.recommendations import HISTORY_TTL


def cleanup(db, rules, now):
    if db.get_bind().dialect.name != "postgresql":
        raise ValueError("PostgreSQL required")
    result = {}
    for key, days in rules.items():
        if type(days) is not int or days < 0:
            raise ValueError("Expected whole non-negative days after technical expiry")
        cutoff = now - timedelta(days=days)
        conditions = {
            "challenges": (AccountChallenge, AccountChallenge.expires_at <= cutoff),
            "registrations": (PendingRegistration, (PendingRegistration.expires_at <= cutoff) &
                ~select(AccountChallenge.id).where(
                    AccountChallenge.registration_id == PendingRegistration.id).exists()),
            "legacy": (AuthSession, (AuthSession.expires_at <= cutoff) &
                ~select(AccountChallenge.id).where(
                    AccountChallenge.legacy_session_digest == AuthSession.token_digest).exists()),
            "access": (AccessToken, AccessToken.expires_at <= cutoff),
            "devices": (DeviceSession, or_(DeviceSession.revoked_at <= cutoff,
                func.coalesce(DeviceSession.last_refreshed_at, DeviceSession.created_at)
                <= cutoff - IDLE_LIFETIME) &
                ~select(AccountChallenge.id).where(AccountChallenge.session_id == DeviceSession.id).exists()),
            "batches": (RecommendationBatch, RecommendationBatch.created_at <= cutoff - HISTORY_TTL),
        }
        if key == "recovery":
            statement = update(RefreshToken).where(
                RefreshToken.recovery_until <= cutoff, RefreshToken.recovery_response.is_not(None)
            ).values(recovery_response=None)
        else:
            model, predicate = conditions[key]
            statement = delete(model).where(predicate)
        result[key] = db.execute(statement.execution_options(synchronize_session=False)).rowcount
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("rules", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    approval = json.loads(args.rules.read_text())
    if not approval.get("approval_id") or not approval.get("days_after_expiry"):
        parser.error("Provide the recorded approval and the approved rules")
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        if db.scalar(select(func.current_database())) != approval["database"]:
            parser.error("Unexpected database")
        counts = cleanup(db, approval["days_after_expiry"], datetime.now(timezone.utc))
        if args.apply:
            db.commit()
        else:
            db.rollback()
        print("applied" if args.apply else "rolled back", counts)


if __name__ == "__main__":
    main()
