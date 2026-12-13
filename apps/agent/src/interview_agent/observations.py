"""Observation queue and the turn policy that decides when Kai may use an observation.

Rules (docs/INTERVIEWER.md, "Observing the board"):
- Observations are never spoken directly. Medium/high ones are offered to Kai as a private note
  before its next reply; Kai decides whether it fits.
- A high-priority one may be raised proactively after the candidate has been quiet for a
  level-dependent time and has not touched the board for BOARD_IDLE_S, never while anyone is
  speaking, at most once per PROACTIVE_GAP_S, and only if the board hasn't changed since the
  observation was made.
- A newer observation replaces older pending ones, and pending ones expire: the board has
  probably moved on.

Drawing mode: while the candidate is drawing (board edited in the last DRAWING_S), Kai doesn't
answer thinking-aloud ("probably a client here", "right, and..."); it only answers when addressed
(`addressed_to_kai`). What was said is kept, and once the candidate stops talking and drawing, Kai
catches up with one reply (an "owed" reply, like a transition forced by the phase timer). A real
interviewer lets the candidate draw.

Pure logic with an injected clock (seconds, monotonic): unit-tested without LiveKit.
"""

import re
import uuid
from dataclasses import dataclass, field

from interview_core.levels import level_policy
from interview_core.observer import Observation, Priority
from interview_core.problem import Level

PROACTIVE_GAP_S = 120.0
BOARD_IDLE_S = 20.0
"""Speaking up unprompted also needs the board untouched this long: a candidate who is drawing
is working, not stuck, even though they are silent."""
DRAWING_S = 10.0
"""The candidate counts as drawing while the board changed within this many seconds."""
EXPIRE_S = 120.0

_ADDRESSED = re.compile(
    r"\?"
    r"|\bkai\b"
    r"|^\W*(can|could|would|will|should|shall|do|does|did|is|are|am|what|how|why|when|where"
    r"|which|who)\b"
    r"|\b(that's it|that is it|i'm done|i am done|i'm finished|what do you think"
    r"|does that make sense|any questions)\b",
    re.IGNORECASE,
)


def addressed_to_kai(text: str) -> bool:
    """A question, Kai's name, or a hand-back ("that's it"): Kai should answer even mid-drawing."""
    return bool(_ADDRESSED.search(text))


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

    def take(
        self, now: float, *, min_priority: Priority = Priority.MEDIUM, rev: int | None = None
    ) -> Queued | None:
        """Hand the pending observation to Kai. With `rev`, only if it was made from that board
        revision: the board has changed since otherwise, and the issue may already be fixed."""
        item = self.peek(now)
        if item is None or _rank(item.observation.priority) < _rank(min_priority):
            return None
        if rev is not None and item.rev != rev:
            return None
        self._pending = None
        self.raised.append(item.observation.observation)
        return item


def _rank(p: Priority) -> int:
    return {Priority.LOW: 0, Priority.MEDIUM: 1, Priority.HIGH: 2}[p]


class TurnPolicy:
    """Tracks who is talking, and when the conversation last went quiet."""

    def __init__(self, level: Level) -> None:
        policy = level_policy(level)  # prompts/levels.yaml
        self.silence_s = policy.proactive_silence_s
        self.hint_after_s = policy.hint_after_s
        self._user_speaking = False
        self._agent_busy = True  # Kai opens the interview; nothing proactive before that
        self._quiet_since: float | None = None
        self._last_proactive = float("-inf")
        self._last_board_change = float("-inf")
        self._owed: list[str] = []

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

    def board_changed(self, now: float) -> None:
        """Any board edit, including moves: the candidate is busy drawing."""
        self._last_board_change = now

    def drawing(self, now: float) -> bool:
        return now - self._last_board_change < DRAWING_S

    def owe(self, instructions: str) -> None:
        """Kai owes the candidate a reply at the next pause: a catch-up after staying quiet during
        drawing, or a transition forced by the phase timer. Duplicates collapse into one."""
        if instructions not in self._owed:
            self._owed.append(instructions)

    def quiet_for(self, now: float) -> float:
        """Seconds since anyone last spoke (0 while the candidate talks or Kai has the floor)."""
        return 0.0 if self._quiet_since is None else now - self._quiet_since

    def owed_due(self, now: float) -> bool:
        return bool(self._owed) and self.quiet_for(now) >= self.silence_s and not self.drawing(now)

    def take_owed(self) -> str:
        """Instructions for the one reply that settles everything owed."""
        owed, self._owed = self._owed, []
        return "\n".join(owed)

    def stuck(self, now: float) -> bool:
        """Silent and not drawing for the level's hint time (never at levels without hints)."""
        return (
            self.hint_after_s is not None
            and self.quiet_for(now) >= self.hint_after_s
            and now - self._last_board_change >= self.hint_after_s
        )

    def proactive_due(self, now: float) -> bool:
        return (
            self.quiet_for(now) >= self.silence_s  # silence_s > 0, so this also means "quiet"
            and now - self._last_board_change >= BOARD_IDLE_S
            and now - self._last_proactive >= PROACTIVE_GAP_S
        )

    def replied(self) -> None:
        """Kai answered the candidate: the reply sees the same history ([Phase] messages, held
        turns), so nothing is owed any more."""
        self._owed.clear()

    def spoke_proactively(self, now: float) -> None:
        """Kai took the floor unprompted (an owed reply counts too): space the next one out."""
        self._last_proactive = now
