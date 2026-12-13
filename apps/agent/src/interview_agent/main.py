"""Interviewer agent worker: Kai's voice pipeline.

Silero VAD → turn detector → STT → interviewer LLM → TTS, with barge-in (framework defaults).

Run:   uv run python -m interview_agent.main dev
Setup: uv run python -m interview_agent.main download-files   (turn-detector + VAD weights)
"""

import asyncio
import contextlib
import logging
import sys
import time

from dotenv import load_dotenv
from interview_core.content import ContentBank, load_content
from interview_core.dispatch import AGENT_NAME, DispatchMetadata
from interview_core.llm import CallSite, client_for, load_llm_config
from interview_core.messages import DATA_TOPIC, BoardUpdated, ChatMessage, parse_data_message
from interview_core.observer import Priority, render_observer_prompt
from interview_core.prompts import render_interviewer_prompt
from livekit import rtc
from livekit.agents import (
    NOT_GIVEN,
    AgentServer,
    AgentSession,
    AgentStateChangedEvent,
    JobContext,
    JobProcess,
    UserStateChangedEvent,
    cli,
)
from livekit.agents.inference import TurnDetector
from livekit.plugins import silero
from pydantic import ValidationError

from interview_agent.board import BoardTracker
from interview_agent.interviewer import CATCH_UP, Interviewer
from interview_agent.observations import ObservationQueue, TurnPolicy
from interview_agent.observer_runner import ObserverRunner
from interview_agent.pipeline import build_interviewer_llm, build_stt, build_tts, missing_env
from interview_agent.recorder import SessionRecorder, Stack
from interview_agent.settings import AgentSettings

log = logging.getLogger("interview_agent")


def prewarm(proc: JobProcess) -> None:
    """Runs once per job process before it takes a job: model loading stays off the call path."""
    settings = AgentSettings()
    proc.userdata["settings"] = settings
    proc.userdata["content"] = load_content(settings.content_dir)  # fail fast on bad content
    proc.userdata["llm_config"] = load_llm_config()
    proc.userdata["vad"] = silero.VAD.load()


server = AgentServer(setup_fnc=prewarm)


