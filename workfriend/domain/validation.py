"""Review findings. These never change the model; a person decides."""
from __future__ import annotations

from typing import Literal

from .models import Index, NodeType, Project, Status, Strict


class Finding(Strict):
    key: str
    code: str
    severity: Literal["error", "warning", "info"]
    message: str
    element_ids: list[str]
    reviewed: str | None = None


def validate(project: Project) -> list[Finding]:
    m, idx = project.model, Index(project.model)
    out: list[Finding] = []

    def add(code: str, severity: str, message: str, *ids: str) -> None:
        key = f"{code}:{','.join(sorted(ids))}"
        out.append(Finding(key=key, code=code, severity=severity, message=message, element_ids=list(ids),
                           reviewed=project.reviewed_findings.get(key)))

    leaves = [n for n in m.nodes if not idx.is_composite(n.id)]
    if not leaves:
        return out
    succ: dict[str, set[str]] = {n.id: set() for n in leaves}
    pred: dict[str, set[str]] = {n.id: set() for n in leaves}
    for e in m.edges:
        s, t = idx.exit(e.source), idx.entry(e.target)
        succ[s].add(t)
        pred[t].add(s)

    def reach(starts, graph) -> set[str]:
        seen, todo = set(starts), list(starts)
        while todo:
            for x in graph[todo.pop()]:
                if x not in seen:
                    seen.add(x)
                    todo.append(x)
        return seen

    starts = [n.id for n in leaves if n.type == NodeType.start]
    if not starts:
        add("no_start", "warning", "The process has no start event.")
    if not any(n.type == NodeType.end for n in leaves):
        add("no_end", "warning", "The process has no end event.")
    from_start = reach(starts, succ)
    can_stop = {n.id for n in leaves if n.type == NodeType.end or n.external_handover or not succ[n.id]}
    to_end = reach(can_stop, pred)

    for n in leaves:
        q = f"'{n.label}'"
        if n.type == NodeType.subprocess:
            add("empty_subprocess", "info", f"{q} is a subprocess with no detail yet.", n.id)
        if n.role_id is None:
            add("missing_owner", "warning", f"{q} has no responsible role.", n.id)
        if not succ[n.id] and not pred[n.id] and len(leaves) > 1:
            add("orphan", "error", f"{q} is not connected to anything.", n.id)
            continue
        if n.type == NodeType.decision:
            outs = [e for e in m.edges if e.source == n.id]
            if len(outs) < 2:
                add("decision_outcomes", "warning", f"Decision {q} has {len(outs)} outcome{'s' * (len(outs) != 1)}; "
                    "at least two are expected.", n.id)
            for e in outs:
                if not e.label:
                    add("unlabelled_outcome", "warning", f"An outcome of {q} (to '{idx.nodes[e.target].label}') "
                        "has no label.", n.id, e.id)
            labels = [e.label.lower() for e in outs if e.label]
            if len(labels) != len(set(labels)):
                add("duplicate_outcome", "warning", f"Two outcomes of {q} have the same label.", n.id)
        if n.type != NodeType.end and not succ[n.id] and not n.external_handover:
            add("dead_end", "warning", f"{q} leads nowhere. Connect it, end the process there, or mark it as an "
                "external handover.", n.id)
        if starts and n.id not in from_start:
            add("unreachable", "warning", f"{q} cannot be reached from the start.", n.id)
        if n.id not in to_end:
            add("endless_loop", "warning", f"{q} is in a loop with no way out.", n.id)
        if n.type == NodeType.start and pred[n.id]:
            add("start_has_input", "warning", f"Start event {q} has an incoming connection.", n.id)
        if n.type == NodeType.end and succ[n.id]:
            add("end_has_output", "warning", f"End event {q} has an outgoing connection.", n.id)
    for n in m.nodes:
        if n.status == Status.confirmed and not n.evidence:
            add("confirmed_no_evidence", "info", f"'{n.label}' is confirmed but has no evidence.", n.id)
    rank = {"error": 0, "warning": 1, "info": 2}
    return sorted(out, key=lambda f: (f.reviewed is not None, rank[f.severity]))
