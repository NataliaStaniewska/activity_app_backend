from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations

from app.activity_vocabulary import CATEGORY_LABELS
from app.models.activity import ActivityEntry
from app.schemas.analytics import MoodComparison, Pattern, PatternFigure
from app.services.activity_metrics import mood_comparison
from app.services.activity_pattern_copy import (
    enjoyment_title,
    group_wording,
    mood_after_title,
    mood_change_title,
)

MINIMUM_OBSERVATIONS = 5
MINIMUM_MEAN_GAP = Fraction(1, 2)
MINIMUM_DIRECTION_SHARE = Fraction(7, 10)
MINIMUM_MEAN_CHANGE = 0.5
MINIMUM_SUPPORTING_ACTIVITIES = 2
MINIMUM_PRELIMINARY_PAIRS = 2
PRIORITY_OBSERVATIONS = 10
DUPLICATE_OVERLAP = Fraction(4, 5)
MAX_PATTERNS = 3

LOCATION_LABELS = {"indoor": "Wewnątrz", "outdoor": "Na zewnątrz", "mixed": "W obu środowiskach"}
COMPANY_LABELS = {"alone": "Samodzielnie", "withOthers": "Z innymi"}
DIMENSIONS = ("category", "location", "company")
METRICS = ("moodChange", "rating", "moodAfter")
MEAN_METRICS = (("rating", "rating"), ("moodAfter", "mood_after"))

Groups = dict[str, list[ActivityEntry]]


@dataclass(frozen=True)
class MeanGroup:
    key: str
    label: str
    ids: frozenset[int]
    mean: Fraction
    activity_means: tuple[Fraction, ...]


@dataclass(frozen=True)
class Candidate:
    dimension: str
    key: tuple[str, ...]
    higher: frozenset[int]
    lower: frozenset[int]
    strength: Fraction
    pattern: Pattern
    means: tuple[Fraction, Fraction] | None = None
    direction: int | None = None

    @property
    def support(self) -> int:
        return min(len(self.higher), len(self.lower)) if self.lower else len(self.higher)

    @property
    def priority(self) -> bool:
        return self.support >= PRIORITY_OBSERVATIONS


def _number(value: float | Fraction) -> str:
    rendered = f"{float(value):.2f}".rstrip("0").rstrip(".")
    return "0" if rendered == "-0" else rendered.replace(".", ",")


def _entry_count(count: int) -> str:
    if count == 1:
        return "1 wpis"
    noun = "wpisy" if 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14 else "wpisów"
    return f"{count} {noun}"


def _by_activity(
    rows: list[ActivityEntry], activity_keys: dict[int, str],
) -> dict[str, list[ActivityEntry]]:
    groups = defaultdict(list)
    for row in rows:
        groups[activity_keys[row.id]].append(row)
    return groups


def _mean_group(
    key: str, label: str, rows: list[ActivityEntry], field: str, activity_keys: dict[int, str],
) -> MeanGroup:
    return MeanGroup(
        key, label, frozenset(row.id for row in rows),
        Fraction(sum(getattr(row, field) for row in rows), len(rows)),
        tuple(
            Fraction(sum(getattr(row, field) for row in group), len(group))
            for group in _by_activity(rows, activity_keys).values()
        ),
    )


def _mean_candidate(
    dimension: str, left: MeanGroup, right: MeanGroup, metric: str,
) -> Candidate | None:
    low, high = sorted((left, right), key=lambda group: group.mean)
    gap = high.mean - low.mean
    category = dimension == "category"
    if gap < MINIMUM_MEAN_GAP or not high.ids.isdisjoint(low.ids) or (category and high != left):
        return None

    high_support = sum(mean > low.mean for mean in high.activity_means)
    low_support = sum(mean < high.mean for mean in low.activity_means)
    if min(high_support, low_support) < MINIMUM_SUPPORTING_ACTIVITIES:
        return None

    wording = group_wording(high.key, high.label)
    pleasure = metric == "rating"
    reference = (
        "w pozostałych wpisach" if category else f"po {group_wording(low.key, low.label).after}"
    )
    title = enjoyment_title(wording) if pleasure else mood_after_title(wording, reference)
    measure = "oceny przyjemności" if pleasure else "oceny samopoczucia po aktywności"
    groups_compared = (
        f'dla kategorii „{high.label}” i pozostałych wpisów' if category
        else f'dla grup „{high.label}” i „{low.label}”'
    )
    figures = [
        PatternFigure(label=group.label, value=f"{_number(group.mean)}/5", note=_entry_count(len(group.ids)))
        for group in (high, low)
    ]
    return Candidate(
        dimension, (high.key, low.key), high.ids, low.ids, gap,
        Pattern(
            metric=metric, title=title,
            description=f'Porównaliśmy średnie {measure} {groups_compared}.',
            evidence="  |  ".join(f"{figure.label} · {figure.value} ({figure.note})" for figure in figures),
            details=f"Średnie różniły się o {_number(gap)} pkt.",
            figures=figures,
            diversity=(
                f"Różnicę wspiera kierunek ocen w {high_support} z {len(high.activity_means)} "
                f"aktywności po wyższej stronie i {low_support} z {len(low.activity_means)} po niższej."
            ),
            group_dimension=dimension, group_key=high.key,
        ),
        means=(high.mean, low.mean),
    )


