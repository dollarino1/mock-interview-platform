"""Prompt templates (files in interview_core/prompts/) rendered with problem data.

Templates use `string.Template` ($name) placeholders: problem text is substituted as values, so a
`$` or `{` inside content can't break rendering, and a missing placeholder raises instead of
silently producing a prompt with a hole in it.
"""

from functools import cache
from importlib.resources import files
from string import Template

import yaml

from interview_core.problem import Level, Problem


@cache
def read_prompt(name: str) -> str:
    return files("interview_core").joinpath("prompts", name).read_text(encoding="utf-8")


@cache
def _level_policies() -> dict[Level, str]:
    raw = yaml.safe_load(read_prompt("levels.yaml"))
    policies = {Level(k): str(v).strip() for k, v in raw.items()}
    missing = set(Level) - policies.keys()
    if missing:
        raise ValueError(f"levels.yaml is missing levels: {sorted(missing)}")
    return policies


def bullets(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items) if items else "- (none)"


def scale_text(problem: Problem) -> str:
    return (
        ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in problem.scale.items()) or "none given"
    )


def render_interviewer_prompt(problem: Problem) -> str:
    """System prompt for the interviewer. Stable for the whole session (prompt-cache friendly)."""
    return Template(read_prompt("interviewer.system.md")).substitute(
        level=problem.level.value,
        level_policy=_level_policies()[problem.level],
        title=problem.title,
        prompt=" ".join(problem.prompt.split()),
        scale=scale_text(problem),
        requirements_hidden=bullets(problem.requirements_hidden),
        deep_dive_topics=bullets(problem.deep_dive_topics),
        expected_components=", ".join(problem.expected_components) or "none listed",
        strong_answer_includes=bullets(problem.strong_answer_includes),
    )
