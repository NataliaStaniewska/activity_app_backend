import pytest

from app.models import Tag, UserFeaturePreference, UserTagPreference

ENDPOINT = "/users/me/interest-preferences"
QUIZ_OPTIONS = [
    ("tag", "nature"),
    ("tag", "creativity"),
    ("tag", "reading"),
    ("tag", "music"),
    ("category", "physical_activity"),
    ("tag", "cooking"),
    ("tag", "games"),
    ("tag", "learning"),
    ("tag", "culture"),
    ("location", "indoor"),
    ("location", "outdoor"),
    ("tag", "calm"),
    ("tag", "movement"),
    ("company", "alone"),
    ("company", "withOthers"),
]
TAG_CODES = {
    "nature", "creativity", "reading", "music", "cooking",
    "games", "learning", "culture", "calm", "movement",
}


@pytest.fixture
def quiz_tags(db_session):
    tags = {
        code: Tag(code=code, label=code)
        for code in TAG_CODES | {"low_cost", "at_home", "fresh_air", "social"}
    }
    db_session.add_all(tags.values())
    db_session.commit()
    return tags


def _features(pairs):
    return [{"kind": kind, "value": value} for kind, value in pairs]


def test_interest_preferences_require_a_valid_session(client, user_session):
    _, headers = user_session("feature-auth@example.com")
    assert client.get(ENDPOINT).status_code == 401
    assert client.put(ENDPOINT, json={"features": []}).status_code == 401
    assert client.post("/auth/logout", headers=headers).status_code == 204
    assert client.get(ENDPOINT, headers=headers).status_code == 401
    assert client.put(
        ENDPOINT, headers=headers, json={"features": None},
    ).status_code == 401


def test_all_fifteen_quiz_options_round_trip_and_complete_onboarding(
    client, user_session, quiz_tags,
):
    _, headers = user_session("all-options@example.com")
    pairs = sorted(QUIZ_OPTIONS)
    response = client.put(ENDPOINT, headers=headers, json={"features": _features(pairs)})
    assert response.status_code == 200
    assert response.json() == {"features": _features(pairs)}
    assert client.get(ENDPOINT, headers=headers).json() == response.json()
    assert client.get("/auth/me", headers=headers).json()[
        "interestsOnboardingCompleted"
    ] is True
    assert {
        tag["code"] for tag in client.get("/users/me/interests", headers=headers).json()
    } == TAG_CODES


def test_quiz_replacement_preserves_unrepresented_historical_preferences(
    client, user_session, db_session, quiz_tags,
):
    user, headers = user_session("preserve-history@example.com")
    db_session.add_all([
        UserTagPreference(user_id=user.id, tag_id=quiz_tags["nature"].id),
        UserTagPreference(user_id=user.id, tag_id=quiz_tags["reading"].id),
        UserTagPreference(user_id=user.id, tag_id=quiz_tags["low_cost"].id),
        UserFeaturePreference(user_id=user.id, kind="category", value="relaxation"),
        UserFeaturePreference(user_id=user.id, kind="location", value="mixed"),
        UserFeaturePreference(user_id=user.id, kind="location", value="indoor"),
        UserFeaturePreference(user_id=user.id, kind="company", value="withOthers"),
    ])
    db_session.commit()
    selected = [
        ("tag", "music"),
        ("category", "physical_activity"),
        ("location", "outdoor"),
        ("company", "alone"),
    ]

    response = client.put(
        ENDPOINT, headers=headers, json={"features": _features(selected)},
    )

    assert response.status_code == 200
    assert {
        (item["kind"], item["value"])
        for item in response.json()["features"]
    } == {
        *selected,
        ("category", "relaxation"),
        ("location", "mixed"),
    }
    assert client.get("/users/me/interests", headers=headers).json() == [
        {"id": quiz_tags["low_cost"].id, "code": "low_cost", "label": "low_cost"},
        {"id": quiz_tags["music"].id, "code": "music", "label": "music"},
    ]


