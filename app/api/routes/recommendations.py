from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.routes.auth import CurrentUser
from app.db.session import get_db
from app.schemas.recommendations import CatalogRecommendationRead, CatalogRecommendationsResponse
from app.services.catalog_recommendations import recommend_catalog_activities

router = APIRouter(prefix="/recommendations", tags=["recommendations"])


@router.post("/generate", response_model=CatalogRecommendationsResponse)
def generate_recommendations(
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> CatalogRecommendationsResponse:
    return CatalogRecommendationsResponse(
        recommendations=[
            CatalogRecommendationRead(
                catalog_activity_id=item.catalog_activity_id,
                name=item.name,
                category=item.category,
                reason=item.reason,
            )
            for item in recommend_catalog_activities(db, user.id)
        ]
    )
