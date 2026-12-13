"""Turns phase-controller events into what Kai should do, and answers the phase_done tool.

The controller (phase_controller.py) decides *when* phases change; this module decides what that
means for the conversation:
- every phase change appends a [Phase] message to Kai's history (never the system prompt);
- a change forced by time also makes Kai owe a short transition at the next pause (TurnPolicy);
- a nudge is only context: Kai steers on its next natural turn;
- the end of the session asks for a closing line, after which the job shuts down.

Pure logic with an injected clock: unit-tested without LiveKit.
"""

import logging
from dataclasses import dataclass
from typing import Literal

from interview_core.messages import PhaseUpdated
from interview_core.phases import PHASE_ORDER, Phase
from interview_core.problem import Level
from interview_core.prompts import PhasePrompts
from interview_core.records import SessionState

from interview_agent.phase_controller import PhaseController, PhaseEvent

log = logging.getLogger("interview_agent.phases")


@dataclass(frozen=True)
class Directive:
    context: str | None = None
    """A [Phase] message to append to Kai's history."""
    owe: str | None = None
    """Instructions for a reply Kai owes at the next pause."""
    finish: str | None = None
    """Instructions for Kai's closing line; the session ends after it is spoken."""
    end: bool = False
    """Kai already said goodbye (it ended wrap-up itself): end once it stops speaking."""


@dataclass(frozen=True)
class TimelineEntry:
    """One step of the phase timeline, for the debrief (records.PhaseRecord)."""

    phase: Phase
    event: Literal["start", "advance", "finish"]
    reason: Literal["start", "time", "signal", "deadline"]
    at: float
    """Monotonic seconds, like every clock passed in."""


class PhaseDirector:
    def __init__(self, level: Level, duration_min: float, start: float) -> None:
        self.controller = PhaseController(level, duration_min, start)
        self._prompts = PhasePrompts(level, duration_min)
        self._ended_by_signal = False
        self._timeline = [TimelineEntry(self.controller.phase, "start", "start", start)]

    @classmethod
    def resumed(
        cls, level: Level, duration_min: float, now: float, state: SessionState
    ) -> "PhaseDirector":
        """Pick up a dropped agent's session at its current phase. Nothing is re-logged: the
        timeline so far is already saved."""
        director = cls(level, duration_min, start=now - state.elapsed_ms / 1000)
        director._timeline = []
        entered = [p for p in state.phases if p.event != "finish"]
        if entered:
            current = entered[-1]
            director.controller = PhaseController.resumed(
                level,
                duration_min,
                now,
                elapsed_s=state.elapsed_ms / 1000,
                phase=current.phase,
                phase_elapsed_s=max(0, state.elapsed_ms - current.at_ms) / 1000,
            )
        return director

    def drain_timeline(self) -> list[TimelineEntry]:
        """Timeline entries since the last call (the recorder ships them to the API)."""
        entries, self._timeline = self._timeline, []
        return entries

    def _log(self, event: PhaseEvent, now: float) -> None:
        if event.kind != "nudge":
            self._timeline.append(TimelineEntry(event.phase, event.kind, event.reason, now))

    def status(self, now: float) -> PhaseUpdated:
        """What the browser shows: phase, step and the clock."""
        c = self.controller
        return PhaseUpdated(
            phase=c.phase,
            step=PHASE_ORDER.index(c.phase) + 1,
            steps=len(PHASE_ORDER),
            phase_remaining_s=round(c.phase_remaining_s(now), 1),
            session_remaining_s=round(c.remaining_s(now), 1),
            finished=c.finished,
        )

    def opening(self) -> str:
        """The [Phase] message Kai starts the interview with."""
        return self._prompts.enter(self.controller.phase)

    def phase_done(self, phase: Phase, now: float) -> str:
        """Result of Kai's phase_done tool call: what to do next, read by the model, not spoken."""
        current = self.controller.phase
        if phase is not current:
            return self._prompts.stale(phase, current)
        event = self.controller.signal_done(phase, now)
        if event is None:
            return self._prompts.not_yet(phase)
        log.info("phase %s -> %s (signal)", phase, event.phase)
        self._log(event, now)
        if event.kind == "finish":
            # The model speaks right after this tool result: let that reply be the goodbye.
            self._ended_by_signal = True
            return self._prompts.finish()
        return self._prompts.enter(event.phase)

    def tick(self, now: float) -> Directive | None:
        if self._ended_by_signal:
            self._ended_by_signal = False
            return Directive(end=True)
        before = self.controller.phase
        event = self.controller.tick(now)
        if event is None:
            return None
        log.info("phase event %s %s (%s)", event.kind, event.phase, event.reason)
        self._log(event, now)
        match event.kind:
            case "nudge":
                return Directive(context=self._prompts.nudge(event.phase))
            case "advance" if event.reason == "deadline":
                return Directive(context=self._prompts.deadline(), owe=self._prompts.transition())
            case "advance":
                return Directive(
                    context=self._prompts.time_up(before, event.phase),
                    owe=self._prompts.transition(),
                )
            case "finish":
                return Directive(finish=self._prompts.finish())
