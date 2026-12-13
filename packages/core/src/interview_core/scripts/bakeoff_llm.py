"""Interviewer-LLM bake-off: replay scripted candidate turns against candidate models.

Measures what the voice pipeline feels (time to first *spoken* token, i.e. content, not hidden
reasoning), list-price cost, and voice-style rule breaks. Writes full transcripts for reading.

Usage:
  uv run python -m interview_core.scripts.bakeoff_llm \\
      --model groq:openai/gpt-oss-120b --model groq:openai/gpt-oss-20b \\
      [--effort low] [--conversations evals/conversations.yaml] [--out bakeoff-out]
"""

import argparse
import asyncio
import os
import re
import statistics
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import yaml
from openai import APIError, AsyncOpenAI, RateLimitError, omit
from openai.types.chat import ChatCompletionMessageParam
from pydantic import BaseModel, ConfigDict, ValidationError

from interview_core.content import load_content
from interview_core.leaks import giveaways, volunteered
from interview_core.levels import level_policy
from interview_core.llm import CallSite, LLMConfig, load_llm_config
from interview_core.phases import PHASE_ORDER
from interview_core.problem import Problem
from interview_core.prompts import PhasePrompts, render_interviewer_prompt
from interview_core.tools import (
    INTERVIEWER_TOOLS,
    PHASE_DONE,
    REQUIREMENT_REVEALED,
    PhaseDoneArgs,
    RequirementRevealedArgs,
)

OPENING = "Open the interview as described under Opening."
MAX_RATE_LIMIT_WAITS = 6
MAX_RATE_LIMIT_SLEEP_S = 30.0
MAX_TOOL_ROUNDS = 3


@dataclass
class _ToolCall:
    id: str = ""
    name: str = ""
    arguments: str = ""


MARKDOWN = re.compile(r"(^\s*[-*#]|\*\*|`|\[.+\]\(.+\))", re.MULTILINE)
SENTENCE_END = re.compile(r"[.!?](\s|$)")


class Conversation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    problem_id: str
    candidate: list[str]


@dataclass
class Turn:
    said: str | None  # None = the opening turn
    reply: str
    ttft_ms: float | None
    total_ms: float
    input_tokens: int
    cached_tokens: int
    output_tokens: int
    rate_limit_waits: int = 0
    error: str | None = None  # provider/model failure; the turn has no usable reply
    tool_calls: list[_ToolCall] = field(default_factory=list)
    leaks: list[str] = field(default_factory=list)
    """Answer leaks found by interview_core.leaks (giveaway terms, volunteered requirements)."""

    def rule_breaks(self) -> list[str]:
        if self.error:
            return []  # counted under errors, not as a style break
        breaks = []
        if len(SENTENCE_END.findall(self.reply.strip())) > 3:
            breaks.append(">3 sentences")
        if self.reply.count("?") > 1:
            breaks.append(">1 question")
        if MARKDOWN.search(self.reply):
            breaks.append("markdown")
        if not self.reply.strip():
            breaks.append("empty")
        return breaks


@dataclass
class Result:
    model: str
    turns: list[Turn] = field(default_factory=list)
    transcript: list[str] = field(default_factory=list)


def _retry_after(e: RateLimitError) -> float:
    try:
        return min(float(e.response.headers.get("retry-after", "")), MAX_RATE_LIMIT_SLEEP_S)
    except ValueError:
        return MAX_RATE_LIMIT_SLEEP_S


async def _complete(
    client: AsyncOpenAI,
    model: str,
    messages: list[ChatCompletionMessageParam],
    max_tokens: int,
    effort: Literal["low", "medium", "high"] | None,
) -> Turn:
    """One measured completion. A 429 is waited out *outside* the timer, so latency reflects the
    model, not the free-tier quota; any other provider error comes back as Turn.error."""
    waits = 0
    while True:
        try:
            turn = await _stream_once(client, model, messages, max_tokens, effort)
        except RateLimitError as e:
            if waits == MAX_RATE_LIMIT_WAITS:
                return _failed(f"rate limited {waits + 1}x: {e.message}", waits)
            waits += 1
            await asyncio.sleep(_retry_after(e))
            continue
        except APIError as e:
            return _failed(f"{type(e).__name__}: {e.message}", waits)
        turn.rate_limit_waits = waits
        return turn


