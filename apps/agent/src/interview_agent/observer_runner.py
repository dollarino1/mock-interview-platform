"""Runs the Board Observer off the audio path, at most one call at a time.

Board messages can arrive faster than the observer answers. Instead of queueing a call per
revision, `notify()` just marks the board dirty; the loop waits until the board has been still for
`settle_s`, then observes the *latest* board. A candidate adding a box and then wiring it up is one
change, not a "this box is unconnected" finding followed by another call: work in progress is
judged once it is finished, and a burst of edits costs one call.
"""

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable

from interview_core.llm import CallSiteConfig
from interview_core.observer import observe, render_observer_input
from openai import AsyncOpenAI

from interview_agent.board import BoardTracker
from interview_agent.observations import ObservationQueue, Queued
from interview_agent.recorder import SessionRecorder

log = logging.getLogger("interview_agent.observer")

BOARD_SETTLE_S = 12.0
"""Observe only after the board has been unchanged this long (on top of the browser's debounce)."""


class ObserverRunner:
    def __init__(
        self,
        *,
        client: AsyncOpenAI,
        site: CallSiteConfig,
        system_prompt: str,
        board: BoardTracker,
        queue: ObservationQueue,
        recorder: SessionRecorder,
        clock: Callable[[], float] = time.monotonic,
        settle_s: float = BOARD_SETTLE_S,
    ) -> None:
        self._settle_s = settle_s
        self._client = client
        self._site = site
        self._system = system_prompt
        self._board = board
        self._queue = queue
        self._recorder = recorder
        self._clock = clock
        self._dirty = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    def notify(self) -> None:
        self._dirty.set()

    def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="board-observer")

    async def aclose(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    async def _run(self) -> None:
        while True:
            await self._dirty.wait()
            await self._wait_until_settled()
            try:
                await self.observe_once()
            except Exception:
                # The observer is an extra: a bug here must never take the interview down.
                log.exception("observer failed")

    async def _wait_until_settled(self) -> None:
        """Return once no board update has arrived for `settle_s`. Updates that land while the
        observer call is running set the flag again and get their own settle + call."""
        while True:
            self._dirty.clear()
            try:
                await asyncio.wait_for(self._dirty.wait(), self._settle_s)
            except TimeoutError:
                return

    async def observe_once(self) -> Queued | None:
        change = self._board.for_observer()
        if change is None:
            return None  # moves only, or nothing new
        user = render_observer_input(
            rev=change.rev,
            graph=change.graph,
            changes=change.changes,
            transcript=self._recorder.recent_transcript(),
            already_raised=self._queue.raised,
        )
        result = await observe(self._client, self._site, system=self._system, user=user)
        self._recorder.add_llm_calls(result.calls)
        if result.observation is None:
            log.warning("observer skipped rev %d: %s", change.rev, result.error)
            return None
        log.info("observer rev %d: %s", change.rev, result.observation.model_dump_json())
        item = Queued(rev=change.rev, observation=result.observation, queued_at=self._clock())
        if not self._queue.push(item):
            return None
        self._recorder.add_observation(item)
        return item
