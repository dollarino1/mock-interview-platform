import pytest
from interview_agent.observations import (
    BOARD_IDLE_S,
    DRAWING_S,
    EXPIRE_S,
    PROACTIVE_GAP_S,
    ObservationQueue,
    Queued,
    TurnPolicy,
    addressed_to_kai,
)
from interview_core.observer import Observation, Priority
from interview_core.problem import Level


def _q(priority: Priority, at: float = 0.0, text: str = "o") -> Queued:
    obs = Observation(notable=True, observation=text, suggested_question="q?", priority=priority)
    return Queued(rev=1, observation=obs, queued_at=at)


def test_low_priority_and_not_notable_are_never_queued() -> None:
    queue = ObservationQueue()
    assert not queue.push(_q(Priority.LOW))
    assert not queue.push(Queued(rev=1, observation=Observation(notable=False), queued_at=0))
    assert queue.peek(0) is None


def test_newest_replaces_pending_and_take_records_it_as_raised() -> None:
    queue = ObservationQueue()
    queue.push(_q(Priority.HIGH, text="old"))
    queue.push(_q(Priority.MEDIUM, text="new"))
    assert queue.take(1, min_priority=Priority.HIGH) is None  # medium isn't enough to interrupt
    item = queue.take(1)
    assert item is not None and item.observation.observation == "new"
    assert queue.raised == ["new"] and queue.peek(1) is None


def test_pending_expires() -> None:
    queue = ObservationQueue()
    queue.push(_q(Priority.HIGH, at=0))
    assert queue.take(EXPIRE_S + 1) is None


def test_proactive_needs_quiet_for_the_level_threshold() -> None:
    policy = TurnPolicy(Level.HARD)  # 5 s
    assert not policy.proactive_due(100)  # Kai hasn't opened yet
    policy.agent_state("speaking", 0)
    policy.agent_state("listening", 10)
    assert not policy.proactive_due(14)
    assert policy.proactive_due(15)

    policy.user_state("speaking", 16)
    assert not policy.proactive_due(30)  # never while the candidate talks
    policy.user_state("listening", 30)
    assert not policy.proactive_due(34) and policy.proactive_due(35)


def test_proactive_rate_limit() -> None:
    policy = TurnPolicy(Level.EASY)  # 8 s
    policy.agent_state("listening", 0)
    assert policy.proactive_due(8)
    policy.spoke_proactively(8)
    policy.agent_state("speaking", 8)
    policy.agent_state("listening", 12)
    assert not policy.proactive_due(8 + PROACTIVE_GAP_S - 1)
    assert policy.proactive_due(8 + PROACTIVE_GAP_S)


def test_take_with_rev_only_returns_an_observation_about_that_board() -> None:
    queue = ObservationQueue()
    queue.push(_q(Priority.HIGH))  # made from rev 1
    assert queue.take(1, min_priority=Priority.HIGH, rev=2) is None  # board moved on
    assert queue.take(1, min_priority=Priority.HIGH, rev=1) is not None


def test_proactive_waits_for_the_board_to_go_idle() -> None:
    policy = TurnPolicy(Level.HARD)  # 5 s of silence
    policy.agent_state("listening", 0)
    policy.board_changed(10)  # silent, but drawing
    assert not policy.proactive_due(15)
    assert not policy.proactive_due(10 + BOARD_IDLE_S - 1)
    assert policy.proactive_due(10 + BOARD_IDLE_S)


@pytest.mark.parametrize(
    "text",
    [
        "Can you remind me what we're designing?",
        "kai, is that enough detail",
        "what about the read path",
        "Okay, that's it for the high-level design.",
        "Does that make sense",
    ],
)
def test_addressed_to_kai(text: str) -> None:
    assert addressed_to_kai(text)


@pytest.mark.parametrize(
    "text",
    ["Right. Right.", "and", "Probably I start with a client.", "Thank you.", "I'm sorry."],
)
def test_thinking_aloud_is_not_addressed_to_kai(text: str) -> None:
    assert not addressed_to_kai(text)


def test_held_turns_get_one_catch_up_after_drawing_and_talking_stop() -> None:
    policy = TurnPolicy(Level.EASY)  # 8 s of silence
    policy.agent_state("listening", 0)
    policy.board_changed(10)
    assert policy.drawing(10 + DRAWING_S - 1)
    policy.owe("catch up")  # Kai stayed quiet on a thinking-aloud turn
    policy.owe("catch up")  # a second held turn owes nothing extra
    assert not policy.owed_due(15)  # still drawing
    assert not policy.owed_due(10 + DRAWING_S - 1)
    assert policy.owed_due(10 + DRAWING_S)  # quiet >= 8 s and the board idle
    assert policy.take_owed() == "catch up"
    policy.spoke_proactively(10 + DRAWING_S)
    assert not policy.owed_due(60)  # owed reply was given
    assert not policy.proactive_due(60)  # and it counts toward the proactive gap


def test_a_normal_reply_settles_what_is_owed() -> None:
    policy = TurnPolicy(Level.EASY)
    policy.agent_state("listening", 0)
    policy.owe("catch up")
    policy.replied()
    assert not policy.owed_due(100)


def test_owed_replies_are_combined_into_one() -> None:
    policy = TurnPolicy(Level.HARD)
    policy.agent_state("listening", 0)
    policy.owe("catch up")
    policy.owe("phase moved on")
    assert policy.owed_due(10)
    assert policy.take_owed() == "catch up\nphase moved on"
    assert not policy.owed_due(20)


def test_stuck_needs_silence_and_an_idle_board_for_the_level_hint_time() -> None:
    easy = TurnPolicy(Level.EASY)  # hint after 60 s
    easy.agent_state("listening", 0)
    easy.board_changed(30)
    assert not easy.stuck(70)  # quiet 70 s, but drew 40 s ago
    assert easy.stuck(90)
    hard = TurnPolicy(Level.HARD)  # no hints at this level
    hard.agent_state("listening", 0)
    assert not hard.stuck(10_000)
