from interview_core.leaks import asks_question, giveaways, volunteered


def test_giveaway_only_when_kai_names_it_first() -> None:
    terms = ["Bloom filter", "simhash", "base62"]
    assert giveaways("You could use a Bloom filter for that.", terms, []) == ["Bloom filter"]
    assert giveaways("Why a bloom filter?", terms, ["I'd use a Bloom filter."]) == []
    assert giveaways("How will you detect duplicates?", terms, []) == []  # probing is fine
    assert giveaways("Base-62 or base 62 codes?", terms, []) == ["base62"]  # spacing variants


def test_giveaway_is_whole_word() -> None:
    assert giveaways("Not a lot of OT here", ["OT"], []) == ["OT"]
    assert giveaways("Nothing to see", ["OT"], []) == []  # "nOThing" isn't "OT"


def test_questions_and_volunteered_reveals() -> None:
    assert asks_question("Is there a limit per site?")
    assert asks_question("tell me about latency targets")
    assert not asks_question("Messages should show up in the right order.")
    assert volunteered([2], "Messages should show up in the right order.") == [2]
    assert volunteered([2], "How fast must messages arrive?") == []
    assert volunteered([], "anything") == []
    assert volunteered([1], None) == [1]  # revealed in the opening turn, before any question
