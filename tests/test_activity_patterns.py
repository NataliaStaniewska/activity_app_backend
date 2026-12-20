import json
from fractions import Fraction

import pytest

from app.models import CatalogActivity
from app.services.activity_pattern_copy import (
    enjoyment_title,
    group_wording,
    mood_after_title,
    mood_change_title,
)
from app.services.activity_patterns import MeanGroup, _mean_candidate, select_patterns


def add(client, headers, payload, **overrides):
    result = client.post("/activities", headers=headers, json={**payload, **overrides})
    assert result.status_code == 201
    return result.json()


def stats(client, headers, **params):
    response = client.get("/statistics", headers=headers, params=params)
    assert response.status_code == 200
    json.dumps(response.json(), allow_nan=False)
    return response.json()


@pytest.mark.parametrize("size", [0, 1, 4, 5])
def test_sparse_or_unpaired_history(client, user_session, valid_activity, size):
    _, headers = user_session("sparse@example.com")
    for i in range(size):
        add(client, headers, valid_activity, moodBefore=None, rating=1 if i == 0 else 5)
    result = stats(client, headers)
    assert result["totalEntries"] == size
    assert result["patterns"] == []
    assert result["meanMoodChange"] == {"mean": None, "observations": 0}
    assert result["minimumObservations"] == 5
    if size:
        group = result["activityOccurrences"][0]
        assert group["meanMoodAfter"] == {"mean": 4.0, "observations": size}
        assert group["meanRating"]["mean"] == round((1 + 5 * (size - 1)) / size, 2)
        assert group["moodComparison"] == {
            "observations": 0, "meanBefore": None, "meanAfter": None, "meanChange": None,
            "medianChange": None, "improved": 0, "unchanged": 0, "worsened": 0,
        }


def test_catalog_identity_normalization_and_retired_entries(client, user_session, valid_activity, db_session):
    _, headers = user_session("identity@example.com")
    first = CatalogActivity(code="first", name="Spacer", is_active=True)
    second = CatalogActivity(code="second", name="Spacer", is_active=True)
    db_session.add_all([first, second])
    db_session.commit()
    add(client, headers, valid_activity, activityName="Stara nazwa", catalogActivityId=first.id)
    add(client, headers, valid_activity, activityName="Spacer", catalogActivityId=first.id)
    add(client, headers, valid_activity, activityName="Spacer", catalogActivityId=second.id)
    for name in ("  Żółty   spacer  ", "Z\u0307O\u0301ŁTY spacer", "Spacer po parku", "Spacer"):
        add(client, headers, valid_activity, activityName=name)
    first.is_active = False
    db_session.commit()
    result = stats(client, headers)
    assert result["distinctActivities"] == 5
    groups = {item["activityKey"]: item for item in result["activityOccurrences"]}
    assert groups[f"catalog:{first.id}"]["count"] == 2
    assert groups[f"catalog:{second.id}"]["count"] == 1
    assert groups[f"catalog:{first.id}"]["activityName"] != groups[f"catalog:{second.id}"]["activityName"]
    assert groups["custom:żółty spacer"]["count"] == 2
    assert groups["custom:spacer po parku"]["count"] == 1
    assert groups["custom:spacer"]["count"] == 1


@pytest.mark.parametrize("start", ["2025-03-25T00:00:00+01:00", "2025-03-02T00:00:00+01:00"])
def test_period_boundaries_and_time_zones(client, user_session, valid_activity, start):
    from datetime import datetime, timedelta, timezone

    _, headers = user_session("dates@example.com")
    left = datetime.fromisoformat(start)
    right = datetime.fromisoformat("2025-04-01T00:00:00+02:00")
    for date, rating in (
        (left - timedelta(microseconds=1), 1), (left.astimezone(timezone.utc), 2),
        (right - timedelta(microseconds=1), 4), (right, 5),
    ):
        add(client, headers, valid_activity, date=date.isoformat(), rating=rating)
    filtered = stats(client, headers, start=start, end=right.isoformat())
    assert filtered["totalEntries"] == 2
    assert filtered["activityOccurrences"][0]["meanRating"] == {"mean": 3.0, "observations": 2}
    assert stats(client, headers)["totalEntries"] == 4
    for bounds in ({"start": start}, {"start": start, "end": start},
                   {"start": "2025-03-01T00:00:00", "end": start}):
        assert client.get("/statistics", headers=headers, params=bounds).status_code == 422