@server.rtc_session(agent_name=AGENT_NAME)
async def entrypoint(ctx: JobContext) -> None:
    settings: AgentSettings = ctx.proc.userdata["settings"]
    content: ContentBank = ctx.proc.userdata["content"]

    meta = DispatchMetadata.model_validate_json(ctx.job.metadata)
    problem = content.problems[meta.problem_id]  # the API only dispatches ids from the same bank
    log.info("dispatched: session=%s problem=%s level=%s", meta.session_id, problem.id, meta.level)

    stt = build_stt(settings)
    tts = build_tts(settings)
    llm_config = ctx.proc.userdata["llm_config"]
    llm = build_interviewer_llm(llm_config)
    observer_client, observer_site = client_for(llm_config, CallSite.OBSERVER)
    recorder = SessionRecorder(
        api_url=settings.api_url,
        token=settings.agent_api_token.get_secret_value(),
        session_id=meta.session_id,
        stack=Stack(stt=stt.label, llm_provider=llm.provider, llm_model=llm.model, tts=tts.label),
    )
    board = BoardTracker()
    queue = ObservationQueue()
    policy = TurnPolicy(problem.level)
    observer = ObserverRunner(
        client=observer_client,
        site=observer_site,
        system_prompt=render_observer_prompt(problem, content.rubrics[problem.rubric]),
        board=board,
        queue=queue,
        recorder=recorder,
    )

    session: AgentSession[None] = AgentSession(
        vad=ctx.proc.userdata["vad"],
        stt=stt.plugin,
        llm=llm.plugin,
        tts=tts.plugin,
        # Barge-in, false-interruption resume and preemptive LLM generation are on by default.
        # v1-mini runs locally. The default in dev mode is LiveKit Cloud's inference gateway, which
        # we don't use (self-hosted LiveKit) and which would send candidate speech to a third party.
        turn_handling={"turn_detection": TurnDetector(version="v1-mini")},
    )
    session.on("metrics_collected", recorder.on_metrics)
    session.on("conversation_item_added", recorder.on_item_added)

    def on_user_state(ev: UserStateChangedEvent) -> None:
        policy.user_state(ev.new_state, time.monotonic())

    def on_agent_state(ev: AgentStateChangedEvent) -> None:
        policy.agent_state(ev.new_state, time.monotonic())

    session.on("user_state_changed", on_user_state)
    session.on("agent_state_changed", on_agent_state)

    async def handle_data(reader: rtc.TextStreamReader, sender: str) -> None:
        try:
            msg = parse_data_message(await reader.read_all())
        except ValidationError as e:
            # Never trust the browser: drop bad messages, keep the session alive.
            log.warning("dropped invalid message from %s: %s", sender, e.errors(include_url=False))
            return
        match msg:
            case BoardUpdated():
                if board.accept(msg):
                    policy.board_changed(time.monotonic())
                    recorder.add_board(msg)
                    observer.notify()
            case ChatMessage():
                # Typing to Kai is always addressed to Kai, even mid-drawing.
                policy.replied()
                _, note = await kai.prepare_reply()  # board context + observer note, as for speech
                session.interrupt()
                session.generate_reply(user_input=msg.text, instructions=note or NOT_GIVEN)

    kai = Interviewer(
        instructions=render_interviewer_prompt(problem),
        board=board,
        queue=queue,
        policy=policy,
        recorder=recorder,
    )
    background: set[asyncio.Task[None]] = set()

    def on_data(reader: rtc.TextStreamReader, sender: str) -> None:
        task = asyncio.create_task(handle_data(reader, sender))
        background.add(task)  # keep a reference until done, or the task can be GC'd mid-run
        task.add_done_callback(background.discard)

    ctx.room.register_text_stream_handler(DATA_TOPIC, on_data)

    async def speak_proactively() -> None:
        """Speak up unprompted, only once the candidate has stopped talking and drawing:
        a catch-up reply to thinking-aloud Kai held back, or else a high-priority observation."""
        while True:
            await asyncio.sleep(0.5)
            now = time.monotonic()
            if policy.catch_up_due(now):
                # One interjection, not two: a pending observation rides along as the note.
                policy.spoke_proactively(now)
                _, note = await kai.prepare_reply()
                session.generate_reply(instructions=f"{CATCH_UP}\n{note}" if note else CATCH_UP)
                continue
            if not policy.proactive_due(now) or board.latest is None:
                continue
            # Only about the board as it is now: after an edit the issue may already be fixed, and
            # the finding can still come up in a reply, where Kai sees the latest [Board] delta.
            item = queue.take(now, min_priority=Priority.HIGH, rev=board.latest.rev)
            if item is None:
                continue
            policy.spoke_proactively(now)
            recorder.add_observation(item, used="proactive")
            session.generate_reply(
                instructions=(
                    "The candidate has gone quiet while working on the whiteboard. "
                    "In one short sentence, raise this as a question, in your own words: "
                    f"{item.observation.suggested_question} "
                    f"(Context, private: {item.observation.observation})"
                )
            )

    proactive = asyncio.create_task(speak_proactively(), name="proactive-observations")

    async def cleanup() -> None:
        proactive.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await proactive
        await observer.aclose()
        await recorder.aclose()
        await llm.client.close()
        await observer_client.close()

    ctx.add_shutdown_callback(cleanup)

    recorder.start()
    observer.start()
    # record=False: no audio/transcript upload until there's a consent UI (ROADMAP open decision 4).
    await session.start(
        agent=kai,
        room=ctx.room,
        record=False,
    )
    session.generate_reply(instructions="Open the interview as described under Opening.")


_SERVING_COMMANDS = {"dev", "start", "console", "connect"}

if __name__ == "__main__":
    load_dotenv()  # repo-root .env when run from the repo root; inherited by job processes
    if _SERVING_COMMANDS.intersection(sys.argv[1:2]):
        missing = missing_env(AgentSettings(), load_llm_config())
        if missing:
            sys.exit(
                f"Missing API keys for the configured voice stack: {', '.join(missing)} (.env)"
            )
    cli.run_app(server)
