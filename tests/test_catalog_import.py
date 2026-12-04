from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from shutil import copytree

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.activity_vocabulary import CATEGORY_LABELS
from app.db.base import Base
from app.models import ActivityEntry, AuthSession, CatalogActivity, CatalogActivityGroup, Tag, User, UserTagPreference
from scripts.catalog_revision_manifest import NEW_CODES, RETIRED_CODES
from scripts.import_catalog import DATA_DIR, ImportCounts, import_catalog, load_catalog


@pytest.fixture
def session_factory():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
        Base.metadata.create_all(connection)
        connection.commit()
        yield sessionmaker(bind=connection)
    engine.dispose()


def test_catalog_has_complete_varied_metadata_and_meaningful_groups():
    seed = load_catalog()
    assert len(seed.items) == 168
    assert len(seed.tags) == 30
    assert {tag for item in seed.items for tag in item.tags} == set(seed.tags)
    assert {value for item in seed.items for kind, value in item.features if kind == "category"} == set(CATEGORY_LABELS)
    assert NEW_CODES <= {item.code for item in seed.items}
    assert not RETIRED_CODES & {item.code for item in seed.items}

    names = {item.name.casefold() for item in seed.items}
    descriptions = {item.description.casefold() for item in seed.items}
    assert len(names) == len(descriptions) == len(seed.items)
    assert len({item.code for item in seed.items}) == len(seed.items)
    assert [item.code for item in seed.items] == sorted(item.code for item in seed.items)
    by_code = {item.code: item for item in seed.items}
    group_counts = Counter(item.group for item in seed.items)
    for code in seed.groups:
        assert by_code[code].group == code
        assert group_counts[code] >= 2
    assert group_counts[None] > 0
    category_counts = Counter(
        value for item in seed.items for kind, value in item.features if kind == "category"
    )
    tag_counts = Counter(tag for item in seed.items for tag in item.tags)
    assert all(category_counts[category] >= 25 for category in CATEGORY_LABELS)
    assert all(tag_counts[tag] >= 15 for tag in ("nature", "music", "cooking"))
    for item in seed.items:
        assert item.name and item.description and len(item.tags) >= 2
        assert {kind for kind, _ in item.features} == {"category", "location", "company"}
        assert item.duration_minutes is not None and item.duration_minutes > 0
        locations = {value for kind, value in item.features if kind == "location"}
        assert "mixed" not in locations or len(locations) == 1


@pytest.mark.parametrize("old, new, error", [
    ("physical_activity,relaxation", "Ruch,relaxation", "categories"),
    ("movement,fresh_air,low_cost,no_equipment", "movement,not_a_tag", "tags"),
    ("movement,fresh_air,low_cost,no_equipment", "movement,movement", "tags"),
    ("25\twalk", "0\twalk", "duration"),
    ("25\twalk", "25\tmissing_group", "unknown variant group"),
    ("25\twalk", "25\t-", "needs a base activity"),
])
def test_invalid_catalog_is_rejected(tmp_path: Path, old, new, error):
    directory = tmp_path / "catalog"
    copytree(DATA_DIR, directory)
    source = directory / "activities.tsv"
    source.write_text(source.read_text(encoding="utf-8").replace(old, new, 1), encoding="utf-8")
    with pytest.raises(ValueError, match=error):
        load_catalog(directory)


def _catalog_snapshot(session_factory):
    with session_factory() as db:
        return {
            item.code: (
                item.id,
                item.name,
                item.description,
                item.group.code if item.group else None,
                item.duration_minutes,
                {(feature.kind, feature.value) for feature in item.features},
                {tag.code for tag in item.tags},
            )
            for item in db.scalars(select(CatalogActivity))
        }


def test_repeated_import_keeps_ids_metadata_and_user_data(session_factory):
    seed = load_catalog()
    with session_factory.begin() as db:
        calm = Tag(code="calm", label=seed.tags["calm"])
        user = User(email="catalog-test@example.com", password_hash="test-only")
        user.tag_preferences.append(UserTagPreference(tag=calm))
        db.add(user)
        db.flush()
        user_id = user.id
        tag_id = calm.id
        db.add(AuthSession(
            token_digest="2" * 64, user_id=user_id,
            expires_at=datetime(2027, 1, 1, tzinfo=timezone.utc),
        ))
        db.add(ActivityEntry(
            user_id=user_id, activity_name="Własna nazwa",
            date=datetime(2025, 11, 1, tzinfo=timezone.utc),
            categories=["relaxation"], emotions=["calm"], location_type="indoor",
            company_type="alone", mood_before=None, mood_after=4, rating=5,
            tags=[calm],
        ))
        db.add(CatalogActivity(code="local_activity", name="Poza materiałem importu"))

    assert import_catalog(session_factory) == ImportCounts(
        len(seed.items), len(seed.tags) - 1, len(seed.groups),
    )
    snapshot = _catalog_snapshot(session_factory)
    for item in seed.items:
        assert snapshot[item.code][1:] == (
            item.name, item.description, item.group, item.duration_minutes,
            item.features, item.tags,
        )

    with session_factory.begin() as db:
        item = db.scalar(select(CatalogActivity).where(CatalogActivity.code == "walk"))
        assert item.is_active
        item.is_active = False  # Restoring the source must not reactivate existing entries.

    assert import_catalog(session_factory) == ImportCounts(0, 0, 0)
    assert _catalog_snapshot(session_factory) == snapshot
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Tag)) == len(seed.tags)
        assert db.scalar(select(func.count()).select_from(CatalogActivityGroup)) == len(seed.groups)
        assert len(snapshot) == len(seed.items) + 1
        assert not db.get(CatalogActivity, snapshot["walk"][0]).is_active
        assert db.get(UserTagPreference, (user_id, tag_id)) is not None
        assert db.get(AuthSession, "2" * 64).user_id == user_id
        entry = db.scalars(select(ActivityEntry)).one()
        assert entry.user_id == user_id and entry.catalog_activity_id is None
        assert entry.activity_name == "Własna nazwa" and entry.rating == 5
        assert [tag.id for tag in entry.tags] == [tag_id]


def test_conflicting_code_aborts_the_whole_import(session_factory):
    with session_factory.begin() as db:
        db.add(CatalogActivity(code="walk", name="Inna istniejąca pozycja"))

    with pytest.raises(ValueError, match="catalog_activities: walk"):
        import_catalog(session_factory)

    with session_factory() as db:
        assert db.scalars(select(CatalogActivity.code)).all() == ["walk"]
        assert db.scalar(select(func.count()).select_from(Tag)) == 0
        assert db.scalar(select(func.count()).select_from(CatalogActivityGroup)) == 0