def history(client, headers, payload, names, count=5, **overrides):
    data = {"rating": 3, "moodAfter": 3, "moodBefore": None, "categories": ["other"], **overrides}
    return [
        add(client, headers, payload, activityName=names[i % len(names)], **data)
        for i in range(count)
    ]


@pytest.mark.parametrize(("field", "higher", "lower", "metric", "dimension", "title"), [
    ("categories", ["learning"], ["other"], "rating", "category",
     "Wyżej oceniasz uczenie się"),
    ("locationType", "outdoor", "indoor", "rating", "location",
     "Wyżej oceniasz zajęcia na świeżym powietrzu"),
    ("companyType", "withOthers", "alone", "moodAfter", "company",
     "Samopoczucie po wspólnych zajęciach oceniasz wyżej niż po zajęciach w pojedynkę"),
])
def test_general_mean_comparison_does_not_require_mood_before(
    client, user_session, valid_activity, field, higher, lower, metric, dimension, title,
):
    _, headers = user_session("mean-pattern@example.com")
    history(client, headers, valid_activity, ("Szkic", "Gliniane kubki"), **{field: higher, metric: 5})
    history(client, headers, valid_activity, ("Reportaż", "Balet"), **{field: lower, metric: 3})
    result = stats(client, headers)
    pattern, = result["patterns"]
    assert pattern["title"] == title
    assert pattern["metric"] == metric
    assert pattern["groupDimension"] == dimension
    assert pattern["activityKey"] is None
    assert [figure["value"] for figure in pattern["figures"]] == ["5/5", "3/5"]
    assert [figure["note"] for figure in pattern["figures"]] == ["5 wpisów", "5 wpisów"]
    assert "2 z 2 aktywności po wyższej stronie i 2 z 2 po niższej" in pattern["diversity"]
    assert "popraw" not in pattern["title"].lower()
    assert result["meanMoodChange"]["observations"] == 0
    assert stats(client, headers) == result


@pytest.mark.parametrize("identity", ["same_catalog", "two_catalog_ids", "custom_aliases"])
def test_diversity_uses_catalog_identity_and_normalized_names(
    client, user_session, valid_activity, db_session, identity,
):
    _, headers = user_session("canonical-diversity@example.com")
    items = [
        CatalogActivity(code=code, name="Spacer", is_active=True) for code in ("park", "rzeka")
    ]
    db_session.add_all(items)
    db_session.commit()
    for i in range(5):
        attrs = {
            "same_catalog": {"catalogActivityId": items[0].id, "activityName": f"Nazwa {i}"},
            "two_catalog_ids": {"catalogActivityId": items[i % 2].id, "activityName": "Spacer"},
            "custom_aliases": {"activityName": "  Żółty   spacer  " if i % 2 else "Z\u0307O\u0301ŁTY spacer"},
        }[identity]
        add(client, headers, valid_activity, rating=5, locationType="outdoor", categories=["other"], moodBefore=None, **attrs)
    history(client, headers, valid_activity, ("Czytanie", "Rysowanie"), locationType="indoor")
    result = stats(client, headers)
    if identity == "two_catalog_ids":
        assert result["patterns"][0]["groupKey"] == "outdoor"
    else:
        assert result["patterns"] == []
    assert result["distinctActivities"] == (4 if identity == "two_catalog_ids" else 3)


@pytest.mark.parametrize("balanced", [True, False])
def test_diversity_needs_concordant_activities_not_only_distinct_names(
    client, user_session, valid_activity, balanced,
):
    _, headers = user_session("diverse-distribution@example.com")
    history(client, headers, valid_activity, ("Bieg",), count=4, locationType="outdoor", rating=5)
    history(client, headers, valid_activity, ("Rower",), count=1, locationType="outdoor", rating=4 if balanced else 1)
    history(client, headers, valid_activity, ("Gra", "Puzzle"), locationType="indoor", rating=3)
    result = stats(client, headers)
    assert bool(result["patterns"]) is balanced
    assert result["totalEntries"] == 10


def test_repeating_one_activity_does_not_make_an_early_or_full_mood_pattern(client, user_session, valid_activity):
    _, headers = user_session("repeated@example.com")
    for count in (4, 6):
        history(client, headers, valid_activity, ("Spacer",), count=count, rating=5, moodBefore=2, moodAfter=4)
        assert stats(client, headers)["patterns"] == []
    assert stats(client, headers)["activityOccurrences"][0]["moodComparison"]["observations"] == 10


