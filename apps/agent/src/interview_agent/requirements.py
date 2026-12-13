"""Which hidden requirements the candidate has been told, for the Requirements tab.

Kai calls the requirement_revealed tool with the number of a hidden requirement (as numbered in its
prompt) when it tells the candidate. At "upfront" levels everything is shown from the start.
Pure state, unit-tested without LiveKit.
"""

from collections.abc import Callable

from interview_core.levels import RevealMode
from interview_core.messages import RequirementsUpdated
from interview_core.records import RequirementRecord


class RevealedRequirements:
    def __init__(self, hidden: list[str], mode: RevealMode, start: float) -> None:
        self._hidden = hidden
        self._revealed: list[int] = list(range(len(hidden))) if mode == "upfront" else []
        self._new: list[tuple[int, float]] = [(i, start) for i in self._revealed]

    def restore(self, numbers: list[int]) -> None:
        """A replacement agent: these were already told (and recorded) by the agent before it.
        Requirements shown up front but never recorded (it dropped first) are still recorded."""
        told = {n - 1 for n in numbers if 1 <= n <= len(self._hidden)}
        self._revealed = sorted(told | set(self._revealed))
        self._new = [(i, at) for i, at in self._new if i not in told]

    @property
    def count(self) -> int:
        return len(self._revealed)

    def reveal(self, number: int, now: float) -> str:
        """Tool result for requirement_revealed (read by the model, never spoken)."""
        if not 1 <= number <= len(self._hidden):
            return f"There is no hidden requirement {number}; nothing was recorded."
        if number - 1 not in self._revealed:
            self._revealed.append(number - 1)
            self._new.append((number - 1, now))
        return "Recorded. Now tell the candidate, in your own words."

    def drain_new(self, to_ms: Callable[[float], int]) -> list[RequirementRecord]:
        """Reveals since the last call, as records; `to_ms` maps monotonic seconds to session ms."""
        new, self._new = self._new, []
        return [
            RequirementRecord(number=i + 1, text=self._hidden[i], revealed_ms=to_ms(at))
            for i, at in new
        ]

    def status(self) -> RequirementsUpdated:
        return RequirementsUpdated(revealed=[self._hidden[i] for i in self._revealed])
