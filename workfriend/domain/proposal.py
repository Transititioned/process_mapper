"""Applying provider proposals.

A provider (fixture, rule-based or AI) never touches the model. It returns a
Proposal - upserts by stable ID - and this module decides what is allowed:

* a "stated" item needs a quote that really is in the source, else it is inferred;
* "confirmed" can only come from an answer the user just gave;
* fields a person edited, and confirmed facts, are never overwritten: a clash
  becomes an issue in the register for someone to settle.
"""
from __future__ import annotations

from pydantic import Field

from .evidence import verify
from .models import (COLLECTIONS, Change, DomainError, Edge, Element, Evidence, Id, Issue, Node, Project,
                     Question, Role, Rule, Status, Strict, System, check_integrity, slug, unique_id)


class Proposal(Strict):
    title: str | None = None
    purpose: str | None = None
    summary: str = ""
    # Patches: only the keys present are applied. `id` is required.
    roles: list[dict] = Field(default_factory=list)
    systems: list[dict] = Field(default_factory=list)
    rules: list[dict] = Field(default_factory=list)
    nodes: list[dict] = Field(default_factory=list)
    edges: list[dict] = Field(default_factory=list)
    remove_ids: list[Id] = Field(default_factory=list)
    questions: list[Question] = Field(default_factory=list)
    issues: list[Issue] = Field(default_factory=list)
    resolve_issue_ids: list[Id] = Field(default_factory=list)


TYPES: dict[str, type[Element]] = {"roles": Role, "systems": System, "rules": Rule, "nodes": Node, "edges": Edge}
PROVENANCE = {"id", "status", "evidence", "note", "manual_fields"}
IDENTITY_FIELDS = {"label", "name", "text", "role_id", "type", "source", "target", "parent_id"}


def element_label(el: Element) -> str:
    for attr in ("label", "name", "text"):
        if getattr(el, attr, ""):
            return getattr(el, attr)
    return f"{el.source} → {el.target}" if isinstance(el, Edge) else el.id


def _plain(v):
    return v.value if isinstance(v, Status) else v