def test_skip_completes_onboarding_without_changing_existing_preferences(
    client, user_session, db_session, quiz_tags,
):
    user, headers = user_session("skip-preserve@example.com")
    db_session.add_all([
        UserTagPreference(user_id=user.id, tag_id=quiz_tags["nature"].id),
        UserTagPreference(user_id=user.id, tag_id=quiz_tags["low_cost"].id),
        UserFeaturePreference(user_id=user.id, kind="category", value="relaxation"),
        UserFeaturePreference(user_id=user.id, kind="location", value="mixed"),
    ])
    db_session.commit()

    response = client.put(ENDPOINT, headers=headers, json={"features": None})

    assert response.status_code == 200
    assert response.json() == {
        "features": _features([
            ("category", "relaxation"),
            ("location", "mixed"),
            ("tag", "nature"),
        ])
    }
    assert client.get("/auth/me", headers=headers).json()[
        "interestsOnboardingCompleted"
    ] is True
    assert {
        (preference.tag_id, preference.user_id)
        for preference in db_session.query(UserTagPreference).all()
    } == {
        (quiz_tags["nature"].id, user.id),
        (quiz_tags["low_cost"].id, user.id),
    }


@pytest.mark.parametrize(
    "feature",
    [
        {"kind": "tag", "value": "low_cost"},
        {"kind": "tag", "value": "missing"},
        {"kind": "category", "value": "relaxation"},
        {"kind": "location", "value": "mixed"},
        {"kind": "company", "value": "unknown"},
        {"kind": "invalid", "value": "x"},
    ],
)
def test_invalid_or_non_quiz_features_do_not_change_preferences(
    client, user_session, quiz_tags, feature,
):
    _, headers = user_session("invalid-feature@example.com")
    valid = {"kind": "tag", "value": "nature"}
    assert client.put(
        ENDPOINT, headers=headers, json={"features": [valid]},
    ).status_code == 200

    response = client.put(
        ENDPOINT, headers=headers, json={"features": [feature]},
    )

    assert response.status_code == 422
    assert client.get(ENDPOINT, headers=headers).json() == {
        "features": [valid]
    }
    assert client.get("/auth/me", headers=headers).json()[
        "interestsOnboardingCompleted"
    ] is True


def test_duplicate_features_are_rejected_without_clearing_saved_choices(
    client, user_session, quiz_tags,
):
    _, headers = user_session("duplicate-feature@example.com")
    saved = {"kind": "tag", "value": "nature"}
    assert client.put(
        ENDPOINT, headers=headers, json={"features": [saved]},
    ).status_code == 200

    response = client.put(
        ENDPOINT, headers=headers, json={"features": [saved, saved]},
    )

    assert response.status_code == 422
    assert client.get(ENDPOINT, headers=headers).json() == {"features": [saved]}


def test_preferences_are_isolated_between_accounts(
    client, user_session, quiz_tags,
):
    _, headers_a = user_session("features-a@example.com")
    _, headers_b = user_session("features-b@example.com")
    assert client.put(
        ENDPOINT,
        headers=headers_a,
        json={"features": _features([("tag", "nature"), ("location", "indoor")])},
    ).status_code == 200
    assert client.put(
        ENDPOINT,
        headers=headers_b,
        json={"features": _features([("tag", "music"), ("company", "alone")])},
    ).status_code == 200
    assert client.get(ENDPOINT, headers=headers_a).json() == {
        "features": _features([("location", "indoor"), ("tag", "nature")])
    }
    assert client.get(ENDPOINT, headers=headers_b).json() == {
        "features": _features([("company", "alone"), ("tag", "music")])
    }


def test_preferences_survive_logout_and_a_new_login(
    client, register_verified, quiz_tags,
):
    from app.api.routes.auth import rate_storage

    rate_storage.reset()
    credentials = {"email": "feature-relogin@example.com", "password": "TestoweHasło2026"}
    assert register_verified(credentials).status_code == 202

    def login():
        response = client.post("/auth/login", json=credentials)
        assert response.status_code == 200
        body = response.json()
        return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]

    try:
        first_headers, _ = login()
        selected = _features([
            ("tag", "culture"),
            ("category", "physical_activity"),
            ("location", "outdoor"),
            ("company", "withOthers"),
        ])
        assert client.put(
            ENDPOINT, headers=first_headers, json={"features": selected},
        ).status_code == 200
        assert client.post("/auth/logout", headers=first_headers).status_code == 204

        second_headers, user = login()
        assert user["interestsOnboardingCompleted"] is True
        assert client.get(ENDPOINT, headers=second_headers).json() == {
            "features": _features(sorted(
                (feature["kind"], feature["value"]) for feature in selected
            ))
        }
    finally:
        rate_storage.reset()
