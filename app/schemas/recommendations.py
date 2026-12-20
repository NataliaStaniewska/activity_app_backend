from pydantic import BaseModel, Field


class CatalogRecommendationRead(BaseModel):
    catalog_activity_id: int = Field(serialization_alias="catalogActivityId", gt=0)
    name: str
    category: str
    reason: str


class CatalogRecommendationsResponse(BaseModel):
    recommendations: list[CatalogRecommendationRead] = Field(max_length=3)
    reused_previous: bool = Field(default=False, serialization_alias="reusedPrevious")
