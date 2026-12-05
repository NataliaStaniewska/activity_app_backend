from typing import Annotated
from unicodedata import normalize

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.routes.auth import CurrentUser
from app.db.session import get_db
from app.models.catalog import CatalogActivity
from app.models.saved_activity import SavedActivity
from app.schemas.saved_activity import SavedActivityCreate, SavedActivityRead

router = APIRouter(prefix="/saved-activities", tags=["saved activities"])
DB = Annotated[Session, Depends(get_db)]


@router.get("", response_model=list[SavedActivityRead])
def list_saved_activities(user: CurrentUser, db: DB) -> list[SavedActivity]:
    return list(db.scalars(
        select(SavedActivity).where(SavedActivity.user_id == user.id).order_by(SavedActivity.id)
    ))


@router.post("", response_model=SavedActivityRead, status_code=201)
def save_activity(data: SavedActivityCreate, user: CurrentUser, db: DB, response: Response) -> SavedActivity:
    catalog_id = data.catalog_activity_id
    manual_key = normalize("NFC", data.name).casefold() if catalog_id is None else None
    same_idea = select(SavedActivity).where(
        SavedActivity.user_id == user.id,
        SavedActivity.manual_name_key == manual_key if catalog_id is None
        else SavedActivity.catalog_activity_id == catalog_id,
    )
    existing = db.scalar(same_idea)
    if existing is not None:
        response.status_code = 200
        return existing

    name = data.name
    if catalog_id is not None:
        catalog = db.scalar(select(CatalogActivity).where(
            CatalogActivity.id == catalog_id, CatalogActivity.is_active.is_(True),
        ).with_for_update(read=True))
        if catalog is None:
            raise HTTPException(422, "Catalog activity does not exist or is inactive.")
        name = catalog.name

    idea = SavedActivity(
        user_id=user.id, name=name, category=data.category, catalog_activity_id=catalog_id,
        from_recommendation=catalog_id is not None, manual_name_key=manual_key,
    )
    try:
        db.add(idea)
        db.commit()
    except IntegrityError:
        db.rollback()
        # A concurrent request can win the per-account uniqueness constraint.
        existing = db.scalar(same_idea)
        if existing is None:
            raise
        response.status_code = 200
        return existing
    return idea


@router.delete("/{idea_id}", status_code=204)
def delete_saved_activity(user: CurrentUser, db: DB, idea_id: Annotated[int, Path(gt=0)]) -> Response:
    deleted_id = db.scalar(delete(SavedActivity).where(
        SavedActivity.id == idea_id, SavedActivity.user_id == user.id,
    ).returning(SavedActivity.id))
    if deleted_id is None:
        raise HTTPException(404, "Saved activity not found.")
    db.commit()
    return Response(status_code=204)
