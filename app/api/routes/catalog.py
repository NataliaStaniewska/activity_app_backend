from unicodedata import combining, normalize

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.activity_vocabulary import CATEGORY_ALIASES, resolve_id
from app.api.routes.auth import CurrentUser
from app.db.session import get_db
from app.models import CatalogActivity
from app.schemas.catalog import CatalogActivityRead

router = APIRouter(prefix="/catalog", tags=["catalog"])


def _search_key(value: str) -> str:
    decomposed = normalize("NFKD", value.casefold().replace("ł", "l"))
    return "".join(char for char in decomposed if not combining(char))


@router.get("/activities", response_model=list[CatalogActivityRead])
def list_catalog_activities(
    user: CurrentUser,
    q: str | None = Query(default=None, max_length=100),
    category: str | None = Query(default=None, max_length=32),
    db: Session = Depends(get_db),
) -> list[CatalogActivityRead]:
    category_id = None
    if category is not None:
        category_id = resolve_id(category, CATEGORY_ALIASES)
        if category_id is None:
            raise HTTPException(status_code=422, detail="Unknown activity category.")

    statement = (
        select(CatalogActivity)
        .where(CatalogActivity.is_active.is_(True))
        .options(
            selectinload(CatalogActivity.features),
            selectinload(CatalogActivity.tags),
            selectinload(CatalogActivity.group),
        )
    )
    activities = list(db.scalars(statement).all())
    query = _search_key(q.strip()) if q and q.strip() else None
    results = []
    for activity in activities:
        features = activity.features
        categories = sorted(
            feature.value for feature in features if feature.kind == "category"
        )
        if category_id is not None and category_id not in categories:
            continue
        if query is not None and query not in _search_key(activity.name):
            continue
        results.append(
            CatalogActivityRead(
                id=activity.id,
                name=activity.name,
                description=activity.description,
                categories=categories,
                tags=sorted(activity.tags, key=lambda tag: (tag.code, tag.id)),
                locations=sorted(
                    feature.value for feature in features if feature.kind == "location"
                ),
                companies=sorted(
                    feature.value for feature in features if feature.kind == "company"
                ),
                duration_minutes=activity.duration_minutes,
                is_variant=activity.group_id is not None,
                variant_group=activity.group,
            )
        )
    return sorted(results, key=lambda item: (_search_key(item.name), item.id))
