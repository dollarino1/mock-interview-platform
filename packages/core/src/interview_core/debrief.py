"""The debrief: per-dimension scores with cited evidence, strengths and gaps.

Produced by the scoring call (scoring.py), stored by the API, shown on the debrief page. Every
score must cite evidence by reference (transcript line T<seq> or board revision B<rev>), and the
scoring call checks the references exist and transcript quotes are really there, so a score can't
rest on something the candidate never said.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Evidence(BaseModel):
    # Models sometimes add keys of their own; they're harmless, so ignore rather than retry.
    model_config = ConfigDict(
        extra="ignore", frozen=True, json_schema_serialization_defaults_required=True
    )

    source: Literal["transcript", "board"]
    ref: int = Field(ge=0)
    """Transcript line `seq` (T12) or board revision `rev` (B5)."""
    quote: str = Field(min_length=1, max_length=300)
    """Words from that transcript line, or what the board revision shows."""


class DimensionScore(BaseModel):
    model_config = ConfigDict(
        extra="ignore", frozen=True, json_schema_serialization_defaults_required=True
    )

    dimension: str
    score: int = Field(ge=1, le=5)
    rationale: str = Field(min_length=1, max_length=800)
    evidence: list[Evidence] = Field(min_length=1, max_length=4)


class Debrief(BaseModel):
    model_config = ConfigDict(
        extra="ignore", frozen=True, json_schema_serialization_defaults_required=True
    )

    summary: str = Field(min_length=1, max_length=1200)
    strengths: list[str] = Field(min_length=1, max_length=5)
    gaps: list[str] = Field(default_factory=list, max_length=5)
    scores: list[DimensionScore] = Field(min_length=1)

    @property
    def overall(self) -> float:
        """Mean score, one decimal: a summary number, not a separate judgement."""
        return round(sum(s.score for s in self.scores) / len(self.scores), 1)
