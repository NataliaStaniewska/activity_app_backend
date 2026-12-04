from fastapi import APIRouter, Depends, HTTPException, Path, Response, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.routes.auth import CurrentUser
from app.db.session import get_db
from app.models.activity import ActivityEntry
from app.models.catalog import CatalogActivity, Tag
from app.schemas.activity import ActivityCreate, ActivityRead

router = APIRouter(prefix="/activities", tags=["activities"])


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
    values = activity_data.model_dump(exclude={"tag_ids"})
    catalog_activity_id = values["catalog_activity_id"]
    catalog_activity = None
    if catalog_activity_id is not None:
        catalog_activity = db.scalar(
            select(CatalogActivity)
            .where(
                CatalogActivity.id == catalog_activity_id,
                CatalogActivity.is_active.is_(True),
            )
            .with_for_update()
        )
        if catalog_activity is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Catalog activity does not exist or is inactive.",
            )

    tag_ids = activity_data.tag_ids
    tags = (
        list(db.scalars(select(Tag).where(Tag.id.in_(tag_ids)).order_by(Tag.code, Tag.id)))
        if tag_ids else []
    )
    if len(tags) != len(tag_ids):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="One or more tag IDs do not exist.",
        )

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
