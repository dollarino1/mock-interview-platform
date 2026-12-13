"""Semantic diff between two design graphs, and text renderings of graphs and diffs for prompts.

Positions are not part of the graph, so moving boxes around produces an empty diff and never
reaches an LLM. Connections are keyed by (source, target): changing an edge's label is a change,
not a remove plus an add.
"""

from dataclasses import dataclass, field

from interview_core.graph import Component, Connection, DesignGraph, Note


@dataclass(frozen=True)
class GraphDiff:
    added: list[Component] = field(default_factory=list)
    removed: list[Component] = field(default_factory=list)
    changed: list[tuple[Component, Component]] = field(default_factory=list)  # (before, after)
    connected: list[Connection] = field(default_factory=list)
    disconnected: list[Connection] = field(default_factory=list)
    relabelled: list[tuple[Connection, Connection]] = field(default_factory=list)
    notes_added: list[Note] = field(default_factory=list)
    notes_removed: list[Note] = field(default_factory=list)
    notes_edited: list[tuple[Note, Note]] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not any(
            (
                self.added,
                self.removed,
                self.changed,
                self.connected,
                self.disconnected,
                self.relabelled,
                self.notes_added,
                self.notes_removed,
                self.notes_edited,
            )
        )


def _edge_key(e: Connection) -> tuple[str, str]:
    return (e.source, e.target)


def diff_graphs(before: DesignGraph, after: DesignGraph) -> GraphDiff:
    b_nodes = {c.id: c for c in before.components}
    a_nodes = {c.id: c for c in after.components}
    # Duplicate edges between the same pair collapse to one: the LLM can't tell them apart either.
    b_edges = {_edge_key(e): e for e in before.connections}
    a_edges = {_edge_key(e): e for e in after.connections}
    b_notes = {n.id: n for n in before.notes}
    a_notes = {n.id: n for n in after.notes}

    return GraphDiff(
        added=[c for i, c in a_nodes.items() if i not in b_nodes],
        removed=[c for i, c in b_nodes.items() if i not in a_nodes],
        changed=[(b_nodes[i], c) for i, c in a_nodes.items() if i in b_nodes and b_nodes[i] != c],
        connected=[e for k, e in a_edges.items() if k not in b_edges],
        disconnected=[e for k, e in b_edges.items() if k not in a_edges],
        relabelled=[
            (b_edges[k], e) for k, e in a_edges.items() if k in b_edges and b_edges[k] != e
        ],
        notes_added=[n for i, n in a_notes.items() if i not in b_notes and n.text],
        notes_removed=[n for i, n in b_notes.items() if i not in a_notes and n.text],
        notes_edited=[
            (b_notes[i], n) for i, n in a_notes.items() if i in b_notes and b_notes[i] != n
        ],
    )


# --- text renderings (what the models read) ---


def _kind(kind: str) -> str:
    return kind.replace("_", " ")


def _component(c: Component) -> str:
    name = f'{_kind(c.kind)} "{c.label}"' if c.label else f"unnamed {_kind(c.kind)}"
    return f"{name} [{', '.join(c.tags)}]" if c.tags else name


def _name(graph: DesignGraph, node_id: str) -> str:
    c = graph.component(node_id)
    if c is None:
        return node_id
    return f'"{c.label}"' if c.label else f"unnamed {_kind(c.kind)}"


def _edge(graph: DesignGraph, e: Connection) -> str:
    arrow = f"{_name(graph, e.source)} -> {_name(graph, e.target)}"
    return f"{arrow} ({e.label})" if e.label else arrow


def describe_diff(diff: GraphDiff, before: DesignGraph, after: DesignGraph) -> list[str]:
    """One line per change, e.g. `+ added cache "Geo Index" [Redis, 5 min TTL]`."""
    lines = [f"+ added {_component(c)}" for c in diff.added]
    lines += [f"- removed {_component(c)}" for c in diff.removed]
    for old, new in diff.changed:
        parts = []
        if old.kind != new.kind:
            parts.append(f"kind {_kind(old.kind)} -> {_kind(new.kind)}")
        if old.label != new.label:
            parts.append(f'renamed "{old.label}" -> "{new.label}"')
        if old.tags != new.tags:
            parts.append(f"tags now [{', '.join(new.tags)}]")
        lines.append(f"~ {_component(old)}: {'; '.join(parts)}")
    lines += [f"+ connected {_edge(after, e)}" for e in diff.connected]
    lines += [f"- disconnected {_edge(before, e)}" for e in diff.disconnected]
    lines += [
        f'~ connection {_edge(before, old)}: label now "{new.label}"'
        for old, new in diff.relabelled
    ]
    lines += [f'+ note: "{n.text}"' for n in diff.notes_added]
    lines += [f'- removed note: "{n.text}"' for n in diff.notes_removed]
    lines += [f'~ note edited: "{old.text}" -> "{new.text}"' for old, new in diff.notes_edited]
    return lines


def describe_graph(graph: DesignGraph) -> str:
    """The whole board as text. Used for the first board message and periodic resyncs."""
    if not graph.components and not graph.notes:
        return "(the board is empty)"
    lines = ["Components:"]
    lines += [f"- {_component(c)}" for c in graph.components] or ["- (none)"]
    lines.append("Connections:")
    lines += [f"- {_edge(graph, e)}" for e in graph.connections] or ["- (none)"]
    if graph.notes:
        lines.append("Notes:")
        lines += [f'- "{n.text}"' for n in graph.notes if n.text]
    return "\n".join(lines)
