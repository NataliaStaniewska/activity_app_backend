from datetime import datetime, timezone

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import Base
from app.models import (
    ActivityEntry,
    CatalogActivity,
    CatalogActivityFeature,
    CatalogActivityGroup,
    Tag,
    User,
    UserTagPreference,
)
from app.models.catalog import activity_tags, catalog_activity_tags


@pytest.fixture
def session():
    engine = sa.create_engine("sqlite+pysqlite:///:memory:")
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
        Base.metadata.create_all(connection)
        connection.commit()
        with Session(bind=connection) as session:
            yield session
    engine.dispose()


def _entry(user, name, **values):
    return ActivityEntry(
        user_id=user.id,
        activity_name=name,
        date=datetime(2025, 3, 8, tzinfo=timezone.utc),
        categories=["physical_activity"],
        emotions=["joy"],
        location_type="outdoor",
        company_type="alone",
        mood_before=None,
        mood_after=4,
        rating=5,
        **values,
    )


def test_variants_features_and_optional_entry_tags(session):
    group = CatalogActivityGroup(code="walking", name="Spacer")
    nature = Tag(code="nature", label="Natura")
    quiet = Tag(code="quiet", label="Cisza")
    outdoor = CatalogActivity(
        code="park_walk",
        name="Spacer w parku",
        group=group,
        duration_minutes=30,
        is_active=True,
        tags=[nature, quiet],
        features=[
            CatalogActivityFeature(kind=kind, value=value)
            for kind, value in (
                ("category", "physical_activity"), ("category", "relaxation"),
                ("location", "outdoor"), ("location", "mixed"),
                ("company", "alone"), ("company", "withOthers"),
            )
        ],
    )
    indoor = CatalogActivity(
        code="museum_walk", name="Spacer po muzeum", group=group, tags=[quiet],
    )
    user = User(email="a@example.com", password_hash="test-only")
    session.add_all([outdoor, indoor, user])
    session.flush()

    linked = _entry(user, "Moja nazwa spaceru", catalog_activity=outdoor)
    custom = _entry(user, "Zbieranie liści", tags=[nature])
    session.add_all([linked, custom])
    session.commit()

    assert {item.code for item in group.variants} == {"park_walk", "museum_walk"}
    assert outdoor.duration_minutes == 30 and outdoor.is_active
    assert indoor.duration_minutes is None and not indoor.is_active
    assert len(outdoor.features) == 6
    assert {tag.code for tag in outdoor.tags} == {"nature", "quiet"}
    assert linked.catalog_activity_id == outdoor.id
    assert custom.catalog_activity_id is None
    assert [tag.code for tag in custom.tags] == ["nature"]

    session.delete(outdoor)
    session.commit()

    assert linked.catalog_activity_id is None
    assert linked.activity_name == "Moja nazwa spaceru"
    assert linked.rating == 5 and linked.mood_before is None
    assert [tag.code for tag in custom.tags] == ["nature"]


def test_preferences_and_entry_tags_are_scoped_to_their_owners(session):
    nature = Tag(code="nature", label="Natura")
    a = User(email="a@example.com", password_hash="test-only")
    b = User(email="b@example.com", password_hash="test-only")
    a.tag_preferences.append(UserTagPreference(tag=nature))
    b.tag_preferences.append(UserTagPreference(tag=nature))
    session.add_all([a, b])
    session.flush()
    entry_a = _entry(a, "Wpis A", tags=[nature])
    entry_b = _entry(b, "Wpis B")
    session.add_all([entry_a, entry_b])
    session.commit()

    assert [p.tag.code for p in a.tag_preferences] == ["nature"]
    assert [p.tag.code for p in b.tag_preferences] == ["nature"]
    assert [tag.code for tag in entry_a.tags] == ["nature"]
    assert entry_b.tags == []

    a.tag_preferences.clear()
    session.delete(entry_a)
    session.commit()
    assert [p.tag.code for p in b.tag_preferences] == ["nature"]
    assert session.get(ActivityEntry, entry_b.id) is not None
    assert session.scalar(sa.select(sa.func.count()).select_from(activity_tags)) == 0


@pytest.mark.parametrize("kind, value", [
    ("category", "Ruch"), ("location", "withOthers"), ("company", "outdoor"),
    ("unknown", "nature"),
])
def test_feature_constraints_reject_invalid_pairs(session, kind, value):
    activity = CatalogActivity(
        code="invalid_features", name="Test",
        features=[CatalogActivityFeature(kind=kind, value=value)],
    )
    session.add(activity)
    with pytest.raises(IntegrityError, match="ck_catalog_feature_value"):
        session.flush()


def test_duration_must_be_positive_when_known(session):
    session.add(CatalogActivity(code="zero", name="Test", duration_minutes=0))
    with pytest.raises(IntegrityError, match="ck_catalog_duration"):
        session.flush()


def test_tag_joins_enforce_unique_pairs_and_valid_foreign_keys(session):
    tag = Tag(code="nature", label="Natura")
    user = User(email="a@example.com", password_hash="test-only")
    catalog = CatalogActivity(code="walk", name="Spacer", tags=[tag])
    user.tag_preferences.append(UserTagPreference(tag=tag))
    session.add_all([user, catalog])
    session.flush()
    entry = _entry(user, "Wpis A", tags=[tag])
    session.add(entry)
    session.flush()

    for table, values in (
        (activity_tags, {"activity_id": entry.id, "tag_id": tag.id}),
        (catalog_activity_tags, {"catalog_activity_id": catalog.id, "tag_id": tag.id}),
        (UserTagPreference.__table__, {"user_id": user.id, "tag_id": tag.id}),
    ):
        with pytest.raises(IntegrityError, match="UNIQUE constraint"), session.begin_nested():
            session.execute(table.insert().values(**values))

    with pytest.raises(IntegrityError, match="FOREIGN KEY constraint"), session.begin_nested():
        session.execute(activity_tags.insert().values(activity_id=entry.id, tag_id=tag.id + 1))
