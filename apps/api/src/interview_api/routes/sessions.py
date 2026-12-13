import random
import uuid

from fastapi import APIRouter, HTTPException, Request, status
from interview_core.api_schema import (
    CreateSessionRequest,
    CreateSessionResponse,
    DebriefView,
    DimensionInfo,
    RequirementOutcome,
    SessionHistory,
    SessionSummary,
)
from interview_core.debrief import Debrief
from interview_core.dispatch import DispatchMetadata
from sqlalchemy import select

from interview_api.auth import (
    CurrentUserDep,
    OptionalUserDep,
    client_ip_hash,
    create_guest,
    sign_in,
)
from interview_api.db import DebriefRow, InterviewSession
from interview_api.deps import ContentDep, DbDep, SettingsDep
from interview_api.livekit_tokens import mint_candidate_token
from interview_api.scoring_jobs import load_scoring_session
from interview_api.usage import enforce, enforce_guest_network_limit, usage_for

router = APIRouter(prefix="/api/sessions", tags=["sessions"])

HISTORY_LIMIT = 50


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_session(
    body: CreateSessionRequest,
    request: Request,
    signed_in: OptionalUserDep,
    content: ContentDep,
    db: DbDep,
    settings: SettingsDep,
) -> CreateSessionResponse:
    """Anyone can start one interview: without a sign-in, the browser becomes a guest."""
    ip_hash = client_ip_hash(request, settings.session_secret.get_secret_value())
    if signed_in is None or signed_in.is_guest:
        await enforce_guest_network_limit(db, ip_hash, settings)
    user = signed_in
    if user is None:
        user = await create_guest(db)
        await sign_in(request, db, user)
    enforce(await usage_for(db, user, settings), user)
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
            id=session_id,
            user_id=user.id,
            client_ip_hash=ip_hash,
            problem_id=problem.id,
            level=problem.level,
            livekit_room=room,
        )
    )
    await db.commit()

    token = mint_candidate_token(
        settings,
        room=room,
        identity=f"candidate-{session_id}",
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


@router.get("")
async def list_sessions(
    user: CurrentUserDep, content: ContentDep, db: DbDep, settings: SettingsDep
) -> SessionHistory:
    """The user's interviews, newest first (at most HISTORY_LIMIT), and their usage."""
    rows = await db.execute(
        select(InterviewSession, DebriefRow)
        .outerjoin(DebriefRow, DebriefRow.session_id == InterviewSession.id)
        .where(InterviewSession.user_id == user.id)
        .order_by(InterviewSession.created_at.desc())
        .limit(HISTORY_LIMIT)
    )
    sessions = []
    for session, job in rows:
        problem = content.problems.get(session.problem_id)
        debrief = Debrief.model_validate(job.debrief) if job and job.debrief else None
        sessions.append(
            SessionSummary(
                session_id=session.id,
                created_at=session.created_at,
                level=session.level,
                problem_title=problem.title if problem else session.problem_id,
                debrief_status=job.status.value if job else "not_started",
                overall=debrief.overall if debrief else None,
            )
        )
    return SessionHistory(sessions=sessions, usage=await usage_for(db, user, settings))


@router.get("/{session_id}/debrief")
async def get_debrief(
    session_id: uuid.UUID, user: CurrentUserDep, content: ContentDep, db: DbDep
) -> DebriefView:
    """The debrief page polls this until `status` is done or failed. Only the owner sees it;
    anyone else gets 404, so session ids can't be probed."""
    session = await db.get(InterviewSession, session_id)
    if session is None or session.user_id != user.id:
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
