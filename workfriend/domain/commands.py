"""Edits made by a person in the workshop. Each is applied to a copy and the
whole result must pass the integrity check, so a failed edit changes nothing."""
from __future__ import annotations

from typing import Annotated, Any, Literal, Union

from pydantic import Field, ValidationError

from .models import (COLLECTIONS, Change, DomainError, Edge, Evidence, Id, Index, Issue, Label, Node, NodeType,
                     Project, Question, Role, Rule, Source, Status, Strict, System, Text, check_integrity, slug,
                     unique_id)
from .proposal import element_label, prune_links

WORKSHOP = "workshop"


class UpdateElement(Strict):
    op: Literal["update"]
    kind: Literal["role", "system", "rule", "node", "edge", "question", "issue"]
    id: Id
    fields: dict[str, Any]


class AddStep(Strict):
    """Insert after an activity (taking over its onward flow), on a connection, or loose in a subprocess."""
    op: Literal["add_step"]
    label: Label
    type: NodeType = NodeType.task
    role_id: Id | None = None
    after_id: Id | None = None
    edge_id: Id | None = None
    parent_id: Id | None = None
    exception: bool = False


class DeleteNode(Strict):
    op: Literal["delete_node"]
    id: Id
    heal: bool = True


class MoveAfter(Strict):
    op: Literal["move_after"]
    id: Id
    after_id: Id


class AddEdge(Strict):
    op: Literal["add_edge"]
    source: Id
    target: Id
    label: str = ""
    payload: str = ""
    kind: Literal["flow", "exception"] = "flow"


class DeleteElement(Strict):
    op: Literal["delete"]
    kind: Literal["role", "system", "rule", "edge", "issue"]
    id: Id


class Group(Strict):
    op: Literal["group"]
    node_ids: list[Id] = Field(min_length=1)
    label: Label


class Ungroup(Strict):
    op: Literal["ungroup"]
    id: Id


class AddRole(Strict):
    op: Literal["add_role"]
    name: Label
    kind: Literal["internal", "external"] = "internal"
    group: str | None = None


class AddSystem(Strict):
    op: Literal["add_system"]
    name: Label
    node_id: Id | None = None


class AddRule(Strict):
    op: Literal["add_rule"]
    text: Label
    node_ids: list[Id] = Field(default_factory=list)


class AddQuestion(Strict):
    op: Literal["add_question"]
    text: Label
    priority: Literal["high", "medium", "low"] = "medium"
    element_ids: list[Id] = Field(default_factory=list)


class AddIssue(Strict):
    op: Literal["add_issue"]
    title: Label
    detail: Text = ""
    kind: Literal["ambiguity", "contradiction", "assumption", "gap", "conflict", "note"] = "note"
    severity: Literal["high", "medium", "low"] = "medium"
    element_ids: list[Id] = Field(default_factory=list)


class ReviewFinding(Strict):
    op: Literal["review_finding"]
    key: str = Field(max_length=300)
    note: str = Field(default="Reviewed", max_length=500)
    reviewed: bool = True


class RenameProject(Strict):
    op: Literal["rename_project"]
    name: Label


Command = Annotated[Union[UpdateElement, AddStep, DeleteNode, MoveAfter, AddEdge, DeleteElement, Group, Ungroup,
                          AddRole, AddSystem, AddRule, AddQuestion, AddIssue, ReviewFinding, RenameProject],
                    Field(discriminator="op")]

EDITABLE = {
    "role": {"name", "kind", "group", "summary", "status"},
    "system": {"name", "status"},
    "rule": {"text", "node_ids", "status"},
    "node": {"label", "description", "type", "parent_id", "role_id", "inputs", "outputs", "system_ids", "exception",
             "external_handover", "summary", "status", "order"},
    "edge": {"source", "target", "label", "payload", "kind", "status"},
    "question": {"text", "why", "priority", "element_ids", "incorporated"},
    "issue": {"title", "detail", "severity", "status", "kind", "element_ids"},
}


