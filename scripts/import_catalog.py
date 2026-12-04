import csv
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.activity_vocabulary import CATEGORY_LABELS
from app.models.catalog import CatalogActivity, CatalogActivityFeature, CatalogActivityGroup, Tag
from app.schemas.activity import CompanyType, LocationType

DATA_DIR = Path(__file__).with_name("catalog_data")
COLUMNS = (
    "code", "name", "description", "categories", "tags", "locations",
    "companies", "duration_minutes", "group",
)
CODE = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*")


@dataclass(frozen=True)
class CatalogItem:
    code: str
    name: str
    description: str
    features: frozenset[tuple[str, str]]
    tags: frozenset[str]
    duration_minutes: int | None
    group: str | None


@dataclass(frozen=True)
class CatalogSeed:
    tags: dict[str, str]
    groups: dict[str, str]
    items: tuple[CatalogItem, ...]


@dataclass(frozen=True)
class ImportCounts:
    activities: int
    tags: int
    groups: int


def _validate_named_codes(entries: dict[str, str], max_code_length: int) -> None:
    for code, label in entries.items():
        if not CODE.fullmatch(code) or len(code) > max_code_length:
            raise ValueError(f"Invalid catalog code: {code!r}")
        if not label or len(label) > 100 or label.strip() != label:
            raise ValueError(f"Invalid catalog label: {code!r}")
    if len({label.casefold() for label in entries.values()}) != len(entries):
        raise ValueError("Duplicate catalog labels")


def _validated_list(value: str, allowed: set[str], code: str, field: str) -> set[str]:
    parts = value.split(",")
    values = set(parts)
    if not values <= allowed or len(values) != len(parts):
        raise ValueError(f"{code}: unknown or duplicate values in {field}")
    return values


def load_catalog(directory: Path = DATA_DIR) -> CatalogSeed:
    vocabulary = json.loads((directory / "vocabulary.json").read_text(encoding="utf-8"))
    tags = vocabulary["tags"]
    groups = vocabulary["groups"]
    _validate_named_codes(tags, 64)
    _validate_named_codes(groups, 100)
    allowed_features = {
        "categories": ("category", set(CATEGORY_LABELS)),
        "locations": ("location", {value.value for value in LocationType}),
        "companies": ("company", {value.value for value in CompanyType}),
    }
    items = {}
    group_counts: Counter[str] = Counter()
    with (directory / "activities.tsv").open(encoding="utf-8", newline="") as source:
        rows = csv.DictReader(source, delimiter="\t")
        if tuple(rows.fieldnames or ()) != COLUMNS:
            raise ValueError("Unexpected catalog column names")
        for row in rows:
            if None in row or None in row.values():
                raise ValueError(f"Invalid number of columns on line {rows.line_num}")
            code = row["code"]
            if code in items:
                raise ValueError(f"Duplicate activity code: {code}")
            description = row["description"].strip()
            if not description or description == "-":
                raise ValueError(f"{code}: description is required")
            group = None if row["group"] == "-" else row["group"]
            if group is not None:
                if group not in groups:
                    raise ValueError(f"{code}: unknown variant group {group!r}")
                group_counts[group] += 1
            duration = None if row["duration_minutes"] == "-" else int(row["duration_minutes"])
            if duration is not None and duration <= 0:
                raise ValueError(f"{code}: duration must be positive")
            items[code] = CatalogItem(
                code=code,
                name=row["name"],
                description=description,
                features=frozenset(
                    (kind, value)
                    for field, (kind, allowed) in allowed_features.items()
                    for value in _validated_list(row[field], allowed, code, field)
                ),
                tags=frozenset(_validated_list(row["tags"], set(tags), code, "tags")),
                duration_minutes=duration,
                group=group,
            )

    _validate_named_codes({code: item.name for code, item in items.items()}, 100)
    for code in groups:
        if code not in items or items[code].group != code or group_counts[code] < 2:
            raise ValueError(f"Group {code!r} needs a base activity and at least one variant")
    return CatalogSeed(tags, groups, tuple(items[code] for code in sorted(items)))


def _ensure_dictionary(db, model, entries, label_field):
    existing = {
        row.code: row
        for row in db.scalars(select(model).where(model.code.in_(entries)))
    }
    added = 0
    for code, label in sorted(entries.items()):
        if code in existing:
            if getattr(existing[code], label_field) != label:
                raise ValueError(f"Catalog seed conflict in {model.__tablename__}: {code}")
            continue
        entry = model(code=code, **{label_field: label})
        db.add(entry)
        existing[code] = entry
        added += 1
    return existing, added


def import_catalog(session_factory: sessionmaker[Session]) -> ImportCounts:
    seed = load_catalog()
    with session_factory.begin() as db:
        if db.bind.dialect.name == "postgresql":
            # Serialize overlapping imports, before reading any seed codes.
            db.execute(text("LOCK TABLE catalog_activities IN SHARE ROW EXCLUSIVE MODE"))

        tags, added_tags = _ensure_dictionary(db, Tag, seed.tags, "label")
        groups, added_groups = _ensure_dictionary(db, CatalogActivityGroup, seed.groups, "name")
        current = {
            activity.code: activity
            for activity in db.scalars(
                select(CatalogActivity)
                .where(CatalogActivity.code.in_([item.code for item in seed.items]))
                .options(
                    selectinload(CatalogActivity.group),
                    selectinload(CatalogActivity.features),
                    selectinload(CatalogActivity.tags),
                )
            )
        }
        added_activities = 0
        for item in seed.items:
            if item.code in current:
                activity = current[item.code]
                if (
                    activity.name != item.name
                    or activity.description != item.description
                    or activity.duration_minutes != item.duration_minutes
                    or (activity.group.code if activity.group else None) != item.group
                    or {(feature.kind, feature.value) for feature in activity.features} != item.features
                    or {tag.code for tag in activity.tags} != item.tags
                ):
                    raise ValueError(f"Catalog seed conflict in catalog_activities: {item.code}")
                continue
            db.add(CatalogActivity(
                code=item.code,
                name=item.name,
                description=item.description,
                duration_minutes=item.duration_minutes,
                group=groups[item.group] if item.group else None,
                is_active=True,
                features=[
                    CatalogActivityFeature(kind=kind, value=value)
                    for kind, value in sorted(item.features)
                ],
                tags=[tags[code] for code in sorted(item.tags)],
            ))
            added_activities += 1
    return ImportCounts(added_activities, added_tags, added_groups)


def main() -> None:
    from app.db.session import SessionLocal

    counts = import_catalog(SessionLocal)
    print(
        f"Dodano aktywności: {counts.activities}, tagów: {counts.tags}, "
        f"grup wariantów: {counts.groups}."
    )


if __name__ == "__main__":
    main()
