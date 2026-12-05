from datetime import datetime, timezone

import pytest

from app.models import ActivityEntry, CatalogActivity, CatalogActivityFeature, Tag


def test_update_preserves_precision_and_existing_inactive_link_and_clears_optional_fields(
    client, db_session, user_session, valid_activity,
):
    _, headers = user_session("editor@example.com")
    catalog = CatalogActivity(code="old", name="Stary spacer", is_active=True)
    tag = Tag(code="wood", label="Las")
    db_session.add_all([catalog, tag])
    db_session.commit()
    data = {
        **valid_activity, "date": "2025-03-08T14:30:12.123456+01:00",
        "catalogActivityId": catalog.id, "tagIds": [tag.id],
        "likes": "Las", "dislikes": "Hałas", "notes": "Przed zmianą", "moodBefore": 2,
    }
    created = client.post("/activities", headers=headers, json=data)
    assert created.status_code == 201
    original = created.json()
    path = f"/activities/{original['id']}"
    catalog.is_active = False
    db_session.commit()

    edited = {
        key: value for key, value in data.items()
        if key not in {"tagIds", "likes", "dislikes", "moodBefore"}
    }
    response = client.put(path, headers=headers, json={**edited, "notes": "Po zmianie"})
    assert response.status_code == 200
    assert response.json() == {**original, "notes": "Po zmianie"}
    assert datetime.fromisoformat(response.json()["date"]).microsecond == 123456

    cleared = client.put(path, headers=headers, json={
        **edited, "catalogActivityId": None, "tagIds": [], "likes": None,
        "dislikes": None, "moodBefore": None, "notes": None,
    })
    assert cleared.status_code == 200
    assert cleared.json() == {
        **original, "catalogActivityId": None, "tags": [], "likes": None,
        "dislikes": None, "moodBefore": None, "notes": None,
    }
    assert client.get(path, headers=headers).json() == cleared.json()
    assert len(client.get("/activities", headers=headers).json()) == 1
    assert client.put(path, headers=headers, json=data).status_code == 422


def test_update_is_scoped_to_owner_and_excludes_archive(
    client, db_session, user_session, valid_activity,
):
    owner, headers = user_session("owner-editor@example.com")
    other_user, other_headers = user_session("other-editor@example.com")
    created = client.post("/activities", headers=headers, json=valid_activity).json()
    archived = ActivityEntry(
        activity_name="Archiwum", is_archived=True,
        date=datetime(2025, 1, 1, tzinfo=timezone.utc), categories=["relaxation"],
        location_type="indoor", company_type="alone", mood_after=4, rating=5, emotions=["joy"],
    )
    db_session.add(archived)
    db_session.commit()

    path = f"/activities/{created['id']}"
    payload = {**valid_activity, "activityName": "Zmieniona nazwa"}
    assert client.put(path, json=payload).status_code == 401
    assert client.put(path, headers=other_headers, json=payload).status_code == 404
    assert client.put(f"/activities/{archived.id}", headers=headers, json=payload).status_code == 404
    assert client.put("/activities/999999", headers=headers, json=payload).status_code == 404
    assert client.get(path, headers=headers).json() == created

    result = client.put(path, headers=headers, json={**payload, "user_id": str(other_user.id)})
    assert result.status_code == 200
    assert result.json()["id"] == created["id"]
    db_session.expire_all()
    assert db_session.get(ActivityEntry, created["id"]).user_id == owner.id
    assert db_session.get(ActivityEntry, archived.id).activity_name == "Archiwum"


@pytest.mark.parametrize("invalid", [
    {"categories": []}, {"emotions": ["nieznana"]}, {"rating": 6},
    {"date": "2025-02-01T10:00:00"}, {"tagIds": [999_999]},
    {"catalogActivityId": 999_999},
])
def test_invalid_update_leaves_original_intact(client, user_session, valid_activity, invalid):
    _, headers = user_session("validator@example.com")
    original = client.post("/activities", headers=headers, json=valid_activity).json()
    path = f"/activities/{original['id']}"
    result = client.put(path, headers=headers, json={
        **valid_activity, "activityName": "Próba zmiany", **invalid,
    })
    assert result.status_code == 422
    assert client.get(path, headers=headers).json() == original


def test_activity_update_changes_statistics_and_next_recommendations(
    client, db_session, user_session, valid_activity,
):
    _, headers = user_session("profile-editor@example.com")
    for category in ("physical_activity", "creativity"):
        db_session.add(CatalogActivity(
            code=category, name=category, is_active=True,
            features=[CatalogActivityFeature(kind="category", value=category)],
        ))
    db_session.commit()

    original = client.post("/activities", headers=headers, json={
        **valid_activity, "categories": ["physical_activity"], "rating": 5,
    }).json()

    def first_recommendation():
        return client.post("/recommendations/generate", headers=headers).json()["recommendations"][0]

    assert first_recommendation()["category"] == "physical_activity"
    result = client.put(f"/activities/{original['id']}", headers=headers, json={
        **valid_activity, "activityName": "Rysowanie", "categories": ["Kreatywność"],
        "rating": 4, "moodBefore": 2, "moodAfter": 5,
    })
    assert result.status_code == 200
    stats = client.get("/statistics", headers=headers).json()
    assert stats["totalEntries"] == 1
    assert stats["activityOccurrences"][0]["activityName"] == "Rysowanie"
    assert stats["activityOccurrences"][0]["meanRating"]["mean"] == 4
    assert stats["meanMoodChange"]["mean"] == 3
    assert first_recommendation()["category"] == "creativity"
