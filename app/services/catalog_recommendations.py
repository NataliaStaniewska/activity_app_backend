from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from math import fsum, sqrt
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.activity_vocabulary import CATEGORY_ALIASES, CATEGORY_LABELS, resolve_id
from app.core.catalog_recommendation_config import (
    DEFAULT_CATALOG_RECOMMENDATION_CONFIG,
    CatalogRecommendationConfig,
)
from app.core.interest_preferences import QUIZ_TAG_CODES
from app.models.activity import ActivityEntry
from app.models.catalog import CatalogActivity, Tag
from app.models.user import UserFeaturePreference, UserTagPreference

Feature = tuple[str, str]
Vector = Mapping[Feature, float]
RECENCY_PENALTY = 0.25

_CONTEXT_LABELS = {
    ("location", "indoor"): "wewnątrz",
    ("location", "outdoor"): "na zewnątrz",
    ("location", "mixed"): "wewnątrz i na zewnątrz",
    ("company", "alone"): "samodzielnie",
    ("company", "withOthers"): "z innymi",
}
_REASON_PREFIXES = {
    "quiz": "Pasuje do zainteresowania z quizu",
    "rating": "Podobna cecha pojawiała się w pozytywnie ocenianych aktywnościach",
    "mood": "Podobna cecha pojawiała się przy zaobserwowanej poprawie samopoczucia",
}


@dataclass(frozen=True)
class Candidate:
    id: int
    code: str
    name: str
    group_id: int | None
    vector: Vector
    labels: Mapping[Feature, str]
    category: str = "other"


@dataclass(frozen=True)
class RankedCandidate:
    candidate: Candidate
    relevance: float
    mmr_score: float
    new_preferences: frozenset[Feature]


@dataclass(frozen=True)
class Recommendation:
    catalog_activity_id: int
    code: str
    name: str
    category: str
    reason: str
    relevance: float
    mmr_score: float


@dataclass(frozen=True)
class UserProfile:
    vector: Vector
    channels: tuple[tuple[str, Vector], ...]
    performed_ids: frozenset[int]
    known_group_ids: frozenset[int]
    category_tags: Mapping[Feature, frozenset[Feature]]


def cosine_similarity(left: Vector, right: Vector) -> float:
    """The zero vector has no detectable similarity to any vector."""
    left_norm = sqrt(fsum(value * value for value in left.values()))
    right_norm = sqrt(fsum(value * value for value in right.values()))
    if not left_norm or not right_norm:
        return 0.0
    dot = fsum(left[key] * right[key] for key in sorted(left.keys() & right.keys()))
    return max(-1.0, min(1.0, dot / (left_norm * right_norm)))


def feature_vector(
    features: Iterable[Feature], config: CatalogRecommendationConfig,
) -> dict[Feature, float]:
    """Every nonempty feature block has squared norm equal to its weight."""
    blocks: dict[str, set[str]] = defaultdict(set)
    for kind, code in features:
        blocks[kind].add(code)
    vector = {}
    for kind, weight in config.feature_weights.items():
        if weight and blocks[kind]:
            value = sqrt(weight / len(blocks[kind]))
            vector.update(((kind, code), value) for code in sorted(blocks[kind]))
    return vector


def _weighted_mean(samples: Sequence[tuple[Vector, float]], weight: float) -> Vector:
    if not samples or not weight:
        return {}
    totals: dict[Feature, list[float]] = defaultdict(list)
    for vector, signal in samples:
        for feature, value in vector.items():
            totals[feature].append(value * signal)
    return {
        feature: weight * fsum(values) / len(samples)
        for feature, values in totals.items()
    }


def _entry_features(entry: ActivityEntry) -> Iterable[Feature]:
    for value in entry.categories:
        if category := resolve_id(value, CATEGORY_ALIASES):
            yield "category", category
    yield "location", entry.location_type
    yield "company", entry.company_type
    for tag in entry.tags:
        yield "tag", tag.code
    if entry.catalog_activity is not None:
        for tag in entry.catalog_activity.tags:
            yield "tag", tag.code


