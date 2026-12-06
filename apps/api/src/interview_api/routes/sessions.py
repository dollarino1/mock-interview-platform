import random
import uuid

from fastapi import APIRouter, HTTPException, status
from interview_core.api_schema import CreateSessionRequest, CreateSessionResponse
from interview_core.dispatch import DispatchMetadata

from interview_api.db import InterviewSession
from interview_api.deps import ContentDep, DbDep, SettingsDep
from interview_api.livekit_tokens import mint_candidate_token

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
