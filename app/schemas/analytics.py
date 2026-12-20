from pydantic import BaseModel, ConfigDict, Field


class APIModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class AverageMetric(APIModel):
    mean: float | None
    observations: int


class MoodComparison(APIModel):
    observations: int
    mean_before: float | None = Field(alias="meanBefore")
    mean_after: float | None = Field(alias="meanAfter")
    mean_change: float | None = Field(alias="meanChange")
    median_change: float | None = Field(alias="medianChange")
    improved: int
    unchanged: int
    worsened: int


class GroupStatistic(APIModel):
    count: int
    mean_mood_after: AverageMetric = Field(alias="meanMoodAfter")
    mean_rating: AverageMetric = Field(alias="meanRating")
    mood_comparison: MoodComparison = Field(alias="moodComparison")


class ActivityStatistic(GroupStatistic):
    activity_name: str = Field(alias="activityName")
    activity_key: str = Field(alias="activityKey")


class NamedStatistic(GroupStatistic):
    name: str


class PatternFigure(APIModel):
    label: str
    value: str
    note: str | None = None


class Pattern(APIModel):
    metric: str
    title: str
    description: str
    evidence: str
    details: str
    figures: list[PatternFigure]
    preliminary: bool = False
    diversity: str = ""
    group_dimension: str | None = Field(default=None, alias="groupDimension")
    group_key: str | None = Field(default=None, alias="groupKey")
    activity_key: str | None = Field(default=None, alias="activityKey")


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
    patterns: list[Pattern]
    minimum_observations: int = Field(alias="minimumObservations")
