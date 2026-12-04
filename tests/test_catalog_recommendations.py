from dataclasses import replace
from datetime import datetime, timezone
from math import sqrt

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.catalog_recommendation_config import (
    DEFAULT_CATALOG_RECOMMENDATION_CONFIG as CONFIG,
    CatalogRecommendationConfig,
)
from app.models import (
    ActivityEntry,
    CatalogActivity,
    CatalogActivityFeature,
    CatalogActivityGroup,
    Tag,
    User,
    UserFeaturePreference,
    UserTagPreference,
)
from app.services.catalog_recommendations import (
    Candidate,
    build_user_profile,
    cosine_similarity,
    feature_vector,
    rank_with_mmr,
    recommend_catalog_activities,
)
from scripts.import_catalog import import_catalog

NATURE = ("tag", "nature")
MUSIC = ("tag", "music")
MOVEMENT = ("category", "physical_activity")


def _candidate(id, code, vector, group=None):
    return Candidate(id, code, code, group, vector, {})


def _activity(code, category, *, tags=(), name=None, group=None, active=True):
    return CatalogActivity(
        code=code,
        name=name or code,
        group=group,
        is_active=active,
        tags=list(tags),
        features=[
            CatalogActivityFeature(kind="category", value=category),
            CatalogActivityFeature(kind="location", value="outdoor"),
            CatalogActivityFeature(kind="company", value="alone"),
        ],
    )


def _user(email, tags=()):
    return User(
        email=email,
        password_hash="test-only",
        tag_preferences=[UserTagPreference(tag=tag) for tag in tags],
    )


def _entry(user, *, name="Własna nazwa", category="Ruch", tags=(),
           catalog=None, rating=5, before=None, after=4, place="outdoor"):
    return ActivityEntry(
        user_id=user.id if user else None,
        is_archived=user is None,
        activity_name=name,
        date=datetime(2025, 1, 1, tzinfo=timezone.utc),
        categories=[category],
        tags=list(tags),
        catalog_activity=catalog,
        location_type=place,
        company_type="alone",
        mood_before=before,
        mood_after=after,
        rating=rating,
        emotions=["joy"],
    )


def test_cosine_similarity_and_zero_vector():
    unit = {NATURE: 1.0}
    assert cosine_similarity(unit, {NATURE: 10.0}) == 1
    assert cosine_similarity(unit, {NATURE: -1.0}) == -1
    assert cosine_similarity(unit, {MUSIC: 1.0}) == 0
    assert cosine_similarity(unit, {}) == 0
    assert cosine_similarity(unit, {NATURE: 1.0, MUSIC: 1.0}) == pytest.approx(1 / sqrt(2))


def test_feature_block_weights_are_split_between_distinct_values():
    features = feature_vector(
        [NATURE, MUSIC, MUSIC, MOVEMENT, ("location", "outdoor"), ("company", "alone")],
        CONFIG,
    )
    assert features[NATURE] == features[MUSIC] == 1
    assert features[MOVEMENT] ** 2 == pytest.approx(2)
    assert features[("location", "outdoor")] ** 2 == pytest.approx(0.5)
    assert features[("company", "alone")] ** 2 == pytest.approx(0.5)


def test_mmr_penalizes_near_duplicates_and_preserves_relevance_order_at_lambda_one():
    profile = {NATURE: 1.0, MUSIC: 0.65}
    choices = [
        _candidate(1, "a", {NATURE: 1.0}),
        _candidate(2, "b", {NATURE: 1.0}),
        _candidate(3, "c", {MUSIC: 1.0}),
    ]
    pure_mmr = replace(CONFIG, max_pair_similarity=1, coverage_min_preference_ratio=1)
    relevance_only = rank_with_mmr(choices, profile, frozenset(), replace(pure_mmr, mmr_lambda=1))
    diversified = rank_with_mmr(choices, profile, frozenset(), pure_mmr)
    assert [item.candidate.id for item in relevance_only] == [1, 2, 3]
    assert [item.candidate.id for item in diversified] == [1, 3, 2]
    assert diversified[-1].mmr_score == pytest.approx(0.6 * diversified[-1].relevance - 0.4)


def test_mmr_penalizes_a_shared_group_even_with_different_features():
    choices = [
        _candidate(1, "a", {NATURE: 1.0}, group=10),
        _candidate(2, "b", {MUSIC: 1.0}, group=10),
        _candidate(3, "c", {MUSIC: 1.0}, group=11),
    ]
    result = rank_with_mmr(choices, {}, frozenset())
    assert [item.candidate.id for item in result] == [1, 3, 2]
    assert result[-1].mmr_score == pytest.approx(-0.4)


