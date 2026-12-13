"""Board state on the agent side: latest revision, and what each consumer has already seen.

Two consumers read the board at their own pace, so each keeps its own "last seen" graph:
- the interviewer gets a `[Board]` message before its next reply (delta, or the whole board
  on the first look and every few updates to correct drift);
- the observer runs once per settled change (see observer_runner.py).
Pure state, no I/O: unit-tested without LiveKit.
"""

from dataclasses import dataclass

from interview_core.board_diff import describe_diff, describe_graph, diff_graphs
from interview_core.graph import DesignGraph
from interview_core.messages import BoardUpdated

FULL_BOARD_EVERY = 5
"""Send the whole board (not a delta) to the interviewer every N board messages."""


@dataclass(frozen=True)
class BoardChange:
    rev: int
    graph: DesignGraph
    changes: list[str]
    """Human-readable delta since the consumer's last look; empty on a first look."""
    first_look: bool


class BoardTracker:
    def __init__(self) -> None:
        self.latest: BoardUpdated | None = None
        self._interviewer_seen: DesignGraph | None = None
        self._interviewer_updates = 0
        self._observer_seen: DesignGraph | None = None

    def accept(self, msg: BoardUpdated) -> bool:
        """Keep `msg` if it is newer than what we have. Data streams can reorder on reconnect."""
        if self.latest is not None and msg.rev <= self.latest.rev:
            return False
        self.latest = msg
        return True

    def _change(self, seen: DesignGraph | None) -> BoardChange | None:
        if self.latest is None:
            return None
        graph = self.latest.graph
        if seen is None:
            if not graph.components and not graph.notes:
                return None  # nothing drawn yet: nothing worth saying
            return BoardChange(self.latest.rev, graph, [], first_look=True)
        diff = diff_graphs(seen, graph)
        if diff.is_empty:
            return None  # moves only, or no change
        return BoardChange(self.latest.rev, graph, describe_diff(diff, seen, graph), False)

    def for_interviewer(self) -> str | None:
        """The `[Board]` context message for the next reply, or None if nothing changed."""
        change = self._change(self._interviewer_seen)
        if change is None:
            return None
        self._interviewer_seen = change.graph
        self._interviewer_updates += 1
        header = f"[Board] Automatic whiteboard update (revision {change.rev}); not speech."
        if change.first_look or self._interviewer_updates % FULL_BOARD_EVERY == 0:
            changes = "" if change.first_look else "\nChanges:\n" + "\n".join(change.changes)
            return f"{header}{changes}\nWhole board:\n{describe_graph(change.graph)}"
        return f"{header}\nChanges:\n" + "\n".join(change.changes)

    def for_observer(self) -> BoardChange | None:
        """The change the observer hasn't looked at yet. Marks it seen."""
        change = self._change(self._observer_seen)
        if change is not None:
            self._observer_seen = change.graph
        return change
