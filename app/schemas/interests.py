from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

TagId = Annotated[int, Field(strict=True, gt=0, le=2_147_483_647)]


class TagRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    label: str


class InterestsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tag_ids: list[TagId] = Field(alias="tagIds")

    @field_validator("tag_ids")
    @classmethod
    def tag_ids_must_be_unique(cls, values: list[int]) -> list[int]:
        if len(values) != len(set(values)):
            raise ValueError("Tag IDs must be unique")
        return values


class InterestPreferenceFeature(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["tag", "category", "location", "company"]
    value: str = Field(min_length=1, max_length=64)


class InterestPreferencesRead(BaseModel):
    features: list[InterestPreferenceFeature]


class InterestPreferencesUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    features: list[InterestPreferenceFeature] | None

    @field_validator("features")
    @classmethod
    def features_must_be_unique(
        cls, values: list[InterestPreferenceFeature] | None,
    ) -> list[InterestPreferenceFeature] | None:
        if values is not None:
            keys = {(item.kind, item.value) for item in values}
            if len(keys) != len(values):
                raise ValueError("Interest features must be unique")
        return values
