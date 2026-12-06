from fastapi import APIRouter
from interview_core.problem import Level, ProblemPublic

from interview_api.deps import ContentDep

router = APIRouter(prefix="/api/problems", tags=["problems"])


@router.get("")
async def list_problems(content: ContentDep, level: Level | None = None) -> list[ProblemPublic]:
    problems = (
        content.by_level(level)
        if level
        else sorted(content.problems.values(), key=lambda p: (p.level, p.id))
    )
    return [p.public() for p in problems]
