"""Integration coverage for an explicitly provisioned empty PostgreSQL 16 database."""

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.routes.auth import password_hasher
from app.db.session import get_db
from app.main import app


def test_account_auth_upgrade_preserves_users_sessions_and_private_data(monkeypatch, captured_account_mail):
    url = os.getenv("ACCOUNT_AUTH_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set ACCOUNT_AUTH_TEST_DATABASE_URL to an empty isolated PostgreSQL 16 database.")
    target = sa.make_url(url)
    assert target.get_backend_name() == "postgresql"
    assert target.host in {"127.0.0.1", "localhost"}
    assert target.database.startswith("activity_auth_test_")
    engine = sa.create_engine(target)
    try:
        with engine.connect() as connection:
            assert connection.dialect.server_version_info[0] == 16
            assert connection.scalar(sa.text("select current_database()")) == target.database
            assert not sa.inspect(connection).get_table_names()
        monkeypatch.setenv("DATABASE_URL", url)
        root = Path(__file__).resolve().parents[1]
        config = Config(str(root / "alembic.ini"))
        config.set_main_option("script_location", str(root / "alembic"))
        command.upgrade(config, "20261122_09")

        old = sa.MetaData()
        old.reflect(engine)
        user_id, other_id = uuid4(), uuid4()
        now = datetime.now(timezone.utc)
        password = "a synthetic integration password"
        digest = password_hasher.hash(password)
        token = token_urlsafe(32)
        with engine.begin() as connection:
            def insert(table, **values):
                connection.execute(old.tables[table].insert().values(**values))

            insert("users", id=user_id, email="existing@example.com", password_hash=digest,
                   interests_onboarding_completed=True)
            insert("users", id=other_id, email="other@example.com", password_hash=digest)
            insert("auth_sessions", user_id=user_id, token_digest=sha256(token.encode()).hexdigest(),
                   expires_at=now + timedelta(hours=1))
            insert("activities", id=1, user_id=user_id, activity_name="Spacer", date=now,
                   is_archived=False, categories=["relaxation"], emotions=["joy"], location_type="outdoor",
                   company_type="alone", mood_after=4, rating=5)
            insert("tags", id=1, code="synthetic", label="Synthetic")
            insert("user_tag_preferences", user_id=user_id, tag_id=1)
            insert("user_feature_preferences", user_id=user_id, kind="location", value="outdoor")
            insert("saved_activities", id=1, user_id=user_id, name="Spacer",
                   from_recommendation=False, manual_name_key="spacer")
            preserved = ("auth_sessions", "activities", "user_tag_preferences",
                         "user_feature_preferences", "saved_activities")
            snapshots = {name: connection.execute(sa.select(old.tables[name])).all() for name in preserved}

        command.upgrade(config, "20261209_14")
        migrated = sa.MetaData()
        migrated.reflect(engine)
        tables = migrated.tables
        with engine.connect() as connection:
            assert connection.scalar(sa.select(tables["alembic_version"].c.version_num)) == "20261209_14"
            for name in preserved:
                assert connection.execute(sa.select(tables[name])).all() == snapshots[name]
            users = tables["users"]
            assert "password_hash" not in users.c
            assert connection.execute(sa.select(
                users.c.id, users.c.email, users.c.interests_onboarding_completed, users.c.email_verified_at,
            ).where(users.c.id == user_id)).one() == (user_id, "existing@example.com", True, None)
            credentials = tables["password_credentials"]
            assert connection.scalar(sa.select(credentials.c.password_hash).where(
                credentials.c.user_id == user_id,
            )) == digest

        with pytest.raises(sa.exc.IntegrityError, match="fk_account_challenges_session_owner"):
            with engine.begin() as connection:
                device_id = uuid4()
                connection.execute(tables["device_sessions"].insert().values(id=device_id, user_id=user_id))
                connection.execute(tables["account_challenges"].insert().values(
                    id=uuid4(), user_id=other_id, session_id=device_id, purpose="reauth",
                    operation="delete_account", secret_digest="c" * 64, expires_at=now,
                ))

        with engine.begin() as connection:
            devices = tables["device_sessions"]
            tokens = tables["refresh_tokens"]
            device_id = uuid4()
            connection.execute(devices.insert().values(id=device_id, user_id=user_id))
            connection.execute(tokens.insert(), [
                {"session_id": device_id, "generation": 0, "token_digest": "a" * 64, "used_at": now},
                {"session_id": device_id, "generation": 1, "token_digest": "b" * 64, "used_at": None},
            ])
            connection.execute(tokens.update().where(
                tokens.c.session_id == device_id, tokens.c.generation == 0,
            ).values(successor_generation=1, attempt_digest="c" * 64,
                     recovery_until=now + timedelta(seconds=60)))
            connection.execute(devices.delete().where(devices.c.id == device_id))
            assert connection.scalar(sa.select(sa.func.count()).select_from(tokens)) == 0

        def migrated_database():
            with Session(engine) as session:
                yield session

        with monkeypatch.context() as override:
            override.setitem(app.dependency_overrides, get_db, migrated_database)
            with TestClient(app) as client:
                legacy_headers = {"Authorization": f"Bearer {token}"}
                assert client.get("/auth/me", headers=legacy_headers).json()["id"] == str(user_id)
                assert [entry["id"] for entry in client.get("/activities", headers=legacy_headers).json()] == [1]
                for email, expected_id in (("existing@example.com", user_id), ("other@example.com", other_id)):
                    response = client.post("/auth/login", json={"email": email, "password": password})
                    assert response.status_code == 200
                    assert response.json()["user"]["id"] == str(expected_id)
                other_headers = {"Authorization": 'Bearer ' + response.json()["access_token"]}
                assert client.get("/activities", headers=other_headers).json() == []
                new_email = "parallel@example.com"
                registration = client.post("/auth/register", json={"email": new_email, "password": password})
                assert registration.status_code == 202
                proof = {key: registration.json()[key] for key in ("registration_id", "device_secret")}
                code = captured_account_mail[-1][2].split("#")[1].splitlines()[0]

                start = Barrier(2, timeout=5)

                def redeem(_):
                    start.wait()
                    return client.post("/auth/email/action/verify", data={
                        "token": code,
                    }).status_code

                with ThreadPoolExecutor(max_workers=2) as pool:
                    assert sorted(pool.map(redeem, range(2))) == [200, 400]

                def exchange(_):
                    start.wait()
                    return client.post("/auth/registration/session", json=proof).status_code

                with ThreadPoolExecutor(max_workers=2) as pool:
                    assert sorted(pool.map(exchange, range(2))) == [200, 410]

                assert client.post("/auth/email/change/request", headers=legacy_headers, json={
                    "email": "migrated-new@example.com", "current_password": password,
                }).status_code == 202
                change_code = captured_account_mail[-1][2].split("#")[1].splitlines()[0]
                assert client.post("/auth/email/action/change", data={
                    "token": change_code, "password": password,
                }).status_code == 200
                assert client.get("/auth/me", headers=legacy_headers).json()["email"] == "migrated-new@example.com"

                login = client.post("/auth/login", json={"email": new_email, "password": password}).json()
                refresh = {"refresh_token": login["refresh_token"], "attempt_id": token_urlsafe(32)}

                def renew(_):
                    start.wait()
                    return client.post("/auth/refresh", json=refresh)

                with ThreadPoolExecutor(max_workers=2) as pool:
                    first, second = pool.map(renew, range(2))
                assert first.status_code == second.status_code == 200 and first.json() == second.json()

                assert client.post("/auth/password/reset/request", json={"email": new_email}).status_code == 202
                reset_code = captured_account_mail[-1][2].split("#")[1].splitlines()[0]
                rotated = {"refresh_token": first.json()["refresh_token"], "attempt_id": token_urlsafe(32)}

                def reset():
                    start.wait()
                    return client.post("/auth/email/action/reset", data={
                        "token": reset_code, "password": "a different local test password",
                    })

                def renew_during_reset():
                    start.wait()
                    return client.post("/auth/refresh", json=rotated)

                with ThreadPoolExecutor(max_workers=2) as pool:
                    reset_result = pool.submit(reset)
                    refresh_result = pool.submit(renew_during_reset)
                    assert reset_result.result().status_code == 200
                    response = refresh_result.result()
                assert response.status_code in {200, 401}
                if response.status_code == 200:
                    stale = {"Authorization": "Bearer " + response.json()["access_token"]}
                    assert client.get("/auth/me", headers=stale).status_code == 401
                assert client.post("/auth/refresh", json=rotated).status_code == 401
                assert client.post("/auth/login", json={"email": new_email, "password": password}).status_code == 401


    finally:
        engine.dispose()
