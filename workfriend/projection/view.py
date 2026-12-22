"""Projects the one canonical model onto whatever the viewer has chosen to see.

``project_view(project, view)`` is a pure function: model + view state in, a
graph of visible boxes, lanes, frames and connections out. It never edits the
model. Layout (geometry) happens later, in the browser.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ..domain.models import Index, Node, NodeType, Project, Status

UNASSIGNED = "unassigned"


class Viewport(BaseModel):
    x: float = 0
    y: float = 0
    k: float = Field(default=1, gt=0, le=20)


class ViewState(BaseModel):
    """Saved separately from the process; changing it never creates a revision."""
    model_config = ConfigDict(extra="ignore")
    preset: Literal["executive", "operational", "department", "detailed", "custom"] = "executive"
    base_preset: str = "executive"
    scope_id: str | None = None
    expanded: list[str] = Field(default_factory=list)
    show_lanes: bool = False
    collapsed_roles: list[str] = Field(default_factory=list)
    collapsed_groups: list[str] = Field(default_factory=list)
    focus_role_id: str | None = None
    show_exceptions: bool = False
    show_systems: bool = False
    show_detail: bool = False
    viewport: Viewport | None = None  # visual zoom only


def preset_view(project: Project, name: str, role_id: str | None = None) -> ViewState:
    idx = Index(project.model)
    composites = [n.id for n in project.model.nodes if idx.is_composite(n.id)]
    base = {"preset": name, "base_preset": name}
    if name == "executive":
        return ViewState(**base)
    if name == "operational":
        top = [n.id for n in idx.children.get(None, []) if idx.is_composite(n.id)]
        return ViewState(**base, expanded=top, show_lanes=True, show_exceptions=True)
    if name == "detailed":
        return ViewState(**base, expanded=composites, show_lanes=True, show_exceptions=True, show_systems=True,
                         show_detail=True)
    if name == "department":
        counts = {r.id: sum(n.role_id == r.id and not idx.is_composite(n.id) for n in project.model.nodes)
                  for r in project.model.roles if r.kind == "internal"}
        role_id = role_id if role_id in idx.roles else (max(counts, key=counts.get) if counts else None)
        mine = [n.id for n in project.model.nodes if n.role_id == role_id and not idx.is_composite(n.id)]
        expanded = {a for n in mine for a in idx.ancestors(n)}
        return ViewState(**base, expanded=[c for c in composites if c in expanded], show_lanes=True,
                         show_exceptions=True, focus_role_id=role_id,
                         collapsed_roles=[r.id for r in project.model.roles if r.id != role_id])
    raise ValueError(f"Unknown preset '{name}'.")


def _worst(statuses: list[Status]) -> str:
    for s in (Status.unresolved, Status.inferred, Status.stated):
        if s in statuses:
            return s.value
    return Status.confirmed.value


def _uniq(items) -> list:
    return list(dict.fromkeys(x for x in items if x))


def project_view(project: Project, view: ViewState) -> dict[str, Any]:
    m = project.model
    idx = Index(m)
    nodes = idx.nodes
    scope = view.scope_id if view.scope_id in nodes and idx.is_composite(view.scope_id) else None
    expanded = {e for e in view.expanded if e in nodes and idx.is_composite(e)}
    open_q: dict[str, list[str]] = {}
    for q in project.questions:
        if q.status != "answered" or not q.incorporated:
            for i in q.element_ids:
                open_q.setdefault(i, []).append(q.id)

    def path(nid: str) -> list[str] | None:
        """From just below the scope down to the node; None when outside the scope."""
        chain = [nid, *idx.ancestors(nid)]
        if scope is not None:
            if scope not in chain[1:]:
                return None
            chain = chain[:chain.index(scope)]
        return chain[::-1]

    def hidden(nid: str) -> bool:
        if view.show_exceptions:
            return False
        p = path(nid) or []
        return any(nodes[x].exception for x in p)

    def rep(nid: str) -> str | None:
        """The box that stands for this node in the current view."""
        p = path(nid)
        if p is None:
            return None
        for x in p:
            if x not in expanded:
                return x
        return nid

    # ---- lanes
    def role_key(role_id: str | None) -> str:
        return role_id if role_id in idx.roles else UNASSIGNED

    def role_collapsed(key: str) -> bool:
        r = idx.roles.get(key)
        return key in view.collapsed_roles or bool(r and r.group and r.group in view.collapsed_groups)

    def lane_of_role(key: str) -> str:
        r = idx.roles.get(key)
        if r and r.group and r.group in view.collapsed_groups:
            return f"group:{r.group}"
        return key

    def involved(nid: str) -> list[str]:
        ids = idx.leaves(nid) if idx.is_composite(nid) else [nid]
        if not view.show_exceptions:
            ids = [i for i in ids if not nodes[i].exception] or ids
        keys = [role_key(nodes[i].role_id) for i in ids]
        lead = [role_key(nodes[nid].role_id)] if nodes[nid].role_id else []
        return sorted(set(keys + lead), key=lambda k: (-(keys.count(k)), k)) if keys else lead

    def lane_role(nid: str) -> tuple[str, bool]:
        """(role whose lane holds this box, is it black-boxed). A collapsed subprocess
        whose lead is black-boxed stays visible with another named participant, so
        collapsing Sales never hides Warehouse work. Steps nobody owns yet do not
        count: they stay with the lead, or collapsing Finance would only move its box."""
        n = nodes[nid]
        inv = involved(nid)
        lead = role_key(n.role_id) if n.role_id or not idx.is_composite(nid) else inv[0]
        if not role_collapsed(lead):
            return lead, False
        if idx.is_composite(nid):
            for k in inv:
                if k != UNASSIGNED and not role_collapsed(k):
                    return k, False
        return lead, True

    visible = _uniq(rep(n.id) for n in sorted(m.nodes, key=lambda n: n.order)
                    if path(n.id) is not None and not hidden(n.id) and not (n.id in expanded))
    visible = [v for v in visible if v not in expanded]

    lane_for: dict[str, str | None] = {}
    boxed: dict[str, str] = {}  # visible node -> lane it is black-boxed into
    for v in visible:
        if not view.show_lanes:
            lane_for[v] = None
            continue
        key, black = lane_role(v)
        lane_for[v] = lane_of_role(key)
        if black:
            boxed[v] = lane_of_role(key)

    def container(nid: str) -> str | None:
        p = path(nid)
        inner = [x for x in p[:-1] if x in expanded]
        return inner[-1] if inner else None

    # ---- connections between visible boxes
    raw = []  # (edge, visible source, visible target, stub leaf outside scope | None)
    for e in m.edges:
        s0 = idx.exit(e.source) if e.source in expanded or e.source == scope else e.source
        t0 = idx.entry(e.target) if e.target in expanded or e.target == scope else e.target
        s, t = rep(s0), rep(t0)
        if s is None and t is None:
            continue
        if not view.show_exceptions and (e.kind == "exception" or idx.is_exception(s0) or idx.is_exception(t0)):
            if e.kind == "exception" or (s and hidden(s0)) or (t and hidden(t0)) or nodes[s0].exception or nodes[t0].exception:
                continue
        raw.append((e, s, t, s0, t0))

    # ---- black boxes: contiguous hidden work keeps its own attachment point ("port")
    parent_uf = {v: v for v in boxed}

    def find(x: str) -> str:
        while parent_uf[x] != x:
            x = parent_uf[x]
        return x

    for e, s, t, *_ in raw:
        if s in boxed and t in boxed and boxed[s] == boxed[t] and container(s) == container(t):
            parent_uf[find(s)] = find(t)
    ports: dict[str, dict] = {}
    port_of: dict[str, str] = {}
    for v in visible:
        if v in boxed:
            root = find(v)
            pid = f"{boxed[v]}#{root}"
            port_of[v] = pid
            port = ports.setdefault(pid, {"id": pid, "lane_id": boxed[v], "parent": container(v), "node_ids": [],
                                          "order": nodes[v].order, "exception": True})
            port["node_ids"].append(v)
            port["exception"] = port["exception"] and idx.is_exception(v)

    out_nodes: list[dict] = []
    out_edges: dict[tuple, dict] = {}
    stubs: dict[str, dict] = {}

    def endpoint(v: str) -> tuple[str, str | None]:
        return (f"lane:{boxed[v]}", port_of[v]) if v in boxed else (v, None)

    for e, s, t, s0, t0 in raw:
        if s is None or t is None:
            outside, inner, way = (s0, t, "in") if s is None else (t0, s, "out")
            on = nodes[outside]
            sid = f"ext-{way}:{outside}"
            own = lane_of_role(role_key(on.role_id))
            usable = view.show_lanes and own in {lane_for[v] for v in visible if v not in boxed}
            stubs.setdefault(sid, {
                "id": sid, "kind": "external", "label": on.label, "way": way, "node_id": outside,
                "lane_id": own if usable else lane_for.get(inner), "parent": None, "order": -1e6 if way == "in" else 1e6,
                "sub": idx.roles[on.role_id].name if on.role_id else "Unassigned", "status": on.status.value,
                "exception": idx.is_exception(outside)})
            a, b = ((sid, None), endpoint(inner)) if way == "in" else (endpoint(inner), (sid, None))
        else:
            a, b = endpoint(s), endpoint(t)
            if a[0] == b[0] and (a[1] is None or a[0].startswith("lane:")):
                continue  # internal to a collapsed box or lane
        label = e.label
        crossing = view.show_lanes and a[0] != b[0] and (a[0].startswith("lane:") or b[0].startswith("lane:"))
        composite_end = any(x in nodes and idx.is_composite(x) for x in (a[0], b[0]))
        # "Yes" means nothing once the decision itself is hidden, so say what is handed over instead.
        source_hidden = a[1] is not None or (a[0] in nodes and idx.is_composite(a[0]))
        if e.payload and (source_hidden or (not label and (crossing or composite_end or view.show_detail))):
            label = e.payload
        ge = out_edges.setdefault((a, b, e.kind), {
            "id": e.id, "source": a[0], "target": b[0], "source_port": a[1], "target_port": b[1], "kind": e.kind,
            "labels": [], "edge_ids": [], "statuses": [], "between": []})
        ge["edge_ids"].append(e.id)
        ge["statuses"].append(e.status)
        ge["between"].append(f"{nodes[s0].label} → {nodes[t0].label}")
        if label and label not in ge["labels"]:
            ge["labels"].append(label)
    edges = []
    for ge in out_edges.values():
        labels = ge["labels"]
        ge["label"] = " / ".join(labels) if len(labels) <= 2 else f"{labels[0]} + {len(labels) - 1} more"
        ge["status"] = _worst(ge.pop("statuses"))
        ge["exception"] = ge["kind"] == "exception"
        edges.append(ge)

    # ---- boxes
    names = lambda keys: [idx.roles[k].name if k in idx.roles else "Unassigned" for k in keys]  # noqa: E731
    systems = {s.id: s.name for s in m.systems}

    def questions_in(ids: list[str]) -> list[str]:
        ids = set(ids)
        linked = [e.id for e in m.edges if e.source in ids]
        return _uniq(q for i in [*ids, *linked] for q in open_q.get(i, []))

    def boundary_out(ids: set[str]) -> list[str]:
        return _uniq(e.payload or e.label for e in m.edges if e.source in ids and e.target not in ids
                     and (view.show_exceptions or e.kind == "flow"))

    def describe(nid: str) -> dict:
        n: Node = nodes[nid]
        comp = idx.is_composite(nid)
        inside = [nid, *idx.descendants(nid)]
        leaves = [x for x in inside if not idx.is_composite(x)]
        d: dict[str, Any] = {
            "id": nid, "node_id": nid, "kind": "subprocess" if comp or n.type == NodeType.subprocess else n.type.value,
            "label": n.label, "collapsed": comp, "exception": idx.is_exception(nid), "order": n.order,
            "parent": container(nid), "lane_id": lane_for[nid],
            "status": _worst([nodes[x].status for x in leaves] if comp else [n.status]),
            "role": idx.roles[n.role_id].name if n.role_id else None,
            "question_ids": questions_in(inside), "manual": bool(n.manual_fields)}
        if comp:
            inv = [k for k in involved(nid)]
            outcome = n.outputs or boundary_out(set(inside))
            d["roles"] = names(inv)
            d["count"] = sum(nodes[x].type in (NodeType.task, NodeType.decision, NodeType.subprocess) for x in leaves)
            d["auto_summary"] = " → ".join(k.label for k in idx.children[nid] if not k.exception and
                                           k.type not in (NodeType.start, NodeType.end)
                                           and not (view.show_lanes and lane_role(k.id)[1]))
            d["summary"] = n.summary or d["auto_summary"]
            d["outcome"] = " or ".join(outcome[:2]) + (f" (+{len(outcome) - 2} more)" if len(outcome) > 2 else "")
        if view.show_systems:
            d["systems"] = _uniq(systems[s] for x in inside for s in nodes[x].system_ids)
        if view.show_detail and not comp:
            d["inputs"], d["outputs"] = n.inputs, n.outputs
        if not view.show_exceptions:
            here = set(inside)
            d["hidden_exceptions"] = len({e.id for e in m.edges if e.source in here
                                          and (e.kind == "exception" or idx.is_exception(e.target))
                                          and not idx.is_exception(e.source)})
        return d

    for v in visible:
        if v not in boxed:
            out_nodes.append(describe(v))
    out_nodes.extend(stubs.values())

    # ---- lanes and black boxes
    lanes: list[dict] = []
    if view.show_lanes:
        used = {lane_for[v] for v in visible}
        for key in [*idx.roles, UNASSIGNED]:
            lid = lane_of_role(key)
            if lid not in used or any(ln["id"] == lid for ln in lanes):
                continue
            is_group = lid.startswith("group:")
            members = [r for r in m.roles if lane_of_role(r.id) == lid]
            r = idx.roles.get(key)
            lane = {"id": lid, "label": lid[6:] if is_group else (r.name if r else "Unassigned"),
                    "role_ids": [x.id for x in members], "is_group": is_group, "group": r.group if r else None,
                    "collapsed": role_collapsed(key), "kind": r.kind if r else "unassigned",
                    "status": r.status.value if r else "unresolved"}
            lanes.append(lane)
            if not lane["collapsed"]:
                continue
            box = f"lane:{lid}"
            mine = [p for p in ports.values() if p["lane_id"] == lid]
            hidden_ids = [x for p in mine for v in p["node_ids"] for x in [v, *idx.descendants(v)]]
            hidden_leaves = [x for x in hidden_ids if not idx.is_composite(x)]
            ins = _uniq(x for e in edges if e["target"] == box for x in e["labels"] or [e["between"][0].split(" → ")[0]])
            outs = _uniq(x for e in edges if e["source"] == box for x in e["labels"] or [e["between"][0].split(" → ")[1]])
            for p in mine:
                # Name a block by what leaves it, so the summary says what the lane delivers, not how.
                inside = {x for v in p["node_ids"] for x in [v, *idx.descendants(v)]}
                steps = sum(nodes[x].type in (NodeType.task, NodeType.decision) and not idx.is_composite(x) for x in inside)
                given = _uniq(e.payload or e.label for e in m.edges if e.source in inside and e.target not in inside
                              and (view.show_exceptions or e.kind == "flow"))
                p["label"] = nodes[p["node_ids"][0]].label if len(p["node_ids"]) == 1 else (
                    " / ".join(given[:2]) + (f" +{len(given) - 2}" if len(given) > 2 else "") or nodes[p["node_ids"][-1]].label)
                p["sub"] = f"{steps} step{'s' * (steps != 1)} hidden" if steps else "event"
            out_nodes.append({
                "id": box, "kind": "lanebox", "label": f"{lane['label']} (collapsed)", "lane_id": lid, "parent": None,
                "count": sum(nodes[x].type in (NodeType.task, NodeType.decision) for x in hidden_leaves),
                "summary": (r.summary if r and not is_group else None) or "",
                "inputs": ins, "outputs": outs, "ports": sorted(mine, key=lambda p: p["order"]),
                "status": _worst([nodes[x].status for x in hidden_leaves] or [Status.inferred]),
                "question_ids": questions_in(hidden_ids), "exception": False, "order": 0, "role_ids": lane["role_ids"]})

    containers = []
    shown_parents = {n["parent"] for n in out_nodes} | {p["parent"] for p in ports.values()}
    needed = {c for p in shown_parents if p for c in [p, *[a for a in idx.ancestors(p) if a in expanded]]}
    for n in sorted(m.nodes, key=lambda n: n.order):
        if n.id in needed and path(n.id) is not None:
            containers.append({"id": n.id, "label": n.label, "parent": container(n.id), "order": n.order,
                               "exception": idx.is_exception(n.id), "roles": names(involved(n.id)),
                               "status": _worst([nodes[x].status for x in idx.leaves(n.id)])})

    crumbs = [{"id": None, "label": m.title}]
    if scope:
        crumbs += [{"id": a, "label": nodes[a].label} for a in reversed([scope, *idx.ancestors(scope)])]
    # How deep the activities on screen sit, for the "Level n" caption.
    depth = max((len(idx.ancestors(v)) for v in visible), default=0) + 1
    unresolved = sum(q.status != "answered" for q in project.questions)
    return {
        "nodes": out_nodes, "edges": edges, "lanes": lanes, "containers": containers, "breadcrumbs": crumbs,
        "scope_id": scope, "level": depth, "revision": project.revision, "title": m.title,
        "scope_label": nodes[scope].label if scope else m.title,
        "provisional": is_provisional(project), "unresolved_questions": unresolved,
        "hidden_exception_count": 0 if view.show_exceptions else sum(
            n.exception and path(n.id) is not None for n in m.nodes)}


def is_provisional(project: Project) -> bool:
    idx = Index(project.model)
    leaf_status = [n.status for n in project.model.nodes if not idx.is_composite(n.id)]
    return (any(q.status != "answered" or not q.incorporated for q in project.questions)
            or any(s in (Status.unresolved, Status.inferred) for s in leaf_status))
