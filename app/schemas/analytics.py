from pydantic import BaseModel, ConfigDict, Field


class APIModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class AverageMetric(APIModel):
    mean: float | None
    observations: int


class ActivityStatistic(APIModel):
    activity_name: str = Field(alias="activityName")
    count: int
    mean_mood_after: AverageMetric = Field(alias="meanMoodAfter")
    mean_rating: AverageMetric = Field(alias="meanRating")


class NamedStatistic(APIModel):
    name: str
    count: int
    mean_mood_after: AverageMetric = Field(alias="meanMoodAfter")
    mean_rating: AverageMetric = Field(alias="meanRating")


class DistributionItem(APIModel):
    value: int
    count: int


class DiversityStatistic(APIModel):
    unique_activities: int = Field(alias="uniqueActivities")
    unique_categories: int = Field(alias="uniqueCategories")


class StatisticsResponse(APIModel):
    total_entries: int = Field(alias="totalEntries")
    distinct_activities: int = Field(alias="distinctActivities")
    distinct_categories: int = Field(alias="distinctCategories")
    activity_occurrences: list[ActivityStatistic] = Field(alias="activityOccurrences")
    mood_after_distribution: list[DistributionItem] = Field(
        alias="moodAfterDistribution"
    )
    categories: list[NamedStatistic]
    location_types: list[NamedStatistic] = Field(alias="locationTypes")
    company_types: list[NamedStatistic] = Field(alias="companyTypes")
    diversity: DiversityStatistic
    mean_mood_change: AverageMetric = Field(alias="meanMoodChange")