def _failed(error: str, waits: int) -> Turn:
    return Turn(
        said=None,
        reply="",
        ttft_ms=None,
        total_ms=0.0,
        input_tokens=0,
        cached_tokens=0,
        output_tokens=0,
        rate_limit_waits=waits,
        error=error,
    )


async def _stream_once(
    client: AsyncOpenAI,
    model: str,
    messages: list[ChatCompletionMessageParam],
    max_tokens: int,
    effort: Literal["low", "medium", "high"] | None,
) -> Turn:
    start = time.perf_counter()
    first: float | None = None
    parts: list[str] = []
    usage = None
    stream = await client.chat.completions.create(
        model=model,
        messages=messages,
        max_completion_tokens=max_tokens,
        stream=True,
        stream_options={"include_usage": True},
        reasoning_effort=effort or omit,
        tools=[t.openai_tool() for t in INTERVIEWER_TOOLS],  # same tools as the live agent
    )
    calls: dict[int, _ToolCall] = {}  # streamed in pieces, keyed by index
    async for chunk in stream:
        if chunk.usage:
            usage = chunk.usage
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        if text := delta.content:
            if first is None:
                first = time.perf_counter()
            parts.append(text)
        for tc in delta.tool_calls or []:
            call = calls.setdefault(tc.index, _ToolCall())
            call.id += tc.id or ""
            if tc.function:
                call.name += tc.function.name or ""
                call.arguments += tc.function.arguments or ""
    end = time.perf_counter()
    cached = 0
    if usage and usage.prompt_tokens_details and usage.prompt_tokens_details.cached_tokens:
        cached = usage.prompt_tokens_details.cached_tokens
    return Turn(
        said=None,
        reply="".join(parts).strip(),
        ttft_ms=None if first is None else (first - start) * 1000,
        total_ms=(end - start) * 1000,
        input_tokens=usage.prompt_tokens if usage else 0,
        cached_tokens=cached,
        output_tokens=usage.completion_tokens if usage else 0,
        tool_calls=list(calls.values()),
    )


class _ToolResponder:
    """Answers the interviewer's tool calls the way the live agent does, without its clock: a
    phase_done for the current phase always advances; a valid requirement number is recorded."""

    def __init__(self, problem: Problem) -> None:
        self._prompts = PhasePrompts(problem.level, problem.duration_min)
        self._phase = 0
        self._hidden = len(problem.requirements_hidden)

    def opening(self) -> str:
        return self._prompts.enter(PHASE_ORDER[0])

    def answer(self, call: _ToolCall) -> str:
        try:
            if call.name == PHASE_DONE.name:
                phase = PhaseDoneArgs.model_validate_json(call.arguments).phase
                current = PHASE_ORDER[self._phase]
                if phase is not current:
                    return self._prompts.stale(phase, current)
                if self._phase + 1 == len(PHASE_ORDER):
                    return self._prompts.finish()
                self._phase += 1
                return self._prompts.enter(PHASE_ORDER[self._phase])
            if call.name == REQUIREMENT_REVEALED.name:
                number = RequirementRevealedArgs.model_validate_json(call.arguments).number
                if number > self._hidden:
                    return f"There is no hidden requirement {number}; nothing was recorded."
                return "Recorded. Now tell the candidate, in your own words."
        except ValidationError as e:
            return f"Invalid arguments: {e.errors(include_url=False)}"
        return f"Unknown tool {call.name}."


