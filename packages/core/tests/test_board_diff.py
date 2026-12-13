import pytest
from interview_core.board_diff import describe_diff, describe_graph, diff_graphs
from interview_core.graph import DesignGraph
from pydantic import ValidationError


def g(components=(), connections=(), notes=()) -> DesignGraph:  # type: ignore[no-untyped-def]
    return DesignGraph.model_validate(
        {
            "components": [
                {"id": i, "kind": k, "label": label, "tags": list(tags)}
                for i, k, label, *tags in components
            ],
            "connections": [{"source": s, "target": t, "label": lab} for s, t, lab in connections],
            "notes": [{"id": i, "text": text} for i, text in notes],
        }
    )


BASE = g(
    components=[("gw", "gateway", "API Gateway"), ("svc", "service", "Shortener", "stateless")],
    connections=[("gw", "svc", "HTTPS")],
)


def test_identical_graphs_have_empty_diff() -> None:
    # Positions aren't in the graph, so a pure layout move arrives as an identical graph.
    assert diff_graphs(
        BASE,
        g(
            components=[
                ("gw", "gateway", "API Gateway"),
                ("svc", "service", "Shortener", "stateless"),
            ],
            connections=[("gw", "svc", "HTTPS")],
        ),
    ).is_empty


def test_added_cache_and_edge() -> None:
    after = g(
        components=[
            ("gw", "gateway", "API Gateway"),
            ("svc", "service", "Shortener", "stateless"),
            ("c", "cache", "Hot links", "Redis", "TTL 1h"),
        ],
        connections=[("gw", "svc", "HTTPS"), ("svc", "c", "")],
    )
    lines = describe_diff(diff_graphs(BASE, after), BASE, after)
    assert lines == [
        '+ added cache "Hot links" [Redis, TTL 1h]',
        '+ connected "Shortener" -> "Hot links"',
    ]


def test_changes_are_described_against_the_right_graph() -> None:
    after = g(
        components=[("svc", "database", "Links DB")],
        notes=[("n1", "shard by hash")],
    )
    diff = diff_graphs(BASE, after)
    lines = describe_diff(diff, BASE, after)
    assert '- removed gateway "API Gateway"' in lines
    assert (
        '~ service "Shortener" [stateless]: kind service -> database; '
        'renamed "Shortener" -> "Links DB"; tags now []'
    ) in lines
    # The removed edge is named from the *before* graph (its source no longer exists after).
    assert '- disconnected "API Gateway" -> "Shortener" (HTTPS)' in lines
    assert '+ note: "shard by hash"' in lines


def test_edge_label_change_is_a_relabel_not_remove_and_add() -> None:
    after = g(
        components=[("gw", "gateway", "API Gateway"), ("svc", "service", "Shortener", "stateless")],
        connections=[("gw", "svc", "gRPC")],
    )
    diff = diff_graphs(BASE, after)
    assert not diff.connected and not diff.disconnected
    assert describe_diff(diff, BASE, after) == [
        '~ connection "API Gateway" -> "Shortener" (HTTPS): label now "gRPC"'
    ]


def test_note_edit_keeps_identity() -> None:
    before = g(notes=[("n1", "cache aside")])
    after = g(notes=[("n1", "write-through cache")])
    assert describe_diff(diff_graphs(before, after), before, after) == [
        '~ note edited: "cache aside" -> "write-through cache"'
    ]


def test_describe_graph() -> None:
    assert describe_graph(DesignGraph()) == "(the board is empty)"
    text = describe_graph(BASE)
    assert 'gateway "API Gateway"' in text
    assert '"API Gateway" -> "Shortener" (HTTPS)' in text


@pytest.mark.parametrize(
    "bad",
    [
        {"components": [{"id": "a", "kind": "cache", "label": "x"}] * 2},  # duplicate id
        {"connections": [{"source": "a", "target": "b"}]},  # dangling edge
        {"components": [{"id": "a", "kind": "cache", "label": "x" * 61}]},  # label too long
        {"components": [{"id": str(i), "kind": "box", "label": ""} for i in range(61)]},
    ],
)
def test_rejects_invalid_graphs(bad: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        DesignGraph.model_validate(bad)
