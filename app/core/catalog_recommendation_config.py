from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class CatalogRecommendationConfig:
    """Initial project heuristics, not weights estimated from user data."""

    category_weight: float = 2.0
    tag_weight: float = 2.0
    location_weight: float = 0.5
    company_weight: float = 0.5
    quiz_weight: float = 1.0
    rating_weight: float = 1.0
    mood_weight: float = 0.5
    mmr_lambda: float = 0.6
    same_group_similarity_floor: float = 0.75
    max_pair_similarity: float = 0.75
    coverage_min_relevance_ratio: float = 0.4
    coverage_min_preference_ratio: float = 0.1
    limit: int = 3

    @property
    def feature_weights(self) -> dict[str, float]:
        return {
            "category": self.category_weight,
            "tag": self.tag_weight,
            "location": self.location_weight,
            "company": self.company_weight,
        }

    def __post_init__(self) -> None:
        weights = (
            *self.feature_weights.values(),
            self.quiz_weight,
            self.rating_weight,
            self.mood_weight,
        )
        if any(not isfinite(value) or value < 0 for value in weights):
            raise ValueError("Recommendation weights must be finite and non-negative")
        ratios = (
            self.mmr_lambda,
            self.same_group_similarity_floor,
            self.max_pair_similarity,
            self.coverage_min_relevance_ratio,
            self.coverage_min_preference_ratio,
        )
        if any(not 0 <= value <= 1 for value in ratios):
            raise ValueError("MMR and coverage parameters must be between 0 and 1")
        if self.limit < 1:
            raise ValueError("Recommendation limit must be positive")


DEFAULT_CATALOG_RECOMMENDATION_CONFIG = CatalogRecommendationConfig()
