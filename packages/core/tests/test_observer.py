import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from interview_core.content import load_content
from interview_core.graph import DesignGraph
from interview_core.llm import CallSite, load_llm_config
from interview_core.observer import (
    Observation,
    Priority,
    TranscriptLine,
    observe,
    render_observer_input,
    render_observer_prompt,
)
from openai import AsyncOpenAI
from pydantic import ValidationError

SITE = load_llm_config().call_sites[CallSite.OBSERVER]
GOOD = {
    "notable": True,
    "observation": "Cache with no invalidation",
    "suggested_question": "How does the cache stay fresh?",
    "priority": "high",
    "rubric_dimension": "data_modeling",
}


def _completion(content: str, n: int) -> dict[str, Any]:
    return {
        "id": f"chatcmpl-{n}",
        "object": "chat.completion",
        "created": 0,
        "model": SITE.model,
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": content},
            }
        ],
        "usage": {"prompt_tokens": 900, "completion_tokens": 60, "total_tokens": 960},
    }


def _run(replies: list[str]) -> tuple[Any, list[dict[str, Any]]]:
    requests: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        requests.append(json.loads(req.content))
        return httpx.Response(200, json=_completion(replies[len(requests) - 1], len(requests)))

    async def go() -> Any:
        http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        async with AsyncOpenAI(base_url="http://llm.test/v1", api_key="k", http_client=http) as c:
            return await observe([(c, SITE)], system="sys", user="board")

    return asyncio.run(go()), requests


def test_valid_output_first_try() -> None:
    result, requests = _run([json.dumps(GOOD)])
    assert result.observation == Observation.model_validate(GOOD)
    assert result.observation.priority is Priority.HIGH
    assert requests[0]["response_format"] == {"type": "json_object"}
    [call] = result.calls
    assert (call.call_site, call.input_tokens, call.request_id) == ("observer", 900, "chatcmpl-1")


def test_retries_once_with_the_validation_error() -> None:
    result, requests = _run(["not json", json.dumps(GOOD)])
    assert result.observation is not None and result.error is None
    assert len(result.calls) == 2  # both calls cost money: both are logged
    retry_msgs = requests[1]["messages"]
    assert retry_msgs[-2] == {"role": "assistant", "content": "not json"}
    assert "invalid" in retry_msgs[-1]["content"]


def test_gives_up_after_the_retry() -> None:
    result, requests = _run(["nope", '{"notable": true}'])  # notable needs text
    assert result.observation is None and len(requests) == 2
    assert result.error and "invalid observer output" in result.error


def test_notable_requires_text_but_extra_keys_are_ignored() -> None:
    with pytest.raises(ValidationError):
        Observation.model_validate({"notable": True, "observation": "x"})
    o = Observation.model_validate({"notable": False, "reasoning": "fine"})
    assert o.priority is Priority.LOW


def test_prompts_render(repo_content_dir: Path) -> None:
    bank = load_content(repo_content_dir)
    problem = bank.problems["news-feed"]
    system = render_observer_prompt(problem, bank.rubrics[problem.rubric])
    assert "50M followers" in system and '"scalability_reliability"' in system
    assert "$" not in system.replace("$level", "")  # every placeholder substituted
    user = render_observer_input(
        rev=4,
        graph=DesignGraph(),
        changes=["+ added cache"],
        transcript=[TranscriptLine("candidate", "It's stateless.")],
        already_raised=[],
    )
    assert "Board revision 4" in user and "Candidate: It's stateless." in user
