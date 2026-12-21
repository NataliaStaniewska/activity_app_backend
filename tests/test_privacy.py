"""Run against a fresh, isolated PostgreSQL 16 database only."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session, sessionmaker

from app.db.session import get_db
from app.main import app
from app.core.privacy import policy
from app.models import (
    AccessToken, AccountChallenge, ActivityEntry, CatalogActivity, ConsentEvent,
    DeviceSession, ExternalIdentity, PasswordCredential, PendingRegistration,
    RecommendationBatch, RefreshToken, SavedActivity, Tag, User,
    UserFeaturePreference, UserTagPreference,
)
from app.models.catalog import activity_tags
from scripts.privacy_retention import cleanup
from tests.test_catalog_recommendations_api import _candidate
from tests.test_device_sessions import EMAIL, PASSWORD, headers, login, proof
from tests.test_google_auth import callback, login_google, provider, proof as google_proof

DELETE = "/auth/account/delete"
CONFIRM = {"confirmation": "DELETE", "current_password": PASSWORD}
CREDENTIALS = {"email": EMAIL, "password": PASSWORD}


@pytest.fixture(scope="module")
def engine():
    url = os.getenv("PRIVACY_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires a new activity_privacy_test_* PostgreSQL database")
    target = sa.make_url(url)
    assert target.get_backend_name() == "postgresql" and target.host == "127.0.0.1"
    assert target.database.startswith("activity_privacy_test_")
    db = sa.create_engine(url)
    with db.connect() as c:
        assert c.scalar(sa.text("select current_database()")) == target.database
        assert not sa.inspect(c).get_table_names()
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("DATABASE_URL", url)
        command.upgrade(cfg, "20261209_15")
        with db.begin() as c:
            c.execute(sa.insert(User).values(id=uuid4(), email="migration@example.com"))
        command.upgrade(cfg, "head")
        with db.connect() as c:
            assert c.scalar(sa.select(User.email)) == "migration@example.com"
            assert c.scalar(sa.text("select version_num from alembic_version")) == "20261220_16"
            assert "consent_events" in sa.inspect(c).get_table_names()
    yield db
    db.dispose()


@pytest.fixture(autouse=True)
def pg(engine, monkeypatch):
    policy.cache_clear()
    monkeypatch.delenv("PRIVACY_CONFIG", raising=False)
    monkeypatch.setenv("PRIVACY_MODE", "synthetic")
    factory = sessionmaker(engine, expire_on_commit=False, autoflush=False)

    def override():
        with factory() as s:
            yield s

    monkeypatch.setitem(app.dependency_overrides, get_db, override)
    with engine.begin() as c:
        c.execute(sa.text("truncate users, pending_registrations, account_challenges, "
                          "catalog_activities, tags, activities cascade"))
    with factory() as s:
        try:
            yield s
        finally:
            policy.cache_clear()


@pytest.fixture
def approved(monkeypatch, tmp_path):
    path = tmp_path / "policy.json"
    values = dict(approved=True, version="test-v1", published="2026-12-20",
                  contact="contact@fixture.example.edu.pl", withdrawal="erase", health_basis="explicit_consent")
    for field in ("controller", "controller_address", "correspondence_basis", "dpo", "account_basis", "security_basis", "retention",
                  "recipients", "transfers", "consent_evidence"):
        values[field] = "Treść kontrolna " + field
    values["terms"] = dict(approved=True, version="reg-1", published="2026-12-20")
    for key in ("provider", "address", "eligibility", "requirements", "contract",
                "fees", "termination", "complaints", "changes"):
        values["terms"][key] = "Treść kontrolna " + key
    monkeypatch.setenv("APP_ENV", "user")
    monkeypatch.setenv("DATABASE_URL", os.environ["PRIVACY_TEST_DATABASE_URL"])
    path.write_text(json.dumps(values))
    monkeypatch.setenv("PRIVACY_MODE", "approved")
    monkeypatch.setenv("PRIVACY_CONFIG", str(path))
    return path


def decision(client, h, scope, choice, version=None):
    version = version or client.get("/auth/privacy").json()["version"]
    return client.post("/auth/consents", headers=h, json={
        "scope": scope, "decision": choice, "version": version,
    }).status_code


def test_draft_is_public_without_consent(client, register_verified):
    doc = client.get("/auth/privacy").json()
    assert not doc["approved"] and not doc["purposes"]
    assert not doc["terms"]["approved"] and "terms.provider" in doc["terms"]["sections"]["Usługodawca"]
    assert "controller" in doc["sections"]["Kto odpowiada za dane"]
    register_verified(CREDENTIALS)
    assert decision(client, headers(login(client)), "journal", "grant") == 409


def test_consent_scope_versions_and_erasure(pg, client, approved, register_verified, valid_activity):
    public = client.get("/auth/privacy").json()
    assert public["approved"] and public["terms"]["approved"]
    register_verified(CREDENTIALS)
    h = headers(login(client))
    old = public["version"]
    assert pg.scalar(sa.select(ConsentEvent)) is None
    assert old.startswith("test-v1-")
    assert client.get("/statistics", headers=h).status_code == 403
    assert decision(client, h, "journal", "refuse") == 204
    assert client.get("/activities", headers=h).status_code == 403
    assert client.post("/activities", headers=h, json=valid_activity).status_code == 403
    assert decision(client, h, "recommendations", "grant") == 409
    assert decision(client, h, "journal", "grant") == 204
    assert client.post("/activities", headers=h, json=valid_activity).status_code == 201
    assert client.post("/recommendations/generate", headers=h).status_code == 403
    assert decision(client, h, "recommendations", "grant") == 204
    uid = pg.scalar(sa.select(User.id))
    events = pg.scalars(sa.select(ConsentEvent).order_by(ConsentEvent.id)).all()
    assert [(e.scope, e.decision) for e in events] == [
        ("journal", "refuse"), ("journal", "grant"), ("recommendations", "grant"),
    ]
    assert all(e.user_id == uid and e.version == old and e.created_at for e in events)
    assert client.post("/recommendations/generate", headers=h).status_code == 200
    assert decision(client, h, "recommendations", "withdraw") == 204
    assert pg.scalar(sa.select(RecommendationBatch)) is None
    assert client.post("/recommendations/generate", headers=h).status_code == 403
    assert len(client.get("/activities", headers=h).json()) == 1
    assert decision(client, h, "recommendations", "grant") == 204
    policy.cache_clear()
    approved.write_text(approved.read_text().replace("test-v1", "test-v2"))
    assert client.get("/activities", headers=h).status_code == 403
    assert decision(client, h, "journal", "grant", old) == 409
    assert decision(client, h, "journal", "withdraw") == 204
    assert not pg.scalar(sa.select(ActivityEntry))
    assert client.get("/statistics", headers=h).status_code == 403
    state = client.get("/auth/consents", headers=h).json()["decisions"]
    assert all(not x["active"] and x["at"] and x["decision"] == "withdraw" for x in state.values())
    assert client.post(DELETE, json=CONFIRM, headers=h).status_code == 204
    assert pg.scalar(sa.select(ConsentEvent)) is None


def test_password_erasure_preserves_other_owner_and_catalog(pg, client, register_verified, valid_activity):
    register_verified(CREDENTIALS)
    first, second = login(client), login(client)
    h = headers(first)
    other = {**CREDENTIALS, "email": "second@example.com"}
    register_verified(other)
    b = headers(client.post("/auth/login", json=other).json())
    assert client.post("/activities", headers=b, json=valid_activity).status_code == 201
    uid = pg.scalar(sa.select(User.id).where(User.email == EMAIL))
    tag = Tag(code="nature", label="Przyroda")
    item = _candidate("walk", "physical_activity", tags=[tag])
    pg.add(item)
    pg.commit()
    assert client.post("/activities", headers=h, json={
        **valid_activity, "catalogActivityId": item.id, "tagIds": [tag.id],
    }).status_code == 201
    assert client.put("/users/me/interest-preferences", headers=h, json={"features":[
        {"kind":"tag","value":"nature"}, {"kind":"location","value":"outdoor"}]}).status_code == 200
    assert client.post("/recommendations/generate", headers=h).status_code == 200
    assert client.post("/saved-activities", headers=h,
                       json={"name":"Test","catalogActivityId":item.id}).status_code == 201
    client.post("/auth/password/reset/request", json={"email": EMAIL})
    assert client.post(DELETE, json=CONFIRM).status_code == 401
    assert client.post(DELETE, headers=b, json={**CONFIRM,"user_id":str(uid)}).status_code == 422
    assert client.post(DELETE, headers=h, json={"current_password":PASSWORD}).status_code == 422
    assert client.post(DELETE, headers=h, json={**CONFIRM,"current_password":"wrong"}).status_code == 403
    assert client.post(DELETE, headers=h, json=CONFIRM).status_code == 204
    for s in (first, second):
        assert client.get("/auth/me", headers=headers(s)).status_code == 401
        assert client.post("/auth/refresh", json=proof(s)).status_code == 401
    assert client.post("/auth/login", json=CREDENTIALS).status_code == 401
    for model in (ActivityEntry, PasswordCredential, DeviceSession, AccountChallenge, SavedActivity,
                  UserFeaturePreference, UserTagPreference, RecommendationBatch):
        assert pg.scalar(sa.select(model).where(model.user_id == uid)) is None
    assert pg.scalar(sa.select(PendingRegistration).where(PendingRegistration.email == EMAIL)) is None
    assert not pg.scalar(sa.select(activity_tags.c.activity_id))
    assert pg.scalar(sa.select(CatalogActivity.id)) == item.id and pg.scalar(sa.select(Tag.id)) == tag.id
    assert len(client.get("/activities", headers=b).json()) == 1
    register_verified(CREDENTIALS)
    assert client.get("/activities", headers=headers(login(client))).json() == []


def test_rollback(pg, client, register_verified, valid_activity, monkeypatch):
    register_verified(CREDENTIALS)
    h = headers(login(client))
    assert client.post("/activities", headers=h, json=valid_activity).status_code == 201
    with monkeypatch.context() as mp:
        def fail(_):
            raise RuntimeError("simulated failure")
        mp.setattr(Session, "commit", fail)
        with pytest.raises(RuntimeError, match="simulated failure"):
            client.post(DELETE, headers=h, json=CONFIRM)
    assert len(client.get("/activities", headers=h).json()) == 1


def test_google_only(pg, client, provider):
    h = headers(login_google(client, provider).json())
    for sub, expected in (("different",403), ("google-user-subject",204)):
        attempt = client.post("/auth/google/delete/start", headers=h).json()
        returned = callback(client, provider[0](attempt, sub=sub))
        body = {**google_proof(attempt, returned), "confirmation":"DELETE"}
        assert client.post("/auth/google/delete/finish", headers=h, json=body).status_code == expected
    for model in (ExternalIdentity, User, DeviceSession, AccessToken, RefreshToken, AccountChallenge):
        assert pg.scalar(sa.select(model)) is None
    assert client.get("/auth/me", headers=h).status_code == 401


def test_retention_only_approved_data(pg, client, register_verified):
    register_verified(CREDENTIALS)
    h = headers(login(client))
    assert client.post("/recommendations/generate", headers=h).status_code == 200
    future = datetime.now(timezone.utc) + timedelta(days=10)
    assert cleanup(pg, {}, future) == {}
    rules = dict(challenges=0, registrations=0, batches=0, access=0, devices=0)
    counts = cleanup(pg, rules, future)
    assert counts["batches"] == counts["registrations"] == counts["access"] == 1
    assert counts["devices"] == 0
    pg.rollback()
    assert client.get("/auth/me", headers=h).status_code == 200
    assert cleanup(pg, rules, future) == counts
    pg.commit()
    assert not any(cleanup(pg, rules, future).values())
    assert pg.scalar(sa.select(RefreshToken)) is not None
    assert cleanup(pg, {"devices":0}, future+timedelta(days=91)) == {"devices":1}
    assert pg.scalar(sa.select(RefreshToken)) is None


def test_production_requires_complete_approval(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_ENV", "user")
    monkeypatch.setenv("PRIVACY_MODE", "approved")
    path = tmp_path / "incomplete.json"
    path.write_text('{"approved": true}')
    monkeypatch.setenv("PRIVACY_CONFIG", str(path))
    with pytest.raises(RuntimeError, match="Incomplete"):
        policy()


def test_expired_oauth_and_retry_material(pg, client, provider):
    now = datetime.now(timezone.utc)
    pair = login_google(client, provider).json()
    assert client.post("/auth/refresh", json=proof(pair)).status_code == 200
    assert pg.scalar(sa.select(AccountChallenge)) is None
    assert client.post("/auth/google/start").status_code == 200
    rules = {"challenges": 0, "recovery": 0}
    assert cleanup(pg, rules, now) == {"challenges": 0, "recovery": 0}
    assert cleanup(pg, rules, now + timedelta(minutes=6)) == {"challenges": 1, "recovery": 1}
    assert pg.scalar(sa.select(sa.func.count()).select_from(RefreshToken)) == 2


def test_google_attempt_bound_to_original_session(client, provider):
    h = headers(login_google(client, provider).json())
    other = headers(login_google(client, provider).json())
    attempt = client.post("/auth/google/delete/start", headers=h).json()
    returned = callback(client, provider[0](attempt))
    data = {**google_proof(attempt, returned), "confirmation":"DELETE"}
    assert client.post("/auth/google/delete/finish", headers=other, json=data).status_code == 410
    assert client.get("/auth/me", headers=h).status_code == 200


def test_deployment_matrix(monkeypatch, approved):
    from itertools import product
    for env, mode, path in product(
        (None, "", "demo", "user", "other"),
        (None, "", "approved", "synthetic", "other"),
        (None, "", str(approved)),
    ):
        for k, v in (("APP_ENV", env), ("PRIVACY_MODE", mode), ("PRIVACY_CONFIG", path)):
            if v is None:
                monkeypatch.delenv(k, raising=False)
            else:
                monkeypatch.setenv(k, v)
        monkeypatch.setenv("DATABASE_URL", "postgresql://127.0.0.1/synthetic"
                           if env == "demo" else os.environ["PRIVACY_TEST_DATABASE_URL"])
        policy.cache_clear()
        if (env, mode, path) == ("demo", "synthetic", None):
            assert policy() is None
        elif (env, mode, path) == ("user", "approved", str(approved)):
            assert policy().terms.approved
        else:
            with pytest.raises(RuntimeError):
                policy()


def test_no_demo_on_non_demo_database(monkeypatch):
    for url in ("postgresql://127.0.0.1/activity_app", "postgresql://remote/synthetic",
                "postgresql://127.0.0.1/synthetic?dbname=activity_app"):
        monkeypatch.setenv("DATABASE_URL", url)
        with pytest.raises(RuntimeError, match="isolated"):
            policy()


def test_approved_rejects_missing_or_draft_fields(approved):
    original = approved.read_text()
    for nested in (False, True):
        fields = json.loads(original)
        for key in (fields["terms"] if nested else fields):
            for value in (None, "", "  ", "[do uzupełnienia]", "TODO"):
                data = json.loads(original)
                target = data["terms"] if nested else data
                if value is None:
                    del target[key]
                else:
                    target[key] = value
                approved.write_text(json.dumps(data))
                with pytest.raises(RuntimeError, match="Incomplete"):
                    policy()
    for field, value in (("approved", False), ("approved", 1), ("published", "2999-01-01"),
                         ("version", "projekt-2"), ("version", "draft-1"),
                         ("contact", "bad"), ("contact", "demo@example.com"),
                         ("withdrawal", "keep"), ("health_basis", "other")):
        data = json.loads(original)
        data[field] = value
        approved.write_text(json.dumps(data))
        with pytest.raises(RuntimeError, match="Incomplete"):
            policy()
    for key, value in (("approved", False), ("version", "projekt-1")):
        data = json.loads(original)
        data["terms"][key] = value
        approved.write_text(json.dumps(data))
        with pytest.raises(RuntimeError, match="Incomplete"):
            policy()
    approved.write_text("{")
    with pytest.raises(RuntimeError, match="Incomplete"):
        policy()
    approved.unlink()
    with pytest.raises(RuntimeError, match="Incomplete"):
        policy()


def test_public_documents_match_account_and_pin_content(client, approved, register_verified):
    register_verified(CREDENTIALS)
    h = headers(login(client))
    initial = client.get("/auth/privacy").json()
    assert initial["approved"] and initial["terms"]["approved"]
    assert initial["terms"]["version"].startswith("reg-1-")
    assert initial["contact"] in initial["terms"]["sections"]["Usługodawca"]
    assert initial["terms"] == client.get("/auth/consents", headers=h).json()["terms"]
    assert decision(client, h, "journal", "grant") == 204
    data = json.loads(approved.read_text())
    data["terms"]["changes"] = "Zmiana warunków usługi"
    approved.write_text(json.dumps(data))
    assert client.get("/auth/privacy").json() == initial  # restart required
    policy.cache_clear()
    current = client.get("/auth/privacy").json()
    assert current["terms"]["version"] != initial["terms"]["version"]
    assert current["version"] == initial["version"]
    data["retention"] = "Zmienione kryterium usuwania"
    approved.write_text(json.dumps(data))
    policy.cache_clear()
    assert client.get("/auth/privacy").json()["version"] != initial["version"]
    assert client.get("/activities", headers=h).status_code == 403
    assert decision(client, h, "journal", "grant", initial["version"]) == 409


def test_user_startup_and_no_silent_fallback(monkeypatch, approved):
    import subprocess
    import sys

    def boot():
        return subprocess.run(
            [sys.executable, "-B", "-c", "from app.main import app"],
            capture_output=True, timeout=30,
        )

    assert boot().returncode == 0
    monkeypatch.setenv("DATABASE_URL", "postgresql://127.0.0.1/activity_defense")
    assert b"separate PostgreSQL" in boot().stderr
    monkeypatch.setenv("DATABASE_URL", os.environ["PRIVACY_TEST_DATABASE_URL"])
    monkeypatch.delenv("PRIVACY_CONFIG")
    monkeypatch.delenv("PRIVACY_MODE")
    assert b"Invalid privacy deployment mode" in boot().stderr
    monkeypatch.setenv("PRIVACY_MODE", "synthetic")
    assert b"Invalid privacy deployment mode" in boot().stderr
    monkeypatch.setenv("APP_ENV", "demo")
    assert b"isolated local demo" in boot().stderr
