from datetime import datetime, timedelta, timezone

import pytest

from app.models.activity import ActivityEntry
from app.models.user import AuthSession
from sqlalchemy import select

PROTECTED_ROUTES = [
    ("POST", "/activities"),
    ("GET", "/activities"),
    ("GET", "/activities/1"),
    ("DELETE", "/activities/1"),
    ("GET", "/catalog/activities"),
    ("GET", "/statistics"),
    ("POST", "/recommendations/generate"),
]


def test_data_routes_reject_missing_expired_and_revoked_sessions(
    client, valid_activity, user_session, db_session, monkeypatch
):
    def unexpected_generator(*args):
        pytest.fail("Unauthenticated requests must not run the catalog service")

    monkeypatch.setattr(
        "app.api.routes.recommendations.recommend_catalog_activities",
        unexpected_generator,
    )
    _, revoked = user_session("revoked@example.com")
    assert client.post("/auth/logout", headers=revoked).status_code == 204
    _, expired = user_session("expired@example.com")
    session = db_session.scalars(select(AuthSession)).one()
    session.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()

    for headers in ({}, expired, revoked):
        for method, path in PROTECTED_ROUTES:
            kwargs = {"json": valid_activity} if (method, path) == ("POST", "/activities") else {}
            assert client.request(method, path, headers=headers, **kwargs).status_code == 401


def test_two_users_and_archive_are_isolated(
    client, valid_activity, user_session, db_session
):
    user_a, headers_a = user_session("a@example.com")
    user_b, headers_b = user_session("b@example.com")
    archived = ActivityEntry(
        is_archived=True,
        activity_name="Zapis archiwalny",
        categories=["Ruch"],
        emotions=["radość"],
        date=datetime(2025, 1, 1, tzinfo=timezone.utc),
        location_type="outdoor",
        company_type="alone",
        mood_after=1,
        rating=1,
        likes="Tekst archiwalny",
    )
    db_session.add(archived)
    db_session.commit()

    assert client.get("/statistics", headers=headers_a).json()["totalEntries"] == 0
    created_a = client.post(
        "/activities",
        headers=headers_a,
        json={**valid_activity, "activityName": "Tylko A", "likes": "Tekst A",
              "user_id": str(user_b.id), "is_archived": True},
    )
    created_b = client.post(
        "/activities",
        headers=headers_b,
        json={**valid_activity, "activityName": "Tylko B", "likes": "Tekst B", "rating": 2},
    )
    assert created_a.status_code == created_b.status_code == 201
    id_a, id_b = created_a.json()["id"], created_b.json()["id"]
    assert db_session.get(ActivityEntry, id_a).user_id == user_a.id
    assert db_session.get(ActivityEntry, id_b).user_id == user_b.id

    for headers, own_id, other_id, suffix, rating in [
        (headers_a, id_a, id_b, "A", 5), (headers_b, id_b, id_a, "B", 2)
    ]:
        assert [item["id"] for item in client.get("/activities", headers=headers).json()] == [own_id]
        assert client.get(f"/activities/{own_id}", headers=headers).status_code == 200
        for hidden in (other_id, archived.id):
            assert client.get(f"/activities/{hidden}", headers=headers).status_code == 404
            assert client.delete(f"/activities/{hidden}", headers=headers).status_code == 404

        statistics = client.get("/statistics", headers=headers).json()
        assert statistics["totalEntries"] == 1
        assert statistics["activityOccurrences"][0]["activityName"] == f"Tylko {suffix}"
        assert statistics["activityOccurrences"][0]["meanRating"]["mean"] == rating

    assert client.delete(f"/activities/{id_a}", headers=headers_a).status_code == 204
    assert client.get("/activities", headers=headers_a).json() == []
    assert client.get(f"/activities/{id_b}", headers=headers_b).status_code == 200
    assert db_session.get(ActivityEntry, archived.id) is not None
