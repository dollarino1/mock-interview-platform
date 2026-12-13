from interview_agent.phase_director import Directive, PhaseDirector
from interview_core.phases import Phase
from interview_core.problem import Level

# Easy, 35 min: intro 60 s, requirements 300 s; wrap-up deadline at 2100 - 240 = 1860 s.


def _director() -> PhaseDirector:
    return PhaseDirector(Level.EASY, 35, start=0)


def test_opens_in_the_intro_phase() -> None:
    opening = _director().opening()
    assert opening.startswith("[Phase]") and '"intro"' in opening


def test_tool_answers_with_the_next_phase_or_not_yet() -> None:
    d = _director()
    answer = d.phase_done(Phase.INTRO, 5)
    assert '"requirements"' in answer and answer.startswith("[Phase]")
    assert "Not yet" in d.phase_done(Phase.REQUIREMENTS, 10)  # too early
    assert "already over" in d.phase_done(Phase.INTRO, 11)  # stale


def test_nudge_is_context_only() -> None:
    d = _director()
    d.phase_done(Phase.INTRO, 0)
    directive = d.tick(240)  # 80% of requirements
    assert directive is not None and directive.context is not None
    assert directive.owe is None and directive.finish is None and not directive.end


def test_forced_move_adds_context_and_owes_a_transition() -> None:
    d = _director()
    directive = d.tick(72)  # intro forced at 120% of 60 s (no nudge first: 80% passed too)
    assert directive is not None and directive.context is not None
    assert "Time is up for intro" in directive.context and '"requirements"' in directive.context
    assert directive.owe is not None


def test_deadline_moves_to_wrap_up_and_the_end_asks_for_a_goodbye() -> None:
    d = _director()
    deadline = d.tick(1860)
    assert deadline is not None and deadline.context is not None and '"wrap_up"' in deadline.context
    assert deadline.owe is not None
    end = None
    t = 1860.0
    while end is None or end.finish is None:
        t += 1
        end = d.tick(t)
    assert end.finish is not None and "goodbye" in end.finish
    assert d.tick(t + 1) is None


def test_ending_wrap_up_by_tool_makes_that_reply_the_goodbye() -> None:
    d = _director()
    d.tick(1860)  # wrap-up from 1860, budget 240 s; signal allowed after 72 s
    answer = d.phase_done(Phase.WRAP_UP, 1960)
    assert "goodbye" in answer
    assert d.tick(1961) == Directive(end=True)
    assert d.tick(1962) is None


def test_status_for_the_browser() -> None:
    d = _director()
    d.phase_done(Phase.INTRO, 10)  # requirements from t=10, budget 300 s
    s = d.status(100)
    assert (s.phase, s.step, s.steps) == (Phase.REQUIREMENTS, 2, 6)
    assert s.phase_remaining_s == 210 and s.session_remaining_s == 2000 and not s.finished
    assert d.status(400).phase_remaining_s == 0  # over budget, not negative


def test_timeline_records_start_changes_and_finish_but_not_nudges() -> None:
    d = _director()
    d.phase_done(Phase.INTRO, 5)  # signal
    d.tick(5 + 240)  # nudge in requirements: not a timeline entry
    d.tick(5 + 360)  # requirements forced at 120%
    entries = d.drain_timeline()
    assert [(e.phase, e.event, e.reason, e.at) for e in entries] == [
        (Phase.INTRO, "start", "start", 0),
        (Phase.REQUIREMENTS, "advance", "signal", 5),
        (Phase.ESTIMATION, "advance", "time", 365),
    ]
    assert d.drain_timeline() == []
    d.tick(1860)  # wrap-up deadline
    t = 1860.0
    while not d.controller.finished:
        t += 1
        d.tick(t)
    assert [(e.event, e.reason) for e in d.drain_timeline()] == [
        ("advance", "deadline"),
        # Wrap-up's own 120% (1860 + 288 s) would land after the session end (2100 s): the end wins.
        ("finish", "deadline"),
    ]


def test_a_replacement_resumes_the_phase_and_clock_without_relogging() -> None:
    from interview_core.records import PhaseRecord, SessionState

    state = SessionState(
        elapsed_ms=400_000,  # 400 s into an easy 35-minute session
        transcript=[],
        phases=[
            PhaseRecord(seq=0, phase="intro", event="start", reason="start", at_ms=0),
            PhaseRecord(
                seq=1, phase="requirements", event="advance", reason="signal", at_ms=60_000
            ),
            PhaseRecord(seq=2, phase="estimation", event="advance", reason="time", at_ms=360_000),
        ],
        revealed=[],
        next_turn_seq=0,
    )
    d = PhaseDirector.resumed(Level.EASY, 35, 10_000.0, state)
    assert d.controller.phase is Phase.ESTIMATION
    assert d.controller.phase_elapsed_s(10_000.0) == 40  # entered 40 s before the drop
    assert d.controller.remaining_s(10_000.0) == 2100 - 400
    assert d.drain_timeline() == []  # already saved by the first agent
    assert '"estimation"' in d.opening()
