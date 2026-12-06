from datetime import timedelta

from interview_core.dispatch import DispatchMetadata
from livekit import api

from interview_api.settings import Settings


def mint_candidate_token(
    settings: Settings, *, room: str, identity: str, dispatch: DispatchMetadata
) -> str:
    """Token that lets the candidate join `room` and dispatches the interviewer agent into it.

    Dispatch rides on the token (room configuration), so the agent is sent when the
    candidate joins: no separate API call, and no orphan agents for rooms nobody joins.
    """
    return (
        api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret.get_secret_value())
        .with_identity(identity)
        .with_name("Candidate")
        .with_ttl(timedelta(minutes=settings.token_ttl_minutes))
        .with_grants(api.VideoGrants(room_join=True, room=room))
        .with_room_config(
            api.RoomConfiguration(
                agents=[
                    api.RoomAgentDispatch(
                        agent_name=settings.agent_name, metadata=dispatch.model_dump_json()
                    )
                ]
            )
        )
        .to_jwt()
    )
