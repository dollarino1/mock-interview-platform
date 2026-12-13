from pathlib import Path

import pytest
from interview_core.content import ContentError, load_content
from interview_core.problem import Level, ProblemPublic

RUBRIC = "dimensions:\n  - id: requirements\n"
PROBLEM = """\
id: {id}
level: {level}
title: T
duration_min: 30
prompt: P
rubric: {rubric}
requirements_hidden: [secret]
"""


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_repo_content_is_valid(repo_content_dir: Path) -> None:
    bank = load_content(repo_content_dir)
    for level in Level:
        assert bank.by_level(level), f"no {level} problems"


def test_public_view_drops_interviewer_only_fields(repo_content_dir: Path) -> None:
    problem = load_content(repo_content_dir).problems["url-shortener"]
    public = problem.public()
    assert type(public) is ProblemPublic
    dumped = public.model_dump()
    for hidden in (
        "requirements_hidden",
        "expected_components",
        "strong_answer_includes",
        "rubric",
    ):
        assert hidden not in dumped


def test_reports_every_error_with_file_path(tmp_path: Path) -> None:
    write(tmp_path, "rubrics/sd.yaml", RUBRIC)
    write(tmp_path, "problems/easy/a.yaml", PROBLEM.format(id="a", level="hard", rubric="sd"))
    write(tmp_path, "problems/easy/b.yaml", PROBLEM.format(id="b", level="easy", rubric="nope"))
    write(tmp_path, "problems/easy/c.yaml", "id: c\n")

    with pytest.raises(ContentError) as exc:
        load_content(tmp_path)

    errors = "\n".join(exc.value.errors)
    assert len(exc.value.errors) == 3
    assert "a.yaml" in errors and "folder 'easy'" in errors
    assert "b.yaml" in errors and "unknown rubric 'nope'" in errors
    assert "c.yaml" in errors


def test_duplicate_ids_rejected(tmp_path: Path) -> None:
    write(tmp_path, "rubrics/sd.yaml", RUBRIC)
    write(tmp_path, "problems/easy/a.yaml", PROBLEM.format(id="x", level="easy", rubric="sd"))
    write(tmp_path, "problems/easy/b.yaml", PROBLEM.format(id="x", level="easy", rubric="sd"))

    with pytest.raises(ContentError, match="duplicate problem id 'x'"):
        load_content(tmp_path)


def test_unknown_field_rejected(tmp_path: Path) -> None:
    write(tmp_path, "rubrics/sd.yaml", RUBRIC)
    write(
        tmp_path,
        "problems/easy/a.yaml",
        PROBLEM.format(id="a", level="easy", rubric="sd") + "typo_field: 1\n",
    )
    with pytest.raises(ContentError, match="typo_field"):
        load_content(tmp_path)


def test_empty_dir_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ContentError, match="no problems found"):
        load_content(tmp_path)


def test_problem_bank_has_three_problems_per_level(repo_content_dir: Path) -> None:
    bank = load_content(repo_content_dir)
    for level in Level:
        assert len(bank.by_level(level)) >= 3, f"{level}: {[p.id for p in bank.by_level(level)]}"


def test_scale_is_given_up_front_only_where_the_level_says_so(repo_content_dir: Path) -> None:
    from interview_core.levels import level_policy

    for p in load_content(repo_content_dir).problems.values():
        upfront = level_policy(p.level).reveal_requirements == "upfront"
        assert bool(p.scale) == upfront, p.id
        assert p.requirements_hidden, p.id  # every level has something to ask about


def test_shipped_rubrics_are_complete(repo_content_dir: Path) -> None:
    # Scoring needs an anchor for every score at every level (Phase 4).
    for name, rubric in load_content(repo_content_dir).rubrics.items():
        for d in rubric.dimensions:
            assert d.is_complete(), f"{name}.{d.id}"
            assert d.assesses, f"{name}.{d.id}"


def test_is_complete_needs_all_scores_for_all_levels() -> None:
    from interview_core.problem import RubricDimension

    full = {level: {s: "x" for s in range(1, 6)} for level in Level}
    assert RubricDimension(id="d", anchors=full).is_complete()
    missing = {**full, Level.HARD: {s: "x" for s in range(1, 5)}}
    assert not RubricDimension(id="d", anchors=missing).is_complete()
