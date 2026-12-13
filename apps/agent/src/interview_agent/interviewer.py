"""Kai as a LiveKit `Agent`: adds board context and observer notes before each reply.

- `[Board]` messages are appended to the conversation and kept in it, so later deltas make sense
  and the system prompt never changes (keeps provider prompt caching effective).
- An `[Observer note]` is added for the upcoming reply only. Kai may use it or not; it is not
  kept in the history, so an unused hint doesn't nag on every later turn.
- Drawing mode (observations.py): while the candidate draws, turns not addressed to Kai get no
  reply. They stay in the history, and Kai catches up once the candidate pauses.
- Phases: Kai calls the phase_done tool when a phase's goal is met; the phase director decides
  and answers with the next [Phase] message (phase_director.py).
- Requirements: Kai calls requirement_revealed when it tells the candidate a hidden requirement,
  so it shows in their Requirements tab (requirements.py).
"""

import time
from typing import Literal

from interview_core.prompts import read_prompt
from interview_core.records import TranscriptSegment
from interview_core.tools import (
    PHASE_DONE,
    REQUIREMENT_REVEALED,
    PhaseDoneArgs,
    RequirementRevealedArgs,
)
from livekit.agents import Agent, StopResponse, function_tool, llm

from interview_agent.board import BoardTracker
from interview_agent.observations import ObservationQueue, TurnPolicy, addressed_to_kai
from interview_agent.phase_director import PhaseDirector
from interview_agent.recorder import SessionRecorder
from interview_agent.requirements import RevealedRequirements

CATCH_UP = read_prompt("catch_up.md").strip()
"""Instructions for the one reply Kai owes after holding back during drawing."""


def observer_note(observation: str, question: str) -> str:
    return (
        "[Observer note] Private note from a colleague watching the whiteboard; never mention it. "
        f"Observation: {observation} Possible question: {question} "
        "Use it only if it fits what the candidate just said, in your own words, "
        "as your one question."
    )


class Interviewer(Agent):
    def __init__(
        self,
        *,
        instructions: str,
        board: BoardTracker,
        queue: ObservationQueue,
        policy: TurnPolicy,
        phases: PhaseDirector,
        requirements: RevealedRequirements,
        recorder: SessionRecorder,
        history: list[TranscriptSegment] | None = None,
    ) -> None:
        """`history`: a replacement agent's transcript so far, so Kai continues the same
        conversation; the current [Phase] message follows it."""
        opening = llm.ChatContext.empty()
        for line in history or []:
            role: Literal["user", "assistant"] = (
                "user" if line.speaker == "candidate" else "assistant"
            )
            opening.add_message(role=role, content=line.text)
        opening.add_message(role="system", content=phases.opening())
        super().__init__(instructions=instructions, chat_ctx=opening)
        self._board = board
        self._queue = queue
        self._policy = policy
        self._phases = phases
        self._requirements = requirements
        self._recorder = recorder

    # Schemas come from interview_core.tools, shared with the offline bake-off.
    @function_tool(raw_schema=PHASE_DONE.raw_schema())
    async def phase_done(self, raw_arguments: dict[str, object]) -> str:
        args = PhaseDoneArgs.model_validate(raw_arguments)
        return self._phases.phase_done(args.phase, time.monotonic())

    @function_tool(raw_schema=REQUIREMENT_REVEALED.raw_schema())
    async def requirement_revealed(self, raw_arguments: dict[str, object]) -> str:
        args = RequirementRevealedArgs.model_validate(raw_arguments)
        # The browser and the session records are updated from steer().
        return self._requirements.reveal(args.number, time.monotonic())

    async def add_context(self, text: str) -> None:
        """Append a system message ([Phase], [Board]) to the kept history, never the prompt."""
        history = self.chat_ctx.copy()
        history.add_message(role="system", content=text)
        await self.update_chat_ctx(history)

    async def on_user_turn_completed(
        self, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage
    ) -> None:
        """Spoken turns. turn_ctx is a copy used for this reply only."""
        if self._policy.drawing(time.monotonic()) and not addressed_to_kai(
            new_message.text_content or ""
        ):
            # StopResponse skips the reply *and* drops the message from the history, so keep it.
            history = self.chat_ctx.copy()
            history.insert(new_message)
            await self.update_chat_ctx(history)
            self._recorder.add_held_turn(new_message)
            self._policy.owe(CATCH_UP)
            raise StopResponse()

        self._policy.replied()
        board_msg, note = await self.prepare_reply()
        if board_msg is not None:
            turn_ctx.add_message(role="system", content=board_msg)
        if note is not None:
            turn_ctx.add_message(role="system", content=note)

    async def prepare_reply(self) -> tuple[str | None, str | None]:
        """Persist any board delta into the history and take a pending observation.

        Returns (board message, observer note). Spoken turns get them via the hook above; typed
        turns and catch-ups call this directly, since the framework runs the hook for spoken turns
        only. No note while the candidate is drawing: answer what they asked, don't add a topic.
        """
        board_msg = self._board.for_interviewer()
        if board_msg is not None:
            await self.add_context(board_msg)

        now = time.monotonic()
        item = None if self._policy.drawing(now) else self._queue.take(now)
        if item is None:
            return board_msg, None
        self._recorder.add_observation(item, used="reply")
        return board_msg, observer_note(
            item.observation.observation, item.observation.suggested_question
        )
