from pydantic import BaseModel, ConfigDict, Field

from app.schemas.interests import TagRead


class CatalogActivityGroupRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str


class CatalogActivityRead(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: int
    name: str
    description: str | None
    categories: list[str]
    tags: list[TagRead]
    locations: list[str]
    companies: list[str]
    duration_minutes: int | None = Field(alias="durationMinutes")
    is_variant: bool = Field(alias="isVariant")
    variant_group: CatalogActivityGroupRead | None = Field(alias="variantGroup")
