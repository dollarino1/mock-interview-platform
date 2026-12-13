"""Board Observer eval: replay evals/board_scenarios.yaml against the observer call site.

Phase 2 exit bar: with --runs 5, every `raise` scenario passes in at least 4 of 5 runs, and
`quiet` scenarios stay quiet. Uses the observer model from llm_config.yaml unless --model is given.

Usage:
  uv run --env-file .env python -m interview_core.scripts.eval_observer [--runs 5] \\
      [--model groq:openai/gpt-oss-120b] [--effort medium]
"""

import argparse
import asyncio
import io
import math
import os
import sys
from pathlib import Path
from typing import Literal

import yaml
from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict, Field

from interview_core.board_diff import describe_diff, diff_graphs
from interview_core.content import ContentBank, load_content
from interview_core.graph import DesignGraph
from interview_core.llm import CallSite, CallSiteConfig, LLMConfig, load_llm_config
from interview_core.observer import (
    Observation,
    ObserverResult,
    Priority,
    TranscriptLine,
    observe,
    render_observer_input,
    render_observer_prompt,
)


class _Line(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    speaker: Literal["candidate", "kai"]
    text: str


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    problem_id: str
    transcript: list[_Line] = Field(default_factory=list)
    before: DesignGraph
    after: DesignGraph
    expect: Literal["raise", "quiet"]
    keywords: list[str] = Field(default_factory=list)


def load_scenarios(path: Path) -> list[Scenario]:
    return [Scenario.model_validate(s) for s in yaml.safe_load(path.read_text(encoding="utf-8"))]


def passed(s: Scenario, o: Observation | None) -> bool:
    raised = o is not None and o.notable and o.priority != Priority.LOW
    if s.expect == "quiet":
        return o is not None and not raised
    if not raised:
        return False
    assert o is not None
    text = f"{o.observation} {o.suggested_question}".lower()
    return any(k.lower() in text for k in s.keywords)


def bad_dimension(o: Observation | None, dims: set[str]) -> bool:
    """A notable finding whose rubric_dimension is set but isn't one of the rubric's ids."""
    return (
        o is not None
        and o.notable
        and o.rubric_dimension is not None
        and (o.rubric_dimension not in dims)
    )


def observer_input(s: Scenario) -> str:
    diff = diff_graphs(s.before, s.after)
    return render_observer_input(
        rev=2,
        graph=s.after,
        changes=describe_diff(diff, s.before, s.after),
        transcript=[TranscriptLine(t.speaker, t.text) for t in s.transcript],
        already_raised=[],
    )


async def _run(
    config: LLMConfig,
    site: CallSiteConfig,
    bank: ContentBank,
    scenarios: list[Scenario],
    runs: int,
    concurrency: int,
) -> int:
    provider = config.providers[site.provider]
    api_key = os.environ.get(provider.api_key_env)
    if not api_key:
        raise SystemExit(f"{provider.api_key_env} is not set")
    failures = 0
    off_rubric = 0
    total_cost = 0.0
    # Free-tier TPM limits are small: cap in-flight calls and let the SDK back off on 429
    # (it honours retry-after), so the eval measures the observer, not the quota.
    limit = asyncio.Semaphore(concurrency)
    async with AsyncOpenAI(base_url=provider.base_url, api_key=api_key, max_retries=8) as client:

        async def one(system: str, user: str) -> ObserverResult:
            async with limit:
                return await observe([(client, site)], system=system, user=user)

        for s in scenarios:
            problem = bank.problems[s.problem_id]
            system = render_observer_prompt(problem, bank.rubrics[problem.rubric])
            results = await asyncio.gather(*(one(system, observer_input(s)) for _ in range(runs)))
            ok = sum(passed(s, r.observation) for r in results)
            dims = {d.id for d in bank.rubrics[problem.rubric].dimensions}
            off_rubric += sum(1 for r in results if bad_dimension(r.observation, dims))
            for r in results:
                for c in r.calls:
                    total_cost += (
                        config.cost_usd(
                            c.provider,
                            c.model,
                            input_tokens=c.input_tokens,
                            cached_input_tokens=c.cached_input_tokens,
                            output_tokens=c.output_tokens,
                        )
                        or 0.0
                    )
            need = runs if s.expect == "quiet" else math.ceil(0.8 * runs)
            verdict = "PASS" if ok >= need else "FAIL"
            failures += verdict == "FAIL"
            print(f"{verdict}  {s.id:<32} {ok}/{runs} (need {need})")
            for r in results:
                o = r.observation
                summary = (
                    r.error
                    if o is None
                    else f"[{o.priority}] {o.observation} | {o.suggested_question}"
                )
                print(f"      {'notable' if o and o.notable else '-':<8} {summary}")
    # Relevance: a finding tagged with a dimension that isn't in the rubric can't feed the debrief.
    print(f"\nfindings tagged with a dimension outside the rubric: {off_rubric}")
    print(f"observer: {site.provider}/{site.model}  cost: ${total_cost:.4f}")
    return failures


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--model", help="provider:model (default: observer call site)")
    parser.add_argument("--effort", choices=["low", "medium", "high"])
    parser.add_argument(
        "--concurrency", type=int, default=2, help="max in-flight calls (raise on paid tiers)"
    )
    parser.add_argument("--scenarios", type=Path, default=Path("evals/board_scenarios.yaml"))
    parser.add_argument("--content", type=Path, default=Path("content"))
    args = parser.parse_args()
    # Model output contains characters like U+2011; the Windows console defaults to cp1252.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")

    config = load_llm_config()
    site = config.call_sites[CallSite.OBSERVER]
    if args.model:
        provider, _, model = args.model.partition(":")
        site = site.model_copy(update={"provider": provider, "model": model})
    if args.effort:
        site = site.model_copy(update={"reasoning_effort": args.effort})
    bank = load_content(args.content)
    scenarios = load_scenarios(args.scenarios)
    failures = asyncio.run(_run(config, site, bank, scenarios, args.runs, args.concurrency))
    raise SystemExit(1 if failures else 0)


if __name__ == "__main__":
    main()
