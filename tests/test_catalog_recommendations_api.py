import pytest

from app.models import CatalogActivity, CatalogActivityFeature, Tag, UserTagPreference


def _candidate(code, *categories, tags=(), active=True):
    return CatalogActivity(
        code=code,
        name=code.replace("_", " ").capitalize(),
        is_active=active,
        features=[CatalogActivityFeature(kind="category", value=value) for value in categories],
        tags=list(tags),
    )


@pytest.mark.parametrize("count", [0, 1, 2, 3, 4])
def test_catalog_response_has_zero_to_three_flutter_compatible_results(
    client, user_session, db_session, count,
):
    _, headers = user_session("catalog@example.com")
    db_session.add(_candidate("disabled", "learning", active=False))
    candidates = [
        _candidate(f"option_{index}", "relaxation", "physical_activity")
        for index in range(count)
    ]
    db_session.add_all(candidates)
    db_session.commit()

    response = client.post("/recommendations/generate", headers=headers)

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.json() == {
        "recommendations": [
            {
                "catalogActivityId": item.id,
                "name": item.name,
                "category": "physical_activity",
                "reason": "Propozycja z katalogu przy braku wyraźnych preferencji.",
            }
            for item in candidates[:3]
        ]
    }


def test_catalog_api_scopes_both_history_and_quiz_to_session(
    client, user_session, db_session, valid_activity,
):
    a, headers_a = user_session("nature@example.com")
    b, headers_b = user_session("music@example.com")
    nature = Tag(code="nature", label="Przyroda")
    music = Tag(code="music", label="Muzyka")
    db_session.add_all([
        UserTagPreference(user_id=a.id, tag=nature),
        UserTagPreference(user_id=b.id, tag=music),
        _candidate("nature_a", "physical_activity", tags=[nature]),
        _candidate("nature_b", "physical_activity"),
        _candidate("music_a", "creativity", tags=[music]),
        _candidate("music_b", "creativity"),
    ])
    db_session.commit()

    for headers, categories in (
        (headers_a, ["physical_activity"]), (headers_b, ["creativity"]),
    ):
        assert client.post(
            "/activities", headers=headers, json={**valid_activity, "categories": categories},
        ).status_code == 201

    for headers, other_user, prefix, label in (
        (headers_a, b.id, "Nature", "Przyroda"),
        (headers_b, a.id, "Music", "Muzyka"),
    ):
        response = client.post(
            "/recommendations/generate",
            headers=headers,
            params={"user_id": str(other_user)},
            json={"user_id": str(other_user)},
        )
        assert response.status_code == 200
        recommendations = response.json()["recommendations"]
        assert [item["name"] for item in recommendations[:2]] == [f"{prefix} a", f"{prefix} b"]
        assert label in recommendations[0]["reason"]
        assert "pozytywnie ocenianych" in recommendations[1]["reason"]


def test_catalog_api_does_not_expose_model_selection(client):
    operation = client.get("/openapi.json").json()["paths"][
        "/recommendations/generate"
    ]["post"]
    assert all(
        parameter["name"] != "model"
        for parameter in operation.get("parameters", [])
    )
