from interview_agent.requirements import RevealedRequirements

HIDDEN = ["Custom aliases are optional", "Links can expire", "Redirect latency p99 < 50 ms"]


def _ms(t: float) -> int:
    return int(t * 1000)


def test_on_ask_starts_empty_and_records_in_reveal_order() -> None:
    r = RevealedRequirements(HIDDEN, "on_ask", start=0)
    assert r.status().revealed == []
    assert r.reveal(2, 10).startswith("Recorded")
    r.reveal(1, 20)
    r.reveal(2, 30)  # twice: no duplicate
    assert r.status().revealed == ["Links can expire", "Custom aliases are optional"]
    assert r.count == 2


def test_unknown_numbers_are_refused() -> None:
    r = RevealedRequirements(HIDDEN, "on_ask", start=0)
    assert "no hidden requirement 4" in r.reveal(4, 1)
    assert "no hidden requirement 0" in r.reveal(0, 1)
    assert r.count == 0 and r.drain_new(_ms) == []


def test_upfront_shows_everything_from_the_start() -> None:
    r = RevealedRequirements(HIDDEN, "upfront", start=5)
    assert r.status().revealed == HIDDEN
    assert [(x.number, x.revealed_ms) for x in r.drain_new(_ms)] == [
        (1, 5000),
        (2, 5000),
        (3, 5000),
    ]


def test_new_reveals_are_drained_once_with_their_time() -> None:
    r = RevealedRequirements(HIDDEN, "on_ask", start=0)
    r.reveal(3, 12.5)
    [record] = r.drain_new(_ms)
    assert (record.number, record.text, record.revealed_ms) == (3, HIDDEN[2], 12500)
    r.reveal(3, 20)  # already revealed: nothing new
    assert r.drain_new(_ms) == []


def test_restored_reveals_are_not_recorded_again() -> None:
    r = RevealedRequirements(HIDDEN, "on_ask", start=0)
    r.restore([2])
    assert r.status().revealed == ["Links can expire"] and r.drain_new(_ms) == []
    upfront = RevealedRequirements(HIDDEN, "upfront", start=0)
    upfront.restore([1, 2])  # the first agent recorded 1 and 2 before it dropped
    assert [x.number for x in upfront.drain_new(_ms)] == [3]  # only the unrecorded one
