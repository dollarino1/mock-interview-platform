"""Agent → API routes. Not for browsers: authenticated with the shared AGENT_API_TOKEN."""

import hmac
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from interview_core.records import SessionRecords
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from interview_api.db import (
    Base,
    BoardRevisionRow,
    InterviewSession,
    LLMCallRow,
    ObservationRow,
    PhaseEventRow,
    RevealedRequirementRow,
    TranscriptSegmentRow,
    TurnLatencyRow,
)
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


async def _insert_new(db: AsyncSession, table: type[Base], rows: list[dict[str, Any]]) -> None:
    """Retried batches are expected (the agent resends on network errors): first write wins."""
    if rows:
        await db.execute(insert(table).values(rows).on_conflict_do_nothing())


@router.post("/sessions/{session_id}/records", status_code=status.HTTP_204_NO_CONTENT)
async def ingest_records(
    session_id: uuid.UUID, batch: SessionRecords, db: DbDep, llm_config: LLMConfigDep
) -> Response:
    if await db.get(InterviewSession, session_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown session")

    def rows(records: list[Any]) -> list[dict[str, Any]]:
        return [{**r.model_dump(), "session_id": session_id} for r in records]

    calls = [
        {
            **row,
            "cost_usd": llm_config.cost_usd(
                row["provider"],
                row["model"],
                input_tokens=row["input_tokens"],
                cached_input_tokens=row["cached_input_tokens"],
                output_tokens=row["output_tokens"],
            ),
        }
        for row in rows(batch.llm_calls)
    ]
    await _insert_new(db, LLMCallRow, calls)
    await _insert_new(db, TurnLatencyRow, rows(batch.turns))
    await _insert_new(db, TranscriptSegmentRow, rows(batch.transcript))
    await _insert_new(db, BoardRevisionRow, rows(batch.board_revisions))
    await _insert_new(db, PhaseEventRow, rows(batch.phases))
    await _insert_new(db, RevealedRequirementRow, rows(batch.requirements))

    if batch.observations:
        # An observation is sent when queued and again once Kai uses it: keep the "used" fields.
        stmt = insert(ObservationRow).values(rows(batch.observations))
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=[ObservationRow.session_id, ObservationRow.id],
                set_={
                    "used_ms": func.coalesce(stmt.excluded.used_ms, ObservationRow.used_ms),
                    "used_how": func.coalesce(stmt.excluded.used_how, ObservationRow.used_how),
                },
            )
        )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
