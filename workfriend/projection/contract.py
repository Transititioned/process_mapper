"""The whole contract between Python and any frontend.

Python decides what is visible and sends a ViewGraph; a frontend only has to place
and draw it. Replacing the bundled JavaScript means consuming this and nothing else.
Published in the OpenAPI schema at /openapi.json.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

ElementStatus = Literal["stated", "confirmed", "inferred", "unresolved"]


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Port(_Out):
    """One contiguous stretch of hidden work inside a black-boxed lane; connections attach to it."""
    id: str
    lane_id: str
    parent: str | None
    node_ids: list[str]
    order: float
    exception: bool
    label: str
    sub: str


class GraphNode(_Out):
    id: str
    kind: Literal["start", "end", "task", "decision", "subprocess", "lanebox", "external"]
    label: str
    lane_id: str | None
    parent: str | None  # enclosing GraphContainer
    status: ElementStatus
    exception: bool = False
    order: float = 0
    node_id: str | None = None  # model ID; absent for a lane box
    collapsed: bool = False  # a subprocess whose content is hidden
    role: str | None = None
    roles: list[str] = []
    count: int | None = None
    summary: str = ""
    auto_summary: str = ""
    outcome: str = ""
    inputs: list[str] = []
    outputs: list[str] = []
    systems: list[str] = []
    question_ids: list[str] = []
    hidden_exceptions: int = 0
    manual: bool = False
    way: Literal["in", "out"] | None = None  # external only
    sub: str = ""
    ports: list[Port] = []  # lanebox only
    role_ids: list[str] = []


class GraphEdge(_Out):
    id: str
    source: str
    target: str
    source_port: str | None
    target_port: str | None
    kind: Literal["flow", "exception"]
    exception: bool
    label: str
    labels: list[str]
    status: ElementStatus
    edge_ids: list[str]  # model connections this one stands for
    between: list[str]


class GraphLane(_Out):
    id: str
    label: str
    role_ids: list[str]
    is_group: bool
    group: str | None
    collapsed: bool
    kind: Literal["internal", "external", "unassigned"]
    status: ElementStatus


class GraphContainer(_Out):
    """An expanded subprocess, drawn as a frame around its members."""
    id: str
    label: str
    parent: str | None
    order: float
    exception: bool
    roles: list[str]
    status: ElementStatus


class Crumb(_Out):
    id: str | None
    label: str


class ViewGraph(_Out):
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    lanes: list[GraphLane]
    containers: list[GraphContainer]
    breadcrumbs: list[Crumb]
    scope_id: str | None
    scope_label: str
    level: int
    title: str
    revision: int
    provisional: bool
    unresolved_questions: int
    hidden_exception_count: int