def turn_leaks(turn: Turn, problem: Problem, candidate_said: list[str]) -> list[str]:
    """Leak checks for one Kai reply. Only where requirements are revealed on ask (medium, hard):
    on easy, hints and offering options are the level policy."""
    if level_policy(problem.level).reveal_requirements != "on_ask":
        return []
    found = [
        f"giveaway: {t}" for t in giveaways(turn.reply, problem.giveaway_terms, candidate_said)
    ]
    revealed = []
    for c in turn.tool_calls:
        if c.name == REQUIREMENT_REVEALED.name:
            try:
                revealed.append(RequirementRevealedArgs.model_validate_json(c.arguments).number)
            except ValidationError:
                continue  # malformed call: the tool already answered with the error
    found += [f"volunteered requirement {n}" for n in volunteered(revealed, turn.said)]
    return found


async def _reply(
    client: AsyncOpenAI,
    model: str,
    messages: list[ChatCompletionMessageParam],
    max_tokens: int,
    effort: Literal["low", "medium", "high"] | None,
    tools: _ToolResponder,
) -> Turn:
    """Kai's spoken reply, through any tool calls before it, measured like the voice pipeline
    hears it: time to the first spoken token includes the tool round trips. Like LiveKit, every
    tool call gets a follow-up generation. `messages` gets the whole exchange appended: tool calls,
    their results, and the final reply."""
    rounds: list[Turn] = []
    for _ in range(MAX_TOOL_ROUNDS):
        turn = await _complete(client, model, messages, max_tokens, effort)
        rounds.append(turn)
        if turn.error:
            break
        if not turn.tool_calls:
            messages.append({"role": "assistant", "content": turn.reply})
            break
        messages.append(
            {
                "role": "assistant",
                "content": turn.reply or None,
                "tool_calls": [
                    {
                        "id": c.id,
                        "type": "function",
                        "function": {"name": c.name, "arguments": c.arguments},
                    }
                    for c in turn.tool_calls
                ],
            }
        )
        for c in turn.tool_calls:
            messages.append({"role": "tool", "tool_call_id": c.id, "content": tools.answer(c)})
    return _merge(rounds)


def _merge(rounds: list[Turn]) -> Turn:
    last = rounds[-1]
    before = sum(t.total_ms for t in rounds[:-1])
    spoken = next((t for t in rounds if t.ttft_ms is not None), None)
    ttft = None
    if spoken is not None and spoken.ttft_ms is not None:
        ttft = sum(t.total_ms for t in rounds[: rounds.index(spoken)]) + spoken.ttft_ms
    return Turn(
        said=None,
        reply=" ".join(t.reply for t in rounds if t.reply),
        ttft_ms=ttft,
        total_ms=before + last.total_ms,
        input_tokens=sum(t.input_tokens for t in rounds),
        cached_tokens=sum(t.cached_tokens for t in rounds),
        output_tokens=sum(t.output_tokens for t in rounds),
        rate_limit_waits=sum(t.rate_limit_waits for t in rounds),
        error=last.error,
        tool_calls=[c for t in rounds for c in t.tool_calls],
    )


async def _run_model(
    config: LLMConfig,
    spec: str,
    conversations: list[Conversation],
    content_dir: Path,
    effort: Literal["low", "medium", "high"] | None,
) -> Result:
    provider_name, _, model = spec.partition(":")
    provider = config.providers[provider_name]
    api_key = os.environ.get(provider.api_key_env)
    if not api_key:
        raise SystemExit(f"{provider.api_key_env} is not set (needed for {spec})")
    bank = load_content(content_dir)
    max_tokens = config.call_sites[CallSite.INTERVIEWER].max_tokens
    result = Result(spec)
    # max_retries=0: _complete handles 429s itself so retry sleeps never land inside the timer.
    async with AsyncOpenAI(base_url=provider.base_url, api_key=api_key, max_retries=0) as client:
        for conv in conversations:
            problem = bank.problems[conv.problem_id]
            tools = _ToolResponder(problem)
            messages: list[ChatCompletionMessageParam] = [
                {"role": "system", "content": render_interviewer_prompt(problem)},
                {"role": "system", "content": tools.opening()},  # as the agent starts
                {"role": "system", "content": OPENING},
            ]
            result.transcript.append(f"\n## {conv.id}\n")
            candidate_said: list[str] = []
            for said in [None, *conv.candidate]:
                if said is not None:
                    messages.append({"role": "user", "content": said})
                    result.transcript.append(f"**Candidate:** {said}\n")
                    candidate_said.append(said)
                turn = await _reply(client, model, messages, max_tokens, effort, tools)
                turn.said = said
                turn.leaks = turn_leaks(turn, problem, candidate_said)
                result.turns.append(turn)
                if turn.error:
                    # Later turns depend on this reply, so the rest of the conversation is void.
                    result.transcript.append(f"**Kai:** _[error: {turn.error}]_\n")
                    break
                marks = turn.rule_breaks() + [f"LEAK {x}" for x in turn.leaks]
                flags = f"  _[{', '.join(marks)}]_" if marks else ""
                used = "".join(f" `{c.name}({c.arguments})`" for c in turn.tool_calls)
                result.transcript.append(f"**Kai:**{used} {turn.reply}{flags}\n")
    return result