def build_user_profile(
    db: Session,
    user_id: UUID,
    config: CatalogRecommendationConfig = DEFAULT_CATALOG_RECOMMENDATION_CONFIG,
) -> UserProfile:
    tag_preferences = db.scalars(
        select(UserTagPreference)
        .join(Tag, Tag.id == UserTagPreference.tag_id)
        .where(
            UserTagPreference.user_id == user_id,
            Tag.code.in_(QUIZ_TAG_CODES),
        )
        .options(selectinload(UserTagPreference.tag))
    )
    feature_preferences = db.scalars(
        select(UserFeaturePreference)
        .where(UserFeaturePreference.user_id == user_id)
    )
    quiz_vector = feature_vector(
        (
            *(("tag", preference.tag.code) for preference in tag_preferences),
            *((preference.kind, preference.value) for preference in feature_preferences),
        ),
        config,
    )
    entries = db.scalars(
        select(ActivityEntry)
        .where(ActivityEntry.user_id == user_id, ActivityEntry.is_archived.is_(False))
        .options(
            selectinload(ActivityEntry.tags),
            selectinload(ActivityEntry.catalog_activity).selectinload(CatalogActivity.tags),
        )
        .order_by(ActivityEntry.id)
    )

    ratings = []
    moods = []
    performed_ids = set()
    known_group_ids = set()
    category_tags: dict[Feature, set[Feature]] = defaultdict(set)
    for entry in entries:
        vector = feature_vector(_entry_features(entry), config)
        rating = (entry.rating - 3) / 2
        ratings.append((vector, rating))
        mood = None
        if entry.mood_before is not None:
            mood = (entry.mood_after - entry.mood_before) / 4
            moods.append((vector, mood))
        if rating > 0 or (mood is not None and mood > 0):
            tags = {key for key in vector if key[0] == "tag"}
            for key in vector:
                if key[0] == "category":
                    category_tags[key].update(tags)
        if entry.catalog_activity_id is not None:
            performed_ids.add(entry.catalog_activity_id)
        if entry.catalog_activity is not None and entry.catalog_activity.group_id is not None:
            known_group_ids.add(entry.catalog_activity.group_id)

    channels = (
        ("quiz", {feature: value * config.quiz_weight for feature, value in quiz_vector.items()}),
        ("rating", _weighted_mean(ratings, config.rating_weight)),
        ("mood", _weighted_mean(moods, config.mood_weight)),
    )
    keys = sorted({key for _, vector in channels for key in vector})
    profile = {
        key: value
        for key in keys
        if (value := fsum(vector.get(key, 0.0) for _, vector in channels))
    }
    return UserProfile(
        profile, channels, frozenset(performed_ids), frozenset(known_group_ids),
        {key: frozenset(tags) for key, tags in category_tags.items()},
    )


def _redundancy(
    left: Candidate, right: Candidate, config: CatalogRecommendationConfig,
) -> float:
    similarity = cosine_similarity(left.vector, right.vector)
    if left.group_id is not None and left.group_id == right.group_id:
        return max(similarity, config.same_group_similarity_floor)
    return similarity


def _coverage_preferences(
    profile: Vector, config: CatalogRecommendationConfig,
) -> dict[str, set[Feature]]:
    preferences = {}
    for kind in ("category", "tag"):
        positive = {key: value for key, value in profile.items() if key[0] == kind and value > 0}
        threshold = max(positive.values(), default=0.0) * config.coverage_min_preference_ratio
        preferences[kind] = {key for key, value in positive.items() if value > threshold}
    return preferences


def _prefer_uncovered(
    candidates: list[Candidate],
    preferences: Mapping[str, set[Feature]],
    covered: set[Feature],
    category_tags: Mapping[Feature, frozenset[Feature]],
) -> list[Candidate]:
    for kind in ("category", "tag"):
        uncovered = preferences[kind] - covered
        matching = [item for item in candidates if uncovered & item.vector.keys()]
        if not matching:
            continue
        if kind == "tag" or not category_tags:
            return matching

        # The category counterpart alone may be generic (e.g. a break instead
        # of reading). Prefer tags observed with that interest in good entries.
        context_overlap = {
            item.id: max(
                len(category_tags.get(key, frozenset()) & item.vector.keys())
                for key in uncovered & item.vector.keys()
            )
            for item in matching
        }
        best = max(context_overlap.values())
        return [item for item in matching if context_overlap[item.id] == best]
    return candidates


def rank_with_mmr(
    candidates: Sequence[Candidate],
    profile: Vector,
    performed_ids: frozenset[int],
    config: CatalogRecommendationConfig = DEFAULT_CATALOG_RECOMMENDATION_CONFIG,
    *,
    category_tags: Mapping[Feature, frozenset[Feature]] | None = None,
    recent_ranks: Mapping[int, int] | None = None,
) -> list[RankedCandidate]:
    relevance = {
        item.id: round(cosine_similarity(profile, item.vector), 12)
        for item in candidates
    }
    preferences = _coverage_preferences(profile, config)
    covered: set[Feature] = set()
    selected: list[RankedCandidate] = []

    if recent_ranks is None:
        tiers = [(None, False, True), (None, False, False), (None, True, True), (None, True, False)]
        minimum_relevance = 0.0
    else:
        # Keep the relevance floor independent of recency, then exhaust fresh matches.
        tiers = [
            (seen, performed, bool(profile))
            for seen in (False, True)
            for performed in (False, True)
        ]
        minimum_relevance = max(relevance.values(), default=0.0) * config.coverage_min_relevance_ratio
    for seen, repeated, positive in tiers:
        pool = [
            item for item in candidates
            if (item.id in performed_ids) == repeated
            and relevance[item.id] >= minimum_relevance
            and (relevance[item.id] > 0) == positive
            and (recent_ranks is None or (item.id in recent_ranks) == seen)
        ]
        quality_floor = max((relevance[item.id] for item in pool), default=0.0)
        quality_floor *= config.coverage_min_relevance_ratio
        while pool and len(selected) < config.limit:
            redundancies = {
                item.id: max(
                    (_redundancy(item, other.candidate, config) for other in selected),
                    default=0.0,
                )
                for item in pool
            }
            eligible = pool
            if selected:
                quality_pool = [item for item in pool if relevance[item.id] >= quality_floor]
                different = [
                    item for item in quality_pool
                    if round(redundancies[item.id], 12) <= config.max_pair_similarity
                ]
                eligible = different or quality_pool or pool
                if positive:
                    eligible = _prefer_uncovered(
                        eligible, preferences, covered, category_tags or {},
                    )

            def score(item: Candidate) -> float:
                return (
                    config.mmr_lambda * relevance[item.id]
                    - (1 - config.mmr_lambda) * redundancies[item.id]
                    - (RECENCY_PENALTY / recent_ranks[item.id] if recent_ranks is not None and seen else 0.0)
                )

            item = min(
                eligible,
                key=lambda candidate: (
                    -round(score(candidate), 12), -relevance[candidate.id], candidate.code,
                ),
            )
            new_preferences = (
                (preferences["category"] | preferences["tag"]) - covered
            ) & item.vector.keys()
            selected.append(RankedCandidate(
                item, relevance[item.id], score(item), frozenset(new_preferences),
            ))
            covered.update(item.vector)
            pool.remove(item)
    return selected


