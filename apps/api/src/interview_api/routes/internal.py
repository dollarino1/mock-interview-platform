"""Agent → API routes. Not for browsers: authenticated with the shared AGENT_API_TOKEN."""

import hmac
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from interview_core.records import (
    PhaseRecord,
    SessionRecords,
    SessionState,
    TranscriptSegment,
)
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from interview_api.db import (
    Base,
    BoardRevisionRow,
    DebriefRow,
    DebriefStatus,
    InterviewSession,
    LLMCallRow,
    ObservationRow,
    PhaseEventRow,
    RevealedRequirementRow,
    SessionStatus,
    TranscriptSegmentRow,
    TurnLatencyRow,
)
from interview_api.deps import DbDep, LLMConfigDep, ScoringDep, SettingsDep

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
    session = await db.get(InterviewSession, session_id)
    if session is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown session")
    if session.started_at is None:
        # The agent flushes within seconds of joining: the session clock's wall-time anchor,
        # used to tell a replacement agent how far into the interview it is.
        session.started_at = datetime.now(UTC)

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


@router.post("/sessions/{session_id}/finished", status_code=status.HTTP_202_ACCEPTED)
async def session_finished(session_id: uuid.UUID, db: DbDep, scoring: ScoringDep) -> Response:
    """The agent is done (interview ended, or the candidate left) and has flushed its records:
    mark the session ended and score it. Idempotent: a repeat never re-scores a done debrief."""
    session = await db.get(InterviewSession, session_id)
    if session is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown session")
    if session.status != SessionStatus.ENDED:
        session.status = SessionStatus.ENDED
        session.ended_at = datetime.now(UTC)
    await db.execute(
        insert(DebriefRow)
        .values(session_id=session_id, status=DebriefStatus.PENDING)
        .on_conflict_do_nothing()
    )
    await db.commit()
    scoring.enqueue(session_id)
    return Response(status_code=status.HTTP_202_ACCEPTED)


@router.get("/sessions/{session_id}/state")
async def session_state(session_id: uuid.UUID, db: DbDep) -> SessionState:
    """For a replacement agent: what has happened so far, and how far into the session we are."""
    session = await db.get(InterviewSession, session_id)
    if session is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown session")
    elapsed = datetime.now(UTC) - session.started_at if session.started_at else None

    async def all_of[R](model: type[R], key: Any, order: Any) -> list[R]:
        rows = await db.scalars(select(model).where(key == session_id).order_by(order))
        return list(rows)

    T, P, R = TranscriptSegmentRow, PhaseEventRow, RevealedRequirementRow
    transcript = await all_of(T, T.session_id, T.seq)
    phases = await all_of(P, P.session_id, P.seq)
    revealed = await all_of(R, R.session_id, R.number)
    last_turn = await db.scalar(
        select(func.max(TurnLatencyRow.seq)).where(TurnLatencyRow.session_id == session_id)
    )
    return SessionState(
        elapsed_ms=int(elapsed.total_seconds() * 1000) if elapsed else 0,
        transcript=[TranscriptSegment.model_validate(r, from_attributes=True) for r in transcript],
        phases=[PhaseRecord.model_validate(r, from_attributes=True) for r in phases],
        revealed=[r.number for r in revealed],
        next_turn_seq=(last_turn + 1) if last_turn is not None else 0,
    )
