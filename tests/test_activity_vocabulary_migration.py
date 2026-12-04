from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

BASE_REVISION = "20261115_02"
VOCABULARY_REVISION = "20261120_03"
BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture
def migration_database(tmp_path, monkeypatch):
    url = f"sqlite+pysqlite:///{tmp_path / 'alembic-test.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config()
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    command.upgrade(config, BASE_REVISION)
    engine = sa.create_engine(url)
    try:
        yield config, engine, sa.Table("activities", sa.MetaData(), autoload_with=engine)
    finally:
        engine.dispose()


def _insert_activity(engine, activities, activity_id, categories, emotions):
    with engine.begin() as connection:
        connection.execute(
            activities.insert().values(
                id=activity_id,
                activity_name="Spacer",
                date=sa.text("'2025-03-08 13:30:00'"),
                categories=categories,
                location_type="outdoor",
                company_type="withOthers",
                mood_before=None,
                mood_after=4,
                rating=5,
                emotions=emotions,
                likes="Świeże powietrze",
                dislikes=None,
                notes="Oryginalna notatka",
            )
        )


def _snapshot(engine, activities):
    with engine.connect() as connection:
        rows = connection.execute(activities.select().order_by(activities.c.id))
        revision = connection.execute(sa.text("SELECT version_num FROM alembic_version"))
        return [dict(row) for row in rows.mappings()], revision.scalar_one()


def test_upgrade_preserves_order_count_ids_and_other_fields(migration_database):
    config, engine, activities = migration_database
    _insert_activity(
        engine, activities, 4, ["Relaks", "Ruch"], ["radość", "spokój", "zmęczenie"]
    )
    _insert_activity(engine, activities, 19, ["learning"], ["focus"])
    original, _ = _snapshot(engine, activities)
    expected = [
        {
            **original[0],
            "categories": ["relaxation", "physical_activity"],
            "emotions": ["joy", "calm", "fatigue"],
        },
        original[1],
    ]
    command.upgrade(config, VOCABULARY_REVISION)
    assert _snapshot(engine, activities) == (expected, VOCABULARY_REVISION)

    command.upgrade(config, VOCABULARY_REVISION)
    assert _snapshot(engine, activities) == (expected, VOCABULARY_REVISION)

    # Re-run the data step itself against canonical data.
    command.stamp(config, BASE_REVISION)
    command.upgrade(config, VOCABULARY_REVISION)
    assert _snapshot(engine, activities) == (expected, VOCABULARY_REVISION)


@pytest.mark.parametrize(
    ("categories", "emotions", "message"),
    [
        (["Nieznana kategoria"], ["radość"], "unknown value in categories"),
        (["Ruch"], ["Radość", "joy"], "duplicate 'joy' in emotions"),
        (["Ruch", "physical_activity"], ["spokój"], "duplicate 'physical_activity'"),
        (["Ruch"], [], "emotions must be a nonempty array"),
        (["Ruch"], [123], "unknown value in emotions"),
    ],
)
def test_invalid_rows_leave_database_and_revision_unchanged(
    migration_database, categories, emotions, message
):
    config, engine, activities = migration_database
    _insert_activity(engine, activities, 4, ["Relaks"], ["radość"])
    _insert_activity(engine, activities, 19, categories, emotions)
    original = _snapshot(engine, activities)

    with pytest.raises(RuntimeError, match=message):
        command.upgrade(config, VOCABULARY_REVISION)

    assert _snapshot(engine, activities) == original


def test_verification_failure_rolls_back_updates(migration_database):
    config, engine, activities = migration_database
    _insert_activity(engine, activities, 4, ["Relaks"], ["radość"])

    with engine.begin() as connection:
        connection.exec_driver_sql(
            """
            CREATE TRIGGER corrupt_emotions AFTER UPDATE ON activities
            BEGIN
                UPDATE activities SET emotions = '["sadness"]' WHERE id = NEW.id;
            END
            """
        )
    original = _snapshot(engine, activities)

    with pytest.raises(RuntimeError, match="verification failed"):
        command.upgrade(config, VOCABULARY_REVISION)

    assert _snapshot(engine, activities) == original


def test_users_revision_adds_tables_without_changing_activities(migration_database):
    config, engine, activities = migration_database
    command.upgrade(config, VOCABULARY_REVISION)
    _insert_activity(engine, activities, 4, ["relaxation"], ["joy"])
    before, _ = _snapshot(engine, activities)

    command.upgrade(config, "20261120_04")

    assert _snapshot(engine, activities) == (before, "20261120_04")
    inspector = sa.inspect(engine)
    assert {"users", "auth_sessions"} <= set(inspector.get_table_names())
    assert inspector.get_foreign_keys("auth_sessions")[0]["referred_table"] == "users"


def test_ownership_revision_preserves_unassigned_rows_and_requires_an_owner(migration_database):
    config, engine, activities = migration_database
    command.upgrade(config, "20261120_04")
    for activity_id in range(1, 42):
        _insert_activity(engine, activities, activity_id, ["relaxation"], ["joy"])
    before, _ = _snapshot(engine, activities)

    command.upgrade(config, "20261121_05")

    upgraded = sa.Table("activities", sa.MetaData(), autoload_with=engine)
    expected = [{**row, "is_archived": True, "user_id": None} for row in before]
    assert _snapshot(engine, upgraded) == (expected, "20261121_05")
    with pytest.raises(sa.exc.IntegrityError, match="ck_activities_ownership"):
        _insert_activity(engine, upgraded, 42, ["relaxation"], ["joy"])
    assert _snapshot(engine, upgraded) == (expected, "20261121_05")