def _direction(
    comparison: MoodComparison, direction: int, minimum_share: Fraction,
) -> tuple[int, Fraction] | None:
    mean = comparison.mean_change
    if mean is None:
        return None
    if direction == 0:
        count = comparison.unchanged
        agrees = abs(mean) < MINIMUM_MEAN_CHANGE
    else:
        count = comparison.improved if direction > 0 else comparison.worsened
        agrees = direction * mean >= MINIMUM_MEAN_CHANGE
    share = Fraction(count, comparison.observations)
    return (count, share) if agrees and share >= minimum_share else None


def _change_candidate(
    dimension: str, key: str, label: str, rows: list[ActivityEntry],
    activity_keys: dict[int, str],
) -> Candidate | None:
    paired = [row for row in rows if row.mood_before is not None]
    n = len(paired)
    if n < MINIMUM_PRELIMINARY_PAIRS:
        return None
    preliminary = n < MINIMUM_OBSERVATIONS
    minimum_share = Fraction(1) if preliminary else MINIMUM_DIRECTION_SHARE
    comparison = mood_comparison(paired)
    by_activity = _by_activity(paired, activity_keys)
    for direction, figure_label in (
        (1, "Poprawa samopoczucia"),
        (0, "Samopoczucie bez zmian"),
        (-1, "Pogorszenie samopoczucia"),
    ):
        result = _direction(comparison, direction, minimum_share)
        if result is None:
            continue
        supporting = sum(
            _direction(mood_comparison(group), direction, minimum_share) is not None
            for group in by_activity.values()
        )
        if supporting < MINIMUM_SUPPORTING_ACTIVITIES:
            continue
        count, share = result
        paired_count = f"{count} z {n} pełnych pomiarów"
        mean = comparison.mean_change
        assert mean is not None
        return Candidate(
            dimension, (key,), frozenset(row.id for row in paired), frozenset(), share,
            Pattern(
                metric="moodChange",
                title=mood_change_title(group_wording(key, label), direction, preliminary=preliminary),
                description=f'Porównaliśmy samopoczucie przed i po dla grupy „{label}”.',
                evidence=paired_count,
                details=f"Średnia zmiana wyniosła {_number(mean)} pkt.",
                figures=[
                    PatternFigure(label=figure_label, value=paired_count),
                    PatternFigure(label="Średnia zmiana", value=f"{_number(mean)} pkt"),
                ],
                diversity=f"Taki sam kierunek widać w {supporting} z {len(by_activity)} różnych aktywności z pełnymi pomiarami.",
                preliminary=preliminary, group_dimension=dimension, group_key=key,
            ),
            direction=direction,
        )
    return None


def _early_rating(
    dimension: str, key: str, label: str, rows: list[ActivityEntry], activity_keys: dict[int, str],
) -> Candidate | None:
    if not 3 <= len(rows) < MINIMUM_OBSERVATIONS or any(row.rating < 4 for row in rows):
        return None
    group = _mean_group(key, label, rows, "rating", activity_keys)
    different = len(group.activity_means)
    if different < MINIMUM_SUPPORTING_ACTIVITIES:
        return None
    figure = PatternFigure(label="Średnia przyjemność", value=f"{_number(group.mean)}/5", note=_entry_count(len(rows)))
    return Candidate(
        dimension, (key,), group.ids, frozenset(), group.mean,
        Pattern(
            metric="rating", title=enjoyment_title(group_wording(key, label), preliminary=True),
            description=f'Wszystkie oceny przyjemności w grupie „{label}” były wysokie.',
            evidence=f"{figure.value} · {figure.note}", details="Każda ocena wyniosła co najmniej 4 z 5.",
            figures=[figure], diversity=f"Te oceny dotyczą {different} różnych aktywności.",
            preliminary=True, group_dimension=dimension, group_key=key,
        ),
    )


