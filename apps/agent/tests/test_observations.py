from interview_agent.observations import (
    EXPIRE_S,
    PROACTIVE_GAP_S,
    ObservationQueue,
    Queued,
    TurnPolicy,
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
