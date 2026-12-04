from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.routes.auth import CurrentUser
from app.db.session import get_db
from app.schemas.analytics import StatisticsResponse
from app.services.analytics import build_statistics

router = APIRouter(tags=["analytics"])


@router.get("/statistics", response_model=StatisticsResponse)
def get_statistics(user: CurrentUser, db: Session = Depends(get_db)) -> StatisticsResponse:
    return build_statistics(db, user.id)
