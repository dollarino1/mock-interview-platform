"""Interviewer agent worker.

Phase 0: joins the dispatched room and validates incoming data messages.
Phase 1 adds the voice pipeline (VAD → STT → LLM → TTS).

Run: uv run python -m interview_agent.main dev
Reads LIVEKIT_URL / LIVEKIT_API_KEY / LIVEKIT_API_SECRET from the environment.
"""

import logging

from dotenv import load_dotenv
from interview_core.dispatch import AGENT_NAME, DispatchMetadata
from interview_core.messages import parse_data_message
from livekit import rtc
from livekit.agents import AgentServer, JobContext, cli
from pydantic import ValidationError

log = logging.getLogger("interview_agent")

server = AgentServer()


@server.rtc_session(agent_name=AGENT_NAME)
async def entrypoint(ctx: JobContext) -> None:
    meta = DispatchMetadata.model_validate_json(ctx.job.metadata)
    log.info(
        "dispatched: session=%s problem=%s level=%s", meta.session_id, meta.problem_id, meta.level
    )

    def on_data(packet: rtc.DataPacket) -> None:
        try:
            msg = parse_data_message(packet.data)
        except ValidationError as e:
            # Never trust the browser: drop bad messages, keep the session alive.
            log.warning("dropped invalid data message: %s", e.errors(include_url=False))
            return
        log.info("received %s", msg.type)

    ctx.room.on("data_received", on_data)
    await ctx.connect()


if __name__ == "__main__":
    load_dotenv()  # repo-root .env when run from the repo root
    cli.run_app(server)
