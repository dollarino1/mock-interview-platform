"""The design graph: the only representation of the whiteboard the LLM sees.

It is the React Flow state with positions dropped. Sizes are capped: the graph arrives from the
browser (untrusted) and goes into LLM prompts, so an unbounded board is both a prompt-cost and a
prompt-injection surface. The caps are far above what a 60-minute interview board needs.
"""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

ComponentKind = Literal[
    "client",
    "gateway",
    "load_balancer",
    "service",
    "cache",
    "database",
    "queue",
    "blob_store",
    "cdn",
    "box",  # anything else; understood by its label
]

MAX_COMPONENTS = 60
MAX_CONNECTIONS = 120
MAX_NOTES = 20

NodeId = Annotated[str, StringConstraints(min_length=1, max_length=64)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]

_FROZEN = ConfigDict(extra="forbid", frozen=True, json_schema_serialization_defaults_required=True)


class Component(BaseModel):
    model_config = _FROZEN

    id: NodeId
    kind: ComponentKind
    label: Label
    tags: list[Tag] = Field(default_factory=list, max_length=6)


class Connection(BaseModel):
    """Edge between components. Field names match React Flow edges."""

    model_config = _FROZEN

    source: NodeId
    target: NodeId
    label: Label = ""


class Note(BaseModel):
    """Free text on the board (a `note` node). Has an id so an edit is a change, not remove+add."""

    model_config = _FROZEN

    id: NodeId
    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]


class DesignGraph(BaseModel):
    model_config = _FROZEN

    components: list[Component] = Field(default_factory=list, max_length=MAX_COMPONENTS)
    connections: list[Connection] = Field(default_factory=list, max_length=MAX_CONNECTIONS)
    notes: list[Note] = Field(default_factory=list, max_length=MAX_NOTES)

    @model_validator(mode="after")
    def _check_refs(self) -> Self:
        ids = [c.id for c in self.components] + [n.id for n in self.notes]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate node ids")
        components = {c.id for c in self.components}
        for e in self.connections:
            if e.source not in components or e.target not in components:
                raise ValueError(f"connection {e.source}->{e.target}: unknown component")
        return self

    def component(self, node_id: str) -> Component | None:
        return next((c for c in self.components if c.id == node_id), None)


class Point(BaseModel):
    model_config = _FROZEN

    x: float
    y: float
