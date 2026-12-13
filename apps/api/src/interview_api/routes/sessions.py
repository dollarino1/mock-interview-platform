import random
import uuid

from fastapi import APIRouter, HTTPException, status
from interview_core.api_schema import (
    CreateSessionRequest,
    CreateSessionResponse,
    DebriefView,
    DimensionInfo,
    RequirementOutcome,
)
from interview_core.debrief import Debrief
from interview_core.dispatch import DispatchMetadata

from interview_api.db import DebriefRow, InterviewSession
from interview_api.deps import ContentDep, DbDep, SettingsDep
from interview_api.livekit_tokens import mint_candidate_token
from interview_api.scoring_jobs import load_scoring_session

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_session(
    body: CreateSessionRequest, content: ContentDep, db: DbDep, settings: SettingsDep
) -> CreateSessionResponse:
    if body.problem_id is None:
        candidates = content.by_level(body.level)
        if not candidates:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"no problems for level {body.level}")
        problem = random.choice(candidates)
    else:
        found = content.problems.get(body.problem_id)
        if found is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"unknown problem {body.problem_id!r}")
        if found.level != body.level:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"problem {found.id!r} is {found.level}, not {body.level}",
            )
        problem = found

    session_id = uuid.uuid4()
    room = f"interview-{session_id}"
    db.add(
        InterviewSession(
            id=session_id, problem_id=problem.id, level=problem.level, livekit_room=room
        )
    )
    await db.commit()

    token = mint_candidate_token(
        settings,
        room=room,
        identity=f"candidate-{session_id}",  # no auth until Phase 5
        dispatch=DispatchMetadata(
            session_id=session_id, problem_id=problem.id, level=problem.level
        ),
    )
    return CreateSessionResponse(
        session_id=session_id,
        room=room,
        livekit_url=settings.livekit_url,
        token=token,
        problem=problem.public(),
    )


@router.get("/{session_id}/debrief")
async def get_debrief(session_id: uuid.UUID, content: ContentDep, db: DbDep) -> DebriefView:
    """The debrief page polls this until `status` is done or failed. No auth until Phase 5: the
    session id (a random UUID) is the capability."""
    if await db.get(InterviewSession, session_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown session")
    record = await load_scoring_session(db, session_id, content)
    problem = record.problem
    job = await db.get(DebriefRow, session_id)
    debrief = Debrief.model_validate(job.debrief) if job and job.debrief else None
    revealed = {r.number: r.revealed_ms for r in record.revealed}
    return DebriefView(
        status=job.status.value if job else "not_started",
        error=job.error if job else None,
        problem=problem.public(),
        debrief=debrief,
        overall=debrief.overall if debrief else None,
        dimensions=[
            DimensionInfo(id=d.id, assesses=d.assesses)
            for d in content.rubrics[problem.rubric].dimensions
        ],
        strong_answer_includes=problem.strong_answer_includes,
        requirements=[
            RequirementOutcome(number=i, text=text, revealed_ms=revealed.get(i))
            for i, text in enumerate(problem.requirements_hidden, 1)
        ],
        transcript=list(record.transcript),
        boards=list(record.boards),
        phases=list(record.phases),
    )
