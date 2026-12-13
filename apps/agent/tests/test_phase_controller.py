from interview_agent.phase_controller import PhaseController, PhaseEvent
from interview_core.phases import Phase
from interview_core.problem import Level

# Easy, 35 min: intro 60 s, requirements 300 s, estimation 180 s (optional), high level 720 s,
# deep dive until the wrap-up deadline, wrap-up 240 s. Wrap-up deadline = 2100 - 240 = 1860 s.
END = 35 * 60
WRAP_DEADLINE = END - 240


def _easy() -> PhaseController:
    return PhaseController(Level.EASY, 35, start=0)


def test_nudges_once_at_80_percent_then_advances_at_120() -> None:
    c = _easy()
    c.signal_done(Phase.INTRO, 10)  # requirements from t=10, budget 300 s
    assert c.tick(10 + 239) is None
    assert c.tick(10 + 240) == PhaseEvent("nudge", Phase.REQUIREMENTS, "time")
    assert c.tick(10 + 241) is None  # only once
    assert c.tick(10 + 360) == PhaseEvent("advance", Phase.ESTIMATION, "time")


def test_done_signal_needs_some_time_in_the_phase() -> None:
    c = _easy()
    assert c.signal_done(Phase.INTRO, 1) == PhaseEvent("advance", Phase.REQUIREMENTS, "signal")
    assert c.signal_done(Phase.REQUIREMENTS, 60) is None  # < 30% of 300 s
    assert c.signal_done(Phase.REQUIREMENTS, 91) == PhaseEvent(
        "advance", Phase.ESTIMATION, "signal"
    )


def test_optional_phase_can_be_skipped_at_once_and_stale_signals_are_ignored() -> None:
    c = _easy()
    c.signal_done(Phase.INTRO, 1)
    c.signal_done(Phase.REQUIREMENTS, 200)
    assert c.signal_done(Phase.REQUIREMENTS, 201) is None  # stale: already in estimation
    assert c.signal_done(Phase.ESTIMATION, 202) == PhaseEvent("advance", Phase.HIGH_LEVEL, "signal")


def test_deep_dive_absorbs_saved_time_and_ends_at_the_wrap_up_deadline() -> None:
    c = _easy()
    for phase, at in [
        (Phase.INTRO, 1),
        (Phase.REQUIREMENTS, 200),
        (Phase.ESTIMATION, 201),
        (Phase.HIGH_LEVEL, 700),
    ]:
        assert c.signal_done(phase, at) is not None
    assert c.phase is Phase.DEEP_DIVE  # from t=700: window of 1160 s instead of 600 s
    nudge_at = 700 + 0.8 * (WRAP_DEADLINE - 700)
    assert c.tick(nudge_at - 1) is None
    assert c.tick(nudge_at) == PhaseEvent("nudge", Phase.DEEP_DIVE, "time")
    assert c.tick(WRAP_DEADLINE - 1) is None  # no forced end of its own
    assert c.tick(WRAP_DEADLINE) == PhaseEvent("advance", Phase.WRAP_UP, "deadline")


def test_running_late_jumps_to_wrap_up_and_the_session_always_ends() -> None:
    c = _easy()
    t = 0.0
    while c.phase is not Phase.WRAP_UP:  # never signal: every phase runs to its forced end
        t += 1
        c.tick(t)
    assert t <= WRAP_DEADLINE
    while not c.finished:
        t += 1
        event = c.tick(t)
    assert event is not None and event.kind == "finish"
    assert t <= END and c.tick(t + 1) is None


def test_wrap_up_can_end_the_interview_early() -> None:
    c = _easy()
    c.tick(WRAP_DEADLINE)
    assert c.phase is Phase.WRAP_UP
    assert c.signal_done(Phase.WRAP_UP, WRAP_DEADLINE + 30) is None  # too early
    assert c.signal_done(Phase.WRAP_UP, WRAP_DEADLINE + 100) == PhaseEvent(
        "finish", Phase.WRAP_UP, "signal"
    )
    assert c.finished and c.remaining_s(WRAP_DEADLINE + 100) == 140
