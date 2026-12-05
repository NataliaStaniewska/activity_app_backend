from fastapi import APIRouter, Depends, HTTPException, Path, Response, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.routes.auth import CurrentUser
from app.db.session import get_db
from app.models.activity import ActivityEntry
from app.models.catalog import CatalogActivity, Tag
from app.schemas.activity import ActivityCreate, ActivityRead

router = APIRouter(prefix="/activities", tags=["activities"])


def _active_catalog_activity(db: Session, catalog_id: int) -> CatalogActivity:
    catalog = db.scalar(
        select(CatalogActivity)
        .where(CatalogActivity.id == catalog_id, CatalogActivity.is_active.is_(True))
        .with_for_update(read=True)
    )
    if catalog is None:
        raise HTTPException(422, "Catalog activity does not exist or is inactive.")
    return catalog


def _resolve_tags(db: Session, tag_ids: list[int]) -> list[Tag]:
    if not tag_ids:
        return []
    tags = list(db.scalars(select(Tag).where(Tag.id.in_(tag_ids)).order_by(Tag.code, Tag.id)))
    if len(tags) != len(tag_ids):
        raise HTTPException(422, "One or more tag IDs do not exist.")
    return tags


@router.post(
    "",
    response_model=ActivityRead,
    status_code=status.HTTP_201_CREATED,
)
def create_activity(
    activity_data: ActivityCreate,
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> ActivityEntry:
    values = activity_data.model_dump(exclude={"tag_ids", "catalog_activity_id"})
    catalog_id = activity_data.catalog_activity_id
    catalog_activity = _active_catalog_activity(db, catalog_id) if catalog_id is not None else None
    tags = _resolve_tags(db, activity_data.tag_ids)

    activity = ActivityEntry(
        user_id=user.id,
        **values,
        catalog_activity=catalog_activity,
        tags=tags,
    )
    db.add(activity)
    db.commit()
    db.refresh(activity)
    return activity


@router.get("", response_model=list[ActivityRead])
def list_activities(user: CurrentUser, db: Session = Depends(get_db)) -> list[ActivityEntry]:
    statement = (
        select(ActivityEntry)
        .where(ActivityEntry.user_id == user.id)
        .order_by(ActivityEntry.date.desc(), ActivityEntry.id.desc())
    )
    return list(db.scalars(statement).all())


@router.get("/{activity_id}", response_model=ActivityRead)
def get_activity(
    user: CurrentUser,
    activity_id: int = Path(gt=0),
    db: Session = Depends(get_db),
) -> ActivityEntry:
    activity = db.scalar(
        select(ActivityEntry).where(
            ActivityEntry.id == activity_id, ActivityEntry.user_id == user.id,
        )
    )
    if activity is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Activity not found",
        )
    return activity


@router.put("/{activity_id}", response_model=ActivityRead)
def update_activity(
    activity_data: ActivityCreate,
    user: CurrentUser,
    activity_id: int = Path(gt=0),
    db: Session = Depends(get_db),
) -> ActivityEntry:
    activity = db.scalar(
        select(ActivityEntry).where(
            ActivityEntry.id == activity_id,
            ActivityEntry.user_id == user.id,
            ActivityEntry.is_archived.is_(False),
        ).with_for_update()
    )
    if activity is None:
        raise HTTPException(404, "Activity not found")

    values = activity_data.model_dump(exclude_unset=True, exclude={"tag_ids"})
    catalog_id = values.get("catalog_activity_id")
    if catalog_id is not None and catalog_id != activity.catalog_activity_id:
        _active_catalog_activity(db, catalog_id)

    if "tag_ids" in activity_data.model_fields_set:
        activity.tags = _resolve_tags(db, activity_data.tag_ids)
    for field, value in values.items():
        setattr(activity, field, value)
    db.commit()
    db.refresh(activity)
    return activity


@router.delete("/{activity_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_activity(
    user: CurrentUser,
    activity_id: int = Path(gt=0),
    db: Session = Depends(get_db),
) -> Response:
    deleted_id = db.scalar(
        delete(ActivityEntry)
        .where(ActivityEntry.id == activity_id, ActivityEntry.user_id == user.id)
        .returning(ActivityEntry.id)
    )
    if deleted_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Activity not found",
        )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
