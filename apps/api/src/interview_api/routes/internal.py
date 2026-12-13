"""Agent → API routes. Not for browsers: authenticated with the shared AGENT_API_TOKEN."""

import hmac
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from interview_core.telemetry import TelemetryBatch
from sqlalchemy.dialects.postgresql import insert

from interview_api.db import InterviewSession, LLMCallRow, TurnLatencyRow
from interview_api.deps import DbDep, LLMConfigDep, SettingsDep

_bearer = HTTPBearer(auto_error=False)


def require_agent(
    settings: SettingsDep,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> None:
    expected = settings.agent_api_token.get_secret_value().encode()
    # compare_digest: no timing side channel on the token.
    if creds is None or not hmac.compare_digest(creds.credentials.encode(), expected):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "invalid agent token", {"WWW-Authenticate": "Bearer"}
        )


router = APIRouter(prefix="/api/internal", tags=["internal"], dependencies=[Depends(require_agent)])


@router.post("/sessions/{session_id}/telemetry", status_code=status.HTTP_204_NO_CONTENT)
async def ingest_telemetry(
    session_id: uuid.UUID, batch: TelemetryBatch, db: DbDep, llm_config: LLMConfigDep
) -> Response:
    if await db.get(InterviewSession, session_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown session")

    if batch.llm_calls:
        rows = [
            {
                **call.model_dump(),
                "session_id": session_id,
                "cost_usd": llm_config.cost_usd(
                    call.provider,
                    call.model,
                    input_tokens=call.input_tokens,
                    cached_input_tokens=call.cached_input_tokens,
                    output_tokens=call.output_tokens,
                ),
            }
            for call in batch.llm_calls
        ]
        # Retried batches are expected (agent retries on network errors): first write wins.
        await db.execute(insert(LLMCallRow).values(rows).on_conflict_do_nothing())
    if batch.turns:
        rows = [{**turn.model_dump(), "session_id": session_id} for turn in batch.turns]
        await db.execute(insert(TurnLatencyRow).values(rows).on_conflict_do_nothing())
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
