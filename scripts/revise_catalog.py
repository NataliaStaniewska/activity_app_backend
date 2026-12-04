import argparse
import hashlib
import json
from dataclasses import dataclass

from sqlalchemy import select, text
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.models.catalog import CatalogActivity, CatalogActivityFeature, CatalogActivityGroup, Tag
from scripts.catalog_revision_manifest import BASELINE_FINGERPRINT, NEW_CODES, RETIRED_CODES
from scripts.import_catalog import CatalogItem, load_catalog


@dataclass(frozen=True)
class RevisionResult:
    state: str
    updated: int = 0
    deactivated: int = 0
    added: int = 0


def _activity_data(activity: CatalogActivity) -> dict:
    return {
        "code": activity.code,
        "name": activity.name,
        "description": activity.description,
        "features": sorted(
            (feature.kind, feature.value) for feature in activity.features
        ),
        "tags": sorted(tag.code for tag in activity.tags),
        "duration_minutes": activity.duration_minutes,
        "group": activity.group.code if activity.group else None,
    }


def _item_data(item: CatalogItem) -> dict:
    return {
        "code": item.code,
        "name": item.name,
        "description": item.description,
        "features": sorted(item.features),
        "tags": sorted(item.tags),
        "duration_minutes": item.duration_minutes,
        "group": item.group,
    }


def _fingerprint_candidates(records: list[dict]) -> set[str]:
    candidates = set()
    for sort_keys in (False, True):
        for ensure_ascii in (False, True):
            for separators in (None, (",", ":")):
                options = {
                    "ensure_ascii": ensure_ascii,
                    "sort_keys": sort_keys,
                }
                if separators is not None:
                    options["separators"] = separators
                serialized = json.dumps(records, **options)
                candidates.add(hashlib.sha256(serialized.encode("utf-8")).hexdigest())
    return candidates


def _snapshot(db: Session) -> tuple[dict[str, CatalogActivity], list[dict]]:
    activities = list(db.scalars(
        select(CatalogActivity).options(
            selectinload(CatalogActivity.group),
            selectinload(CatalogActivity.features),
            selectinload(CatalogActivity.tags),
        )
    ))
    by_code = {activity.code: activity for activity in activities}
    records = [_activity_data(by_code[code]) for code in sorted(by_code)]
    return by_code, records


def _assert_manifest(seed_items: tuple[CatalogItem, ...]) -> set[str]:
    target_codes = {item.code for item in seed_items}
    if len(NEW_CODES) != 29 or len(RETIRED_CODES) != 29:
        raise ValueError("Catalog revision must replace exactly 29 retired codes with 29 new codes")
    if not NEW_CODES <= target_codes or RETIRED_CODES & target_codes:
        raise ValueError("Catalog revision manifest does not match the active seed")
    original_codes = (target_codes - NEW_CODES) | RETIRED_CODES
    if len(original_codes) != 168:
        raise ValueError("Catalog revision manifest must describe the 168-item baseline")
    return original_codes


def _dictionary_rows(db: Session, seed) -> tuple[dict[str, Tag], dict[str, CatalogActivityGroup]]:
    tags = {
        row.code: row
        for row in db.scalars(select(Tag).where(Tag.code.in_(seed.tags)))
    }
    groups = {
        row.code: row
        for row in db.scalars(
            select(CatalogActivityGroup).where(CatalogActivityGroup.code.in_(seed.groups))
        )
    }
    if any(tags.get(code) is None or tags[code].label != label for code, label in seed.tags.items()):
        raise ValueError("Catalog revision requires the existing tag dictionary to match the seed")
    if any(groups.get(code) is None or groups[code].name != name for code, name in seed.groups.items()):
        raise ValueError("Catalog revision requires the existing variant groups to match the seed")
    return tags, groups


def _matches_item(activity: CatalogActivity, item: CatalogItem) -> bool:
    return _activity_data(activity) == _item_data(item)


