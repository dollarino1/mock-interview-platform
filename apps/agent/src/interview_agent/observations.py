"""Observation queue and the turn policy that decides when Kai may use an observation.

Rules (docs/INTERVIEWER.md, "Observing the board"):
- Observations are never spoken directly. Medium/high ones are offered to Kai as a private note
  before its next reply; Kai decides whether it fits.
- A high-priority one may be raised proactively after the candidate has been quiet for a
  level-dependent time, never while anyone is speaking, and at most once per PROACTIVE_GAP_S.
- A newer observation replaces older pending ones, and pending ones expire: the board has
  probably moved on.
Pure logic with an injected clock (seconds, monotonic): unit-tested without LiveKit.
"""

import uuid
from dataclasses import dataclass, field

from interview_core.observer import Observation, Priority
from interview_core.problem import Level

PROACTIVE_SILENCE_S: dict[Level, float] = {Level.EASY: 8.0, Level.MEDIUM: 6.0, Level.HARD: 5.0}
PROACTIVE_GAP_S = 60.0
EXPIRE_S = 120.0


@dataclass(frozen=True)
class Queued:
    rev: int
    observation: Observation
    queued_at: float
    id: uuid.UUID = field(default_factory=uuid.uuid4)


class ObservationQueue:
    def __init__(self) -> None:
        self._pending: Queued | None = None
        self.raised: list[str] = []
        """Observations already handed to Kai; the observer is told not to repeat them."""

    def push(self, item: Queued) -> bool:
        """Queue a notable observation. Returns False if it's too minor to ever bring up."""
        if not item.observation.notable or item.observation.priority == Priority.LOW:
            return False
        self._pending = item  # newest wins: it was made from the latest board
        return True

    def peek(self, now: float) -> Queued | None:
        if self._pending and now - self._pending.queued_at > EXPIRE_S:
            self._pending = None
        return self._pending

    def take(self, now: float, *, min_priority: Priority = Priority.MEDIUM) -> Queued | None:
        item = self.peek(now)
        if item is None or _rank(item.observation.priority) < _rank(min_priority):
            return None
        self._pending = None
        self.raised.append(item.observation.observation)
        return item


def _rank(p: Priority) -> int:
    return {Priority.LOW: 0, Priority.MEDIUM: 1, Priority.HIGH: 2}[p]


class TurnPolicy:
    """Tracks who is talking, and when the conversation last went quiet."""

    def __init__(self, level: Level) -> None:
        self.silence_s = PROACTIVE_SILENCE_S[level]
        self._user_speaking = False
        self._agent_busy = True  # Kai opens the interview; nothing proactive before that
        self._quiet_since: float | None = None
        self._last_proactive = float("-inf")

    def _update(self, now: float) -> None:
        busy = self._user_speaking or self._agent_busy
        if busy:
            self._quiet_since = None
        elif self._quiet_since is None:
            self._quiet_since = now

    def user_state(self, state: str, now: float) -> None:
        self._user_speaking = state == "speaking"
        self._update(now)

    def agent_state(self, state: str, now: float) -> None:
        # "thinking"/"speaking" = Kai has the floor; "initializing" = not started yet.
        self._agent_busy = state not in ("listening", "idle")
        self._update(now)

    def proactive_due(self, now: float) -> bool:
        return (
            self._quiet_since is not None
            and now - self._quiet_since >= self.silence_s
            and now - self._last_proactive >= PROACTIVE_GAP_S
        )

    def spoke_proactively(self, now: float) -> None:
        self._last_proactive = now
