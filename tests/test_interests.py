import pytest

from app.models import CatalogActivity, Tag

INTERESTS = "/users/me/interests"


@pytest.fixture
def tags(db_session):
    items = {
        "nature": Tag(code="nature", label="Przyroda"),
        "reading": Tag(code="reading", label="Czytanie"),
        "music": Tag(code="music", label="Muzyka"),
    }
    db_session.add_all(items.values())
    db_session.commit()
    return items


def _tag(tag):
    return {"id": tag.id, "code": tag.code, "label": tag.label}


@pytest.mark.parametrize("method,path", [
    ("GET", "/tags"), ("GET", INTERESTS), ("PUT", INTERESTS),
])
def test_interest_endpoints_require_valid_session(client, user_session, method, path):
    _, headers = user_session("revoked-interests@example.com")
    assert client.post("/auth/logout", headers=headers).status_code == 204
    kwargs = {"json": {"tagIds": []}} if method == "PUT" else {}
    for credentials in ({}, headers):
        assert client.request(method, path, headers=credentials, **kwargs).status_code == 401


def test_list_available_tags_and_empty_interests(client, user_session, tags):
    _, headers = user_session("empty-interests@example.com")
    response = client.get("/tags", headers=headers)
    assert response.status_code == 200
    assert response.json() == [_tag(tags[code]) for code in ("music", "nature", "reading")]
    assert client.get(INTERESTS, headers=headers).json() == []


def test_replacement_is_repeatable_and_clear_is_supported(client, user_session, tags):
    _, headers = user_session("replace-interests@example.com")
    for selected in (
        ["reading", "nature"], ["reading", "nature"], ["nature", "music"], [], [],
    ):
        expected = [_tag(tags[code]) for code in sorted(selected)]
        response = client.put(
            INTERESTS, headers=headers, json={"tagIds": [tags[code].id for code in selected]},
        )
        assert response.status_code == 200
        assert response.json() == expected
        assert client.get(INTERESTS, headers=headers).json() == expected


@pytest.mark.parametrize("value", [[0], [-1], [2**31], ["1"], [True], [1.0], None])
def test_invalid_tag_ids_are_rejected(client, user_session, value):
    _, headers = user_session("invalid-interest@example.com")
    assert client.put(INTERESTS, headers=headers, json={"tagIds": value}).status_code == 422


def test_unknown_and_duplicate_ids_do_not_change_previous_interests(client, user_session, tags):
    _, headers = user_session("keep-interests@example.com")
    nature, reading = tags["nature"], tags["reading"]
    assert client.put(INTERESTS, headers=headers, json={"tagIds": [nature.id]}).status_code == 200
    for ids in ([reading.id, 999999], [reading.id, reading.id]):
        assert client.put(INTERESTS, headers=headers, json={"tagIds": ids}).status_code == 422
        assert client.get(INTERESTS, headers=headers).json() == [_tag(nature)]


def test_interests_and_recommendations_are_isolated_and_update_immediately(
    client, user_session, db_session, tags,
):
    _, headers_a = user_session("interests-a@example.com")
    user_b, headers_b = user_session("interests-b@example.com")
    db_session.add_all([
        CatalogActivity(code=code, name=tag.label, tags=[tag], is_active=True)
        for code, tag in tags.items()
    ])
    db_session.commit()

    def set_interest(headers, code, **kwargs):
        return client.put(INTERESTS, headers=headers, json={"tagIds": [tags[code].id]}, **kwargs)

    def first_recommendation(headers):
        response = client.post("/recommendations/generate", headers=headers)
        assert response.status_code == 200
        return response.json()["recommendations"][0]

    assert set_interest(headers_a, "nature", params={"user_id": str(user_b.id)}).status_code == 200
    assert set_interest(headers_b, "reading").status_code == 200
    assert client.put(
        INTERESTS, headers=headers_a,
        json={"tagIds": [tags["music"].id], "user_id": str(user_b.id)},
    ).status_code == 422
    assert first_recommendation(headers_a)["name"] == "Przyroda"
    assert first_recommendation(headers_b)["name"] == "Czytanie"

    assert set_interest(headers_a, "music").status_code == 200
    recommendation = first_recommendation(headers_a)
    assert recommendation["name"] == "Muzyka"
    assert "quizu: Muzyka" in recommendation["reason"]
    assert first_recommendation(headers_b)["name"] == "Czytanie"
    assert client.get(INTERESTS, headers=headers_b).json() == [_tag(tags["reading"])]


def test_invalid_interests_do_not_complete_onboarding(client, user_session, tags):
    _, headers = user_session("onboarding-invalid@example.com")
    for ids in ([999999], [tags["nature"].id] * 2):
        assert client.put(INTERESTS, headers=headers, json={"tagIds": ids}).status_code == 422
        assert client.get("/auth/me", headers=headers).json()["interestsOnboardingCompleted"] is False
        assert client.get(INTERESTS, headers=headers).json() == []


@pytest.mark.parametrize("skip", [True, False])
def test_save_or_skip_persists_across_new_sessions(client, register_verified, tags, skip):
    from app.api.routes.auth import rate_storage

    rate_storage.reset()
    credentials = {"email": "onboarding@example.com", "password": "TestoweHasło2026"}
    assert register_verified(credentials).status_code == 202

    def login():
        response = client.post("/auth/login", json=credentials)
        assert response.status_code == 200
        body = response.json()
        return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]

    try:
        first, fresh = login()
        assert fresh["interestsOnboardingCompleted"] is False
        ids = [] if skip else [tags["nature"].id]
        response = client.put(INTERESTS, headers=first, json={"tagIds": ids})
        assert response.status_code == 200
        assert client.post("/auth/logout", headers=first).status_code == 204

        second, restored = login()
        assert first != second
        assert restored["interestsOnboardingCompleted"] is True
        assert client.get("/auth/me", headers=second).json() == restored
        assert client.get(INTERESTS, headers=second).json() == response.json()

        assert client.put(INTERESTS, headers=second, json={"tagIds": [999999]}).status_code == 422
        assert client.get("/auth/me", headers=second).json()["interestsOnboardingCompleted"] is True
        assert client.get(INTERESTS, headers=second).json() == response.json()
    finally:
        rate_storage.reset()
