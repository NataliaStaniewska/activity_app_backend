from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.routes.auth import CurrentUser
from app.db.session import get_db
from app.models import CatalogActivity, RecommendationBatch, SavedActivity, User
from app.schemas.recommendations import CatalogRecommendationRead, CatalogRecommendationsResponse
from app.services.catalog_recommendations import recommend_catalog_activities

router = APIRouter(prefix="/recommendations", tags=["recommendations"])
HISTORY_TTL = timedelta(days=7)
HISTORY_LIMIT = 50


@router.post("/generate", response_model=CatalogRecommendationsResponse, response_model_exclude_defaults=True)
def generate_recommendations(
    user: CurrentUser,
    db: Session = Depends(get_db),
    request_id: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> CatalogRecommendationsResponse:
    # Serialize reads and writes of the rotation for this account, including first use.
    user_id = user.id
    db.execute(select(User.id).where(User.id == user_id).with_for_update()).scalar_one()
    now = datetime.now(timezone.utc)
    own_history = select(RecommendationBatch).where(
        RecommendationBatch.user_id == user_id,
        RecommendationBatch.created_at > now - HISTORY_TTL,
    )
    saved_ids = frozenset(db.scalars(select(SavedActivity.catalog_activity_id).where(
        SavedActivity.user_id == user_id, SavedActivity.catalog_activity_id.is_not(None),
    )))
    if request_id is not None:
        previous = db.scalar(own_history.where(RecommendationBatch.request_id == request_id))
        if previous is not None:
            active_ids = set(db.scalars(select(CatalogActivity.id).where(
                CatalogActivity.is_active.is_(True),
                CatalogActivity.id.in_(item["catalog_activity_id"] for item in previous.recommendations),
            )))
            return CatalogRecommendationsResponse(
                recommendations=[
                    CatalogRecommendationRead.model_validate(item) for item in previous.recommendations
                    if item["catalog_activity_id"] in active_ids - saved_ids
                ],
                reused_previous=previous.reused_previous,
            )

    history = list(db.scalars(own_history.order_by(
        RecommendationBatch.created_at.desc(), RecommendationBatch.request_id.desc(),
    ).limit(HISTORY_LIMIT - 1)))
    recent_ranks: dict[int, int] = {}
    for rank, batch in enumerate(history, start=1):
        for item in batch.recommendations:
            recent_ranks.setdefault(item["catalog_activity_id"], rank)

    recommendations = [
        CatalogRecommendationRead(
            catalog_activity_id=item.catalog_activity_id,
            name=item.name,
            category=item.category,
            reason=item.reason,
        )
        for item in recommend_catalog_activities(
            db, user_id, excluded_ids=saved_ids, recent_ranks=recent_ranks,
        )
    ]
    reused_previous = any(item.catalog_activity_id in recent_ranks for item in recommendations)
    db.execute(delete(RecommendationBatch).where(
        RecommendationBatch.user_id == user_id,
        RecommendationBatch.request_id.not_in(batch.request_id for batch in history),
    ), execution_options={"synchronize_session": False})
    db.add(RecommendationBatch(
        user_id=user_id,
        request_id=request_id or uuid4(),
        created_at=now,
        recommendations=[item.model_dump() for item in recommendations],
        reused_previous=reused_previous,
    ))
    db.commit()
    return CatalogRecommendationsResponse(
        recommendations=recommendations, reused_previous=reused_previous,
    )
