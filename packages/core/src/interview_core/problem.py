"""Problem bank and rubric models (source: content/*.yaml)."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Level(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class ProblemPublic(BaseModel):
    """The part of a problem that may be shown to the candidate."""

    model_config = ConfigDict(frozen=True, json_schema_serialization_defaults_required=True)

    id: str
    level: Level
    title: str
    duration_min: int = Field(gt=0)
    prompt: str
    # Easy problems give scale up front; medium/hard leave it empty so the candidate has to ask.
    scale: dict[str, str | int] = Field(default_factory=dict)


class Problem(ProblemPublic):
    """Full problem including interviewer-only guidance. Never send this to the browser."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    requirements_hidden: list[str] = Field(default_factory=list)
    expected_components: list[str] = Field(default_factory=list)
    deep_dive_topics: list[str] = Field(default_factory=list)
    strong_answer_includes: list[str] = Field(default_factory=list)
    rubric: str

    def public(self) -> ProblemPublic:
        return ProblemPublic.model_validate(
            self.model_dump(include=set(ProblemPublic.model_fields))
        )


class RubricDimension(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    # level -> score (1-5) -> what that score looks like at this level
    anchors: dict[Level, dict[int, str]] = Field(default_factory=dict)


class Rubric(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    dimensions: list[RubricDimension] = Field(min_length=1)
