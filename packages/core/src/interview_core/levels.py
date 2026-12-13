"""Level policies: how Kai behaves at each level (prompts/levels.yaml, docs/INTERVIEWER.md).

One file feeds both the interviewer prompt (`prompt`, `requirements_rule`) and the agent's timing
(`hint_after_s`, `proactive_silence_s`), so the words and the behaviour can't drift apart.
"""

from functools import cache
from importlib.resources import files
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from interview_core.problem import Level

RevealMode = Literal["upfront", "on_ask"]


class LevelPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reveal_requirements: RevealMode
    """upfront: hidden requirements are shared during the requirements discussion (and shown in the
    Requirements tab from the start); on_ask: only when the candidate asks about that area."""
    hint_after_s: float | None = Field(gt=0)
    """Silent and not drawing this long counts as stuck and Kai offers a hint; None = never."""
    proactive_silence_s: float = Field(gt=0)
    prompt: str
    requirements_rule: str = ""
    """Filled in from `requirements_rules` by reveal mode."""


class _LevelsFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    requirements_rules: dict[RevealMode, str]
    levels: dict[Level, LevelPolicy]


@cache
def level_policies() -> dict[Level, LevelPolicy]:
    text = files("interview_core").joinpath("prompts", "levels.yaml").read_text(encoding="utf-8")
    data = _LevelsFile.model_validate(yaml.safe_load(text))
    missing = set(Level) - data.levels.keys()
    if missing:
        raise ValueError(f"levels.yaml is missing levels: {sorted(missing)}")
    return {
        level: policy.model_copy(
            update={
                "prompt": " ".join(policy.prompt.split()),
                "requirements_rule": " ".join(
                    data.requirements_rules[policy.reveal_requirements].split()
                ),
            }
        )
        for level, policy in data.levels.items()
    }


def level_policy(level: Level) -> LevelPolicy:
    return level_policies()[level]
