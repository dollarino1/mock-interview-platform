"""Kai as a LiveKit `Agent`: adds board context and observer notes before each reply.

- `[Board]` messages are appended to the conversation and kept in it, so later deltas make sense
  and the system prompt never changes (keeps provider prompt caching effective).
- An `[Observer note]` is added for the upcoming reply only. Kai may use it or not; it is not
  kept in the history, so an unused hint doesn't nag on every later turn.
"""

import time

from livekit.agents import Agent, llm

from interview_agent.board import BoardTracker
from interview_agent.observations import ObservationQueue
from interview_agent.recorder import SessionRecorder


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
        recorder: SessionRecorder,
    ) -> None:
        super().__init__(instructions=instructions)
        self._board = board
        self._queue = queue
        self._recorder = recorder

    async def on_user_turn_completed(
        self, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage
    ) -> None:
        """Spoken turns. turn_ctx is a copy used for this reply only."""
        board_msg, note = await self.prepare_reply()
        if board_msg is not None:
            turn_ctx.add_message(role="system", content=board_msg)
        if note is not None:
            turn_ctx.add_message(role="system", content=note)

    async def prepare_reply(self) -> tuple[str | None, str | None]:
        """Persist any board delta into the history and take a pending observation.

        Returns (board message, observer note). Spoken turns get them via the hook above; typed
        turns call this directly, since the framework runs the hook for spoken turns only.
        """
        board_msg = self._board.for_interviewer()
        if board_msg is not None:
            history = self.chat_ctx.copy()
            history.add_message(role="system", content=board_msg)
            await self.update_chat_ctx(history)

        item = self._queue.take(time.monotonic())
        if item is None:
            return board_msg, None
        self._recorder.add_observation(item, used="reply")
        return board_msg, observer_note(
            item.observation.observation, item.observation.suggested_question
        )
