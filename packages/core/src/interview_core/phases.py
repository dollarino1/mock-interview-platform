"""Interview phases and their time budgets per level (docs/INTERVIEWER.md, "Phases").

Shared by the agent (phase controller), the browser (timer, via generated types) and the debrief.
Budgets are soft and in minutes; they sum to the level's standard duration (35/45/60) and are
scaled when a problem has a different `duration_min`.
"""

from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from interview_core.problem import Level


class Phase(StrEnum):
    INTRO = "intro"
    REQUIREMENTS = "requirements"
    ESTIMATION = "estimation"
    HIGH_LEVEL = "high_level"
    DEEP_DIVE = "deep_dive"
    WRAP_UP = "wrap_up"


PHASE_ORDER: Final = tuple(Phase)


@dataclass(frozen=True)
class Budget:
    minutes: float
    optional: bool = False
    """The candidate may skip it entirely (Kai's "done" signal is accepted at any time)."""


_BUDGETS: Final = MappingProxyType(
    {
        Level.EASY: (
            (Phase.INTRO, Budget(1)),
            (Phase.REQUIREMENTS, Budget(5)),
            (Phase.ESTIMATION, Budget(3, optional=True)),
            (Phase.HIGH_LEVEL, Budget(12)),
            (Phase.DEEP_DIVE, Budget(10)),
            (Phase.WRAP_UP, Budget(4)),
        ),
        Level.MEDIUM: (
            (Phase.INTRO, Budget(1)),
            (Phase.REQUIREMENTS, Budget(7)),
            (Phase.ESTIMATION, Budget(5)),
            (Phase.HIGH_LEVEL, Budget(14)),
            (Phase.DEEP_DIVE, Budget(14)),
            (Phase.WRAP_UP, Budget(4)),
        ),
        Level.HARD: (
            (Phase.INTRO, Budget(1)),
            (Phase.REQUIREMENTS, Budget(8)),
            (Phase.ESTIMATION, Budget(7)),
            (Phase.HIGH_LEVEL, Budget(16)),
            (Phase.DEEP_DIVE, Budget(22)),
            (Phase.WRAP_UP, Budget(6)),
        ),
    }
)


def standard_duration_min(level: Level) -> float:
    return sum(b.minutes for _, b in _BUDGETS[level])


def phase_budgets(level: Level, duration_min: float) -> dict[Phase, Budget]:
    """Budgets for one session, scaled so they sum to `duration_min`."""
    scale = duration_min / standard_duration_min(level)
    return {p: Budget(b.minutes * scale, b.optional) for p, b in _BUDGETS[level]}