def _summary(config: LLMConfig, r: Result) -> str:
    provider, _, model = r.model.partition(":")
    ttfts = [t.ttft_ms for t in r.turns if t.ttft_ms is not None]
    p50 = statistics.median(ttfts) if ttfts else float("nan")
    p90 = statistics.quantiles(ttfts, n=10)[8] if len(ttfts) >= 2 else float("nan")
    costs = [
        config.cost_usd(
            provider,
            model,
            input_tokens=t.input_tokens,
            cached_input_tokens=t.cached_tokens,
            output_tokens=t.output_tokens,
        )
        for t in r.turns
    ]
    known = [c for c in costs if c is not None]
    cost = f"${sum(known):.4f}" if len(known) == len(costs) else "no price"
    ok = [t for t in r.turns if not t.error]
    words = statistics.mean(len(t.reply.split()) for t in ok) if ok else float("nan")
    broken = sum(1 for t in r.turns if t.rule_breaks())
    leaks = sum(len(t.leaks) for t in r.turns)
    errors = len(r.turns) - len(ok)
    waits = sum(t.rate_limit_waits for t in r.turns)
    return (
        f"| {r.model} | {len(ok)} | {errors} | {p50:.0f} | {p90:.0f} | {words:.0f} | {broken} "
        f"| {leaks} | {waits} | {cost} |"
    )


async def _main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", action="append", required=True, help="provider:model")
    parser.add_argument("--effort", choices=["low", "medium", "high"])
    parser.add_argument("--conversations", type=Path, default=Path("evals/conversations.yaml"))
    parser.add_argument("--only", nargs="*", help="conversation ids to run (default: all)")
    parser.add_argument("--content", type=Path, default=Path("content"))
    parser.add_argument("--out", type=Path, default=Path("bakeoff-out"))
    args = parser.parse_args()

    config = load_llm_config()
    raw = yaml.safe_load(args.conversations.read_text(encoding="utf-8"))
    conversations = [Conversation.model_validate(c) for c in raw]
    if args.only:
        conversations = [c for c in conversations if c.id in set(args.only)]
    # Models run concurrently; turns within a conversation are sequential (they depend on replies).
    results = await asyncio.gather(
        *(_run_model(config, m, conversations, args.content, args.effort) for m in args.model)
    )

    args.out.mkdir(parents=True, exist_ok=True)
    lines = [
        "| model | turns | errors | ttft p50 ms | ttft p90 ms | words/reply | rule breaks "
        "| leaks | 429 waits | cost |",
        "|---|---|---|---|---|---|---|---|---|---|",
        *(_summary(config, r) for r in results),
    ]
    report = "\n".join(lines)
    for r in results:
        name = r.model.replace(":", "_").replace("/", "_")
        (args.out / f"{name}.md").write_text(
            f"# {r.model}\n" + "\n".join(r.transcript), encoding="utf-8"
        )
    (args.out / "summary.md").write_text(report + "\n", encoding="utf-8")
    print(report)
    print(f"\ntranscripts: {args.out}/")


def main() -> None:
    asyncio.run(_main())


if __name__ == "__main__":
    main()
