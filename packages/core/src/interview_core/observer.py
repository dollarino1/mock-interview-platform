"""Board Observer: one structured LLM call per meaningful board change.

The observer never speaks. It returns an `Observation` that the agent may queue for Kai. Output is
JSON validated with Pydantic; on a validation failure the model gets one retry with the error, then
the change is skipped (a missed observation is cheap, a crashed session is not).
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from string import Template
from typing import Literal, Self

from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict, Field, model_validator

from interview_core.board_diff import describe_graph
from interview_core.graph import DesignGraph
from interview_core.llm import CallSite, CallSiteConfig, LLMCall, structured_call
from interview_core.problem import Problem, Rubric
from interview_core.prompts import bullets, read_prompt, scale_text


class Priority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class Observation(BaseModel):
    # Models sometimes add keys of their own; they're harmless, so ignore rather than retry.
    model_config = ConfigDict(extra="ignore", frozen=True)

    notable: bool
    observation: str = Field(default="", max_length=500)
    suggested_question: str = Field(default="", max_length=300)
    priority: Priority = Priority.LOW
    rubric_dimension: str | None = Field(default=None, max_length=40)

    @model_validator(mode="after")
    def _notable_needs_text(self) -> Self:
        if self.notable and not (self.observation.strip() and self.suggested_question.strip()):
            raise ValueError("notable=true needs a non-empty observation and suggested_question")
        return self


@dataclass(frozen=True)
class TranscriptLine:
    speaker: Literal["candidate", "kai"]
    text: str


def render_observer_prompt(problem: Problem, rubric: Rubric) -> str:
    """System prompt. Stable for the whole session, so providers can cache it."""
    return Template(read_prompt("observer.system.md")).substitute(
        level=problem.level.value,
        title=problem.title,
        prompt=" ".join(problem.prompt.split()),
        scale=scale_text(problem),
        requirements_hidden=bullets(problem.requirements_hidden),
        expected_components=", ".join(problem.expected_components) or "none listed",
        strong_answer_includes=bullets(problem.strong_answer_includes),
        rubric_dimensions=", ".join(f'"{d.id}"' for d in rubric.dimensions),
    )


def render_observer_input(
    *,
    rev: int,
    graph: DesignGraph,
    changes: Sequence[str],
    transcript: Sequence[TranscriptLine],
    already_raised: Sequence[str],
) -> str:
    convo = "\n".join(
        f"{'Candidate' if t.speaker == 'candidate' else 'Kai'}: {t.text}" for t in transcript
    )
    return "\n\n".join(
        [
            f"# Board revision {rev}\n## Changes since you last looked\n"
            + ("\n".join(changes) or "(first look)"),
            f"## Whole board\n{describe_graph(graph)}",
            f"## Recent conversation\n{convo or '(nothing said yet)'}",
            "## Already raised\n" + bullets(list(already_raised)),
        ]
    )


@dataclass
class ObserverResult:
    observation: Observation | None
    """None when the call failed or the output stayed invalid after the retry."""
    calls: list[LLMCall] = field(default_factory=list)
    error: str | None = None


async def observe(
    client: AsyncOpenAI, site: CallSiteConfig, *, system: str, user: str
) -> ObserverResult:
    r = await structured_call(
        client,
        site,
        CallSite.OBSERVER,
        system=system,
        user=user,
        parse=Observation.model_validate_json,
    )
    return ObserverResult(observation=r.value, calls=r.calls, error=r.error)
