from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from app.api.routes.auth import CurrentUser
from app.db.session import get_db
from app.schemas.analytics import StatisticsResponse
from app.services.analytics import build_statistics

router = APIRouter(tags=["analytics"])


@router.get("/statistics", response_model=StatisticsResponse)
def get_statistics(
    user: CurrentUser,
    db: Session = Depends(get_db),
    start: AwareDatetime | None = None,
    end: AwareDatetime | None = None,
) -> StatisticsResponse:
    if (start is None) != (end is None) or (start is not None and end is not None and start >= end):
        raise HTTPException(422, "Provide both start and end, with start before end.")
    return build_statistics(db, user.id, start=start, end=end)