def _classify_state(
    db: Session,
    seed,
    original_codes: set[str],
    baseline_fingerprint: str,
) -> tuple[str, dict[str, CatalogActivity]]:
    by_code, records = _snapshot(db)
    target_by_code = {item.code: item for item in seed.items}
    target_codes = set(target_by_code)
    expected_revised_codes = target_codes | RETIRED_CODES

    if set(by_code) == original_codes and baseline_fingerprint in _fingerprint_candidates(records):
        _dictionary_rows(db, seed)
        return "ready", by_code

    if set(by_code) == expected_revised_codes:
        _dictionary_rows(db, seed)
        if (
            all(_matches_item(by_code[code], item) for code, item in target_by_code.items())
            and all(not by_code[code].is_active for code in RETIRED_CODES)
        ):
            return "already_applied", by_code

    raise ValueError(
        "Catalog database is neither the verified baseline nor the completed revision; "
        "no changes were made"
    )


def _lock_catalog_tables(db: Session) -> None:
    if db.bind.dialect.name == "postgresql":
        db.execute(text(
            "LOCK TABLE catalog_activities, catalog_activity_features, "
            "catalog_activity_tags, catalog_activity_groups, tags "
            "IN SHARE ROW EXCLUSIVE MODE"
        ))


def revise_catalog(
    session_factory: sessionmaker[Session],
    *,
    apply: bool = False,
    baseline_fingerprint: str = BASELINE_FINGERPRINT,
) -> RevisionResult:
    seed = load_catalog()
    original_codes = _assert_manifest(seed.items)

    if not apply:
        with session_factory() as db:
            state, _ = _classify_state(db, seed, original_codes, baseline_fingerprint)
        return RevisionResult(state)

    with session_factory.begin() as db:
        _lock_catalog_tables(db)
        state, existing = _classify_state(db, seed, original_codes, baseline_fingerprint)
        if state == "already_applied":
            return RevisionResult(state)

        tags, groups = _dictionary_rows(db, seed)
        updated = 0
        added = 0
        for item in seed.items:
            activity = existing.get(item.code)
            if activity is not None and _matches_item(activity, item):
                continue
            features = [
                CatalogActivityFeature(kind=kind, value=value)
                for kind, value in sorted(item.features)
            ]
            item_tags = [tags[code] for code in sorted(item.tags)]
            group = groups[item.group] if item.group else None
            if activity is None:
                db.add(CatalogActivity(
                    code=item.code,
                    name=item.name,
                    description=item.description,
                    duration_minutes=item.duration_minutes,
                    group=group,
                    is_active=True,
                    features=features,
                    tags=item_tags,
                ))
                added += 1
            else:
                activity.name = item.name
                activity.description = item.description
                activity.duration_minutes = item.duration_minutes
                activity.group = group
                activity.features = features
                activity.tags = item_tags
                updated += 1

        deactivated = 0
        for code in RETIRED_CODES:
            activity = existing[code]
            if activity.is_active:
                activity.is_active = False
                deactivated += 1

        db.flush()
        state, _ = _classify_state(db, seed, original_codes, baseline_fingerprint)
        if state != "already_applied":
            raise ValueError("Catalog revision failed post-apply verification")
        return RevisionResult("applied", updated, deactivated, added)


def main() -> None:
    parser = argparse.ArgumentParser(description="Safely revise the imported activity catalog.")
    parser.add_argument("--database-url", required=True, help="Explicit PostgreSQL URL; .env is not read.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Verify baseline or already revised state.")
    mode.add_argument("--apply", action="store_true", help="Apply the catalog revision transactionally.")
    args = parser.parse_args()

    from sqlalchemy import create_engine

    engine = create_engine(args.database_url, pool_pre_ping=True)
    try:
        if engine.dialect.name != "postgresql":
            raise SystemExit("Catalog revision requires an explicit PostgreSQL database URL.")
        session_factory = sessionmaker(bind=engine, expire_on_commit=False)
        result = revise_catalog(session_factory, apply=args.apply)
    finally:
        engine.dispose()

    if args.check:
        print(f"Kontrola katalogu: {result.state}.")
    else:
        print(
            f"Rewizja katalogu: {result.state}; zaktualizowano {result.updated}, "
            f"wycofano {result.deactivated}, dodano {result.added}."
        )


if __name__ == "__main__":
    main()