def build_candidates(
    entries: list[ActivityEntry],
    activity_keys: dict[int, str],
    categories: Groups,
    locations: Groups,
    companies: Groups,
) -> list[Candidate]:
    candidates = []
    dimensions = (
        ("category", categories, CATEGORY_LABELS),
        ("location", locations, LOCATION_LABELS),
        ("company", companies, COMPANY_LABELS),
    )
    for dimension, groups, labels in dimensions:
        for key, rows in groups.items():
            label = labels.get(key, key)
            if candidate := _change_candidate(dimension, key, label, rows, activity_keys):
                candidates.append(candidate)
            if candidate := _early_rating(dimension, key, label, rows, activity_keys):
                candidates.append(candidate)

        for metric, field in MEAN_METRICS:
            eligible = [
                _mean_group(key, labels.get(key, key), rows, field, activity_keys)
                for key, rows in groups.items() if len(rows) >= MINIMUM_OBSERVATIONS
            ]
            if dimension == "category":
                for category in eligible:
                    rest = [row for row in entries if row.id not in category.ids]
                    if len(rest) >= MINIMUM_OBSERVATIONS:
                        complement = _mean_group(f"rest:{category.key}", "Pozostałe wpisy", rest, field, activity_keys)
                        if candidate := _mean_candidate(dimension, category, complement, metric):
                            candidates.append(candidate)
            else:
                for left, right in combinations(eligible, 2):
                    if candidate := _mean_candidate(dimension, left, right, metric):
                        candidates.append(candidate)
    return candidates


def _similar(left: frozenset[int], right: frozenset[int]) -> bool:
    return Fraction(len(left & right), len(left | right)) >= DUPLICATE_OVERLAP


def _repeats(candidate: Candidate, selected: Candidate) -> bool:
    if candidate.direction is not None and selected.direction is not None:
        return candidate.direction == selected.direction and _similar(candidate.higher, selected.higher)
    if candidate.means is None or selected.means is None:
        return False
    if candidate.pattern.metric == selected.pattern.metric:
        same_side = candidate.higher == selected.higher or candidate.lower == selected.lower
        return (candidate.dimension == selected.dimension and same_side) or (
            _similar(candidate.higher, selected.higher) and _similar(candidate.lower, selected.lower)
        )
    return (
        candidate.higher == selected.higher and candidate.lower == selected.lower
        and tuple(_number(mean) for mean in candidate.means) == tuple(_number(mean) for mean in selected.means)
    )


def select_patterns(candidates: list[Candidate]) -> list[Pattern]:
    remaining = [item for item in candidates if not item.pattern.preliminary]
    chosen = []
    dimensions: Counter[str] = Counter()
    metrics: Counter[str] = Counter()
    while remaining and len(chosen) < MAX_PATTERNS:
        winners = {}
        for candidate in sorted(remaining, key=lambda item: (-item.strength, -item.support, item.key)):
            winners.setdefault((candidate.priority, candidate.dimension, candidate.pattern.metric), candidate)
        winner = min(winners.values(), key=lambda item: (
            not item.priority, dimensions[item.dimension], metrics[item.pattern.metric], -item.support,
            DIMENSIONS.index(item.dimension), METRICS.index(item.pattern.metric), item.key,
        ))
        chosen.append(winner)
        dimensions[winner.dimension] += 1
        metrics[winner.pattern.metric] += 1
        remaining = [item for item in remaining if item is not winner and not _repeats(item, winner)]

    if len(chosen) < MAX_PATTERNS:
        distinct = [
            item for item in candidates if item.pattern.preliminary and not any(
                item.pattern.metric == full.pattern.metric
                and any(group and _similar(item.higher, group) for group in (full.higher, full.lower))
                for full in chosen
            )
        ]
        if distinct:
            chosen.append(min(distinct, key=lambda item: (
                -item.support, METRICS.index(item.pattern.metric), -item.strength,
                DIMENSIONS.index(item.dimension), item.key,
            )))
    return [item.pattern for item in chosen]


def detect_patterns(
    entries: list[ActivityEntry],
    activity_keys: dict[int, str],
    categories: Groups,
    locations: Groups,
    companies: Groups,
) -> list[Pattern]:
    return select_patterns(build_candidates(entries, activity_keys, categories, locations, companies))