@pytest.mark.parametrize(("field", "group_value", "dimension", "key", "before", "after", "result"), [
    ("categories", ["relaxation"], "category", "relaxation", 2, 4, "lepiej"),
    ("categories", ["relaxation"], "category", "relaxation", 4, 2, "gorzej"),
    ("categories", ["relaxation"], "category", "relaxation", 3, 3, "zwykle się nie zmienia"),
    ("locationType", "outdoor", "location", "outdoor", 2, 4, "lepiej"),
    ("locationType", "outdoor", "location", "outdoor", 4, 2, "gorzej"),
    ("companyType", "withOthers", "company", "withOthers", 2, 4, "lepiej"),
    ("companyType", "withOthers", "company", "withOthers", 4, 2, "gorzej"),
])
def test_paired_change_at_general_levels(
    client, user_session, valid_activity, field, group_value, dimension, key, before, after, result,
):
    _, headers = user_session("grouped-pairs@example.com")
    history(client, headers, valid_activity, ("Bieg", "Rower"), moodBefore=before, moodAfter=after,
            **{field: group_value})
    history(client, headers, valid_activity, ("Szkic", "Haft"), count=5,
            locationType="indoor" if dimension == "location" else "outdoor",
            companyType="alone", moodBefore=after, moodAfter=after)
    history(client, headers, valid_activity, ("Brak oceny przed",), count=1, moodAfter=after,
            **{field: group_value})
    patterns = stats(client, headers)["patterns"]
    pattern = next(item for item in patterns
                   if (item["groupDimension"], item["groupKey"], item["metric"]) == (dimension, key, "moodChange"))
    assert pattern["metric"] == "moodChange"
    assert result in pattern["title"]
    assert pattern["figures"][0]["value"] == "5 z 5 pełnych pomiarów"
    assert pattern["figures"][1]["value"] == f"{after - before} pkt"
    assert "2 z 2 różnych aktywności" in pattern["diversity"]
    assert not pattern["preliminary"]


def test_category_complements_with_overlapping_categories_and_period_and_account(client, user_session, valid_activity):
    _, owner = user_session("category-window@example.com")
    _, other = user_session("out-of-scope@example.com")
    date = "2025-03-08T12:00:00Z"
    for labels, score, names in (
        (["learning", "relaxation"], 4, ("Haft", "Glina")),
        (["learning"], 5, ("Czytanie", "Podcast")),
        (["relaxation"], 1, ("Spacer", "Puzzle")),
    ):
        history(client, owner, valid_activity, names, 6, categories=labels, rating=score, date=date)
    for headers, timestamp in ((owner, "2025-03-01T12:00:00Z"), (other, date)):
        history(client, headers, valid_activity, ("Inne",), categories=["learning"], rating=1, date=timestamp)
    result = stats(client, owner, start="2025-03-08T00:00:00Z", end="2025-03-09T00:00:00Z")
    assert result["totalEntries"] == 18
    assert {group["name"]: group["count"] for group in result["categories"]} == {"learning": 12, "relaxation": 12}
    pattern, = result["patterns"]
    assert pattern["groupKey"] == "learning"
    assert pattern["figures"] == [
        {"label": "Nauka", "value": "4,5/5", "note": "12 wpisów"},
        {"label": "Pozostałe wpisy", "value": "1/5", "note": "6 wpisów"},
    ]
    assert stats(client, other)["patterns"] == []


@pytest.mark.parametrize(("count", "diverse", "expected"), [
    (2, True, False), (3, False, False), (3, True, True), (4, True, True), (5, True, False),
])
def test_preliminary_pleasure_needs_multiple_activities(client, user_session, valid_activity, count, diverse, expected):
    _, headers = user_session("early-general@example.com")
    history(client, headers, valid_activity, ("Rower", "Bieg") if diverse else ("Rower",), count, rating=5)
    patterns = stats(client, headers)["patterns"]
    assert bool(patterns) is expected
    if expected:
        pattern, = patterns
        assert pattern["preliminary"]
        assert pattern["title"] == "Na razie wygląda na to, że lubisz aktywności oznaczone jako „Inne”"
        assert pattern["figures"][0]["note"] == f"{count} wpisy"
        assert "2 różnych aktywności" in pattern["diversity"]


