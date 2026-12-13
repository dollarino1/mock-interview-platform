from interview_agent.board import FULL_BOARD_EVERY, BoardTracker
from interview_core.graph import DesignGraph
from interview_core.messages import BoardUpdated


def _msg(rev: int, *labels: str, x: float = 0) -> BoardUpdated:
    return BoardUpdated.model_validate(
        {
            "rev": rev,
            "graph": {
                "components": [
                    {"id": f"n{i}", "kind": "service", "label": label}
                    for i, label in enumerate(labels)
                ]
            },
            "layout": {f"n{i}": {"x": x, "y": 0} for i in range(len(labels))},
        }
    )


def test_ignores_stale_revisions() -> None:
    board = BoardTracker()
    assert board.accept(_msg(2, "A"))
    assert not board.accept(_msg(2, "B"))
    assert not board.accept(_msg(1, "B"))
    assert board.latest is not None and board.latest.graph.components[0].label == "A"


def test_empty_board_says_nothing() -> None:
    board = BoardTracker()
    board.accept(BoardUpdated(rev=0, graph=DesignGraph()))
    assert board.for_interviewer() is None
    assert board.for_observer() is None


def test_interviewer_gets_whole_board_first_then_deltas() -> None:
    board = BoardTracker()
    board.accept(_msg(1, "A"))
    first = board.for_interviewer()
    assert first is not None and "Whole board" in first and '"A"' in first
    assert board.for_interviewer() is None  # nothing new since

    board.accept(_msg(2, "A", x=300))  # moved only
    assert board.for_interviewer() is None

    board.accept(_msg(3, "A", "B"))
    delta = board.for_interviewer()
    assert delta is not None and '+ added service "B"' in delta and "Whole board" not in delta


def test_interviewer_resyncs_whole_board_periodically() -> None:
    board = BoardTracker()
    labels = ["A"]
    messages = []
    for rev in range(1, FULL_BOARD_EVERY + 1):
        board.accept(_msg(rev, *labels))
        messages.append(board.for_interviewer())
        labels.append(f"N{rev}")
    assert all(m is not None for m in messages)
    assert "Whole board" in messages[-1] and "Changes:" in messages[-1]  # type: ignore[operator]


def test_observer_and_interviewer_track_separately() -> None:
    board = BoardTracker()
    board.accept(_msg(1, "A"))
    assert board.for_interviewer() is not None
    change = board.for_observer()
    assert change is not None and change.first_look and change.rev == 1
    board.accept(_msg(2, "A", "B"))
    obs = board.for_observer()
    assert obs is not None and obs.changes == ['+ added service "B"']
    assert board.for_observer() is None