def test_mmr_ties_use_code_and_new_variants_rank_before_repeats():
    choices = [
        _candidate(1, "a", {NATURE: 1.0}, group=10),
        _candidate(2, "b", {NATURE: 1.0}, group=10),
        _candidate(3, "c", {MUSIC: 1.0}),
        _candidate(4, "d", {MUSIC: 1.0}),
    ]
    arguments = ({}, frozenset({1}))
    result = rank_with_mmr(choices, *arguments)
    assert [item.candidate.id for item in result] == [2, 3, 4]
    assert rank_with_mmr(list(reversed(choices)), *arguments) == result
    small = rank_with_mmr(choices[:2], *arguments)
    assert [item.candidate.id for item in small] == [2, 1]
    assert rank_with_mmr([], *arguments) == []


def test_invalid_configuration():
    for settings in ({"mmr_lambda": 2}, {"rating_weight": -1}, {"limit": 0}):
        with pytest.raises(ValueError):
            CatalogRecommendationConfig(**settings)


def test_missing_before_is_omitted_from_the_mood_average(db_session):
    user = _user("mood@example.com")
    db_session.add(user)
    db_session.flush()
    db_session.add(_entry(user, rating=1, before=1, after=5))
    db_session.flush()
    channels = dict(build_user_profile(db_session, user.id).channels)
    assert channels["rating"][MOVEMENT] == pytest.approx(-sqrt(2))
    assert channels["mood"][MOVEMENT] == pytest.approx(0.5 * sqrt(2))

    db_session.add(_entry(user, rating=3))
    db_session.flush()
    missing = dict(build_user_profile(db_session, user.id).channels)
    assert missing["mood"] == channels["mood"]
    assert missing["rating"][MOVEMENT] == pytest.approx(-sqrt(2) / 2)

    db_session.add(_entry(user, rating=3, before=4, after=4))
    db_session.flush()
    unchanged = dict(build_user_profile(db_session, user.id).channels)
    assert unchanged["mood"][MOVEMENT] == pytest.approx(channels["mood"][MOVEMENT] / 2)


def test_quiz_prefers_matching_features_even_with_no_history(db_session):
    nature = Tag(code="nature", label="Przyroda")
    user = _user("quiz@example.com", [nature])
    db_session.add_all([
        user,
        _activity("a_drawing", "creativity"),
        _activity("z_walking", "physical_activity", tags=[nature]),
    ])
    db_session.flush()
    result = recommend_catalog_activities(db_session, user.id)
    assert [item.code for item in result] == ["z_walking", "a_drawing"]
    assert result[0].relevance > result[1].relevance
    assert result[0].reason == "Pasuje do zainteresowania z quizu: Przyroda."


def test_feature_quiz_preference_changes_ranking_and_legacy_tags_are_ignored(db_session):
    legacy = Tag(code="low_cost", label="Niski koszt")
    user = _user("feature-quiz@example.com", [legacy])
    indoor = CatalogActivity(
        code="indoor",
        name="W domu",
        is_active=True,
        features=[
            CatalogActivityFeature(kind="category", value="physical_activity"),
            CatalogActivityFeature(kind="location", value="indoor"),
        ],
    )
    outdoor = CatalogActivity(
        code="outdoor",
        name="Na zewnątrz",
        is_active=True,
        features=[
            CatalogActivityFeature(kind="category", value="physical_activity"),
            CatalogActivityFeature(kind="location", value="outdoor"),
        ],
    )
    db_session.add_all([user, indoor, outdoor])
    db_session.flush()
    db_session.add(UserFeaturePreference(
        user_id=user.id,
        kind="location",
        value="indoor",
    ))
    db_session.flush()

    profile = build_user_profile(db_session, user.id)
    assert dict(profile.channels)["quiz"] == {
        ("location", "indoor"): pytest.approx(sqrt(0.5) * CONFIG.quiz_weight),
    }
    assert ("tag", "low_cost") not in profile.vector
    assert [
        item.code for item in recommend_catalog_activities(db_session, user.id)
    ] == ["indoor", "outdoor"]


