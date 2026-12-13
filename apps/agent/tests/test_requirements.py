from interview_agent.requirements import RevealedRequirements

HIDDEN = ["Custom aliases are optional", "Links can expire", "Redirect latency p99 < 50 ms"]


def test_on_ask_starts_empty_and_records_in_reveal_order() -> None:
    r = RevealedRequirements(HIDDEN, "on_ask")
    assert r.status().revealed == []
    assert r.reveal(2).startswith("Recorded")
    r.reveal(1)
    r.reveal(2)  # twice: no duplicate
    assert r.status().revealed == ["Links can expire", "Custom aliases are optional"]
    assert r.count == 2


def test_unknown_numbers_are_refused() -> None:
    r = RevealedRequirements(HIDDEN, "on_ask")
    assert "no hidden requirement 4" in r.reveal(4)
    assert "no hidden requirement 0" in r.reveal(0)
    assert r.count == 0


def test_upfront_shows_everything_from_the_start() -> None:
    assert RevealedRequirements(HIDDEN, "upfront").status().revealed == HIDDEN
