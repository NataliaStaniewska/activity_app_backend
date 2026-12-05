from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.activity_vocabulary import CATEGORY_LABELS


class SavedActivityCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    category: str | None = None
    catalog_activity_id: int | None = Field(
        default=None, alias="catalogActivityId", strict=True, gt=0, le=2_147_483_647,
    )

    @field_validator("category")
    @classmethod
    def validate_category(cls, category: str | None) -> str | None:
        if category is not None and category not in CATEGORY_LABELS:
            raise ValueError("Unknown activity category")
        return category


class SavedActivityRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    category: str | None
    catalog_activity_id: int | None = Field(serialization_alias="catalogActivityId")
    from_recommendation: bool = Field(serialization_alias="fromRecommendation")
