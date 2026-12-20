from collections import Counter, defaultdict
from datetime import datetime, timezone
from unicodedata import normalize
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.activity_vocabulary import CATEGORY_ALIASES, resolve_id
from app.models.activity import ActivityEntry
from app.schemas.analytics import (
    ActivityStatistic,
    AverageMetric,
    DistributionItem,
    DiversityStatistic,
    GroupStatistic,
    NamedStatistic,
    StatisticsResponse,
)
from app.services.activity_metrics import average, mood_comparison
from app.services.activity_patterns import MINIMUM_OBSERVATIONS, detect_patterns


def _metric(values: list[int]) -> AverageMetric:
    return AverageMetric(mean=average(values), observations=len(values))


def _group_stat(entries: list[ActivityEntry]) -> GroupStatistic:
    return GroupStatistic(
        count=len(entries),
        mean_rating=_metric([entry.rating for entry in entries]),
        mean_mood_after=_metric([entry.mood_after for entry in entries]),
        mood_comparison=mood_comparison(entries),
    )


def _normalize_name(name: str) -> str:
    return normalize("NFC", " ".join(name.split()).casefold())


def _activity_key(entry: ActivityEntry) -> str:
    if entry.catalog_activity_id is not None:
        return f"catalog:{entry.catalog_activity_id}"
    return f"custom:{_normalize_name(entry.activity_name)}"


def _display_names(groups: dict[str, list[ActivityEntry]]) -> dict[str, str]:
    # The latest entry in the queried period supplies the display name.
    names = {key: entries[-1].activity_name.strip() for key, entries in groups.items()}
    duplicates = Counter(_normalize_name(name) for name in names.values())
    return {
        key: f"{name} (katalog #{key.split(':', 1)[1]})"
        if key.startswith("catalog:") and duplicates[_normalize_name(name)] > 1
        else name
        for key, name in names.items()
    }


def _named_stats(groups: dict[str, list[ActivityEntry]]) -> list[NamedStatistic]:
    return [
        NamedStatistic(name=name, **_group_stat(groups[name]).model_dump())
        for name in sorted(groups, key=lambda value: (value.casefold(), value))
    ]


def build_statistics(
    db: Session, user_id: UUID, *, start: datetime | None = None, end: datetime | None = None,
) -> StatisticsResponse:
    statement = select(ActivityEntry).where(ActivityEntry.user_id == user_id)
    if start is not None and end is not None:
        statement = statement.where(
            ActivityEntry.date >= start.astimezone(timezone.utc),
            ActivityEntry.date < end.astimezone(timezone.utc),
        )
    entries = list(db.scalars(statement.order_by(ActivityEntry.date, ActivityEntry.id)))

    activities = defaultdict(list)
    categories = defaultdict(list)
    locations = defaultdict(list)
    companies = defaultdict(list)
    activity_keys = {entry.id: _activity_key(entry) for entry in entries}
    for entry in entries:
        activities[activity_keys[entry.id]].append(entry)
        locations[entry.location_type].append(entry)
        companies[entry.company_type].append(entry)
        # One entry contributes at most once to each canonical category.
        for category in {resolve_id(value, CATEGORY_ALIASES) or value for value in entry.categories}:
            categories[category].append(entry)

    names = _display_names(activities)
    activity_stats = [
        ActivityStatistic(activity_key=key, activity_name=names[key], **_group_stat(activities[key]).model_dump())
        for key in sorted(activities, key=lambda key: (names[key].casefold(), key))
    ]
    comparison = mood_comparison(entries)

    return StatisticsResponse(
        total_entries=len(entries),
        distinct_activities=len(activities),
        distinct_categories=len(categories),
        activity_occurrences=activity_stats,
        mood_after_distribution=[
            DistributionItem(value=value, count=count)
            for value, count in sorted(Counter(entry.mood_after for entry in entries).items())
        ],
        categories=_named_stats(categories),
        location_types=_named_stats(locations),
        company_types=_named_stats(companies),
        diversity=DiversityStatistic(unique_activities=len(activities), unique_categories=len(categories)),
        mean_mood_change=AverageMetric(
            mean=round(comparison.mean_change, 2) if comparison.mean_change is not None else None,
            observations=comparison.observations,
        ),
        patterns=detect_patterns(
            entries, activity_keys, categories, locations, companies,
        ),
        minimum_observations=MINIMUM_OBSERVATIONS,
    )
