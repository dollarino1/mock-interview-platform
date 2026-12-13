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
