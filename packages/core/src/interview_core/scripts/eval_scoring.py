"""Scoring eval: score scripted sessions and compare with human reference scores.

Phase 4 exit bar: model scores within +-1 of the reference on >= 80% of dimensions, counted over
sessions a person has reviewed (`reviewed: true`). Unreviewed sessions are reported separately:
their reference scores are a proposal, not ground truth.

Usage:
  uv run --env-file .env python -m interview_core.scripts.eval_scoring [--only ID ...] \\
      [--model groq:openai/gpt-oss-120b] [--effort high] [--out evals-out/scoring.json]
"""

import argparse
import asyncio
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict, Field

from interview_core.content import ContentBank, load_content
from interview_core.debrief import Debrief
from interview_core.graph import DesignGraph
from interview_core.llm import CallSite, CallSiteConfig, LLMConfig, load_llm_config
from interview_core.phases import Phase
from interview_core.records import BoardRevision, PhaseRecord, RequirementRecord, TranscriptSegment
from interview_core.scoring import ScoringSession, score_session

AGREEMENT_BAR = 0.8
LINE_EVERY_MS = 25_000
"""Scripted lines are spaced this far apart; boards and phases give their own times."""


class _Board(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    at_s: int = Field(ge=0)
    graph: DesignGraph


class EvalSession(BaseModel):
    """One scripted session. Transcript lines are [speaker, text]; seq and times are assigned."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    problem_id: str
    note: str
    """What the session is meant to test (the quality band, the trap)."""
    transcript: list[tuple[Literal["kai", "you"], str]] = Field(min_length=1)
    boards: list[_Board] = Field(default_factory=list)
    phases: list[tuple[Phase, int]] = Field(default_factory=list)
    """[phase, at_s] for each phase entered after the intro."""
    revealed: list[tuple[int, int]] = Field(default_factory=list)
    """[requirement number, at_s] (on-ask levels)."""
    reference: dict[str, int]
    """Rubric dimension -> score 1-5."""
    reviewed: bool = False

    def to_scoring(self, bank: ContentBank) -> ScoringSession:
        problem = bank.problems[self.problem_id]
        transcript = [
            TranscriptSegment(
                seq=i,
                speaker="kai" if who == "kai" else "candidate",
                text=text,
                created_ms=i * LINE_EVERY_MS,
            )
            for i, (who, text) in enumerate(self.transcript)
        ]
        boards = [
            BoardRevision(rev=i + 1, graph=b.graph, created_ms=b.at_s * 1000)
            for i, b in enumerate(self.boards)
        ]
        phases = [PhaseRecord(seq=0, phase=Phase.INTRO, event="start", reason="start", at_ms=0)]
        phases += [
            PhaseRecord(seq=i + 1, phase=p, event="advance", reason="signal", at_ms=at * 1000)
            for i, (p, at) in enumerate(self.phases)
        ]
        revealed = [
            RequirementRecord(
                number=n, text=problem.requirements_hidden[n - 1], revealed_ms=at * 1000
            )
            for n, at in self.revealed
        ]
        return ScoringSession(problem, transcript, boards, phases, revealed)


def load_eval_sessions(path: Path) -> list[EvalSession]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [EvalSession.model_validate(s) for s in raw]


def check_eval_sessions(sessions: list[EvalSession], bank: ContentBank) -> list[str]:
    """Content errors (unknown problem, reference not matching the rubric, bad requirement)."""
    errors = []
    ids = [s.id for s in sessions]
    errors += [f"duplicate id {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    for s in sessions:
        problem = bank.problems.get(s.problem_id)
        if problem is None:
            errors.append(f"{s.id}: unknown problem {s.problem_id}")
            continue
        dims = {d.id for d in bank.rubrics[problem.rubric].dimensions}
        if set(s.reference) != dims:
            errors.append(f"{s.id}: reference must score exactly {sorted(dims)}")
        if any(not 1 <= v <= 5 for v in s.reference.values()):
            errors.append(f"{s.id}: reference scores must be 1-5")
        if any(not 1 <= n <= len(problem.requirements_hidden) for n, _ in s.revealed):
            errors.append(f"{s.id}: revealed requirement number out of range")
    return errors


@dataclass(frozen=True)
class Outcome:
    session: EvalSession
    debrief: Debrief | None
    error: str | None
    cost_usd: float

    def diffs(self) -> dict[str, int]:
        """Model minus reference, per dimension (empty when scoring failed)."""
        if self.debrief is None:
            return {}
        got = {s.dimension: s.score for s in self.debrief.scores}
        return {d: got[d] - ref for d, ref in self.session.reference.items() if d in got}


def agreement(outcomes: list[Outcome]) -> tuple[int, int]:
    """(dimensions within +-1, dimensions compared). A failed scoring run counts as all misses."""
    within = total = 0
    for o in outcomes:
        diffs = o.diffs()
        total += len(o.session.reference)
        within += sum(1 for d in diffs.values() if abs(d) <= 1)
    return within, total


async def _run(
    config: LLMConfig, site: CallSiteConfig, bank: ContentBank, sessions: list[EvalSession]
) -> list[Outcome]:
    provider = config.providers[site.provider]
    api_key = os.environ.get(provider.api_key_env)
    if not api_key:
        raise SystemExit(f"{provider.api_key_env} is not set")
    outcomes = []
    async with AsyncOpenAI(base_url=provider.base_url, api_key=api_key, max_retries=6) as client:
        for s in sessions:  # one at a time: scoring calls are large and free tiers are small
            scoring = s.to_scoring(bank)
            rubric = bank.rubrics[scoring.problem.rubric]
            r = await score_session([(client, site)], rubric, scoring)
            cost = sum(
                config.cost_usd(
                    c.provider,
                    c.model,
                    input_tokens=c.input_tokens,
                    cached_input_tokens=c.cached_input_tokens,
                    output_tokens=c.output_tokens,
                )
                or 0.0
                for c in r.calls
            )
            outcome = Outcome(s, r.value, r.error, cost)
            outcomes.append(outcome)
            _print_session(outcome)
    return outcomes


def _print_session(o: Outcome) -> None:
    tag = "" if o.session.reviewed else "  (reference not reviewed)"
    print(f"\n{o.session.id}  [{o.session.problem_id}]{tag}")
    if o.debrief is None:
        print(f"  scoring failed: {o.error}")
        return
    got = {s.dimension: s.score for s in o.debrief.scores}
    for dim, ref in o.session.reference.items():
        diff = got[dim] - ref
        mark = "ok " if abs(diff) <= 1 else "OFF"
        print(f"  {mark} {dim:<24} model {got[dim]}  reference {ref}  ({diff:+d})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", nargs="*", help="session ids to run (default: all)")
    parser.add_argument("--model", help="provider:model (default: scoring call site)")
    parser.add_argument("--effort", choices=["low", "medium", "high"])
    parser.add_argument("--sessions", type=Path, default=Path("evals/scoring_sessions.yaml"))
    parser.add_argument("--content", type=Path, default=Path("content"))
    parser.add_argument("--out", type=Path, default=Path("evals-out/scoring.json"))
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]  # Windows consoles

    config = load_llm_config()
    site = config.call_sites[CallSite.SCORING]
    if args.model:
        provider, _, model = args.model.partition(":")
        site = site.model_copy(update={"provider": provider, "model": model})
    if args.effort:
        site = site.model_copy(update={"reasoning_effort": args.effort})
    bank = load_content(args.content)
    sessions = load_eval_sessions(args.sessions)
    if errors := check_eval_sessions(sessions, bank):
        raise SystemExit("invalid eval sessions:\n" + "\n".join(errors))
    if args.only:
        sessions = [s for s in sessions if s.id in set(args.only)]

    outcomes = asyncio.run(_run(config, site, bank, sessions))

    print()
    for label, group in (
        ("reviewed", [o for o in outcomes if o.session.reviewed]),
        ("unreviewed", [o for o in outcomes if not o.session.reviewed]),
    ):
        within, total = agreement(group)
        if total:
            print(f"{label:<11} {within}/{total} dimensions within +-1 ({within / total:.0%})")
    cost = sum(o.cost_usd for o in outcomes)
    print(f"scorer: {site.provider}/{site.model}  cost: ${cost:.4f}")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(
            [
                {
                    "id": o.session.id,
                    "reviewed": o.session.reviewed,
                    "reference": o.session.reference,
                    "model": o.debrief.model_dump(mode="json") if o.debrief else None,
                    "error": o.error,
                }
                for o in outcomes
            ],
            indent=2,
        ),
        encoding="utf-8",
    )
    reviewed = [o for o in outcomes if o.session.reviewed]
    within, total = agreement(reviewed)
    if total and within / total < AGREEMENT_BAR:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