def test_history_without_quiz_uses_entry_categories_context_and_both_tag_sources(db_session):
    nature = Tag(code="nature", label="Przyroda")
    music = Tag(code="music", label="Muzyka")
    group = CatalogActivityGroup(code="walks", name="Spacery")
    base = _activity("base", "physical_activity", tags=[nature], group=group)
    variant = _activity("variant", "physical_activity", tags=[nature], group=group)
    same_name = _activity("different_catalog_entry", "creativity", name="Własna nazwa")
    user = _user("history@example.com")
    db_session.add_all([base, variant, same_name, user])
    db_session.flush()
    db_session.add(_entry(user, catalog=base, tags=[music, nature], before=2, after=4))
    db_session.add(_entry(user, name=same_name.name))
    db_session.flush()

    profile = build_user_profile(db_session, user.id)
    assert profile.performed_ids == {base.id}
    assert profile.known_group_ids == {group.id}
    rating = dict(profile.channels)["rating"]
    assert rating[NATURE] == rating[MUSIC] == pytest.approx(0.5)
    assert rating[MOVEMENT] > 0
    assert rating[("location", "outdoor")] > 0 and rating[("company", "alone")] > 0
    result = recommend_catalog_activities(db_session, user.id)
    assert [item.code for item in result] == ["variant", "different_catalog_entry", "base"]
    assert result[0].reason.startswith("Nowy wariant znanej aktywności.")
    assert result[2].reason.startswith("Do powtórzenia.")


def test_history_without_catalog_link_still_influences_ranking(db_session):
    user = _user("unlinked@example.com")
    db_session.add_all([
        user,
        _activity("a_drawing", "creativity"),
        _activity("z_exercise", "physical_activity"),
    ])
    db_session.flush()
    db_session.add(_entry(user))
    db_session.flush()
    result = recommend_catalog_activities(db_session, user.id)
    assert [item.code for item in result] == ["z_exercise", "a_drawing"]
    assert result[0].reason.startswith("Podobna cecha pojawiała się w pozytywnie ocenianych")


def test_no_quiz_or_history_is_deterministic_and_skips_inactive_catalog_items(db_session):
    user = _user("empty@example.com")
    inactive = _activity("a_inactive", "learning", active=False)
    db_session.add_all([user, inactive])
    db_session.flush()
    assert recommend_catalog_activities(db_session, user.id) == []

    db_session.add_all([
        _activity("b_drawing", "creativity"),
        _activity("c_walking", "physical_activity"),
    ])
    db_session.flush()
    result = recommend_catalog_activities(db_session, user.id)
    assert [item.code for item in result] == ["b_drawing", "c_walking"]
    assert all(item.relevance == 0 and "braku" in item.reason for item in result)
    assert recommend_catalog_activities(db_session, user.id) == result


def test_users_do_not_share_preferences_history_or_performed_ids(db_session):
    nature = Tag(code="nature", label="Przyroda")
    music = Tag(code="music", label="Muzyka")
    archived_tag = Tag(code="archive", label="Archiwum")
    a = _user("a@example.com", [nature])
    b = _user("b@example.com", [music])
    walk = _activity("walk", "physical_activity", tags=[nature])
    concert = _activity("concert", "creativity", tags=[music])
    db_session.add_all([a, b, walk, concert])
    db_session.flush()
    db_session.add_all([
        _entry(a, catalog=walk, tags=[nature]),
        _entry(b, catalog=concert, tags=[music], category="creativity"),
        _entry(None, tags=[archived_tag], catalog=concert),
    ])
    db_session.flush()

    a_profile = build_user_profile(db_session, a.id)
    b_profile = build_user_profile(db_session, b.id)
    assert NATURE in a_profile.vector and MUSIC not in a_profile.vector
    assert MUSIC in b_profile.vector and NATURE not in b_profile.vector
    assert all(("tag", "archive") not in profile.vector for profile in (a_profile, b_profile))
    assert a_profile.performed_ids == {walk.id}
    assert b_profile.performed_ids == {concert.id}
    assert recommend_catalog_activities(db_session, a.id)[0].code == "concert"
    assert recommend_catalog_activities(db_session, b.id)[0].code == "walk"


def test_full_seed_catalog_produces_three_unique_results(db_session):
    user = _user("seed@example.com")
    db_session.add(user)
    db_session.commit()
    import_catalog(sessionmaker(bind=db_session.bind))

    results = recommend_catalog_activities(db_session, user.id)
    assert len({item.catalog_activity_id for item in results}) == 3
    assert recommend_catalog_activities(db_session, user.id) == results



