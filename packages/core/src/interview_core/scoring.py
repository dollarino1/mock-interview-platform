"""Debrief scoring: one reasoning-model call over a finished session.

The model sees the problem (with the private notes), the level's rubric anchors, the numbered
transcript, the board's revisions, the phase timeline and which hidden requirements came up. Its
reply is validated as a `Debrief`, then checked against the session: every rubric dimension scored
exactly once, every cited transcript line or board revision real, every transcript quote actually
in that line. On failure the model gets one retry with the problems (llm.structured_call).
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from string import Template

from openai import AsyncOpenAI

from interview_core.board_diff import describe_diff, describe_graph, diff_graphs
from interview_core.debrief import Debrief
from interview_core.levels import level_policy
from interview_core.llm import CallSite, CallSiteConfig, StructuredResult, structured_call
from interview_core.problem import Problem, Rubric
from interview_core.prompts import bullets, numbered, read_prompt, scale_text
from interview_core.records import BoardRevision, PhaseRecord, RequirementRecord, TranscriptSegment

_REASONS = {
    "start": "interview started",
    "signal": "Kai judged the previous phase done",
    "time": "the previous phase ran out of time",
    "deadline": "the interview clock",
}


@dataclass(frozen=True)
class ScoringSession:
    """Everything recorded about one session that the scorer sees."""

    problem: Problem
    transcript: Sequence[TranscriptSegment]
    boards: Sequence[BoardRevision]
    phases: Sequence[PhaseRecord]
    revealed: Sequence[RequirementRecord]


def mmss(ms: int) -> str:
    s = max(0, ms) // 1000
    return f"{s // 60:02d}:{s % 60:02d}"


def _rubric_text(rubric: Rubric, problem: Problem) -> str:
    blocks = []
    for d in rubric.dimensions:
        anchors = d.anchors.get(problem.level, {})
        lines = [f"## {d.id}: {d.assesses}"]
        lines += [f"{score}. {anchors[score]}" for score in sorted(anchors)]
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def render_scoring_prompt(problem: Problem, rubric: Rubric) -> str:
    return Template(read_prompt("scoring.system.md")).substitute(
        level=problem.level.value,
        title=problem.title,
        prompt=" ".join(problem.prompt.split()),
        scale=scale_text(problem),
        requirements_hidden=numbered(problem.requirements_hidden),
        expected_components=", ".join(problem.expected_components) or "none listed",
        strong_answer_includes=bullets(problem.strong_answer_includes),
        rubric=_rubric_text(rubric, problem),
        dimension_ids=", ".join(f'"{d.id}"' for d in rubric.dimensions),
    )


def render_scoring_input(s: ScoringSession) -> str:
    parts = ["# Transcript (cite as T<number>)"]
    for t in sorted(s.transcript, key=lambda t: t.seq):
        who = "Candidate" if t.speaker == "candidate" else "Kai"
        cut = " (interrupted)" if t.interrupted else ""
        parts.append(f"T{t.seq} [{mmss(t.created_ms)}] {who}: {t.text}{cut}")
    if not s.transcript:
        parts.append("(nothing was said)")

    parts.append("\n# Board revisions (cite as B<number>)")
    boards = sorted(s.boards, key=lambda b: b.rev)
    previous = None
    for b in boards:
        if previous is None:
            changes = ["first version"] if b.graph.components or b.graph.notes else []
        else:
            changes = describe_diff(diff_graphs(previous.graph, b.graph), previous.graph, b.graph)
        if changes:  # revisions that only moved boxes say nothing about the design
            parts.append(f"B{b.rev} [{mmss(b.created_ms)}]: " + "; ".join(changes))
        previous = b
    if boards:
        parts.append(f"\nFinal board (B{boards[-1].rev}):\n{describe_graph(boards[-1].graph)}")
    else:
        parts.append("(the candidate never drew anything)")

    parts.append("\n# Phase timeline")
    for p in sorted(s.phases, key=lambda p: p.seq):
        what = "interview ended" if p.event == "finish" else p.phase.value
        parts.append(f"{mmss(p.at_ms)} {what} ({_REASONS[p.reason]})")

    parts.append("\n# Hidden requirements")
    if level_policy(s.problem.level).reveal_requirements == "upfront":
        parts.append("All were shared with the candidate up front at this level.")
    else:
        revealed = {r.number: r for r in s.revealed}
        for i, text in enumerate(s.problem.requirements_hidden, 1):
            r = revealed.get(i)
            when = f"revealed at {mmss(r.revealed_ms)}" if r else "never came up"
            parts.append(f"{i}. {text} - {when}")
    return "\n".join(parts)


_APOSTROPHES = {0x2018: "'", 0x2019: "'"}  # curly single quotes, as speech-to-text writes them


def _normalise(text: str) -> str:
    """Lowercase, curly apostrophes made straight, all other punctuation and spacing collapsed."""
    text = text.lower().translate(_APOSTROPHES)
    return " ".join(re.sub(r"[^\w\s']", " ", text).split())


def check_debrief(debrief: Debrief, rubric: Rubric, s: ScoringSession) -> None:
    """Raise ValueError listing every way the debrief doesn't match the rubric or the session."""
    problems: list[str] = []
    expected = [d.id for d in rubric.dimensions]
    got = [sc.dimension for sc in debrief.scores]
    missing = [d for d in expected if d not in got]
    extra = sorted({d for d in got if d not in expected})
    duplicated = sorted({d for d in got if got.count(d) > 1})
    if missing:
        problems.append(f"missing dimensions {missing}")
    if extra:
        problems.append(f"unknown dimensions {extra}; use exactly {expected}")
    if duplicated:
        problems.append(f"dimensions scored more than once {duplicated}")

    lines = {t.seq: _normalise(t.text) for t in s.transcript}
    revs = {b.rev for b in s.boards}
    for sc in debrief.scores:
        for e in sc.evidence:
            if e.source == "board":
                if e.ref not in revs:
                    problems.append(f"{sc.dimension}: there is no board revision B{e.ref}")
                continue
            line = lines.get(e.ref)
            if line is None:
                problems.append(f"{sc.dimension}: there is no transcript line T{e.ref}")
                continue
            fragments = [_normalise(f) for f in re.split(r"\.\.\.|…", e.quote)]
            if not all(f in line for f in fragments if f):
                problems.append(
                    f"{sc.dimension}: the quote {e.quote!r} is not in T{e.ref}; copy words exactly"
                )
    if problems:
        raise ValueError("; ".join(problems))


async def score_session(
    client: AsyncOpenAI, site: CallSiteConfig, rubric: Rubric, s: ScoringSession
) -> StructuredResult[Debrief]:
    def parse(text: str) -> Debrief:
        debrief = Debrief.model_validate_json(text)
        check_debrief(debrief, rubric, s)
        return debrief

    return await structured_call(
        client,
        site,
        CallSite.SCORING,
        system=render_scoring_prompt(s.problem, rubric),
        user=render_scoring_input(s),
        parse=parse,
    )
