from pathlib import Path

from interview_core.content import load_content
from interview_core.debrief import Debrief
from interview_core.scripts.eval_scoring import (
    EvalSession,
    Outcome,
    agreement,
    check_eval_sessions,
    load_eval_sessions,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
SESSIONS = REPO_ROOT / "evals" / "scoring_sessions.yaml"


def test_shipped_eval_sessions_are_valid(repo_content_dir: Path) -> None:
    bank = load_content(repo_content_dir)
    sessions = load_eval_sessions(SESSIONS)
    assert check_eval_sessions(sessions, bank) == []
    assert len(sessions) >= 15  # Phase 4: 15-20 scripted sessions
    for s in sessions:
        scoring = s.to_scoring(bank)
        assert any(t.speaker == "candidate" for t in scoring.transcript), s.id  # else not scored
    levels = {bank.problems[s.problem_id].level for s in sessions}
    assert len(levels) == 3


def _session(reference: dict[str, int]) -> EvalSession:
    return EvalSession(
        id="s", problem_id="url-shortener", note="", transcript=[("you", "hi")], reference=reference
    )


def _debrief(scores: dict[str, int]) -> Debrief:
    ev = [{"source": "transcript", "ref": 0, "quote": "hi"}]
    return Debrief.model_validate(
        {
            "summary": "s",
            "strengths": ["x"],
            "scores": [
                {"dimension": d, "score": v, "rationale": "r", "evidence": ev}
                for d, v in scores.items()
            ],
        }
    )


def test_agreement_counts_within_one_and_failed_runs_as_misses() -> None:
    ref = {"a": 3, "b": 3, "c": 1}
    scored = Outcome(_session(ref), _debrief({"a": 4, "b": 1, "c": 2}), None, 0.0)
    assert scored.diffs() == {"a": 1, "b": -2, "c": 1}
    failed = Outcome(_session(ref), None, "rate limited", 0.0)
    assert agreement([scored]) == (2, 3)
    assert agreement([scored, failed]) == (2, 6)