class Editor:
    def __init__(self, project: Project):
        self.p = project.model_copy(deep=True)
        self.m = self.p.model
        self.changes: list[Change] = []

    # -- helpers
    def ids(self) -> set[str]:
        return {el.id for c in COLLECTIONS.values() for el in getattr(self.m, c)}

    def new_id(self, prefix: str, label: str) -> str:
        return unique_id(f"{prefix}{slug(label)}", self.ids())

    def node(self, nid: str) -> Node:
        n = next((n for n in self.m.nodes if n.id == nid), None)
        if n is None:
            raise DomainError(f"Activity '{nid}' does not exist.")
        return n

    def workshop(self) -> dict:
        """Provenance for something a person typed in rather than something a source said."""
        if not any(s.id == WORKSHOP for s in self.p.sources):
            self.p.sources.append(Source(id=WORKSHOP, title="Workshop edits", kind="workshop",
                                         text="Added or changed directly on the map by a person."))
        return {"status": Status.stated, "note": "Added in the workshop.",
                "evidence": [Evidence(source_id=WORKSHOP)]}

    def log(self, el, action, **kw) -> None:
        self.changes.append(Change(element_id=el.id, label=element_label(el) if hasattr(el, "manual_fields") else
                                   getattr(el, "text", getattr(el, "title", "")), action=action, **kw))

    def edge(self, source: str, target: str, label="", payload="", kind="flow", **prov) -> Edge | None:
        if source == target or any(e.source == source and e.target == target and e.label == label
                                   for e in self.m.edges):
            return None
        e = Edge(id=self.new_id("e-", f"{source}-{target}"), source=source, target=target, label=label,
                 payload=payload, kind=kind, **(prov or self.workshop()))
        self.m.edges.append(e)
        self.log(e, "added")
        return e

    # -- operations
    def update(self, c: UpdateElement) -> None:
        bad = set(c.fields) - EDITABLE[c.kind]
        if bad:
            raise DomainError(f"Cannot edit {', '.join(sorted(bad))} on a {c.kind}.")
        items = {"question": self.p.questions, "issue": self.p.issues}.get(c.kind)
        if items is None:
            items = getattr(self.m, COLLECTIONS[c.kind])
        el = next((x for x in items if x.id == c.id), None)
        if el is None:
            raise DomainError(f"The {c.kind} '{c.id}' does not exist.")
        if c.kind == "node" and "type" in c.fields and c.fields["type"] != "subprocess" and Index(self.m).is_composite(c.id):
            raise DomainError("This subprocess contains activities. Ungroup it before changing its type.")
        for f, v in c.fields.items():
            before = getattr(el, f)
            setattr(el, f, v)
            after = getattr(el, f)
            if before == after:
                continue
            if hasattr(el, "manual_fields") and f != "status" and f not in el.manual_fields:
                el.manual_fields = [*el.manual_fields, f]
            self.log(el, "changed", field=f, before=getattr(before, "value", before), after=getattr(after, "value", after))
        if c.fields.get("status") == "confirmed":
            el.note = ""
            self.workshop()
            if not any(e.source_id == WORKSHOP for e in el.evidence):
                el.evidence = [*el.evidence, Evidence(source_id=WORKSHOP)]

    def _order_after(self, node: Node) -> float:
        later = [n.order for n in self.m.nodes if n.parent_id == node.parent_id and n.order > node.order]
        return (node.order + min(later)) / 2 if later else node.order + 10

    def _splice(self, after_id: str, new_id: str) -> None:
        """Route the flow leaving `after_id` (or its whole subtree) through `new_id`."""
        idx = Index(self.m)
        inside = {after_id, *idx.descendants(after_id)}
        after = idx.nodes[after_id]
        if after.type == NodeType.decision:
            self.edge(after_id, new_id, label="New outcome")
            return
        out = [e for e in self.m.edges if e.source in inside and e.target not in inside and e.target != new_id
               and e.kind == "flow"]
        targets, sources = [], set()
        for e in out:
            if e.target not in targets:
                targets.append(e.target)
            if e.source in sources:
                self.m.edges.remove(e)
            else:
                sources.add(e.source)
                e.target = new_id
                self.log(e, "changed", field="target", after=new_id)
        if not out:
            self.edge(after_id, new_id)
        for t in targets:
            self.edge(new_id, t)

    def add_step(self, c: AddStep) -> None:
        parent, order = c.parent_id, None
        if c.after_id:
            a = self.node(c.after_id)
            parent, order = a.parent_id, self._order_after(a)
        edge = None
        if c.edge_id:
            edge = next((e for e in self.m.edges if e.id == c.edge_id), None)
            if edge is None:
                raise DomainError("That connection does not exist.")
            a = self.node(edge.source)
            parent, order = a.parent_id, self._order_after(a)
        if order is None:
            order = max((n.order for n in self.m.nodes if n.parent_id == parent), default=0) + 10
        role = c.role_id or (a.role_id if (c.after_id or c.edge_id) else None)
        n = Node(id=self.new_id("n-", c.label), label=c.label, type=c.type, role_id=role, parent_id=parent, order=order,
                 exception=c.exception, **self.workshop())
        self.m.nodes.append(n)
        self.log(n, "added")
        if edge is not None:
            old = edge.target
            edge.target = n.id
            self.log(edge, "changed", field="target", before=old, after=n.id)
            self.edge(n.id, old, kind=edge.kind)
        elif c.after_id:
            if c.exception:
                self.edge(c.after_id, n.id, kind="exception", label="Exception")
            else:
                self._splice(c.after_id, n.id)

    def _detach(self, ids: set[str], heal: bool) -> None:
        ins = [e for e in self.m.edges if e.target in ids and e.source not in ids]
        outs = [e for e in self.m.edges if e.source in ids and e.target not in ids]
        self.m.edges = [e for e in self.m.edges if e.source not in ids and e.target not in ids]
        main = {e.target for e in outs if e.kind == "flow"} or {e.target for e in outs}
        # Only reconnect when the onward path is unambiguous; otherwise validation flags the gap.
        if heal and len(main) == 1:
            target = main.pop()
            for e in ins:
                self.edge(e.source, target, label=e.label, payload=e.payload, kind=e.kind, status=e.status,
                          evidence=e.evidence, note=e.note or "Reconnected after an activity was moved or removed.")

    def delete_node(self, c: DeleteNode) -> None:
        self.node(c.id)
        ids = {c.id, *Index(self.m).descendants(c.id)}
        self._detach(ids, c.heal)
        for n in [n for n in self.m.nodes if n.id in ids]:
            self.m.nodes.remove(n)
            self.log(n, "removed")

    def move_after(self, c: MoveAfter) -> None:
        n, after = self.node(c.id), self.node(c.after_id)
        inside = {c.id, *Index(self.m).descendants(c.id)}
        if c.after_id in inside:
            raise DomainError("An activity cannot be moved after itself.")
        if len(inside) > 1 or n.type == NodeType.decision:
            raise DomainError("Only single activities can be moved in one step. Change the connections of a "
                              "decision or subprocess instead.")
        self._detach(inside, True)
        n.order, n.parent_id = self._order_after(after), after.parent_id
        self._splice(after.id, n.id)
        self.log(n, "changed", field="position", after=f"after {after.label}")

    def group(self, c: Group) -> None:
        nodes = [self.node(i) for i in dict.fromkeys(c.node_ids)]
        if len({n.parent_id for n in nodes}) != 1:
            raise DomainError("Select activities that sit at the same level to group them.")
        roles = [n.role_id for n in nodes if n.role_id]
        sp = Node(id=self.new_id("sp-", c.label), label=c.label, type=NodeType.subprocess, parent_id=nodes[0].parent_id,
                  order=min(n.order for n in nodes), role_id=max(roles, key=roles.count) if roles else None,
                  exception=all(n.exception for n in nodes), **self.workshop())
        self.m.nodes.append(sp)
        self.log(sp, "added")
        for n in nodes:
            n.parent_id = sp.id
            self.log(n, "changed", field="parent_id", after=sp.id)

    def ungroup(self, c: Ungroup) -> None:
        sp = self.node(c.id)
        idx = Index(self.m)
        if not idx.is_composite(c.id):
            raise DomainError("This item does not contain any activities.")
        entry, exit_ = idx.entry(c.id), idx.exit(c.id)
        for e in self.m.edges:
            if e.source == c.id:
                e.source = exit_
            if e.target == c.id:
                e.target = entry
        kids = idx.children[c.id]
        for i, n in enumerate(kids):
            n.parent_id = sp.parent_id
            n.order = sp.order + i / (len(kids) + 1) * 0.9
            n.exception = n.exception or sp.exception
            self.log(n, "changed", field="parent_id", before=c.id, after=sp.parent_id)
        self.m.nodes.remove(sp)
        self.log(sp, "removed")

    def add_edge(self, c: AddEdge) -> None:
        self.node(c.source), self.node(c.target)
        if c.source == c.target:
            raise DomainError("An activity cannot connect to itself. Model a loop through the step that repeats.")
        if self.edge(c.source, c.target, c.label, c.payload, c.kind) is None:
            raise DomainError("That connection already exists.")

    def delete(self, c: DeleteElement) -> None:
        items = self.p.issues if c.kind == "issue" else getattr(self.m, COLLECTIONS[c.kind])
        el = next((x for x in items if x.id == c.id), None)
        if el is None:
            raise DomainError(f"The {c.kind} '{c.id}' does not exist.")
        if c.kind == "role":
            for n in self.m.nodes:
                if n.role_id == c.id:
                    n.role_id = None
        if c.kind == "system":
            for n in self.m.nodes:
                n.system_ids = [s for s in n.system_ids if s != c.id]
        items.remove(el)
        self.log(el, "removed")

    def add_role(self, c: AddRole) -> None:
        r = Role(id=self.new_id("r-", c.name), name=c.name, kind=c.kind, group=c.group, **self.workshop())
        self.m.roles.append(r)
        self.log(r, "added")

    def add_system(self, c: AddSystem) -> None:
        s = System(id=self.new_id("sys-", c.name), name=c.name, **self.workshop())
        self.m.systems.append(s)
        self.log(s, "added")
        if c.node_id:
            n = self.node(c.node_id)
            n.system_ids = [*n.system_ids, s.id]

    def add_rule(self, c: AddRule) -> None:
        r = Rule(id=self.new_id("rule-", c.text), text=c.text, node_ids=c.node_ids, **self.workshop())
        self.m.rules.append(r)
        self.log(r, "added")

    def add_question(self, c: AddQuestion) -> None:
        q = Question(id=unique_id(f"q-{slug(c.text)}", [q.id for q in self.p.questions]), text=c.text,
                     priority=c.priority, element_ids=c.element_ids, why="Raised in the workshop.",
                     round=max((q.round for q in self.p.questions), default=1))
        self.p.questions.append(q)
        self.log(q, "added")

    def add_issue(self, c: AddIssue) -> None:
        i = Issue(id=unique_id(f"i-{slug(c.title)}", [i.id for i in self.p.issues]), **c.model_dump(exclude={"op"}))
        self.p.issues.append(i)
        self.log(i, "added")

    def review_finding(self, c: ReviewFinding) -> None:
        if c.reviewed:
            self.p.reviewed_findings[c.key] = c.note
        else:
            self.p.reviewed_findings.pop(c.key, None)

    def rename_project(self, c: RenameProject) -> None:
        self.p.name = c.name


def apply_commands(project: Project, commands: list[Command]) -> tuple[Project, list[Change]]:
    ed = Editor(project)
    try:
        for c in commands:
            getattr(ed, c.op)(c)
    except ValidationError as exc:
        err = exc.errors()[0]
        raise DomainError(f"Not a valid value for {'.'.join(map(str, err['loc']))}: {err['msg']}") from exc
    prune_links(ed.p)
    check_integrity(ed.m)
    return ed.p, ed.changes
