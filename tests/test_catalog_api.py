import pytest

from app.models import CatalogActivity, CatalogActivityFeature, CatalogActivityGroup, Tag

pytestmark = pytest.mark.usefixtures("authenticated_user")


@pytest.fixture
def activity_catalog(db_session):
    nature = Tag(code="nature", label="Przyroda")
    group = CatalogActivityGroup(code="walk", name="Spacer")
    walk = CatalogActivity(
        code="yellow_walk",
        name="Żółty spacer",
        description="Spacer po okolicy.",
        group=group,
        duration_minutes=25,
        is_active=True,
        tags=[nature],
        features=[
            CatalogActivityFeature(kind="category", value="physical_activity"),
            CatalogActivityFeature(kind="category", value="relaxation"),
            CatalogActivityFeature(kind="location", value="outdoor"),
            CatalogActivityFeature(kind="company", value="alone"),
            CatalogActivityFeature(kind="company", value="withOthers"),
        ],
    )
    breathing = CatalogActivity(
        code="breathing",
        name="Ćwiczenie oddechowe",
        is_active=True,
        features=[
            CatalogActivityFeature(kind="category", value="relaxation"),
            CatalogActivityFeature(kind="location", value="indoor"),
            CatalogActivityFeature(kind="company", value="alone"),
        ],
    )
    inactive = CatalogActivity(
        code="inactive",
        name="Nieaktywna propozycja",
        is_active=False,
    )
    db_session.add_all([walk, breathing, inactive])
    db_session.commit()
    return {"walk": walk, "breathing": breathing, "inactive": inactive, "nature": nature}


def test_catalog_requires_valid_session(client):
    response = client.get(
        "/catalog/activities", headers={"Authorization": "Bearer invalid"},
    )
    assert response.status_code == 401


def test_catalog_lists_active_items_with_variant_and_features(
    client, activity_catalog,
):
    response = client.get("/catalog/activities")

    assert response.status_code == 200
    results = response.json()
    assert [item["name"] for item in results] == [
        "Ćwiczenie oddechowe",
        "Żółty spacer",
    ]
    walk = results[1]
    assert walk == {
        "id": activity_catalog["walk"].id,
        "name": "Żółty spacer",
        "description": "Spacer po okolicy.",
        "categories": ["physical_activity", "relaxation"],
        "tags": [{
            "id": activity_catalog["nature"].id,
            "code": "nature",
            "label": "Przyroda",
        }],
        "locations": ["outdoor"],
        "companies": ["alone", "withOthers"],
        "durationMinutes": 25,
        "isVariant": True,
        "variantGroup": {
            "id": activity_catalog["walk"].group_id,
            "code": "walk",
            "name": "Spacer",
        },
    }


@pytest.mark.parametrize("query", ["ŻÓŁTY", "zolty", "óŁtY"])
def test_catalog_search_is_case_and_polish_diacritic_insensitive(
    client, activity_catalog, query,
):
    response = client.get("/catalog/activities", params={"q": query})

    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [activity_catalog["walk"].id]


def test_catalog_filters_by_category_code_or_polish_label(client, activity_catalog):
    response = client.get("/catalog/activities", params={"category": "Ruch"})

    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [activity_catalog["walk"].id]
    relaxation = client.get(
        "/catalog/activities", params={"category": "relaxation"},
    )
    assert relaxation.status_code == 200
    assert {item["id"] for item in relaxation.json()} == {
        activity_catalog["walk"].id,
        activity_catalog["breathing"].id,
    }


def test_catalog_rejects_unknown_category(client, activity_catalog):
    assert client.get(
        "/catalog/activities", params={"category": "nieznana"},
    ).status_code == 422


def test_create_catalog_activity_preserves_performance_details(
    client, valid_activity, activity_catalog, db_session,
):
    payload = {
        **valid_activity,
        "activityName": "Mój spacer po pracy",
        "catalogActivityId": activity_catalog["walk"].id,
        "moodBefore": 2,
        "moodAfter": 5,
        "rating": 4,
        "locationType": "mixed",
        "companyType": "withOthers",
        "notes": "Zmieniona trasa i tempo.",
    }

    response = client.post("/activities", json=payload)

    assert response.status_code == 201
    created = response.json()
    assert created["activityName"] == "Mój spacer po pracy"
    assert created["catalogActivityId"] == activity_catalog["walk"].id
    assert created["moodBefore"] == 2
    assert created["moodAfter"] == 5
    assert created["rating"] == 4
    assert created["locationType"] == "mixed"
    assert created["companyType"] == "withOthers"
    assert created["notes"] == "Zmieniona trasa i tempo."
    assert db_session.get(CatalogActivity, activity_catalog["walk"].id).id == created[
        "catalogActivityId"
    ]


def test_create_custom_activity_with_tags_and_legacy_payload(
    client, valid_activity, activity_catalog,
):
    tagged = client.post(
        "/activities",
        json={**valid_activity, "tagIds": [activity_catalog["nature"].id]},
    )
    legacy = client.post("/activities", json=valid_activity)

    assert tagged.status_code == legacy.status_code == 201
    assert tagged.json()["catalogActivityId"] is None
    assert tagged.json()["tags"] == [{
        "id": activity_catalog["nature"].id,
        "code": "nature",
        "label": "Przyroda",
    }]
    assert legacy.json()["catalogActivityId"] is None
    assert legacy.json()["tags"] == []


@pytest.mark.parametrize("catalog_id", [0, -1, 2_147_483_648, "1", True])
def test_activity_rejects_malformed_catalog_ids(client, valid_activity, catalog_id):
    response = client.post(
        "/activities",
        json={**valid_activity, "catalogActivityId": catalog_id},
    )

    assert response.status_code == 422


def test_activity_rejects_missing_or_inactive_catalog_entry(
    client, valid_activity, activity_catalog,
):
    for catalog_id in (999_999, activity_catalog["inactive"].id):
        response = client.post(
            "/activities",
            json={**valid_activity, "catalogActivityId": catalog_id},
        )
        assert response.status_code == 422


@pytest.mark.parametrize("tag_ids", [[999_999], [True], [1.0], [1, 1]])
def test_custom_activity_rejects_invalid_tag_ids(client, valid_activity, tag_ids):
    response = client.post(
        "/activities",
        json={**valid_activity, "tagIds": tag_ids},
    )

    assert response.status_code == 422


def test_linked_activity_remains_private_to_its_owner(
    client, valid_activity, activity_catalog, user_session,
):
    _, owner_headers = user_session("catalog-owner@example.com")
    _, other_headers = user_session("catalog-other@example.com")
    created = client.post(
        "/activities",
        headers=owner_headers,
        json={
            **valid_activity,
            "catalogActivityId": activity_catalog["walk"].id,
        },
    )
    assert created.status_code == 201
    activity_id = created.json()["id"]

    assert client.get(
        f"/activities/{activity_id}", headers=other_headers,
    ).status_code == 404
    assert client.get("/catalog/activities", headers=other_headers).status_code == 200
