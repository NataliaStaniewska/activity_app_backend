"""Reproduce synthetic experiments without opening any database connection.

Run from the backend root with .venv/bin/python -B docs/experiments/pattern_sensitivity.py.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from fractions import Fraction as F
from itertools import combinations
from statistics import median

# Freeze the labels and formatter used by the original experiment.
CATEGORY_LABELS = {
    "physical_activity": "Ruch", "relaxation": "Relaks", "creativity": "Kreatywność",
    "socializing": "Spotkania", "learning": "Nauka", "other": "Inne",
}
LOCATION_LABELS = {"indoor": "Wewnątrz", "outdoor": "Na zewnątrz", "mixed": "W obu środowiskach"}
COMPANY_LABELS = {"alone": "Samodzielnie", "withOthers": "Z innymi"}


def _number(value):
    return f"{float(value):.2f}".rstrip("0").rstrip(".").replace(".", ",")


@dataclass(frozen=True)
class Row:
    id: int
    activity: str
    categories: tuple[str, ...]
    place: str
    company: str
    rating: int
    mood_after: int
    mood_before: int | None


@dataclass(frozen=True)
class Rules:
    n: int = 5
    gap: F = F(1, 2)
    share: F = F(7, 10)
    change: F = F(1, 2)
    use_median: bool = True


@dataclass(frozen=True)
class Candidate:
    metric: str
    dimension: str
    key: str
    higher: frozenset[int]
    lower: frozenset[int]
    scores: tuple[F, ...]
    rendered: str

    @property
    def support(self):
        return min(len(self.higher), len(self.lower)) if self.lower else len(self.higher)

    @property
    def strength(self):
        return self.scores[0] - self.scores[1] if self.lower else self.scores[0]

    @property
    def identity(self):
        return self.metric, self.dimension, self.key


DIMENSIONS = ("Aktywności", "Kategorie", "Miejsce", "Towarzystwo")
METRICS = ("moodChange", "rating", "moodAfter")
DEFAULT = Rules()


def rows(*specs):
    result = []
    for n, options in specs:
        for _ in range(n):
            values = dict(activity="Spacer", categories=("other",), place="indoor",
                          company="alone", rating=3, mood_after=3, mood_before=None)
            values.update(options)
            result.append(Row(len(result) + 1, **values))
    return result


def group_data(entries):
    activities, categories, places, companies = (defaultdict(list) for _ in range(4))
    for row in entries:
        activities[row.activity].append(row)
        for key in set(row.categories):
            categories[key].append(row)
        places[row.place].append(row)
        companies[row.company].append(row)
    return activities, categories, places, companies


def categorize(entries, rules, complement=False):
    activities, categories, places, companies = group_data(entries)
    dimensions = zip(DIMENSIONS, (activities, categories, places, companies),
                     ({}, CATEGORY_LABELS, LOCATION_LABELS, COMPANY_LABELS))
    accepted = []
    reasons = Counter()
    for dimension, groups, labels in dimensions:
        for metric, field in (("rating", "rating"), ("moodAfter", "mood_after")):
            if complement and dimension == "Kategorie":
                pairs = []
                for key, members in sorted(groups.items()):
                    ids = {row.id for row in members}
                    rest = [row for row in entries if row.id not in ids]
                    name = labels.get(key, key)
                    pairs.append(((f"nie należy do „{name}”", rest), (f"należy do „{name}”", members)))
                labels = {}
            else:
                pairs = combinations(sorted(groups.items()), 2)
            for pair in pairs:
                if any(len(observations) < rules.n for _, observations in pair):
                    reasons["n"] += 1
                    continue
                groups_with_mean = sorted(
                    [(key, frozenset(row.id for row in sample),
                      F(sum(getattr(row, field) for row in sample), len(sample)))
                     for key, sample in pair],
                    key=lambda group: group[2],
                )
                (low_key, low, lo), (high_key, high, hi) = groups_with_mean
                if high & low:
                    reasons["overlap"] += 1
                    continue
                if hi - lo < rules.gap:
                    reasons["gap"] += 1
                    continue
                text = (
                    f"{dimension} — „{labels.get(high_key, high_key)}”: średnio {_number(hi)}/5 "
                    f"({len(high)} wpisów), a „{labels.get(low_key, low_key)}”: {_number(lo)}/5 "
                    f"({len(low)} wpisów). Różnica: {_number(hi - lo)} pkt."
                )
                accepted.append(Candidate(metric, dimension, f"{high_key}>{low_key}", high, low, (hi, lo), text))
    for key, sample in sorted(activities.items()):
        paired = [row for row in sample if row.mood_before is not None]
        if len(paired) < rules.n:
            reasons["n"] += 1
            continue
        deltas = [row.mood_after - row.mood_before for row in paired]
        counts = Counter((delta > 0) - (delta < 0) for delta in deltas)
        direction = max((1, 0, -1), key=counts.__getitem__)
        share = F(counts[direction], len(paired))
        if share < rules.share:
            reasons["share"] += 1
            continue
        mean = F(sum(deltas), len(deltas))
        middle = median(deltas)
        if (abs(mean) >= rules.change if not direction else direction * mean < rules.change):
            reasons["magnitude"] += 1
            continue
        if rules.use_median and (middle != 0 if not direction else direction * middle <= 0):
            reasons["median"] += 1
            continue
        wording = {1: "poprawę", 0: "brak zmiany", -1: "pogorszenie"}[direction]
        text = (
            f"Po aktywności „{key}” odnotowano {wording} w {counts[direction]} z {len(paired)} pełnych pomiarów. "
            f"Średnia zmiana: {_number(mean)} pkt, mediana: {_number(middle)} pkt."
        )
        accepted.append(Candidate("moodChange", "Aktywności", f"{key}:{direction}",
                                  frozenset(row.id for row in paired), frozenset(), (share, mean, F(middle)), text))
    return accepted, reasons


def previous(candidates):
    result = []
    for metric in METRICS:
        options = [item for item in candidates if item.metric == metric
                   and (metric != "moodAfter" or item.rendered not in {i.rendered for i in result if i.metric == "rating"})]
        if options:
            result.append(max(options, key=lambda item: (item.strength, item.support, len(item.higher) + len(item.lower))))
    return result


def jaccard(left, right):
    return F(len(left & right), len(left | right))


def repeated(candidate, prior):
    if not candidate.lower or not prior.lower:
        return False
    if candidate.metric == prior.metric:
        if candidate.dimension == prior.dimension and (
            candidate.higher == prior.higher or candidate.lower == prior.lower
        ):
            return True
        return (jaccard(candidate.higher, prior.higher) >= F(4, 5)
                and jaccard(candidate.lower, prior.lower) >= F(4, 5))
    return (candidate.higher == prior.higher and candidate.lower == prior.lower
            and all(round(a, 2) == round(b, 2) for a, b in zip(candidate.scores, prior.scores)))


def proposed(candidates, rules):
    result = []
    while len(result) < 5:
        remaining = [candidate for candidate in candidates if candidate not in result
                     and not any(repeated(candidate, prior) for prior in result)]
        if not remaining:
            break
        # First find the largest effect among comparable candidates in each stratum.
        winners = {}
        for candidate in sorted(remaining, key=lambda item: item.identity):
            tier = candidate.support >= 2 * rules.n
            slot = tier, candidate.dimension, candidate.metric
            current = winners.get(slot)
            if current is None or (candidate.strength, candidate.support) > (current.strength, current.support):
                winners[slot] = candidate
        dimensions = Counter(item.dimension for item in result)
        metrics = Counter(item.metric for item in result)
        result.append(min(winners.values(), key=lambda item: (
            item.support < 2 * rules.n, dimensions[item.dimension], metrics[item.metric],
            -item.support, DIMENSIONS.index(item.dimension), METRICS.index(item.metric), item.key,
        )))
    return result


def paired(n_positive, n_flat, n_negative=0, *, activity="Spacer", positive_after=4, negative_after=1):
    return rows(
        (n_positive, dict(activity=activity, mood_before=3, mood_after=positive_after)),
        (n_flat, dict(activity=activity, mood_before=3)),
        (n_negative, dict(activity=activity, mood_before=5, mood_after=negative_after)),
    )


def comparison(n, m, high, low):
    return rows((n, dict(place="outdoor", rating=high)), (m, dict(rating=low)))


def combine(*histories):
    return [replace(row, id=index) for index, row in enumerate(
        (row for history in histories for row in history), start=1,
    )]


HISTORIES = {
    "pusta": [],
    "jedna": rows((1, {})),
    "4 vs 15": comparison(4, 15, 5, 1),
    "5 vs 25": comparison(5, 25, 5, 1),
    "6 vs 12": comparison(6, 12, 4, 3),
    "10 vs 10, Δ=1": comparison(10, 10, 4, 3),
    "Δ=0.4": rows((2, dict(place="outdoor", rating=5)), (3, dict(place="outdoor", rating=4)), (5, dict(rating=4))),
    "Δ=0.5": rows((5, dict(place="outdoor", rating=4)), (5, dict(place="outdoor", rating=5)), (10, dict(rating=4))),
    "Δ=0.6": rows((3, dict(place="outdoor", rating=5)), (2, dict(place="outdoor", rating=4)), (5, dict(rating=4))),
    "3/5 popraw": paired(3, 2),
    "4/5 popraw": paired(4, 1),
    "7/10 popraw": paired(7, 3),
    "9/10 popraw": paired(9, 1),
    "7/10 popraw, 3 spadki o 4": paired(7, 0, 3),
    "średnia zmiany =0.5": paired(7, 2, 1, negative_after=3),
    "7/10 popraw, średnia=0.3": paired(7, 2, 1),
    "8/10 bez zmian": paired(1, 8, 1, negative_after=4),
    "5/5 pogorszeń": paired(0, 0, 5),
    "braki przed": combine(paired(4, 0), rows((12, dict(mood_after=5)))),
    "kategorie nakładają się": rows(
        (6, dict(categories=("learning", "relaxation"), rating=4)),
        (6, dict(categories=("learning",), rating=5)),
        (6, dict(categories=("relaxation",), rating=1)),
    ),
    "mała skrajna kontra większa": rows(
        (5, dict(activity="A", rating=5)), (5, dict(activity="B", rating=1)),
        (20, dict(activity="C", rating=4)), (20, dict(activity="D", rating=3)),
    ),
    "wielowymiarowa": combine(paired(9, 1, activity="Bieg"), paired(0, 0, 12, activity="Taniec"),
        rows((12, dict(activity="Rower", categories=("relaxation",), place="outdoor", rating=5, mood_after=4)),
             (12, dict(activity="Książka", categories=("learning",), company="withOthers", rating=2, mood_after=3)),
             (12, dict(activity="Joga", categories=("relaxation", "physical_activity"), company="withOthers", rating=4, mood_after=5)))),
    "ten sam podział, różne etykiety": rows(
        (10, dict(activity="A", categories=("learning",), place="outdoor", company="withOthers", rating=5, mood_after=5)),
        (10, dict(activity="B", categories=("relaxation",), rating=1, mood_after=1)),
    ),
    "różny skład grup miejsca": rows(
        (18, dict(activity="Rower", rating=5, place="outdoor")),
        (6, dict(activity="Rower", rating=5)),
        (6, dict(activity="Książka", rating=1, place="outdoor")),
        (18, dict(activity="Książka", rating=1)),
    ),
    "identyczne średnie": comparison(10, 10, 3, 3),
}

VARIANTS = {
    "obecne": DEFAULT,
    "n=4": replace(DEFAULT, n=4),
    "n=6": replace(DEFAULT, n=6),
    "n=8": replace(DEFAULT, n=8),
    "różnica=0.3": replace(DEFAULT, gap=F(3, 10)),
    "różnica=0.75": replace(DEFAULT, gap=F(3, 4)),
    "kierunek=60%": replace(DEFAULT, share=F(3, 5)),
    "kierunek=80%": replace(DEFAULT, share=F(4, 5)),
    "|średnia Δ|=0.25": replace(DEFAULT, change=F(1, 4)),
    "|średnia Δ|=0.75": replace(DEFAULT, change=F(3, 4)),
    "bez kontroli mediany": replace(DEFAULT, use_median=False),
    "docelowe": replace(DEFAULT, use_median=False),
}


def labels(candidates):
    return ", ".join(f"{item.metric}/{item.dimension}/{item.key}[{item.support}]" for item in candidates) or "—"


def main():
    print("variant | eligible | n | gap | overlap | share | magnitude | median | old shown | new shown | histories with any")
    for title, rules in VARIANTS.items():
        rejection = Counter()
        totals = Counter()
        for history in HISTORIES.values():
            eligible, reasons = categorize(history, rules)
            rejection.update(reasons)
            totals.update(eligible=len(eligible), old=len(previous(eligible)),
                          new=len(proposed(eligible, rules)), histories=bool(eligible))
        print(title, totals["eligible"], *(rejection[key] for key in ("n", "gap", "overlap", "share", "magnitude", "median")),
              totals["old"], totals["new"], totals["histories"], sep=" | ")
    rules = VARIANTS["docelowe"]
    print("\nPer history under fixed current thresholds: eligible | old | new")
    for name in HISTORIES:
        data = HISTORIES[name]
        eligible, _ = categorize(data, DEFAULT)
        print(name, len(eligible), labels(previous(eligible)), labels(proposed(eligible, DEFAULT)), sep=" | ")
    print("\nOverlap experiment with target thresholds:")
    data = HISTORIES["kategorie nakładają się"]
    for enabled in (False, True):
        eligible, reasons = categorize(data, rules, complement=enabled)
        print(enabled, labels(eligible), [candidate.rendered for candidate in proposed(eligible, rules)], dict(reasons))
    print("\nFull proposed intake with target thresholds and category complements:")
    intake = [categorize(history, rules, complement=True) for history in HISTORIES.values()]
    print(sum(len(items) for items, _ in intake),
          sum(len(proposed(items, rules)) for items, _ in intake),
          sum(bool(items) for items, _ in intake))
    print("\nPerturbations under both configurations:")
    for name, additions in (
        ("4 vs 15", rows((1, dict(place="outdoor", rating=5)))),
        ("5 vs 25", rows((1, dict(place="outdoor", rating=5)))),
        ("Δ=0.5", rows((1, dict(place="outdoor", rating=4)))),
        ("4/5 popraw", rows((1, dict(mood_before=3)))),
        ("7/10 popraw", rows((1, dict(mood_before=3)))),
        ("9/10 popraw", rows((1, dict(mood_before=3)))),
        ("średnia zmiany =0.5", rows((1, dict(mood_before=3)))),
    ):
        original = HISTORIES[name]
        changed = combine(original, additions)
        for title, rule in (("obecne", DEFAULT), ("docelowe", rules)):
            before, _ = categorize(original, rule)
            after, _ = categorize(changed, rule)
            print(name, title, labels(before), "→", labels(after), sep=" | ")

    print("\nPerturbations of all profiles (new selector):")
    for title, rule, selector, use_complement in (
        ("obecne", DEFAULT, lambda history, items: previous(items), False),
        ("nowa selekcja", DEFAULT, lambda history, items: proposed(items, DEFAULT), False),
        ("docelowe", rules, lambda history, items: proposed(items, rules), True),
    ):
        changed_sets = 0
        changed_first = 0
        transitions = 0
        trials = 0
        for history in HISTORIES.values():
            selected = selector(history, categorize(history, rule, complement=use_complement)[0])
            baseline = [item.identity for item in selected]
            for row in history[:1] + history[-1:]:
                # One more entry with the same attributes as the first or last event.
                changed = combine(history, [row])
                revised = selector(changed, categorize(changed, rule, complement=use_complement)[0])
                revised_ids = [item.identity for item in revised]
                changed_sets += set(baseline) != set(revised_ids)
                changed_first += baseline[:1] != revised_ids[:1]
                transitions += bool(baseline) != bool(revised_ids)
                trials += 1
        print(title, trials, changed_sets, changed_first, transitions, sep=" | ")


if __name__ == "__main__":
    main()
