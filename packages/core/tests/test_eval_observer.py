from pathlib import Path

from interview_core.board_diff import diff_graphs
from interview_core.content import load_content
from interview_core.observer import Observation, Priority
from interview_core.scripts.eval_observer import load_scenarios, observer_input, passed

REPO_ROOT = Path(__file__).resolve().parents[3]

SCENARIOS = load_scenarios(REPO_ROOT / "evals" / "board_scenarios.yaml")


def test_scenarios_are_well_formed(repo_content_dir: Path) -> None:
    bank = load_content(repo_content_dir)
    assert len(SCENARIOS) >= 5
    for s in SCENARIOS:
        assert s.problem_id in bank.problems, s.id
        assert not diff_graphs(s.before, s.after).is_empty, (
            f"{s.id}: the edit must change the graph"
        )
        assert s.expect == "quiet" or s.keywords, f"{s.id}: raise scenarios need keywords"
        assert "Board revision" in observer_input(s)


def test_pass_rules() -> None:
    [raise_s] = [s for s in SCENARIOS if s.id == "cache-without-invalidation"]
    [quiet_s] = [s for s in SCENARIOS if s.expect == "quiet"][:1]
    hit = Observation(
        notable=True,
        observation="Cache has no invalidation strategy",
        suggested_question="How do entries go stale?",
        priority=Priority.HIGH,
    )
    off_topic = hit.model_copy(update={"observation": "DB not sharded", "suggested_question": "x?"})
    low = hit.model_copy(update={"priority": Priority.LOW})
    assert passed(raise_s, hit)
    assert not passed(raise_s, off_topic)  # flagged, but not the issue the scenario is about
    assert not passed(raise_s, None)  # failed call
    assert passed(quiet_s, Observation(notable=False)) and passed(quiet_s, low)
    assert not passed(quiet_s, hit)


def test_bad_dimension_flags_only_notable_findings_outside_the_rubric() -> None:
    from interview_core.observer import Observation, Priority
    from interview_core.scripts.eval_observer import bad_dimension

    dims = {"data_modeling", "tradeoffs"}

    def obs(dim: str | None, notable: bool = True) -> Observation:
        if not notable:
            return Observation(notable=False, rubric_dimension=dim)
        return Observation(
            notable=True,
            observation="o",
            suggested_question="q?",
            priority=Priority.HIGH,
            rubric_dimension=dim,
        )

    assert bad_dimension(obs("caching"), dims)
    assert not bad_dimension(obs("data_modeling"), dims)
    assert not bad_dimension(obs(None), dims)
    assert not bad_dimension(obs("caching", notable=False), dims)
    assert not bad_dimension(None, dims)
