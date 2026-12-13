"""Interviewer agent worker: Kai's voice pipeline.

Silero VAD → turn detector → STT → interviewer LLM → TTS, with barge-in (framework defaults).

Run:   uv run python -m interview_agent.main dev
Setup: uv run python -m interview_agent.main download-files   (turn-detector + VAD weights)
"""

import logging
import sys

from dotenv import load_dotenv
from interview_core.content import ContentBank, load_content
from interview_core.dispatch import AGENT_NAME, DispatchMetadata
from interview_core.llm import load_llm_config
from interview_core.messages import parse_data_message
from interview_core.prompts import render_interviewer_prompt
from livekit import rtc
from livekit.agents import Agent, AgentServer, AgentSession, JobContext, JobProcess, cli
from livekit.agents.inference import TurnDetector
from livekit.plugins import silero
from pydantic import ValidationError

from interview_agent.pipeline import build_interviewer_llm, build_stt, build_tts, missing_env
from interview_agent.settings import AgentSettings
from interview_agent.telemetry import Stack, TelemetryReporter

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
    llm = build_interviewer_llm(ctx.proc.userdata["llm_config"])
    telemetry = TelemetryReporter(
        api_url=settings.api_url,
        token=settings.agent_api_token.get_secret_value(),
        session_id=meta.session_id,
        stack=Stack(stt=stt.label, llm_provider=llm.provider, llm_model=llm.model, tts=tts.label),
    )

    async def cleanup() -> None:
        await telemetry.aclose()
        await llm.client.close()

    ctx.add_shutdown_callback(cleanup)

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
    session.on("metrics_collected", telemetry.on_metrics)
    session.on("conversation_item_added", telemetry.on_item_added)

    def on_data(packet: rtc.DataPacket) -> None:
        try:
            msg = parse_data_message(packet.data)
        except ValidationError as e:
            # Never trust the browser: drop bad messages, keep the session alive.
            log.warning("dropped invalid data message: %s", e.errors(include_url=False))
            return
        log.info("received %s", msg.type)  # board handling arrives in Phase 2

    ctx.room.on("data_received", on_data)

    telemetry.start()
    # record=False: no audio/transcript upload until there's a consent UI (ROADMAP open decision 4).
    await session.start(
        agent=Agent(instructions=render_interviewer_prompt(problem)),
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
