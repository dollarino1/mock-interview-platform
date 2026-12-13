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

import httpx
from dotenv import load_dotenv
from interview_core.content import ContentBank, load_content
from interview_core.dispatch import AGENT_NAME, DispatchMetadata
from interview_core.levels import level_policy
from interview_core.llm import CallSite, LLMClients, load_llm_config
from interview_core.messages import (
    AGENT_TOPIC,
    DATA_TOPIC,
    AgentMessage,
    BoardUpdated,
    ChatMessage,
    parse_data_message,
)
from interview_core.observer import Priority, render_observer_prompt
from interview_core.prompts import read_prompt, render_interviewer_prompt
from interview_core.records import SessionState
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
from interview_agent.interviewer import Interviewer
from interview_agent.observations import ObservationQueue, TurnPolicy
from interview_agent.observer_runner import ObserverRunner
from interview_agent.phase_director import PhaseDirector
from interview_agent.pipeline import build_interviewer_llm, build_stt, build_tts, missing_env
from interview_agent.recorder import SessionRecorder, Stack
from interview_agent.requirements import RevealedRequirements
from interview_agent.settings import AgentSettings

log = logging.getLogger("interview_agent")

FINISH_PAUSE_S = 1.0
"""Before the closing line, wait for the candidate to pause this long..."""
FINISH_GRACE_S = 20.0
"""...but no longer than this: the session must end."""
HINT = read_prompt("hint.md").strip()
RESUME = read_prompt("resume.md").strip()
"""Kai's first words as a replacement agent: a short apology, then carry on."""


async def _resume_state(recorder: SessionRecorder) -> SessionState | None:
    """What the dropped agent recorded. If the API can't be reached, start fresh rather than
    leave the candidate alone in the room (logged loudly: the interview restarts)."""
    try:
        return await recorder.fetch_state()
    except httpx.HTTPError:
        log.exception("couldn't load the session state; starting the interview over")
        return None