def apply_proposal(project: Project, proposal: Proposal, answered: set[str] = frozenset()) -> tuple[Project, list[Change]]:
    p = project.model_copy(deep=True)
    sources = {s.id: s for s in p.sources}
    changes: list[Change] = []

    def conflict(el: Element, field: str, wanted) -> None:
        changes.append(Change(element_id=el.id, label=element_label(el), action="skipped", field=field,
                              before=_plain(getattr(el, field, None)), after=wanted))
        p.issues.append(Issue(
            id=unique_id(f"conflict-{slug(el.id, 40)}-{slug(field, 20)}", [i.id for i in p.issues]),
            kind="conflict", severity="medium", title=f"Suggested change to '{element_label(el)[:120]}' not applied",
            detail=f"A suggestion wanted to change {field.replace('_', ' ')} to '{wanted}', "
                   "but this was edited or confirmed by a person. Decide which is right.",
            element_ids=[el.id]))

    for coll, cls in TYPES.items():
        items: list[Element] = getattr(p.model, coll)
        for patch in getattr(proposal, coll):
            patch = dict(patch)
            pid = patch.get("id")
            if not pid:
                raise DomainError(f"A proposed item in {coll} has no ID.")
            patch.pop("manual_fields", None)
            raw_ev = [e if isinstance(e, Evidence) else Evidence.model_validate(e) for e in patch.pop("evidence", [])]
            evidence = [v for v in (verify(e, sources) for e in raw_ev) if v]
            from_answer = any(e.question_id in answered for e in evidence)
            wanted = Status(patch.pop("status")) if "status" in patch else None
            note = patch.pop("note", None)
            if wanted == Status.confirmed and not from_answer:
                wanted = Status.stated
            if wanted == Status.stated and not evidence:
                wanted = Status.inferred
                note = note or "Marked as inferred: no matching passage was found in the source."

            current = next((x for x in items if x.id == pid), None)
            if current is None:
                el = cls.model_validate({**patch, "status": wanted or Status.inferred, "evidence": evidence,
                                         "note": note or ""})
                items.append(el)
                changes.append(Change(element_id=el.id, label=element_label(el), action="added", after=el.status.value))
                continue

            for field, value in patch.items():
                if field in PROVENANCE:
                    continue
                if field not in cls.model_fields:
                    raise DomainError(f"Unknown field '{field}' proposed for {pid}.")
                before = getattr(current, field)
                probe = current.model_copy(deep=True)
                setattr(probe, field, value)  # validates and coerces
                value = getattr(probe, field)
                if before == value:
                    continue
                locked = field in current.manual_fields or (
                    current.status == Status.confirmed and field in IDENTITY_FIELDS and not from_answer)
                if locked:
                    conflict(current, field, value)
                    continue
                setattr(current, field, value)
                changes.append(Change(element_id=pid, label=element_label(current), action="changed", field=field,
                                      before=_plain(before), after=_plain(value)))
            have = {(e.source_id, e.quote) for e in current.evidence}
            current.evidence = current.evidence + [e for e in evidence if (e.source_id, e.quote) not in have]
            if wanted and wanted != current.status and (current.status != Status.confirmed or from_answer):
                changes.append(Change(element_id=pid, label=element_label(current), action="changed", field="status",
                                      before=current.status.value, after=wanted.value))
                current.status = wanted
            if note is not None:
                current.note = note
            elif from_answer and wanted == Status.confirmed:
                current.note = ""

    for rid in proposal.remove_ids:
        _remove(p, rid, answered, changes, conflict)

    if proposal.title and p.model.title == "Untitled process":
        p.model.title = proposal.title
    if proposal.purpose and not p.model.purpose:
        p.model.purpose = proposal.purpose

    ids = {el.id for c in COLLECTIONS.values() for el in getattr(p.model, c)}
    known_q = {q.id for q in p.questions}
    for q in proposal.questions:
        if q.id not in known_q:  # never reopen or overwrite a question the user has dealt with
            q = q.model_copy(update={"element_ids": [i for i in q.element_ids if i in ids], "status": "open",
                                     "answer": "", "incorporated": False})
            p.questions.append(q)
            known_q.add(q.id)
    known_i = {i.id for i in p.issues}
    for i in proposal.issues:
        if i.id not in known_i:
            p.issues.append(i.model_copy(update={"element_ids": [x for x in i.element_ids if x in ids]}))
    for i in p.issues:
        if i.id in proposal.resolve_issue_ids:
            i.status = "resolved"
    prune_links(p)
    check_integrity(p.model)
    return p, changes


def _remove(p: Project, rid: str, answered: set[str], changes: list[Change], conflict) -> None:
    for coll in COLLECTIONS.values():
        items = getattr(p.model, coll)
        el = next((x for x in items if x.id == rid), None)
        if el is None:
            continue
        if el.manual_fields or (el.status == Status.confirmed and not answered):
            conflict(el, "existence", "removed")
            return
        if coll == "roles" and any(n.role_id == rid for n in p.model.nodes) or (
                coll == "nodes" and any(n.parent_id == rid for n in p.model.nodes)):
            conflict(el, "existence", "removed")
            return
        items.remove(el)
        changes.append(Change(element_id=rid, label=element_label(el), action="removed"))
        if coll == "nodes":
            for e in [e for e in p.model.edges if rid in (e.source, e.target)]:
                p.model.edges.remove(e)
                changes.append(Change(element_id=e.id, label=element_label(e), action="removed"))
        return


def prune_links(p: Project) -> None:
    """Drop register and rule links to items that no longer exist."""
    ids = {el.id for c in COLLECTIONS.values() for el in getattr(p.model, c)}
    node_ids = {n.id for n in p.model.nodes}
    for x in [*p.questions, *p.issues]:
        x.element_ids = [i for i in x.element_ids if i in ids]
    for r in p.model.rules:
        r.node_ids = [i for i in r.node_ids if i in node_ids]