def test_similar_options_from_different_groups_are_deferred_if_possible():
    choices = [
        _candidate(1, "a", {NATURE: 1.0}, group=10),
        _candidate(2, "b", {NATURE: 1.0}, group=20),
        _candidate(3, "c", {MUSIC: 1.0}, group=30),
    ]
    config = replace(CONFIG, mmr_lambda=1, coverage_min_preference_ratio=1)
    profile = {NATURE: 1.0, MUSIC: 0.65}
    ranked = rank_with_mmr(choices, profile, frozenset(), config)
    assert [item.candidate.id for item in ranked] == [1, 3, 2]
    assert [item.candidate.id for item in rank_with_mmr(choices[:2], profile, frozenset(), config)] == [1, 2]


def test_only_neutral_exploration_when_positive_matches_are_unavailable(db_session):
    user = _user("negative@example.com")
    db_session.add_all([
        user,
        _activity("movement", "physical_activity"),
        CatalogActivity(
            code="neutral", name="Propozycja neutralna", is_active=True,
            features=[
                CatalogActivityFeature(kind="category", value="learning"),
                CatalogActivityFeature(kind="location", value="indoor"),
                CatalogActivityFeature(kind="company", value="withOthers"),
            ],
        ),
    ])
    db_session.flush()
    db_session.add(_entry(user, rating=1, before=5, after=2))
    db_session.flush()
    result = recommend_catalog_activities(db_session, user.id)
    assert [item.code for item in result] == ["neutral"]
    assert result[0].relevance == 0
    assert "do wypróbowania" in result[0].reason
    assert "braku dodatniego dopasowania" in result[0].reason
    neutral = db_session.scalar(select(CatalogActivity).where(CatalogActivity.code == "neutral"))
    neutral.is_active = False
    db_session.flush()
    assert recommend_catalog_activities(db_session, user.id) == []


def test_reason_uses_a_specific_tag_that_contributed_to_the_score(db_session):
    nature = Tag(code="nature", label="Przyroda")
    music = Tag(code="music", label="Muzyka")
    user = _user("reason@example.com")
    db_session.add_all([user, _activity("a", "physical_activity", tags=[nature, music])])
    db_session.flush()
    db_session.add(_entry(user, tags=[nature]))
    db_session.flush()

    reason = recommend_catalog_activities(db_session, user.id)[0].reason
    assert reason == "Podobna cecha pojawiała się w pozytywnie ocenianych aktywnościach: Przyroda."


def test_full_catalog_covers_nature_and_secondary_interests(db_session):
    import_catalog(sessionmaker(bind=db_session.bind))
    catalog = {item.code: item for item in db_session.scalars(select(CatalogActivity))}
    tags = {tag.code: tag for tag in db_session.scalars(select(Tag))}
    nature = _user("nature-profile@example.com", [tags[code] for code in ("nature", "fresh_air", "movement")])
    repeated = _user("reading-profile@example.com")
    mixed = _user("cooking-profile@example.com")
    db_session.add_all([nature, repeated, mixed])
    db_session.flush()
    db_session.add_all([
        _entry(nature, catalog=catalog["walk"], before=2),
        _entry(nature, catalog=catalog["park_walk"]),
        *[_entry(repeated, catalog=catalog["walk"], before=2) for _ in range(18)],
        *[_entry(repeated, catalog=catalog["quiet_reading"], category="relaxation", place="indoor", rating=4) for _ in range(6)],
        *[_entry(mixed, catalog=catalog["simple_meal"], category="other", place="indoor", before=2) for _ in range(5)],
        *[_entry(mixed, catalog=catalog["language_practice"], category="learning", place="indoor", rating=4) for _ in range(3)],
    ])
    db_session.flush()

    expectations = [
        (nature, {"nature"}, {"walk", "park_walk"}),
        (repeated, {"reading"}, {"walk", "quiet_reading"}),
        (mixed, {"cooking", "learning"}, {"simple_meal", "language_practice"}),
    ]
    for user, expected_tags, performed in expectations:
        result = recommend_catalog_activities(db_session, user.id)
        codes = {item.code for item in result}
        assert len(codes) == 3 and not codes & performed
        actual_tags = {tag.code for code in codes for tag in catalog[code].tags}
        assert expected_tags <= actual_tags
        assert result == recommend_catalog_activities(db_session, user.id)
