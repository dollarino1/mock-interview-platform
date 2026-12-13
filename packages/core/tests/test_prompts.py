from pathlib import Path

import pytest
from interview_core.content import load_content
from interview_core.problem import Level, Problem
from interview_core.prompts import render_interviewer_prompt


def test_renders_every_problem_in_the_bank(repo_content_dir: Path) -> None:
    for problem in load_content(repo_content_dir).problems.values():
        prompt = render_interviewer_prompt(problem)
        assert problem.title in prompt
        assert f"{problem.level.value}-level" in prompt
        for hidden in problem.requirements_hidden:
            assert hidden in prompt  # the interviewer must know them to reveal on ask


def _problem(level: Level, prompt: str = "Design it") -> Problem:
    return Problem(id="p", level=level, title="T", duration_min=30, prompt=prompt, rubric="r")


def test_each_level_gets_its_own_policy() -> None:
    prompts = {render_interviewer_prompt(_problem(level)) for level in Level}
    assert len(prompts) == len(Level)


@pytest.mark.parametrize("text", ["Costs $5 per {unit}", "$title", "${prompt}"])
def test_content_is_substituted_verbatim(text: str) -> None:
    prompt = render_interviewer_prompt(_problem(Level.EASY, text))
    assert text in prompt
    assert "- (none)" in prompt  # empty lists render explicitly


def test_phase_prompts_render_every_phase() -> None:
    from interview_core.phases import Phase
    from interview_core.prompts import PhasePrompts

    easy, hard = PhasePrompts(Level.EASY, 35), PhasePrompts(Level.HARD, 60)
    for phase in Phase:
        text = easy.enter(phase)
        assert text.startswith("[Phase]") and f'"{phase.value}"' in text and "$" not in text
    assert "optional" in easy.enter(Phase.ESTIMATION)
    assert "optional" not in hard.enter(Phase.ESTIMATION)
    assert "(about 7 minutes)" in hard.enter(Phase.ESTIMATION)
    assert "Time is up for intro" in easy.time_up(Phase.INTRO, Phase.REQUIREMENTS)