def _catalog_candidate(item: CatalogActivity, config: CatalogRecommendationConfig) -> Candidate:
    features = [(feature.kind, feature.value) for feature in item.features]
    features.extend(("tag", tag.code) for tag in item.tags)
    labels = {("category", code): label for code, label in CATEGORY_LABELS.items()}
    labels.update(_CONTEXT_LABELS)
    labels.update({("tag", tag.code): tag.label for tag in item.tags})
    categories = {code for kind, code in features if kind == "category"}
    category = next((code for code in CATEGORY_LABELS if code in categories), "other")
    return Candidate(
        item.id, item.code, item.name, item.group_id,
        feature_vector(features, config), labels, category,
    )


def _reason(result: RankedCandidate, profile: UserProfile) -> str:
    item = result.candidate
    matches = [
        (strength * item.vector[feature], source, feature)
        for source, vector in profile.channels
        for feature, strength in vector.items()
        if strength > 0 and feature in item.vector and profile.vector.get(feature, 0.0) > 0
    ]
    if result.relevance == 0:
        reason = (
            "Propozycja z katalogu przy braku wyraźnych preferencji."
            if not profile.vector
            else "Propozycja do wypróbowania przy braku dodatniego dopasowania."
        )
    else:
        # Prefer specific contributing tags, then context, then broad categories.
        specificity = {"tag": 0, "location": 1, "company": 1, "category": 2}
        focused = [match for match in matches if match[2] in result.new_preferences]
        ordered = sorted(
            focused or matches,
            key=lambda match: (
                specificity[match[2][0]], -round(match[0], 12), match[1], match[2],
            ),
        )
        strength, source, feature = ordered[0]
        labels = [item.labels[feature]]
        if feature[0] == "tag":
            second = next(
                (item.labels[other] for value, channel, other in ordered[1:]
                 if channel == source and other[0] == "tag"
                 and item.labels[other] != labels[0] and value >= strength / 2),
                None,
            )
            if second is not None:
                labels.append(second)
        reason = f"{_REASON_PREFIXES[source]}: {', '.join(labels)}."
    if item.id in profile.performed_ids:
        return f"Do powtórzenia. {reason}"
    if item.group_id in profile.known_group_ids:
        return f"Nowy wariant znanej aktywności. {reason}"
    return reason


def recommend_catalog_activities(
    db: Session,
    user_id: UUID,
    config: CatalogRecommendationConfig = DEFAULT_CATALOG_RECOMMENDATION_CONFIG,
    *,
    excluded_ids: frozenset[int] = frozenset(),
    recent_ranks: Mapping[int, int] | None = None,
) -> list[Recommendation]:
    """Read-only service; callers supply the authenticated owner's ID."""
    profile = build_user_profile(db, user_id, config)
    catalog = db.scalars(
        select(CatalogActivity)
        .where(CatalogActivity.is_active.is_(True))
        .options(selectinload(CatalogActivity.features), selectinload(CatalogActivity.tags))
        .order_by(CatalogActivity.code)
    )
    candidates = [_catalog_candidate(item, config) for item in catalog if item.id not in excluded_ids]
    return [
        Recommendation(
            catalog_activity_id=result.candidate.id,
            code=result.candidate.code,
            name=result.candidate.name,
            category=result.candidate.category,
            reason=_reason(result, profile),
            relevance=result.relevance,
            mmr_score=result.mmr_score,
        )
        for result in rank_with_mmr(
            candidates, profile.vector, profile.performed_ids, config,
            category_tags=profile.category_tags, recent_ranks=recent_ranks,
        )
    ]
