from collections import Counter, defaultdict
from statistics import fmean
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.activity_vocabulary import CATEGORY_ALIASES, resolve_id
from app.models.activity import ActivityEntry
from app.schemas.analytics import (
    ActivityStatistic,
    AverageMetric,
    DiversityStatistic,
    DistributionItem,
    NamedStatistic,
    StatisticsResponse,
)


def _average(values: list[float]) -> AverageMetric:
    return AverageMetric(
        mean=round(fmean(values), 2) if values else None,
        observations=len(values),
    )


def build_statistics(db: Session, user_id: UUID) -> StatisticsResponse:
    entries = list(
        db.scalars(
            select(ActivityEntry)
            .where(ActivityEntry.user_id == user_id)
            .order_by(ActivityEntry.date, ActivityEntry.id)
        )
    )

    activity_values: dict[str, dict[str, list[float]]] = defaultdict(
        lambda: {"mood_after": [], "rating": []}
    )
    category_values: dict[str, dict[str, list[float]]] = defaultdict(
        lambda: {"mood_after": [], "rating": []}
    )
    location_values: dict[str, dict[str, list[float]]] = defaultdict(
        lambda: {"mood_after": [], "rating": []}
    )
    company_values: dict[str, dict[str, list[float]]] = defaultdict(
        lambda: {"mood_after": [], "rating": []}
    )
    mood_distribution: Counter[int] = Counter()
    mood_changes: list[float] = []

    for entry in entries:
        activity_values[entry.activity_name]["mood_after"].append(entry.mood_after)
        activity_values[entry.activity_name]["rating"].append(entry.rating)
        mood_distribution[entry.mood_after] += 1
        location_values[entry.location_type]["mood_after"].append(entry.mood_after)
        location_values[entry.location_type]["rating"].append(entry.rating)
        company_values[entry.company_type]["mood_after"].append(entry.mood_after)
        company_values[entry.company_type]["rating"].append(entry.rating)

        # Retain unmapped historical values in their original groups.
        categories = {
            resolve_id(value, CATEGORY_ALIASES) or value for value in entry.categories
        }
        for category in categories:
            category_values[category]["mood_after"].append(entry.mood_after)
            category_values[category]["rating"].append(entry.rating)

        if entry.mood_before is not None:
            mood_changes.append(entry.mood_after - entry.mood_before)

    activity_stats = [
        ActivityStatistic(
            activity_name=name,
            count=len(values["mood_after"]),
            mean_mood_after=_average(values["mood_after"]),
            mean_rating=_average(values["rating"]),
        )
        for name, values in sorted(
            activity_values.items(), key=lambda item: item[0].casefold()
        )
    ]

    def named_stats(
        groups: dict[str, dict[str, list[float]]],
    ) -> list[NamedStatistic]:
        return [
            NamedStatistic(
                name=name,
                count=len(values["mood_after"]),
                mean_mood_after=_average(values["mood_after"]),
                mean_rating=_average(values["rating"]),
            )
            for name, values in sorted(groups.items(), key=lambda item: item[0].casefold())
        ]

    category_stats = named_stats(category_values)
    stats = StatisticsResponse(
        total_entries=len(entries),
        distinct_activities=len(activity_values),
        distinct_categories=len(category_values),
        activity_occurrences=activity_stats,
        mood_after_distribution=[
            DistributionItem(value=value, count=count)
            for value, count in sorted(mood_distribution.items())
        ],
        categories=category_stats,
        location_types=named_stats(location_values),
        company_types=named_stats(company_values),
        diversity=DiversityStatistic(
            unique_activities=len(activity_values),
            unique_categories=len(category_values),
        ),
        mean_mood_change=_average(mood_changes),
    )
    return stats
