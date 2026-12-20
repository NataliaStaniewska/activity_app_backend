"""Polish titles for observations. Numerical qualification lives in activity_patterns."""

from dataclasses import dataclass


@dataclass(frozen=True)
class GroupWording:
    rated: str
    after: str


GROUP_WORDING = {
    "physical_activity": GroupWording("aktywność fizyczną", "aktywnościach ruchowych"),
    "relaxation": GroupWording("chwile relaksu", "chwilach relaksu"),
    "creativity": GroupWording("twórcze zajęcia", "twórczych zajęciach"),
    "socializing": GroupWording("spotkania z innymi", "spotkaniach z innymi"),
    "learning": GroupWording("uczenie się", "zajęciach związanych z nauką"),
    "other": GroupWording('aktywności oznaczone jako „Inne”', 'aktywnościach oznaczonych jako „Inne”'),
    "indoor": GroupWording("zajęcia w pomieszczeniach", "zajęciach w pomieszczeniach"),
    "outdoor": GroupWording("zajęcia na świeżym powietrzu", "zajęciach na świeżym powietrzu"),
    "mixed": GroupWording("zajęcia łączące wnętrza i plener", "zajęciach łączących wnętrza i plener"),
    "alone": GroupWording("zajęcia w pojedynkę", "zajęciach w pojedynkę"),
    "withOthers": GroupWording("wspólne zajęcia", "wspólnych zajęciach"),
}

CHANGE_WORDING = {
    1: ("często czujesz się lepiej niż wcześniej", "czujesz się lepiej niż wcześniej"),
    0: ("Twoje samopoczucie zwykle się nie zmienia", "Twoje samopoczucie się nie zmienia"),
    -1: ("często czujesz się gorzej niż wcześniej", "czujesz się gorzej niż wcześniej"),
}


def group_wording(key: str, label: str) -> GroupWording:
    return GROUP_WORDING.get(key) or GroupWording(
        f'aktywności oznaczone jako „{label}”',
        f'aktywnościach oznaczonych jako „{label}”',
    )


def enjoyment_title(group: GroupWording, *, preliminary: bool = False) -> str:
    if preliminary:
        return f"Na razie wygląda na to, że lubisz {group.rated}"
    return f"Wyżej oceniasz {group.rated}"


def mood_after_title(group: GroupWording, reference: str) -> str:
    return f"Samopoczucie po {group.after} oceniasz wyżej niż {reference}"


def mood_change_title(group: GroupWording, direction: int, *, preliminary: bool) -> str:
    established, early = CHANGE_WORDING[direction]
    if preliminary:
        return f"Pierwsze pomiary sugerują, że po {group.after} {early}"
    return f"Po {group.after} {established}"
