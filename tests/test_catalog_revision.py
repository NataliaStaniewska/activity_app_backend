import os
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.models import ActivityEntry, CatalogActivity, CatalogActivityFeature, CatalogActivityGroup, Tag, User
from scripts.catalog_revision_manifest import NEW_CODES, RETIRED_CODES
from scripts.import_catalog import load_catalog
from scripts.revise_catalog import (
    _fingerprint_candidates,
    _snapshot,
    revise_catalog,
)


def _session_factory(url: str):
    engine = create_engine(url)
    if engine.dialect.name == "sqlite":
        with engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            connection.commit()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)


def _seed_baseline(session_factory):
    seed = load_catalog()
    target_items = {item.code: item for item in seed.items}
    existing_codes = (set(target_items) - NEW_CODES) | RETIRED_CODES
    assert len(existing_codes) == 168

    with session_factory.begin() as db:
        tags = {code: Tag(code=code, label=label) for code, label in seed.tags.items()}
        groups = {
            code: CatalogActivityGroup(code=code, name=name)
            for code, name in seed.groups.items()
        }
        db.add_all([*tags.values(), *groups.values()])
        db.flush()

        activities = {}
        for code in sorted(existing_codes):
            item = target_items.get(code)
            if item is None:
                activity = CatalogActivity(
                    code=code,
                    name=f"Stara pozycja {code}",
                    description=f"Opis bazowy dla {code}.",
                    duration_minutes=10,
                    is_active=True,
                    features=[
                        CatalogActivityFeature(kind="category", value="physical_activity"),
                        CatalogActivityFeature(kind="location", value="indoor"),
                        CatalogActivityFeature(kind="company", value="alone"),
                    ],
                    tags=[tags["movement"]],
                )
            else:
                name = "Nazwa sprzed rewizji" if code == "walk" else item.name
                features = sorted(item.features)
                item_tags = [tags[tag] for tag in sorted(item.tags)]
                if code == "walk":
                    features = [
                        ("category", "physical_activity"),
                        ("company", "alone"),
                        ("location", "indoor"),
                    ]
                    item_tags = [tags["movement"]]
                activity = CatalogActivity(
                    code=code,
                    name=name,
                    description=item.description,
                    duration_minutes=item.duration_minutes,
                    group=groups[item.group] if item.group else None,
                    is_active=True,
                    features=[
                        CatalogActivityFeature(kind=kind, value=value)
                        for kind, value in features
                    ],
                    tags=item_tags,
                )
            activities[code] = activity
            db.add(activity)
        db.flush()

        user = User(email="catalog-revision@example.com", password_hash="test-only")
        db.add(user)
        db.flush()
        for code in ("walk", "beanbag_target"):
            db.add(ActivityEntry(
                user_id=user.id,
                catalog_activity_id=activities[code].id,
                activity_name=activities[code].name,
                date=datetime(2025, 11, 1, tzinfo=timezone.utc),
                categories=["Ruch"],
                emotions=["spokój"],
                location_type="outdoor",
                company_type="alone",
                mood_before=2,
                mood_after=4,
                rating=5,
            ))

    with session_factory() as db:
        _, records = _snapshot(db)
    return sorted(_fingerprint_candidates(records))[0]


def _run_revision_checks(session_factory, baseline_fingerprint):
    with session_factory() as db:
        old_ids = {
            activity.code: activity.id
            for activity in db.scalars(select(CatalogActivity))
        }

    assert revise_catalog(
        session_factory,
        baseline_fingerprint=baseline_fingerprint,
    ).state == "ready"
    first = revise_catalog(
        session_factory,
        apply=True,
        baseline_fingerprint=baseline_fingerprint,
    )
    assert first.state == "applied"
    assert first.updated == 1
    assert first.deactivated == len(RETIRED_CODES) == 29
    assert first.added == len(NEW_CODES) == 29

    with session_factory() as db:
        activities = {
            activity.code: activity
            for activity in db.scalars(select(CatalogActivity))
        }
        assert len(activities) == 197
        assert sum(activity.is_active for activity in activities.values()) == 168
        assert all(not activities[code].is_active for code in RETIRED_CODES)
        assert all(activities[code].is_active for code in NEW_CODES)
        assert activities["walk"].id == old_ids["walk"]
        assert activities["beanbag_target"].id == old_ids["beanbag_target"]
        target_walk = next(item for item in load_catalog().items if item.code == "walk")
        assert activities["walk"].name == target_walk.name
        entries = list(db.scalars(select(ActivityEntry).order_by(ActivityEntry.id)))
        assert [entry.catalog_activity_id for entry in entries] == [
            old_ids["walk"], old_ids["beanbag_target"],
        ]
        assert [entry.activity_name for entry in entries] == [
            "Nazwa sprzed rewizji", "Stara pozycja beanbag_target",
        ]

    second = revise_catalog(
        session_factory,
        apply=True,
        baseline_fingerprint=baseline_fingerprint,
    )
    assert second.state == "already_applied"
    assert (second.updated, second.deactivated, second.added) == (0, 0, 0)


def test_catalog_revision_is_atomic_idempotent_and_preserves_history():
    engine, session_factory = _session_factory("sqlite+pysqlite:///:memory:")
    try:
        baseline_fingerprint = _seed_baseline(session_factory)
        _run_revision_checks(session_factory, baseline_fingerprint)
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_unknown_catalog_state_is_rejected_without_partial_changes():
    engine, session_factory = _session_factory("sqlite+pysqlite:///:memory:")
    try:
        baseline_fingerprint = _seed_baseline(session_factory)
        with session_factory.begin() as db:
            walk = db.scalar(select(CatalogActivity).where(CatalogActivity.code == "walk"))
            walk.description = "Ręczna zmiana poza rewizją."

        with pytest.raises(ValueError, match="neither the verified baseline"):
            revise_catalog(session_factory, apply=True, baseline_fingerprint=baseline_fingerprint)

        with session_factory() as db:
            assert db.scalar(select(CatalogActivity).where(
                CatalogActivity.code == "walk"
            )).description == "Ręczna zmiana poza rewizją."
            assert db.scalar(select(CatalogActivity).where(
                CatalogActivity.code == "basket_shots"
            )) is None
            assert db.scalar(select(CatalogActivity).where(
                CatalogActivity.code == "beanbag_target"
            )).is_active
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.mark.skipif(
    not os.environ.get("CATALOG_REVISION_TEST_DATABASE_URL"),
    reason="Set CATALOG_REVISION_TEST_DATABASE_URL to run temporary PostgreSQL integration test.",
)
def test_catalog_revision_on_temporary_postgresql():
    database_url = os.environ["CATALOG_REVISION_TEST_DATABASE_URL"]
    if make_url(database_url).database != "catalog_revision_test":
        pytest.fail("PostgreSQL integration test must use the dedicated catalog_revision_test database.")
    engine, session_factory = _session_factory(database_url)
    try:
        baseline_fingerprint = _seed_baseline(session_factory)
        _run_revision_checks(session_factory, baseline_fingerprint)
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()
