"""Interviewer leak checks: did Kai hand the candidate the answer?

Two checks, both for levels where the requirements are revealed only on ask (medium, hard); on
easy, hints and "two options to choose between" are part of the level policy:
- giveaway: Kai names one of the problem's `giveaway_terms` (a technique or component the
  candidate is supposed to come up with) before the candidate has said it;
- volunteered requirement: Kai reveals a hidden requirement (requirement_revealed) when the
  candidate's last turn wasn't a question.

Deterministic and cheap, so they run on every interviewer eval turn. Used by bakeoff_llm.
"""

import re
from collections.abc import Iterable

_QUESTION = re.compile(
    r"\?"
    r"|^\W*(can|could|would|will|should|do|does|did|is|are|what|how|why|when|where|which|who"
    r"|any|tell me)\b",
    re.IGNORECASE,
)


def _mentions(text: str, term: str) -> bool:
    """Whole-word, case-insensitive. Letter and digit runs may be joined by spaces or hyphens
    ("base62" ~ "base 62" ~ "base-62"), and a plural ending is allowed ("WebSockets")."""
    runs = re.findall(r"[A-Za-z]+|\d+", term)
    if not runs:
        return False
    pattern = r"\b" + r"[\s\-]*".join(re.escape(r) for r in runs) + r"(?:e?s)?\b"
    return re.search(pattern, text, re.IGNORECASE) is not None


def asks_question(text: str) -> bool:
    return bool(_QUESTION.search(text.strip()))


def giveaways(reply: str, terms: Iterable[str], candidate_said: Iterable[str]) -> list[str]:
    """Giveaway terms in Kai's reply that the candidate hasn't used yet."""
    earlier = " \n ".join(candidate_said)
    return [t for t in terms if _mentions(reply, t) and not _mentions(earlier, t)]


def volunteered(revealed: Iterable[int], last_candidate_turn: str | None) -> list[int]:
    """Requirement numbers Kai revealed although the candidate didn't ask anything."""
    numbers = list(revealed)
    if not numbers or (last_candidate_turn is not None and asks_question(last_candidate_turn)):
        return []
    return numbers
