"""Which hidden requirements the candidate has been told, for the Requirements tab.

Kai calls the requirement_revealed tool with the number of a hidden requirement (as numbered in its
prompt) when it tells the candidate. At "upfront" levels everything is shown from the start.
Pure state, unit-tested without LiveKit.
"""

from interview_core.levels import RevealMode
from interview_core.messages import RequirementsUpdated


class RevealedRequirements:
    def __init__(self, hidden: list[str], mode: RevealMode) -> None:
        self._hidden = hidden
        self._revealed: list[int] = list(range(len(hidden))) if mode == "upfront" else []

    @property
    def count(self) -> int:
        return len(self._revealed)

    def reveal(self, number: int) -> str:
        """Tool result for requirement_revealed (read by the model, never spoken)."""
        if not 1 <= number <= len(self._hidden):
            return f"There is no hidden requirement {number}; nothing was recorded."
        if number - 1 not in self._revealed:
            self._revealed.append(number - 1)
        return "Recorded. Now tell the candidate, in your own words."

    def status(self) -> RequirementsUpdated:
        return RequirementsUpdated(revealed=[self._hidden[i] for i in self._revealed])