def test_early_group_change_and_corrobation_after_incomplete_entry(client, user_session, valid_activity):
    _, headers = user_session("early-paired-group@example.com")
    history(client, headers, valid_activity, ("Rower",), count=2, moodBefore=2, moodAfter=4)
    history(client, headers, valid_activity, ("Spacer",), count=1)
    assert stats(client, headers)["patterns"] == []
    history(client, headers, valid_activity, ("Joga",), count=1, moodBefore=2, moodAfter=4)
    pattern, = stats(client, headers)["patterns"]
    assert pattern["preliminary"]
    assert pattern["figures"][0]["value"] == "3 z 3 pełnych pomiarów"


def test_recompute_after_mutations_at_70_percent_and_deduplicate_groups(client, user_session, valid_activity):
    _, headers = user_session("mutation-example@example.com")
    first = history(client, headers, valid_activity, ("Joga",), count=4, moodBefore=3, moodAfter=4)
    history(client, headers, valid_activity, ("Spacer",), count=3, moodBefore=3, moodAfter=4)
    history(client, headers, valid_activity, ("Puzzle",), count=3, moodBefore=3, moodAfter=3)
    baseline = stats(client, headers)
    pattern, = baseline["patterns"]
    assert pattern["figures"][0]["value"] == "7 z 10 pełnych pomiarów"
    extra, = history(client, headers, valid_activity, ("Puzzle",), count=1, moodBefore=3, moodAfter=3)
    assert stats(client, headers)["patterns"] == []
    assert client.delete(f"/activities/{extra['id']}", headers=headers).status_code == 204
    assert stats(client, headers) == baseline
    path = f"/activities/{first[0]['id']}"
    updated = client.put(path, headers=headers, json={
        **valid_activity, "activityName": "Joga", "categories": ["other"], "moodBefore": 3, "moodAfter": 3,
    })
    assert updated.status_code == 200
    assert stats(client, headers)["patterns"] == []


def test_limit_and_determinism_for_multiple_general_patterns(client, user_session, valid_activity):
    _, headers = user_session("general-limit@example.com")
    for category in ("physical_activity", "relaxation", "creativity", "learning"):
        history(client, headers, valid_activity, (category + " 1", category + " 2"), categories=[category], rating=5)
    history(client, headers, valid_activity, ("Tło 1", "Tło 2"), 15, rating=1)
    result = stats(client, headers)
    assert len(result["patterns"]) == 3
    assert all(item["metric"] == "rating" and item["groupDimension"] == "category" for item in result["patterns"])
    assert stats(client, headers) == result


def test_mean_threshold_before_rounding_and_hidden_complement():
    low = MeanGroup("indoor", "Wewnątrz", frozenset(range(5)), Fraction(3), (Fraction(3),) * 2)
    for delta, qualifies in ((Fraction(499, 1000), False), (Fraction(1, 2), True)):
        mean = low.mean + delta
        high = MeanGroup("outdoor", "Na zewnątrz", frozenset(range(5, 10)), mean, (mean,) * 2)
        assert (_mean_candidate("location", low, high, "rating") is not None) == qualifies
        assert _mean_candidate("category", low, high, "rating") is None


def test_deduplicates_same_groups_and_keeps_distinct_metrics():
    high = MeanGroup("outdoor", "Na zewnątrz", frozenset(range(5)), Fraction(5), (Fraction(5),) * 2)
    low = MeanGroup("indoor", "Wewnątrz", frozenset(range(5, 10)), Fraction(3), (Fraction(3),) * 2)
    originals = [
        _mean_candidate("location", high, low, "rating"),
        _mean_candidate("company", high, low, "moodAfter"),
    ]
    assert all(originals)
    result = select_patterns(originals)
    assert len(result) == 1
    assert result == select_patterns(list(reversed(originals)))
    different = MeanGroup(low.key, low.label, low.ids, Fraction(2), (Fraction(2),) * 2)
    candidates = [originals[0], _mean_candidate("location", high, different, "moodAfter")]
    assert len(select_patterns(candidates)) == 2


