import asyncio
from typing import Any, cast

from interview_agent.observer_runner import ObserverRunner


def test_a_burst_of_edits_is_observed_once_after_the_board_settles() -> None:
    async def scenario() -> int:
        runner = ObserverRunner(
            client=cast(Any, None),
            site=cast(Any, None),
            system_prompt="",
            board=cast(Any, None),
            queue=cast(Any, None),
            recorder=cast(Any, None),
            settle_s=0.5,
        )
        calls = 0
        observed = asyncio.Event()

        async def fake_observe() -> None:
            nonlocal calls
            calls += 1
            observed.set()

        runner.observe_once = fake_observe  # type: ignore[method-assign,assignment]
        runner.start()
        # Edits ~20 ms apart, far inside the 500 ms settle window even on a busy CI machine.
        for _ in range(5):
            runner.notify()
            await asyncio.sleep(0.02)
        assert calls == 0  # still drawing
        await asyncio.wait_for(observed.wait(), timeout=5)
        await asyncio.sleep(0.6)  # one more settle window: no second call without new edits
        await runner.aclose()
        return calls

    assert asyncio.run(scenario()) == 1