def test_catalog_revision_keeps_existing_activities_users_and_sessions(migration_database):
    config, engine, _ = migration_database
    command.upgrade(config, "20261121_05")
    metadata = sa.MetaData()
    scoped = sa.Table("activities", metadata, autoload_with=engine)
    users = sa.Table("users", metadata, autoload_with=engine)
    sessions = sa.Table("auth_sessions", metadata, autoload_with=engine)
    user_id = "1" * 32
    with engine.begin() as connection:
        connection.execute(users.insert().values(
            id=user_id, email="migration@example.com", password_hash="test-only",
        ))
        connection.execute(sessions.insert().values(
            token_digest="2" * 64, user_id=user_id,
            expires_at=sa.text("'2027-01-01 00:00:00'"),
        ))
        for activity_id, owner, archived in ((4, None, True), (19, user_id, False)):
            connection.execute(scoped.insert().values(
                id=activity_id, activity_name="Spacer",
                date=sa.text("'2025-03-08 13:30:00'"),
                user_id=owner, is_archived=archived, categories=["relaxation"],
                emotions=["joy"], location_type="outdoor", company_type="alone",
                mood_after=4, rating=5,
            ))
        accounts_before = connection.execute(sa.select(users)).all()
        sessions_before = connection.execute(sa.select(sessions)).all()

    before, _ = _snapshot(engine, scoped)
    command.upgrade(config, "20261122_06")

    upgraded = sa.MetaData()
    upgraded.reflect(engine)
    expected = [{**row, "catalog_activity_id": None} for row in before]
    assert _snapshot(engine, upgraded.tables["activities"]) == (expected, "20261122_06")
    with engine.connect() as connection:
        assert connection.execute(sa.select(users)).all() == accounts_before
        assert connection.execute(sa.select(sessions)).all() == sessions_before
        for table in ("catalog_activities", "tags", "user_tag_preferences", "activity_tags"):
            assert connection.scalar(sa.select(sa.func.count()).select_from(upgraded.tables[table])) == 0


def test_onboarding_migration_defaults_to_false_for_existing_and_new_accounts(migration_database):
    config, engine, _ = migration_database
    command.upgrade(config, "20261122_06")
    with engine.begin() as connection:
        connection.execute(sa.text(
            "INSERT INTO users (id, email, password_hash) VALUES (:id, 'old@example.com', 'test')"
        ), {"id": "1" * 32})

    command.upgrade(config, "20261122_07")

    with engine.begin() as connection:
        connection.execute(sa.text(
            "INSERT INTO users (id, email, password_hash) VALUES (:id, 'new@example.com', 'test')"
        ), {"id": "2" * 32})
        assert connection.execute(sa.text(
            "SELECT DISTINCT interests_onboarding_completed FROM users"
        )).scalars().all() == [0]
        column = next(
            field for field in sa.inspect(connection).get_columns("users")
            if field["name"] == "interests_onboarding_completed"
        )
        assert not column["nullable"]


def test_feature_preference_migration_copies_context_and_preserves_tag_history(
    migration_database,
):
    config, engine, _ = migration_database
    command.upgrade(config, "20261122_07")
    metadata = sa.MetaData()
    users = sa.Table("users", metadata, autoload_with=engine)
    tags = sa.Table("tags", metadata, autoload_with=engine)
    preferences = sa.Table("user_tag_preferences", metadata, autoload_with=engine)
    user_id = "3" * 32
    legacy_codes = ("at_home", "fresh_air", "social", "low_cost")
    with engine.begin() as connection:
        connection.execute(users.insert().values(
            id=user_id,
            email="feature-migration@example.com",
            password_hash="test-only",
        ))
        connection.execute(tags.insert(), [
            {"id": 31 + index, "code": code, "label": code}
            for index, code in enumerate(legacy_codes)
        ])
        connection.execute(preferences.insert(), [
            {"user_id": user_id, "tag_id": 31 + index}
            for index in range(len(legacy_codes))
        ])

    command.upgrade(config, "20261122_08")

    with engine.connect() as connection:
        assert connection.execute(
            sa.select(preferences.c.tag_id)
            .where(preferences.c.user_id == user_id)
            .order_by(preferences.c.tag_id)
        ).scalars().all() == [31, 32, 33, 34]
        feature_preferences = sa.Table(
            "user_feature_preferences", sa.MetaData(), autoload_with=engine,
        )
        assert connection.execute(
            sa.select(
                feature_preferences.c.kind,
                feature_preferences.c.value,
            )
            .where(feature_preferences.c.user_id == user_id)
            .order_by(feature_preferences.c.kind, feature_preferences.c.value)
        ).all() == [
            ("company", "withOthers"),
            ("location", "indoor"),
            ("location", "outdoor"),
        ]
        assert connection.execute(
            sa.text("SELECT version_num FROM alembic_version")
        ).scalar_one() == "20261122_08"
