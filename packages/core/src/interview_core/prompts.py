"""Prompt templates (files in interview_core/prompts/) rendered with problem data.

Templates use `string.Template` ($name) placeholders: problem text is substituted as values, so a
`$` or `{` inside content can't break rendering, and a missing placeholder raises instead of
silently producing a prompt with a hole in it.
"""

from functools import cache
from importlib.resources import files
from string import Template

import yaml
from pydantic import BaseModel, ConfigDict

from interview_core.levels import level_policy
from interview_core.phases import Phase, phase_budgets
from interview_core.problem import Level, Problem


@cache
def read_prompt(name: str) -> str:
    return files("interview_core").joinpath("prompts", name).read_text(encoding="utf-8")


def bullets(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items) if items else "- (none)"


def numbered(items: list[str]) -> str:
    """1-based, so a tool can refer to an item by its number (requirement_revealed)."""
    return "\n".join(f"{i}. {item}" for i, item in enumerate(items, 1)) if items else "- (none)"


def scale_text(problem: Problem) -> str:
    return (
        ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in problem.scale.items()) or "none given"
    )


def render_interviewer_prompt(problem: Problem) -> str:
    """System prompt for the interviewer. Stable for the whole session (prompt-cache friendly)."""
    policy = level_policy(problem.level)
    return Template(read_prompt("interviewer.system.md")).substitute(
        level=problem.level.value,
        level_policy=policy.prompt,
        requirements_rule=policy.requirements_rule,
        title=problem.title,
        prompt=" ".join(problem.prompt.split()),
        scale=scale_text(problem),
        requirements_hidden=numbered(problem.requirements_hidden),
        deep_dive_topics=bullets(problem.deep_dive_topics),
        expected_components=", ".join(problem.expected_components) or "none listed",
        strong_answer_includes=bullets(problem.strong_answer_includes),
    )


class _PhaseTemplates(BaseModel):
    """prompts/phases.yaml. Validated so a missing goal or message fails at load, not mid-call."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    goals: dict[Phase, str]
    enter: str
    optional: str
    nudge: str
    time_up: str
    transition: str
    deadline: str
    not_yet: str
    stale: str
    finish: str


@cache
def _phase_templates() -> _PhaseTemplates:
    templates = _PhaseTemplates.model_validate(yaml.safe_load(read_prompt("phases.yaml")))
    missing = set(Phase) - templates.goals.keys()
    if missing:
        raise ValueError(f"phases.yaml has no goal for: {sorted(missing)}")
    return templates


def _fill(template: str, **values: str) -> str:
    return Template(" ".join(template.split())).substitute(values)


class PhasePrompts:
    """[Phase] messages and phase_done tool results for one session (level and duration fixed)."""

    def __init__(self, level: Level, duration_min: float) -> None:
        self._t = _phase_templates()
        self._budgets = phase_budgets(level, duration_min)

    def enter(self, phase: Phase) -> str:
        budget = self._budgets[phase]
        return _fill(
            self._t.enter,
            phase=phase.value,
            minutes=f"{budget.minutes:.0f}",
            goal=self._t.goals[phase],
            optional=self._t.optional if budget.optional else "",
        )

    def nudge(self, phase: Phase) -> str:
        return _fill(self._t.nudge, phase=phase.value)

    def time_up(self, previous: Phase, current: Phase) -> str:
        return "\n".join([_fill(self._t.time_up, previous=previous.value), self.enter(current)])

    def transition(self) -> str:
        return _fill(self._t.transition)

    def deadline(self) -> str:
        return "\n".join([_fill(self._t.deadline), self.enter(Phase.WRAP_UP)])

    def not_yet(self, phase: Phase) -> str:
        return _fill(self._t.not_yet, phase=phase.value)

    def stale(self, phase: Phase, current: Phase) -> str:
        return _fill(self._t.stale, phase=phase.value, current=current.value)

    def finish(self) -> str:
        return _fill(self._t.finish)
