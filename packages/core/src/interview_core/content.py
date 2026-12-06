"""Load and validate the problem bank and rubrics from disk."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from interview_core.problem import Level, Problem, Rubric


class ContentError(Exception):
    """Raised when content files are invalid. Lists every problem, not just the first."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("invalid content:\n  " + "\n  ".join(errors))


@dataclass(frozen=True)
class ContentBank:
    problems: dict[str, Problem]
    rubrics: dict[str, Rubric]

    def by_level(self, level: Level) -> list[Problem]:
        return sorted((p for p in self.problems.values() if p.level == level), key=lambda p: p.id)


def _read_yaml(path: Path) -> Any:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_content(content_dir: Path) -> ContentBank:
    """Load content/rubrics/*.yaml and content/problems/<level>/*.yaml.

    Rubrics are keyed by file stem; problems by their `id`. Fails with every error found.
    """
    errors: list[str] = []
    rubrics: dict[str, Rubric] = {}
    problems: dict[str, Problem] = {}

    for path in sorted((content_dir / "rubrics").glob("*.yaml")):
        try:
            rubrics[path.stem] = Rubric.model_validate(_read_yaml(path))
        except (yaml.YAMLError, ValidationError) as e:
            errors.append(f"{path}: {e}")

    for path in sorted((content_dir / "problems").glob("*/*.yaml")):
        try:
            problem = Problem.model_validate(_read_yaml(path))
        except (yaml.YAMLError, ValidationError) as e:
            errors.append(f"{path}: {e}")
            continue
        if problem.level.value != path.parent.name:
            errors.append(f"{path}: level {problem.level.value!r} != folder {path.parent.name!r}")
        if problem.id in problems:
            errors.append(f"{path}: duplicate problem id {problem.id!r}")
        if problem.rubric not in rubrics:
            errors.append(f"{path}: unknown rubric {problem.rubric!r}")
        problems[problem.id] = problem

    if not problems and not errors:
        errors.append(f"{content_dir}: no problems found")
    if errors:
        raise ContentError(errors)
    return ContentBank(problems=problems, rubrics=rubrics)
