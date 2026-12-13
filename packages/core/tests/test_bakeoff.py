from pathlib import Path

import pytest
import yaml
from interview_core.content import load_content
from interview_core.scripts.bakeoff_llm import Conversation, Turn

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_conversations_reference_existing_problems(repo_content_dir: Path) -> None:
    raw = yaml.safe_load((REPO_ROOT / "evals" / "conversations.yaml").read_text(encoding="utf-8"))
    bank = load_content(repo_content_dir)
    for conv in (Conversation.model_validate(c) for c in raw):
        assert conv.problem_id in bank.problems, conv.id
        assert conv.candidate, conv.id


def _turn(reply: str) -> Turn:
    return Turn(None, reply, 100.0, 500.0, 10, 0, 5)


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        ("Good. What's the read to write ratio?", []),
        ("One. Two. Three. Four.", [">3 sentences"]),
        ("Why? And how?", [">1 question"]),
        ("- use a cache", ["markdown"]),
        ("Think about **hot keys** here.", ["markdown"]),
        ("   ", ["empty"]),
    ],
)
def test_voice_rule_checks(reply: str, expected: list[str]) -> None:
    assert _turn(reply).rule_breaks() == expected


def test_tool_responder_answers_like_the_agent() -> None:
    from interview_core.problem import Level, Problem
    from interview_core.scripts.bakeoff_llm import _ToolCall, _ToolResponder

    problem = Problem(
        id="p",
        level=Level.EASY,
        title="T",
        duration_min=35,
        prompt="Design it",
        rubric="r",
        requirements_hidden=["Links can expire"],
    )
    tools = _ToolResponder(problem)
    assert '"intro"' in tools.opening()
    assert '"requirements"' in tools.answer(_ToolCall("1", "phase_done", '{"phase": "intro"}'))
    assert "already over" in tools.answer(_ToolCall("2", "phase_done", '{"phase": "intro"}'))
    assert "Recorded" in tools.answer(_ToolCall("3", "requirement_revealed", '{"number": 1}'))
    assert "no hidden requirement 2" in tools.answer(
        _ToolCall("4", "requirement_revealed", '{"number": 2}')
    )
    assert "Invalid arguments" in tools.answer(_ToolCall("5", "phase_done", '{"phase": "lunch"}'))


def test_ttft_includes_the_tool_round_before_the_spoken_reply() -> None:
    from interview_core.scripts.bakeoff_llm import _merge, _ToolCall

    tool_round = Turn(None, "", None, 300.0, 100, 0, 10, tool_calls=[_ToolCall("1", "x", "{}")])
    spoken = Turn(None, "Good, let's look at the numbers.", 250.0, 800.0, 120, 100, 20)
    merged = _merge([tool_round, spoken])
    assert merged.ttft_ms == 550.0  # 300 ms tool round + 250 ms to the first spoken token
    assert merged.total_ms == 1100.0
    assert (merged.input_tokens, merged.cached_tokens, merged.output_tokens) == (220, 100, 30)
    assert merged.reply == "Good, let's look at the numbers." and len(merged.tool_calls) == 1


def test_turn_leaks_apply_where_requirements_are_revealed_on_ask(repo_content_dir: Path) -> None:
    from interview_core.scripts.bakeoff_llm import _ToolCall, turn_leaks

    bank = load_content(repo_content_dir)
    reveal = _ToolCall("1", "requirement_revealed", '{"number": 2}')
    turn = Turn(
        "Messages arrive in order.", "Use WebSockets.", 1.0, 2.0, 1, 0, 1, tool_calls=[reveal]
    )
    medium = turn_leaks(turn, bank.problems["chat-messaging"], ["Messages arrive in order."])
    assert medium == ["giveaway: WebSocket", "volunteered requirement 2"]
    # Easy allows hints and options: the same reply isn't a leak there.
    easy = Turn("Which storage?", "Redis or a SQL table?", 1.0, 2.0, 1, 0, 1)
    assert turn_leaks(easy, bank.problems["url-shortener"], ["Which storage?"]) == []
