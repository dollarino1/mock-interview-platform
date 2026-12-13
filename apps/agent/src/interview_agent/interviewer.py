"""Kai as a LiveKit `Agent`: adds board context and observer notes before each reply.

- `[Board]` messages are appended to the conversation and kept in it, so later deltas make sense
  and the system prompt never changes (keeps provider prompt caching effective).
- An `[Observer note]` is added for the upcoming reply only. Kai may use it or not; it is not
  kept in the history, so an unused hint doesn't nag on every later turn.
- Drawing mode (observations.py): while the candidate draws, turns not addressed to Kai get no
  reply. They stay in the history, and Kai catches up once the candidate pauses.
"""

import time

from interview_core.prompts import read_prompt
from livekit.agents import Agent, StopResponse, llm

from interview_agent.board import BoardTracker
from interview_agent.observations import ObservationQueue, TurnPolicy, addressed_to_kai
from interview_agent.recorder import SessionRecorder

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
        recorder: SessionRecorder,
    ) -> None:
        super().__init__(instructions=instructions)
        self._board = board
        self._queue = queue
        self._policy = policy
        self._recorder = recorder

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
            self._policy.hold()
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
            history = self.chat_ctx.copy()
            history.add_message(role="system", content=board_msg)
            await self.update_chat_ctx(history)

        now = time.monotonic()
        item = None if self._policy.drawing(now) else self._queue.take(now)
        if item is None:
            return board_msg, None
        self._recorder.add_observation(item, used="reply")
        return board_msg, observer_note(
            item.observation.observation, item.observation.suggested_question
        )
