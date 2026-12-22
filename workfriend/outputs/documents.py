"""Narrative and register, generated from the same model as the map."""
from __future__ import annotations

from ..domain.models import Index, NodeType, Project
from ..domain.validation import Finding, validate
from ..projection.view import is_provisional

STATUS_TEXT = {"stated": "stated in source", "confirmed": "confirmed", "inferred": "inferred, not confirmed",
               "unresolved": "unresolved"}


def narrative(project: Project) -> dict:
    m, idx = project.model, Index(project.model)
    systems = {s.id: s.name for s in m.systems}
    waiting: dict[str, list[str]] = {}
    for q in project.questions:
        if q.status != "answered" or not q.incorporated:
            for i in q.element_ids:
                waiting.setdefault(i, []).append(q.id)
    sections: list[dict] = []

    def who(n) -> str:
        return idx.roles[n.role_id].name if n.role_id else "Owner not yet known"

    def sentence(n) -> str:
        outs = [e for e in m.edges if e.source == n.id]
        label = n.label[0].lower() + n.label[1:] if n.label[1:2].islower() else n.label
        if n.type == NodeType.start:
            text = f"The process starts: {label.rstrip('.')}."
        elif n.type == NodeType.end:
            text = f"This path ends: {label.rstrip('.')}."
        elif n.type == NodeType.decision:
            text = f"{who(n)} decides: {n.label.rstrip('?')}?"
            for e in outs:
                text += f" {e.label or 'Unlabelled outcome'}: go to “{idx.nodes[e.target].label}”."
        else:
            text = f"{who(n)}: {label.rstrip('.')}."
        if n.description:
            text += f" {n.description.rstrip('.')}."
        if n.outputs:
            text += f" Produces {', '.join(n.outputs)}."
        if n.system_ids:
            text += f" Uses {', '.join(systems[s] for s in n.system_ids)}."
        if n.type != NodeType.decision:
            for e in outs:
                t = idx.nodes[e.target]
                if t.role_id != n.role_id or e.kind == "exception":
                    what = f"{e.payload} " if e.payload else ""
                    text += f" Hands {what}over to {who(t)} (“{t.label}”)."
        if n.external_handover:
            text += " Work leaves this process here."
        return text

    def walk(parent: str | None, depth: int, number: str) -> None:
        kids = idx.children.get(parent, [])
        for i, n in enumerate(kids, 1):
            num = f"{number}{i}"
            section = {"node_id": n.id, "number": num, "depth": depth, "heading": idx.is_composite(n.id),
                       "label": n.label, "status": n.status.value, "exception": idx.is_exception(n.id),
                       "question_ids": waiting.get(n.id, []),
                       "rules": [{"id": r.id, "text": r.text, "status": r.status.value} for r in m.rules
                                 if n.id in r.node_ids]}
            if section["heading"]:
                roles = [idx.roles[r].name for r in dict.fromkeys(idx.nodes[x].role_id for x in idx.leaves(n.id)) if r]
                section["text"] = " ".join(filter(None, [n.description or n.summary,
                                                         f"Involves {', '.join(roles)}." if roles else ""]))
            else:
                section["text"] = sentence(n)
            sections.append(section)
            walk(n.id, depth + 1, num + ".")

    walk(None, 1, "")
    linked = {i for r in m.rules for i in r.node_ids}
    return {"title": m.title, "purpose": m.purpose, "provisional": is_provisional(project), "sections": sections,
            "general_rules": [{"id": r.id, "text": r.text, "status": r.status.value} for r in m.rules
                              if not (set(r.node_ids) & linked)]}


def narrative_markdown(project: Project) -> str:
    n = narrative(project)
    out = [f"# {n['title']}", ""]
    if n["provisional"]:
        out += ["> **Provisional.** Contains inferred or unresolved items. See the register at the end.", ""]
    if n["purpose"]:
        out += [n["purpose"], ""]
    for s in n["sections"]:
        if s["heading"]:
            out += ["", f"{'#' * min(s['depth'] + 1, 6)} {s['number']} {s['label']}", ""]
            if s["text"]:
                out += [s["text"], ""]
        else:
            flag = "" if s["status"] == "confirmed" else f" _[{STATUS_TEXT[s['status']]}]_"
            out.append(f"- **{s['number']}** {s['text']}{flag} `{s['node_id']}`")
            out += [f"  - Rule: {r['text']}" + ("" if r["status"] == "confirmed" else f" _[{STATUS_TEXT[r['status']]}]_")
                    for r in s["rules"]]
    out += ["", "## Questions and issues", ""]
    for q in project.questions:
        out.append(f"- **{q.status}** ({q.priority}): {q.text}" + (f" — {q.answer}" if q.answer else ""))
    out += [f"- **{i.status}** ({i.kind}): {i.title}" for i in project.issues]
    return "\n".join(out) + "\n"


def register(project: Project, findings: list[Finding] | None = None) -> dict:
    findings = validate(project) if findings is None else findings
    return {"questions": [q.model_dump() for q in project.questions],
            "issues": [i.model_dump() for i in project.issues],
            "findings": [f.model_dump() for f in findings]}
