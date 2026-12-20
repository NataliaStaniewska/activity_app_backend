from statistics import median

from app.models.activity import ActivityEntry
from app.schemas.analytics import MoodComparison


def average(values: list[int]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def mood_comparison(entries: list[ActivityEntry]) -> MoodComparison:
    pairs = [(entry.mood_before, entry.mood_after) for entry in entries if entry.mood_before is not None]
    changes = [after - before for before, after in pairs]
    return MoodComparison(
        observations=len(pairs),
        mean_before=average([before for before, _ in pairs]),
        mean_after=average([after for _, after in pairs]),
        mean_change=sum(changes) / len(changes) if changes else None,
        median_change=median(changes) if changes else None,
        improved=sum(change > 0 for change in changes),
        unchanged=sum(change == 0 for change in changes),
        worsened=sum(change < 0 for change in changes),
    )
