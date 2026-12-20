from app.models.catalog import CatalogActivity


def test_catalog_idea_is_saved_once_per_account(client, db_session, user_session):
    catalog = CatalogActivity(code="walk", name="Spacer", is_active=True)
    db_session.add(catalog)
    db_session.commit()
    _, owner = user_session("ideas-owner@example.com")
    _, other = user_session("ideas-other@example.com")

    payload = {"name": "Spacer", "catalogActivityId": catalog.id, "category": "physical_activity"}
    created = client.post("/saved-activities", headers=owner, json=payload)
    assert created.status_code == 201
    idea = created.json()
    assert idea == {
        "id": idea["id"], "name": "Spacer", "catalogActivityId": catalog.id,
        "category": "physical_activity", "fromRecommendation": True,
    }
    repeat = client.post("/saved-activities", headers=owner, json={**payload, "name": "Inna nazwa"})
    assert repeat.status_code == 200
    assert repeat.json() == idea
    assert client.get("/saved-activities", headers=owner).json() == [idea]

    assert client.get("/saved-activities", headers=other).json() == []
    assert client.delete(f"/saved-activities/{idea['id']}", headers=other).status_code == 404
    assert client.post("/saved-activities", headers=other, json=payload).status_code == 201
    assert client.get("/saved-activities", headers=owner).json() == [idea]


def test_manual_idea_can_be_read_and_deleted_after_new_login(client, register_verified):
    credentials = {"email": "manual-ideas@example.com", "password": "example-password-for-test"}
    assert register_verified(credentials).status_code == 202

    def sign_in():
        token = client.post("/auth/login", json=credentials).json()["access_token"]
        return {"Authorization": f"Bearer {token}"}

    first_session = sign_in()
    response = client.post("/saved-activities", headers=first_session, json={"name": " Czytanie "})
    assert response.status_code == 201
    idea = response.json()
    assert idea == {
        "id": idea["id"], "name": "Czytanie", "category": None,
        "catalogActivityId": None, "fromRecommendation": False,
    }
    duplicate = client.post("/saved-activities", headers=first_session, json={"name": "czytanie"})
    assert duplicate.status_code == 200
    assert duplicate.json() == idea
    assert client.post("/auth/logout", headers=first_session).status_code == 204

    second_session = sign_in()
    assert client.get("/saved-activities", headers=second_session).json() == [idea]
    assert client.delete(f"/saved-activities/{idea['id']}", headers=second_session).status_code == 204
    assert client.get("/saved-activities", headers=second_session).json() == []


def test_saved_activity_requires_session_and_active_catalog_entry(client, user_session):
    _, headers = user_session("private-ideas@example.com")
    assert client.get("/saved-activities").status_code == 401
    assert client.post("/saved-activities", json={"name": "Spacer"}).status_code == 401
    assert client.delete("/saved-activities/1").status_code == 401
    assert client.post(
        "/saved-activities", headers=headers, json={"name": "Spacer", "catalogActivityId": 999}
    ).status_code == 422
