"""Sending an interviewer agent into a room explicitly (the first one rides on the candidate token).

Used to replace an agent that dropped mid-interview. Behind a small protocol so tests can count
dispatches without a LiveKit server.
"""

from typing import Protocol

from interview_core.dispatch import DispatchMetadata
from livekit import api

from interview_api.settings import Settings


class AgentDispatcher(Protocol):
    async def dispatch(self, *, room: str, metadata: DispatchMetadata) -> None: ...


class LiveKitDispatcher:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def dispatch(self, *, room: str, metadata: DispatchMetadata) -> None:
        s = self._settings
        # The server API speaks HTTP on the same host and port as the WebSocket URL.
        url = s.livekit_url.replace("wss://", "https://", 1).replace("ws://", "http://", 1)
        lk = api.LiveKitAPI(url, s.livekit_api_key, s.livekit_api_secret.get_secret_value())
        try:
            await lk.agent_dispatch.create_dispatch(
                api.CreateAgentDispatchRequest(
                    agent_name=s.agent_name, room=room, metadata=metadata.model_dump_json()
                )
            )
        finally:
            await lk.aclose()
