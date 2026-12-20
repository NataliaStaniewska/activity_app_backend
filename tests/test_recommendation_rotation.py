import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.main import app
from app.models import (
    AuthSession, CatalogActivity, RecommendationBatch, SavedActivity, Tag, User, UserTagPreference,
)
from tests.test_catalog_recommendations_api import _candidate


def _generate(client, headers, key=None):
    response = client.post("/recommendations/generate", headers={
        **headers, "Idempotency-Key": str(key or uuid4()),
    })
    assert response.status_code == 200
    return response.json()


def _ids(batch):
    return [item["catalogActivityId"] for item in batch["recommendations"]]


def test_rotation_preserves_fit_excludes_saved_and_survives_new_client(
    client, user_session, db_session,
):
    owner, headers = user_session("rotation@example.com")
    other, other_headers = user_session("other-rotation@example.com")
    nature = Tag(code="nature", label="Przyroda")
    db_session.add_all([UserTagPreference(user_id=user.id, tag=nature) for user in (owner, other)])
    matches = [_candidate(f"nature_{i}", "physical_activity", tags=[nature]) for i in range(7)]
    db_session.add_all([*matches, _candidate("unrelated", "creativity")])
    db_session.flush()
    db_session.add(SavedActivity(
        user_id=owner.id, catalog_activity_id=matches[6].id,
        name="Saved", from_recommendation=True,
    ))
    db_session.commit()

    key = uuid4()
    first = _generate(client, headers, key)
    assert _ids(first) == [item.id for item in matches[:3]]
    with TestClient(app) as new_client:
        assert _generate(new_client, headers, key) == first
        second = _generate(new_client, headers)
    assert _ids(second) == [item.id for item in matches[3:6]]
    assert "reusedPrevious" not in second
    assert _generate(client, other_headers, key) == first
    repeat = _generate(client, headers)
    assert repeat["reusedPrevious"] is True
    assert _ids(repeat) == _ids(first)

    db_session.add(SavedActivity(
        user_id=owner.id, catalog_activity_id=matches[0].id,
        name="Saved after generation", from_recommendation=True,
    ))
    db_session.commit()
    assert _ids(_generate(client, headers, key)) == _ids(first)[1:]
    db_session.execute(sa.delete(SavedActivity).where(SavedActivity.catalog_activity_id == matches[0].id))

    db_session.execute(sa.update(RecommendationBatch).values(
        created_at=datetime.now(timezone.utc) - timedelta(days=8),
    ))
    db_session.commit()
    assert _generate(client, headers, key) == first
    assert db_session.scalar(sa.select(sa.func.count()).select_from(RecommendationBatch).where(
        RecommendationBatch.user_id == owner.id,
    )) == 1


def test_rotation_returns_short_personalized_batch(client, user_session, db_session):
    user, headers = user_session("short-rotation@example.com")
    nature = Tag(code="nature", label="Przyroda")
    match = _candidate("match", "physical_activity", tags=[nature])
    db_session.add_all([
        UserTagPreference(user_id=user.id, tag=nature), match, _candidate("unrelated", "creativity"),
    ])
    db_session.commit()
    assert _ids(_generate(client, headers)) == [match.id]


def test_postgres_upgrade_and_concurrent_rotation(monkeypatch, user_session, db_session):
    url = os.getenv("RECOMMENDATION_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires an empty isolated PostgreSQL 16 database")
    target = sa.make_url(url)
    assert target.get_backend_name() == "postgresql"
    assert target.host == "127.0.0.1" and target.database.startswith("activity_rotation_test_")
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
        command.upgrade(config, "20261209_14")

        user, headers = user_session("concurrent-rotation@example.com")
        session = db_session.scalar(sa.select(AuthSession).where(AuthSession.user_id == user.id))
        with Session(engine) as db:
            db.add(User(id=user.id, email=user.email))
            db.flush()
            db.add(AuthSession(user_id=user.id, token_digest=session.token_digest, expires_at=session.expires_at))
            candidates = [_candidate(f"option_{i}", "relaxation") for i in range(7)]
            db.add_all(candidates)
            db.flush()
            db.add(SavedActivity(
                user_id=user.id, name=candidates[6].name, catalog_activity_id=candidates[6].id,
                from_recommendation=True,
            ))
            db.commit()
            saved_id = candidates[6].id
        command.upgrade(config, "head")

        def postgres_db():
            with Session(engine, expire_on_commit=False, autoflush=False) as db:
                yield db

        monkeypatch.setitem(app.dependency_overrides, get_db, postgres_db)

        def parallel(left, right):
            barrier = Barrier(2, timeout=10)

            def send(key):
                with TestClient(app) as client:
                    barrier.wait()
                    return _generate(client, headers, key)

            with ThreadPoolExecutor(max_workers=2) as pool:
                return list(pool.map(send, [left, right]))

        key = uuid4()
        first, retry = parallel(key, key)
        assert len(_ids(first)) == 3 and first == retry
        assert saved_id not in _ids(first)
        second, third = parallel(uuid4(), uuid4())
        assert not set(_ids(second)) & set(_ids(third))
        assert saved_id not in _ids(second) + _ids(third)
        assert {frozenset(_ids(second)), frozenset(_ids(third))} & {frozenset(_ids(first))}
        with engine.connect() as connection:
            assert connection.scalar(sa.text("select version_num from alembic_version")) == "20261220_16"
            assert connection.scalar(sa.select(sa.func.count()).select_from(RecommendationBatch)) == 3
            assert connection.scalar(sa.select(User.id)) == user.id
            assert connection.scalar(sa.select(sa.func.count()).select_from(CatalogActivity)) == 7
            assert connection.scalar(sa.select(SavedActivity.catalog_activity_id)) == saved_id
    finally:
        engine.dispose()
