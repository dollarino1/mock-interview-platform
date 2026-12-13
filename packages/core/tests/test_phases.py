from pathlib import Path

import pytest
from interview_core.content import load_content
from interview_core.phases import PHASE_ORDER, Phase, phase_budgets, standard_duration_min
from interview_core.problem import Level


@pytest.mark.parametrize(
    ("level", "minutes"), [(Level.EASY, 35), (Level.MEDIUM, 45), (Level.HARD, 60)]
)
def test_standard_durations(level: Level, minutes: int) -> None:
    assert standard_duration_min(level) == minutes


@pytest.mark.parametrize("level", list(Level))
def test_every_level_runs_every_phase_in_order(level: Level) -> None:
    assert tuple(phase_budgets(level, 40)) == PHASE_ORDER


def test_budgets_scale_to_the_problem_duration() -> None:
    budgets = phase_budgets(Level.EASY, 70)  # twice the standard 35
    assert budgets[Phase.HIGH_LEVEL].minutes == 24
    assert sum(b.minutes for b in budgets.values()) == 70
    assert budgets[Phase.ESTIMATION].optional
    assert not phase_budgets(Level.MEDIUM, 45)[Phase.ESTIMATION].optional


def test_problem_bank_uses_standard_durations(repo_content_dir: Path) -> None:
    # Not required (budgets scale), but a different duration is probably a typo in the YAML.
    for p in load_content(repo_content_dir).problems.values():
        assert p.duration_min == standard_duration_min(p.level), p.id
