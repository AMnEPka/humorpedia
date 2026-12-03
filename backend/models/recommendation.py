"""Global settings for the public "Читайте также" block."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator


RecommendationResultType = Literal[
    "article",
    "person",
    "kvn_team",
    "show_team",
    "show",
    "city",
    "kvn",
    "quiz",
    "news",
]

DEFAULT_RECOMMENDATION_TYPES: list[RecommendationResultType] = [
    "article",
    "person",
    "kvn_team",
    "show_team",
    "show",
    "city",
    "kvn",
    "quiz",
]


class RecommendationTargets(BaseModel):
    articles: bool = True
    news: bool = True
    people: bool = True
    kvn_teams: bool = True
    show_teams: bool = True
    shows: bool = True
    cities: bool = True
    kvn: bool = True


class RecommendationPageReference(BaseModel):
    type: RecommendationResultType
    id: str = Field(min_length=1, max_length=200)

    @field_validator("id", mode="before")
    @classmethod
    def strip_id(cls, value):
        return value.strip() if isinstance(value, str) else value


class RecommendationSettings(BaseModel):
    enabled: bool = True
    max_items: int = Field(default=3, ge=1, le=12)
    result_types: list[RecommendationResultType] = Field(
        default_factory=lambda: list(DEFAULT_RECOMMENDATION_TYPES),
        min_length=1,
    )
    apply_to: RecommendationTargets = Field(default_factory=RecommendationTargets)
    excluded_items: list[RecommendationPageReference] = Field(default_factory=list)
    pinned_item: RecommendationPageReference | None = None

    @field_validator("excluded_items")
    @classmethod
    def unique_excluded_items(cls, value):
        unique = {(item.type, item.id): item for item in value}
        return list(unique.values())

    @field_validator("result_types")
    @classmethod
    def unique_result_types(cls, value: list[RecommendationResultType]) -> list[RecommendationResultType]:
        return list(dict.fromkeys(value))


RecommendationSourceType = Literal["article", "news", "person", "team", "show", "city", "kvn"]