def test_lower_learning_mean_is_visible_without_an_inverted_insight(client, user_session, valid_activity):
    _, headers = user_session("learning-screen@example.com")
    for labels, ratings in (
        (["learning", "other"], [4, 4, 4, 4, 5]),
        (["other"], [4, 5, 5, 5, 5]),
    ):
        for index, rating in enumerate(ratings):
            add(client, headers, valid_activity, categories=labels, rating=rating, moodBefore=None,
                activityName=f"{labels[0]} {index % 2}")
    result = stats(client, headers)
    assert result["patterns"] == []
    category = next(item for item in result["categories"] if item["name"] == "learning")
    assert category["meanRating"] == {"mean": 4.2, "observations": 5}


def test_opposite_directions_are_explicitly_about_different_metrics(client, user_session, valid_activity):
    _, headers = user_session("separate-metrics@example.com")
    history(client, headers, valid_activity, ("Bieg", "Rower"), locationType="outdoor", rating=5, moodAfter=1)
    history(client, headers, valid_activity, ("Szkic", "Haft"), locationType="indoor", rating=1, moodAfter=5)
    result = stats(client, headers)
    assert [(item["metric"], item["title"]) for item in result["patterns"]] == [
        ("rating", "Wyżej oceniasz zajęcia na świeżym powietrzu"),
        ("moodAfter", "Samopoczucie po zajęciach w pomieszczeniach oceniasz wyżej niż po zajęciach na świeżym powietrzu"),
    ]

@pytest.mark.parametrize(("key", "rated", "after"), [
    ("physical_activity", "aktywność fizyczną", "aktywnościach ruchowych"),
    ("relaxation", "chwile relaksu", "chwilach relaksu"),
    ("creativity", "twórcze zajęcia", "twórczych zajęciach"),
    ("socializing", "spotkania z innymi", "spotkaniach z innymi"),
    ("learning", "uczenie się", "zajęciach związanych z nauką"),
    ("other", "aktywności oznaczone jako „Inne”", "aktywnościach oznaczonych jako „Inne”"),
    ("indoor", "zajęcia w pomieszczeniach", "zajęciach w pomieszczeniach"),
    ("outdoor", "zajęcia na świeżym powietrzu", "zajęciach na świeżym powietrzu"),
    ("mixed", "zajęcia łączące wnętrza i plener", "zajęciach łączących wnętrza i plener"),
    ("alone", "zajęcia w pojedynkę", "zajęciach w pojedynkę"),
    ("withOthers", "wspólne zajęcia", "wspólnych zajęciach"),
    ("legacy", "aktywności oznaczone jako „Dawna grupa”", "aktywnościach oznaczonych jako „Dawna grupa”"),
])
def test_pattern_copy_by_group_and_measure(key, rated, after):
    group = group_wording(key, "Dawna grupa")
    assert enjoyment_title(group) == f"Wyżej oceniasz {rated}"
    assert enjoyment_title(group, preliminary=True) == f"Na razie wygląda na to, że lubisz {rated}"
    assert mood_after_title(group, "w pozostałych wpisach") == (
        f"Samopoczucie po {after} oceniasz wyżej niż w pozostałych wpisach"
    )
    for direction, established, preliminary in (
        (1, "często czujesz się lepiej niż wcześniej", "czujesz się lepiej niż wcześniej"),
        (0, "Twoje samopoczucie zwykle się nie zmienia", "Twoje samopoczucie się nie zmienia"),
        (-1, "często czujesz się gorzej niż wcześniej", "czujesz się gorzej niż wcześniej"),
    ):
        assert mood_change_title(group, direction, preliminary=False) == f"Po {after} {established}"
        assert mood_change_title(group, direction, preliminary=True) == (
            f"Pierwsze pomiary sugerują, że po {after} {preliminary}"
        )


def test_after_only_title_does_not_infer_good_mood_or_improvement(client, user_session, valid_activity):
    _, headers = user_session("low-mood@example.com")
    history(client, headers, valid_activity, ("Spacer", "Rower"), moodAfter=3, locationType="outdoor")
    history(client, headers, valid_activity, ("Film", "Czytanie"), moodAfter=2, locationType="indoor")

    result = stats(client, headers)
    pattern, = result["patterns"]
    assert pattern["metric"] == "moodAfter"
    assert pattern["title"] == (
        "Samopoczucie po zajęciach na świeżym powietrzu oceniasz wyżej niż po zajęciach w pomieszczeniach"
    )
    assert [figure["value"] for figure in pattern["figures"]] == ["3/5", "2/5"]
    assert [figure["note"] for figure in pattern["figures"]] == ["5 wpisów", "5 wpisów"]
    assert result["meanMoodChange"]["observations"] == 0