"""Owed when the candidate is stuck (levels.yaml hint_after_s)."""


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
    llm_clients = LLMClients(llm_config)  # one client per provider for this job
    llm = build_interviewer_llm(llm_clients)
    recorder = SessionRecorder(
        api_url=settings.api_url,
        token=settings.agent_api_token.get_secret_value(),
        session_id=meta.session_id,
        stack=Stack(stt=stt.label, llm_provider=llm.provider, llm_model=llm.model, tts=tts.label),
    )
    # A replacement for an agent that dropped continues from what it recorded.
    state = await _resume_state(recorder) if meta.resume else None
    board = BoardTracker()  # the browser resends the board when an agent joins
    queue = ObservationQueue()
    policy = TurnPolicy(problem.level)
    now = time.monotonic()
    if state is None:
        phases = PhaseDirector(problem.level, problem.duration_min, start=now)
    else:
        recorder.resume(state)
        phases = PhaseDirector.resumed(problem.level, problem.duration_min, now, state)
    requirements = RevealedRequirements(
        problem.requirements_hidden,
        level_policy(problem.level).reveal_requirements,
        start=now,
    )
    if state is not None:
        requirements.restore(state.revealed)
    observer = ObserverRunner(
        route=llm_clients.route(CallSite.OBSERVER),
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
        phases=phases,
        requirements=requirements,
        recorder=recorder,
        history=state.transcript if state else None,
    )
    background: set[asyncio.Task[None]] = set()

    def on_data(reader: rtc.TextStreamReader, sender: str) -> None:
        task = asyncio.create_task(handle_data(reader, sender))
        background.add(task)  # keep a reference until done, or the task can be GC'd mid-run
        task.add_done_callback(background.discard)

    ctx.room.register_text_stream_handler(DATA_TOPIC, on_data)

    async def publish(msg: AgentMessage) -> None:
        """Send one agent -> browser message (timer badge, Requirements tab)."""
        try:
            # Tiny JSON: compression buys nothing and needs a newer browser client to decode.
            await ctx.room.local_participant.send_text(
                msg.model_dump_json(), topic=AGENT_TOPIC, compress=False
            )
        except Exception:
            # Display only: a failed send must never break the interview.
            log.warning("could not publish %s", msg.type, exc_info=True)

    async def publish_all() -> None:
        await publish(phases.status(time.monotonic()))
        await publish(requirements.status())

    def on_participant_connected(_: rtc.RemoteParticipant) -> None:
        # A reloaded browser has lost its state: resend it, like the board is resent to the agent.
        task = asyncio.create_task(publish_all())
        background.add(task)
        task.add_done_callback(background.discard)

    ctx.room.on("participant_connected", on_participant_connected)

    # The session is over only when the interview finished or the candidate left. Any other end
    # of this job (a crash, a worker restart) leaves it open for a replacement agent.
    over = {"interview": False, "candidate_left": False}

    def on_participant_disconnected(participant: rtc.RemoteParticipant) -> None:
        if participant.identity.startswith("candidate-"):
            over["candidate_left"] = True

    ctx.room.on("participant_disconnected", on_participant_disconnected)

    async def end_interview(closing: str | None) -> None:
        """Say goodbye (unless Kai already did) once the candidate pauses, then end the job."""
        over["interview"] = True
        deadline = time.monotonic() + FINISH_GRACE_S

        def waiting() -> bool:
            now = time.monotonic()
            return policy.quiet_for(now) < FINISH_PAUSE_S and now < deadline

        # A pause is a clock condition (quiet for N s), not an event anything fires: poll it.
        while waiting():  # noqa: ASYNC110
            await asyncio.sleep(0.25)
        if closing is not None:
            goodbye = session.generate_reply(
                instructions=closing, tool_choice="none", allow_interruptions=False
            )
            await goodbye.wait_for_playout()
        ctx.shutdown(reason="interview finished")

    async def steer() -> None:
        """Everything Kai does unprompted, every half second: phase changes from the controller,
        then replies Kai owes (catch-up after drawing, a forced transition), then a high-priority
        observation. Owed replies and observations wait until the candidate stops talking and
        drawing."""
        # Both were sent after session start; changes come from tick() or from Kai's tools, so
        # compare each half second instead of threading callbacks through the tools.
        shown = (phases.controller.phase, phases.controller.finished)
        shown_requirements = requirements.count
        while True:
            await asyncio.sleep(0.5)
            now = time.monotonic()
            directive = phases.tick(now)
            if directive is not None:
                if directive.context is not None:
                    await kai.add_context(directive.context)
                if directive.owe is not None:
                    policy.owe(directive.owe)
            current = (phases.controller.phase, phases.controller.finished)
            if current != shown:
                shown = current
                await publish(phases.status(now))
            if requirements.count != shown_requirements:
                shown_requirements = requirements.count
                await publish(requirements.status())
            # Timeline and reveals go to the API with the next batch (debrief, Phase 4).
            recorder.add_phase_events(phases.drain_timeline())
            recorder.add_requirements(requirements.drain_new(recorder.ms_at))
            if policy.stuck(now):
                policy.owe(HINT)  # an owed reply: duplicates collapse, said at the next pause
            if directive is not None and (directive.finish is not None or directive.end):
                await end_interview(directive.finish)
                return
            if policy.owed_due(now):
                # One interjection, not two: a pending observation rides along as the note.
                policy.spoke_proactively(now)
                owed = policy.take_owed()
                _, note = await kai.prepare_reply()
                session.generate_reply(instructions=f"{owed}\n{note}" if note else owed)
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

    steering = asyncio.create_task(steer(), name="steer")

    async def cleanup() -> None:
        steering.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await steering
        await observer.aclose()
        # steer() is gone: hand over the last timeline entries (the finish) before the final flush.
        recorder.add_phase_events(phases.drain_timeline())
        recorder.add_requirements(requirements.drain_new(recorder.ms_at))
        # Final flush; reports the session finished (scoring) only if it really is over.
        await recorder.aclose(report_finished=over["interview"] or over["candidate_left"])
        await llm_clients.aclose()

    ctx.add_shutdown_callback(cleanup)

    recorder.start()
    observer.start()
    # record=False: no audio/transcript upload until there's a consent UI (ROADMAP open decision 4).
    await session.start(
        agent=kai,
        room=ctx.room,
        record=False,
    )
    await publish_all()
    if state is None:
        session.generate_reply(instructions="Open the interview as described under Opening.")
    else:
        session.generate_reply(instructions=RESUME)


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
