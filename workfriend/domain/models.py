"""Canonical data model. Everything the app shows is derived from a Project.

Hierarchy lives in ``Node.parent_id``; edges normally join leaf activities, and
views work out what a collapsed box should connect to. No view is stored here.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from enum import StrEnum
from typing import Annotated, Any, Iterable, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

SCHEMA_VERSION = 1
ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,79}$"
Id = Annotated[str, StringConstraints(pattern=ID_PATTERN)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Text = Annotated[str, StringConstraints(max_length=4000)]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def slug(text: str, limit: int = 48) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:limit].strip("-")
    return s or "item"


def unique_id(base: str, taken: Iterable[str]) -> str:
    taken = set(taken)
    if base not in taken:
        return base
    n = 2
    while f"{base}-{n}" in taken:
        n += 1
    return f"{base}-{n}"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class Status(StrEnum):
    stated = "stated"          # the source text says so (quote verified)
    confirmed = "confirmed"    # a person confirmed it, or answered a question
    inferred = "inferred"      # a reasonable reading nobody has stated
    unresolved = "unresolved"  # known gap or ambiguity


class NodeType(StrEnum):
    start = "start"
    end = "end"
    task = "task"
    decision = "decision"
    subprocess = "subprocess"


class Evidence(Strict):
    source_id: Id
    quote: Text = ""
    start: int | None = None
    end: int | None = None
    question_id: Id | None = None


class Element(Strict):
    id: Id
    status: Status = Status.inferred
    evidence: list[Evidence] = Field(default_factory=list)
    note: Text = ""  # why it is inferred or unresolved
    manual_fields: list[str] = Field(default_factory=list)  # edited by a person; providers may not overwrite


class Role(Element):
    name: Label
    kind: Literal["internal", "external"] = "internal"
    group: str | None = None
    summary: Text | None = None  # manual black-box summary; None = derived


class System(Element):
    name: Label


class Rule(Element):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    node_ids: list[Id] = Field(default_factory=list)


class Node(Element):
    type: NodeType = NodeType.task
    label: Label
    description: Text = ""
    parent_id: Id | None = None
    role_id: Id | None = None
    inputs: list[Label] = Field(default_factory=list)
    outputs: list[Label] = Field(default_factory=list)
    system_ids: list[Id] = Field(default_factory=list)
    exception: bool = False
    external_handover: bool = False  # deliberately leaves this process
    order: float = 0
    summary: Text | None = None  # manual collapsed summary; None = derived


class Edge(Element):
    source: Id
    target: Id
    label: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""
    payload: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""  # what is handed over
    kind: Literal["flow", "exception"] = "flow"


class ProcessModel(Strict):
    title: Label = "Untitled process"
    purpose: Text = ""
    roles: list[Role] = Field(default_factory=list)
    systems: list[System] = Field(default_factory=list)
    rules: list[Rule] = Field(default_factory=list)
    nodes: list[Node] = Field(default_factory=list)
    edges: list[Edge] = Field(default_factory=list)


class Source(Strict):
    id: Id
    title: Label
    kind: Literal["narrative", "answer", "workshop"] = "narrative"
    text: Annotated[str, StringConstraints(max_length=200_000)]
    added_at: str = Field(default_factory=now)


class Question(Strict):
    id: Id
    text: Label | Text
    why: Text = ""
    priority: Literal["high", "medium", "low"] = "medium"
    round: int = 1
    status: Literal["open", "answered", "deferred", "unknown"] = "open"
    options: list[Text] = Field(default_factory=list)  # suggested answers, never applied unasked
    answer: Text = ""
    incorporated: bool = False
    element_ids: list[Id] = Field(default_factory=list)


class Issue(Strict):
    id: Id
    kind: Literal["ambiguity", "contradiction", "assumption", "gap", "conflict", "note"] = "note"
    title: Label
    detail: Text = ""
    severity: Literal["high", "medium", "low"] = "medium"
    status: Literal["open", "resolved", "accepted"] = "open"
    element_ids: list[Id] = Field(default_factory=list)
    question_id: Id | None = None


class Change(Strict):
    element_id: str
    label: str = ""
    action: Literal["added", "changed", "removed", "skipped"]
    field: str = ""
    before: Any = None
    after: Any = None


class Revision(Strict):
    revision: int
    at: str = Field(default_factory=now)
    actor: str
    summary: str
    changes: list[Change] = Field(default_factory=list)


class Project(Strict):
    schema_version: Literal[1] = SCHEMA_VERSION
    id: Id
    name: Label
    created_at: str = Field(default_factory=now)
    updated_at: str = Field(default_factory=now)
    revision: int = 0
    provider: str | None = None
    provisional_accepted: bool = False
    sources: list[Source] = Field(default_factory=list)
    model: ProcessModel = Field(default_factory=ProcessModel)
    questions: list[Question] = Field(default_factory=list)
    issues: list[Issue] = Field(default_factory=list)
    reviewed_findings: dict[str, str] = Field(default_factory=dict)
    history: list[Revision] = Field(default_factory=list)


class DomainError(ValueError):
    """A request that cannot be applied; the message is safe to show the user."""


COLLECTIONS = {"role": "roles", "system": "systems", "rule": "rules", "node": "nodes", "edge": "edges"}


class Index:
    """Read-only lookups over a model. Build a new one after mutating."""

    def __init__(self, model: ProcessModel):
        self.model = model
        self.nodes = {n.id: n for n in model.nodes}
        self.roles = {r.id: r for r in model.roles}
        self.children: dict[str | None, list[Node]] = {}
        for n in sorted(model.nodes, key=lambda n: n.order):
            self.children.setdefault(n.parent_id, []).append(n)

    def is_composite(self, node_id: str) -> bool:
        return bool(self.children.get(node_id))

    def ancestors(self, node_id: str) -> list[str]:
        """Nearest first, excluding the node itself."""
        out, cur = [], self.nodes[node_id].parent_id
        while cur is not None:
            out.append(cur)
            cur = self.nodes[cur].parent_id
        return out

    def descendants(self, node_id: str) -> list[str]:
        out = []
        for c in self.children.get(node_id, []):
            out.append(c.id)
            out.extend(self.descendants(c.id))
        return out

    def leaves(self, node_id: str) -> list[str]:
        return [n for n in self.descendants(node_id) if not self.is_composite(n)] or [node_id]

    def is_exception(self, node_id: str) -> bool:
        return any(self.nodes[n].exception for n in [node_id, *self.ancestors(node_id)])

    def _terminal(self, node_id: str, entry: bool) -> str:
        kids = self.children.get(node_id)
        if not kids:
            return node_id
        ids = {k.id for k in kids}

        def lift(x: str) -> str | None:
            return next((a for a in [x, *self.ancestors(x)] if a in ids), None)

        linked = set()
        for e in self.model.edges:
            s, t = lift(e.source), lift(e.target)
            if s and t and s != t:
                linked.add(t if entry else s)
        free = [k for k in kids if k.id not in linked and not k.exception]
        seq = free or [k for k in kids if not k.exception] or kids
        return self._terminal((seq[0] if entry else seq[-1]).id, entry)

    def entry(self, node_id: str) -> str:
        """Leaf that receives an edge drawn to a subprocess as a whole."""
        return self._terminal(node_id, True)

    def exit(self, node_id: str) -> str:
        return self._terminal(node_id, False)


def check_integrity(model: ProcessModel) -> None:
    """Structural rules that must always hold. Raises DomainError."""
    seen: set[str] = set()
    for coll in COLLECTIONS.values():
        for el in getattr(model, coll):
            if el.id in seen:
                raise DomainError(f"Duplicate ID '{el.id}'.")
            seen.add(el.id)
    nodes = {n.id: n for n in model.nodes}
    roles, systems = {r.id for r in model.roles}, {s.id for s in model.systems}
    for n in model.nodes:
        if n.parent_id is not None:
            parent = nodes.get(n.parent_id)
            if parent is None:
                raise DomainError(f"'{n.label}' refers to a parent that does not exist ({n.parent_id}).")
            if parent.type != NodeType.subprocess:
                raise DomainError(f"'{parent.label}' is not a subprocess, so it cannot contain '{n.label}'.")
        if n.role_id is not None and n.role_id not in roles:
            raise DomainError(f"'{n.label}' refers to a role that does not exist ({n.role_id}).")
        for s in n.system_ids:
            if s not in systems:
                raise DomainError(f"'{n.label}' refers to a system that does not exist ({s}).")
        walked, cur = {n.id}, n.parent_id
        while cur is not None:
            if cur in walked:
                raise DomainError(f"'{n.label}' would be contained in itself.")
            walked.add(cur)
            cur = nodes[cur].parent_id if cur in nodes else None
    for e in model.edges:
        for end in (e.source, e.target):
            if end not in nodes:
                raise DomainError(f"Connection '{e.id}' refers to an activity that does not exist ({end}).")
        if e.source == e.target:
            raise DomainError(f"Connection '{e.id}' joins an activity to itself.")
        for a, b in ((e.source, e.target), (e.target, e.source)):
            cur = nodes[a].parent_id
            while cur is not None:
                if cur == b:
                    raise DomainError(f"The connection between '{nodes[a].label}' and '{nodes[b].label}' would join a "
                                      "subprocess to its own content.")
                cur = nodes[cur].parent_id
    for r in model.rules:
        for nid in r.node_ids:
            if nid not in nodes:
                raise DomainError(f"Rule '{r.id}' refers to an activity that does not exist ({nid}).")
