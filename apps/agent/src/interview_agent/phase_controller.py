"""Phase controller: a deterministic state machine that moves the interview through its phases.

Kai (the LLM) may *signal* that a phase is done; the controller decides, also using time, so a
chatty model can't skip the deep dive and a slow one can't overrun the session
(docs/INTERVIEWER.md).

Rules, per phase, with budgets from interview_core.phases:
- at NUDGE_AT of the budget: one "nudge" event (Kai starts steering towards the next phase);
- at FORCE_AT of the budget: "advance" (Kai moves on explicitly: "let's park that and look at...");
- a "done" signal advances only after MIN_BEFORE_SIGNAL of the budget (any time for optional and
  intro phases);
- the deep dive has no forced end of its own: it absorbs time saved or lost earlier and ends at
  the wrap-up deadline;
- at the wrap-up deadline (duration minus the wrap-up budget) any phase jumps to wrap-up;
- leaving wrap-up (by time or signal) or reaching the end of the session is a "finish" event: the
  interview may end a little early when the candidate was quick, like a real one.

Pure logic with an injected clock (seconds, monotonic): unit-tested without LiveKit.
"""

from dataclasses import dataclass
from typing import Literal

from interview_core.phases import PHASE_ORDER, Phase, phase_budgets
from interview_core.problem import Level

NUDGE_AT = 0.8
FORCE_AT = 1.2
MIN_BEFORE_SIGNAL = 0.3


@dataclass(frozen=True)
class PhaseEvent:
    kind: Literal["nudge", "advance", "finish"]
    phase: Phase
    """For "nudge": the phase being nudged. For "advance"/"finish": the phase now current."""
    reason: Literal["time", "signal", "deadline"]


class PhaseController:
    def __init__(self, level: Level, duration_min: float, start: float) -> None:
        self._budgets = phase_budgets(level, duration_min)
        self._start = start
        self._end = start + duration_min * 60
        self._wrap_deadline = self._end - self._budgets[Phase.WRAP_UP].minutes * 60
        self._index = 0
        self._phase_start = start
        self._nudged = False
        self._finished = False

    @classmethod
    def resumed(
        cls,
        level: Level,
        duration_min: float,
        now: float,
        *,
        elapsed_s: float,
        phase: Phase,
        phase_elapsed_s: float,
    ) -> "PhaseController":
        """Continue a session a dropped agent started: same deadlines, same phase and phase age."""
        c = cls(level, duration_min, start=now - elapsed_s)
        c._index = PHASE_ORDER.index(phase)
        c._phase_start = now - phase_elapsed_s
        return c

    @property
    def phase(self) -> Phase:
        return PHASE_ORDER[self._index]

    @property
    def finished(self) -> bool:
        return self._finished

    def remaining_s(self, now: float) -> float:
        return max(0.0, self._end - now)

    def phase_elapsed_s(self, now: float) -> float:
        return now - self._phase_start

    def phase_remaining_s(self, now: float) -> float:
        """Soft budget left in the current phase (0 once it runs over)."""
        return max(0.0, self._budget_s() - self.phase_elapsed_s(now))

    def _budget_s(self) -> float:
        """This phase's budget. The deep dive gets whatever is left before the wrap-up deadline."""
        if self.phase is Phase.DEEP_DIVE:
            return max(0.0, self._wrap_deadline - self._phase_start)
        return self._budgets[self.phase].minutes * 60

    def _enter(self, index: int, now: float) -> None:
        self._index = index
        self._phase_start = now
        self._nudged = False

    def tick(self, now: float) -> PhaseEvent | None:
        """Call regularly (every second or so). Returns at most one event per call."""
        if self._finished:
            return None
        if now >= self._end:
            self._finished = True
            return PhaseEvent("finish", self.phase, "deadline")
        if now >= self._wrap_deadline and self.phase is not Phase.WRAP_UP:
            self._enter(PHASE_ORDER.index(Phase.WRAP_UP), now)
            return PhaseEvent("advance", Phase.WRAP_UP, "deadline")

        elapsed, budget = self.phase_elapsed_s(now), self._budget_s()
        if self.phase is not Phase.DEEP_DIVE and elapsed >= FORCE_AT * budget:
            return self._next(now, "time")
        if not self._nudged and elapsed >= NUDGE_AT * budget:
            self._nudged = True
            return PhaseEvent("nudge", self.phase, "time")
        return None

    def signal_done(self, phase: Phase, now: float) -> PhaseEvent | None:
        """Kai reports `phase` is complete. Ignored if stale (not the current phase) or early."""
        if self._finished or phase is not self.phase:
            return None
        early_ok = self.phase is Phase.INTRO or self._budgets[self.phase].optional
        if not early_ok and self.phase_elapsed_s(now) < MIN_BEFORE_SIGNAL * self._budget_s():
            return None
        return self._next(now, "signal")

    def _next(self, now: float, reason: Literal["time", "signal"]) -> PhaseEvent:
        """Leave the current phase. After wrap-up the interview is over (it may end early)."""
        if self.phase is Phase.WRAP_UP:
            self._finished = True
            return PhaseEvent("finish", Phase.WRAP_UP, reason)
        self._enter(self._index + 1, now)
        return PhaseEvent("advance", self.phase, reason)
