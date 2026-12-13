"""Debrief scoring jobs, run in the API process.

The `debriefs` row is the job record: pending -> running -> done | failed. Jobs are created when the
agent reports a session finished, and pending or running rows are picked up again on startup, so a
restart mid-job doesn't lose it. One job type, about one per interview, latency irrelevant: a table
plus in-process tasks is enough; a separate queue and worker (Procrastinate) can come when
volume needs workers of their own (docs/TECH_STACK.md).
"""

import asyncio
import logging
import uuid

from interview_core.content import ContentBank
from interview_core.llm import CallSite, LLMConfig, Route
from interview_core.records import BoardRevision, PhaseRecord, RequirementRecord, TranscriptSegment
from interview_core.scoring import ScoringSession, score_session
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from interview_api.db import (
    BoardRevisionRow,
    DebriefRow,
    DebriefStatus,
    InterviewSession,
    LLMCallRow,
    PhaseEventRow,
    RevealedRequirementRow,
    TranscriptSegmentRow,
)

log = logging.getLogger(__name__)

MAX_CONCURRENT = 2
"""Scoring calls are long and token-heavy; don't let a burst of finished sessions hit the limit."""


async def load_scoring_session(
    db: AsyncSession, session_id: uuid.UUID, content: ContentBank
) -> ScoringSession:
    session = await db.get(InterviewSession, session_id)
    if session is None:
        raise LookupError(f"unknown session {session_id}")

    T, B, P, R = TranscriptSegmentRow, BoardRevisionRow, PhaseEventRow, RevealedRequirementRow
    transcript = await db.scalars(select(T).where(T.session_id == session_id).order_by(T.seq))
    boards = await db.scalars(select(B).where(B.session_id == session_id).order_by(B.rev))
    phases = await db.scalars(select(P).where(P.session_id == session_id).order_by(P.seq))
    revealed = await db.scalars(select(R).where(R.session_id == session_id).order_by(R.number))
    return ScoringSession(
        problem=content.problems[session.problem_id],
        transcript=[TranscriptSegment.model_validate(r, from_attributes=True) for r in transcript],
        boards=[BoardRevision.model_validate(r, from_attributes=True) for r in boards],
        phases=[PhaseRecord.model_validate(r, from_attributes=True) for r in phases],
        revealed=[RequirementRecord.model_validate(r, from_attributes=True) for r in revealed],
    )


class ScoringJobs:
    def __init__(
        self,
        *,
        sessionmaker: async_sessionmaker[AsyncSession],
        content: ContentBank,
        llm_config: LLMConfig,
        route: Route,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._content = content
        self._llm_config = llm_config
        self._route = route
        self._limit = asyncio.Semaphore(MAX_CONCURRENT)
        self._tasks: set[asyncio.Task[None]] = set()

    def enqueue(self, session_id: uuid.UUID) -> None:
        task = asyncio.create_task(self._run(session_id), name=f"score-{session_id}")
        self._tasks.add(task)  # keep a reference until done, or the task can be GC'd mid-run
        task.add_done_callback(self._tasks.discard)

    def score_later(self, session_id: uuid.UUID, delay_s: float) -> None:
        """Safety net for a session the agent never reported finished (it crashed, then the
        candidate left): after `delay_s`, create the job unless the agent already did."""

        async def later() -> None:
            await asyncio.sleep(delay_s)
            async with self._sessionmaker() as db:
                created = await db.scalar(
                    insert(DebriefRow)
                    .values(session_id=session_id, status=DebriefStatus.PENDING)
                    .on_conflict_do_nothing()
                    .returning(DebriefRow.session_id)
                )
                await db.commit()
            if created is not None:  # the agent's own report would have made the row
                log.info("scoring %s without the agent's report", session_id)
                await self._run(session_id)

        task = asyncio.create_task(later(), name=f"score-later-{session_id}")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def recover(self) -> int:
        """Re-run jobs a previous process left pending or running. Returns how many."""
        async with self._sessionmaker() as db:
            unfinished = (DebriefStatus.PENDING, DebriefStatus.RUNNING)
            ids = list(
                await db.scalars(
                    select(DebriefRow.session_id).where(DebriefRow.status.in_(unfinished))
                )
            )
        for session_id in ids:
            self.enqueue(session_id)
        return len(ids)

    async def aclose(self) -> None:
        for task in list(self._tasks):
            task.cancel()  # left "running": recover() picks it up on the next start
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def _run(self, session_id: uuid.UUID) -> None:
        async with self._limit:
            try:
                await self.run_once(session_id)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.exception("scoring %s crashed", session_id)
                await self._finish(session_id, error=f"{type(e).__name__}: {e}")

    async def run_once(self, session_id: uuid.UUID) -> None:
        async with self._sessionmaker() as db:
            job = await db.get(DebriefRow, session_id)
            if job is None or job.status == DebriefStatus.DONE:
                return
            job.status = DebriefStatus.RUNNING
            job.attempts += 1
            await db.commit()
            session = await load_scoring_session(db, session_id, self._content)

        if not self._route:
            site = self._llm_config.call_sites[CallSite.SCORING]
            provider = self._llm_config.providers[site.provider]
            await self._finish(session_id, error=f"{provider.api_key_env} is not set")
            return
        if not any(t.speaker == "candidate" for t in session.transcript):
            await self._finish(session_id, error="nothing to score: the candidate never spoke")
            return

        rubric = self._content.rubrics[session.problem.rubric]
        result = await score_session(self._route, rubric, session)
        async with self._sessionmaker() as db:
            if result.calls:  # scoring cost counts toward the session, like every LLM call
                calls = [
                    {
                        **c.model_dump(),
                        "session_id": session_id,
                        "cost_usd": self._llm_config.cost_usd(
                            c.provider,
                            c.model,
                            input_tokens=c.input_tokens,
                            cached_input_tokens=c.cached_input_tokens,
                            output_tokens=c.output_tokens,
                        ),
                    }
                    for c in result.calls
                ]
                await db.execute(insert(LLMCallRow).values(calls).on_conflict_do_nothing())
                await db.commit()
        # After a failover the debrief comes from a fallback: record the model that answered.
        used = f"{result.calls[-1].provider}/{result.calls[-1].model}" if result.calls else None
        if result.value is None:
            await self._finish(session_id, error=result.error or "scoring failed", model=used)
        else:
            await self._finish(session_id, debrief=result.value.model_dump(mode="json"), model=used)

    async def _finish(
        self,
        session_id: uuid.UUID,
        *,
        debrief: dict[str, object] | None = None,
        error: str = "",
        model: str | None = None,
    ) -> None:
        async with self._sessionmaker() as db:
            job = await db.get(DebriefRow, session_id)
            if job is None:
                return
            job.status = DebriefStatus.DONE if debrief is not None else DebriefStatus.FAILED
            job.debrief = debrief
            job.error = None if debrief is not None else error
            job.model = model
            await db.commit()
        if debrief is None:
            log.warning("scoring %s failed: %s", session_id, error)
