"""The design graph: the only representation of the whiteboard the LLM sees."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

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


class Component(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, json_schema_serialization_defaults_required=True
    )

    id: str
    kind: ComponentKind
    label: str
    tags: list[str] = Field(default_factory=list)


class Connection(BaseModel):
    """Edge between components. Field names match React Flow edges."""

    model_config = ConfigDict(
        extra="forbid", frozen=True, json_schema_serialization_defaults_required=True
    )

    source: str
    target: str
    label: str = ""


class DesignGraph(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, json_schema_serialization_defaults_required=True
    )

    components: list[Component] = Field(default_factory=list)
    connections: list[Connection] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
