import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from interview_core.content import load_content
from interview_core.debrief import Debrief
from interview_core.graph import DesignGraph
from interview_core.llm import CallSite, load_llm_config
from interview_core.records import (
    BoardRevision,
    PhaseRecord,
    RequirementRecord,
    TranscriptSegment,
)
from interview_core.scoring import (
    ScoringSession,
    check_debrief,
    render_scoring_input,
    render_scoring_prompt,
    score_session,
)
from openai import AsyncOpenAI

SITE = load_llm_config().call_sites[CallSite.SCORING]


@pytest.fixture
def session(repo_content_dir: Path) -> tuple[Any, ScoringSession]:
    bank = load_content(repo_content_dir)
    problem = bank.problems["news-feed"]  # medium: requirements revealed on ask
    graph1 = DesignGraph.model_validate(
        {"components": [{"id": "api", "kind": "service", "label": "Feed API"}]}
    )
    graph2 = DesignGraph.model_validate(
        {
            "components": [
                {"id": "api", "kind": "service", "label": "Feed API"},
                {"id": "c", "kind": "cache", "label": "Feed cache", "tags": ["Redis"]},
            ],
            "connections": [{"source": "api", "target": "c"}],
        }
    )
    s = ScoringSession(
        problem=problem,
        transcript=[
            TranscriptSegment(seq=0, speaker="kai", text="Let's design a feed.", created_ms=0),
            TranscriptSegment(
                seq=1,
                speaker="candidate",
                text="How many daily users, and what\u2019s the latency target?",
                created_ms=15_000,
            ),
            TranscriptSegment(
                seq=2, speaker="candidate", text="I'll cache feeds in Redis.", created_ms=200_000
            ),
        ],
        boards=[
            BoardRevision(rev=1, graph=graph1, created_ms=100_000),
            BoardRevision(rev=2, graph=graph1, created_ms=110_000),  # layout-only move
            BoardRevision(rev=3, graph=graph2, created_ms=190_000),
        ],
        phases=[
            PhaseRecord(seq=0, phase="intro", event="start", reason="start", at_ms=0),
            PhaseRecord(seq=1, phase="requirements", event="advance", reason="signal", at_ms=9_000),
        ],
        revealed=[RequirementRecord(number=2, text="Feed load p99 < 300 ms", revealed_ms=20_000)],
    )
    return bank.rubrics[problem.rubric], s


def _debrief(rubric: Any, evidence: dict[str, Any] | None = None) -> dict[str, Any]:
    e = evidence or {"source": "transcript", "ref": 1, "quote": "what's the latency target"}
    return {
        "summary": "Solid scoping, thin on scale.",
        "strengths": ["Asked for the latency target early"],
        "gaps": ["Never estimated the fan-out"],
        "scores": [
            {"dimension": d.id, "score": 3, "rationale": "Met the bar.", "evidence": [e]}
            for d in rubric.dimensions
        ],
    }


def test_input_numbers_lines_and_skips_layout_only_revisions(session: Any) -> None:
    _, s = session
    text = render_scoring_input(s)
    assert "T1 [00:15] Candidate: How many daily users" in text
    assert "B1 [01:40]: first version" in text
    assert "B2" not in text.split("Final board")[0]  # moved boxes only: says nothing
    assert "B3 [03:10]:" in text and "Final board (B3)" in text
    assert "00:09 requirements (Kai judged the previous phase done)" in text
    assert "2. Feed load p99 < 300 ms - revealed at 00:20" in text
    assert "1. 300M DAU" in text and "never came up" in text


def test_prompt_has_the_level_anchors_and_every_dimension(session: Any) -> None:
    rubric, s = session
    prompt = render_scoring_prompt(s.problem, rubric)
    assert "medium-level" in prompt and "$" not in prompt.replace("$level", "")
    for d in rubric.dimensions:
        assert f"## {d.id}:" in prompt and d.anchors[s.problem.level][3] in prompt


def test_a_well_grounded_debrief_passes(session: Any) -> None:
    rubric, s = session
    debrief = Debrief.model_validate(_debrief(rubric))
    check_debrief(debrief, rubric, s)
    assert debrief.overall == 3.0


@pytest.mark.parametrize(
    ("evidence", "problem"),
    [
        ({"source": "transcript", "ref": 9, "quote": "x"}, "no transcript line T9"),
        ({"source": "board", "ref": 7, "quote": "a cache"}, "no board revision B7"),
        ({"source": "transcript", "ref": 2, "quote": "I'll use Memcached"}, "is not in T2"),
    ],
)
def test_invented_evidence_is_rejected(
    session: Any, evidence: dict[str, Any], problem: str
) -> None:
    rubric, s = session
    with pytest.raises(ValueError, match=problem):
        check_debrief(Debrief.model_validate(_debrief(rubric, evidence)), rubric, s)


def test_quotes_tolerate_case_punctuation_and_ellipses(session: Any) -> None:
    rubric, s = session
    e = {"source": "transcript", "ref": 1, "quote": "How many daily users ... latency TARGET"}
    check_debrief(Debrief.model_validate(_debrief(rubric, e)), rubric, s)


def test_every_dimension_exactly_once(session: Any) -> None:
    rubric, s = session
    data = _debrief(rubric)
    _, *rest = data["scores"]  # drop "requirements", repeat one, add an unknown one
    data["scores"] = [*rest, rest[0], {**rest[0], "dimension": "x"}]
    with pytest.raises(ValueError) as exc:
        check_debrief(Debrief.model_validate(data), rubric, s)
    assert "missing dimensions ['requirements']" in str(exc.value)
    assert "unknown dimensions ['x']" in str(exc.value) and "more than once" in str(exc.value)


def test_score_session_retries_once_with_the_problems(session: Any) -> None:
    rubric, s = session
    bad = _debrief(rubric, {"source": "transcript", "ref": 9, "quote": "made up"})
    replies = [json.dumps(bad), json.dumps(_debrief(rubric))]
    requests: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        requests.append(json.loads(req.content))
        n = len(requests)
        return httpx.Response(
            200,
            json={
                "id": f"c{n}",
                "object": "chat.completion",
                "created": 0,
                "model": SITE.model,
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": replies[n - 1]},
                    }
                ],
                "usage": {"prompt_tokens": 4000, "completion_tokens": 900, "total_tokens": 4900},
            },
        )

    async def go() -> Any:
        http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        async with AsyncOpenAI(base_url="http://llm.test/v1", api_key="k", http_client=http) as c:
            return await score_session([(c, SITE)], rubric, s)

    result = asyncio.run(go())
    assert result.value is not None and result.error is None
    assert len(result.calls) == 2 and all(c.call_site == CallSite.SCORING for c in result.calls)
    assert requests[0]["reasoning_effort"] == "high"
    assert "no transcript line T9" in requests[1]["messages"][-1]["content"]
