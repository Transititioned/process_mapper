"""One model, many views: hierarchy, black-boxed lanes and boundary connections."""
import itertools
import random

import pytest

from workfriend.domain.models import Index
from workfriend.projection.contract import ViewGraph
from workfriend.projection.view import ViewState, preset_view, project_view


def ids(g):
    return {n["id"] for n in g["nodes"]}


def flows(g):
    return {(e["source"], e["target"]) for e in g["edges"]}


def test_executive_is_three_connected_stages(full):
    g = project_view(full, preset_view(full, "executive"))
    assert ids(g) == {"receive-order", "fulfil-order", "receive-payment"}
    assert flows(g) == {("receive-order", "fulfil-order"), ("fulfil-order", "receive-payment")}
    assert g["lanes"] == [] and g["hidden_exception_count"] > 0
    assert not any("Yes" in e["label"] or "Released" == e["label"] for e in g["edges"])  # hidden outcomes make no sense here


def test_operational_shows_lanes_and_collapsed_subprocesses(full):
    g = project_view(full, preset_view(full, "operational"))
    assert {"sales", "finance", "warehouse", "dispatch"} <= {x["id"] for x in g["lanes"]}
    assert {"check-credit", "pick-and-pack", "dispatch-order"} <= ids(g) and "pick-items" not in ids(g)


def test_expand_one_subprocess_only(full):
    v = preset_view(full, "operational")
    v.expanded.append("pick-and-pack")
    g = project_view(full, v)
    assert {"allocate-stock", "pick-items", "verify-items", "resolve-discrepancy", "pack-order"} <= ids(g)
    assert "pick-and-pack" not in ids(g) and {"check-credit", "resolve-shortage", "dispatch-order"} <= ids(g)
    assert ("resolve-discrepancy", "verify-items") in flows(g) and ("pack-order", "dispatch-order") in flows(g)


def test_scope_has_breadcrumbs_and_named_outside_connections(full):
    g = project_view(full, ViewState(scope_id="pick-and-pack", show_lanes=True, show_exceptions=True))
    assert [b["label"] for b in g["breadcrumbs"]] == ["Order to payment", "Fulfil order", "Pick and pack"]
    outside = {n["label"]: n["way"] for n in g["nodes"] if n["kind"] == "external"}
    assert outside["Stock available?"] == "in" and outside["Send order out"] == "out"


def test_collapsed_finance_keeps_boundary_and_restores(full):
    v = preset_view(full, "detailed")
    before = project_view(full, v)
    v.collapsed_roles = ["finance"]
    g = project_view(full, v)
    fin = {n.id for n in full.model.nodes if n.role_id == "finance" and not Index(full.model).is_composite(n.id)}
    assert not fin & ids(g) and {"pick-items", "validate-order"} <= ids(g)
    box = next(n for n in g["nodes"] if n["id"] == "lane:finance")
    assert box["count"] == 11
    assert "Credit released" in box["outputs"] and "Fulfilled order" in box["inputs"]
    # Every model connection that crosses the Finance boundary is still represented, with its direction.
    crossing = {e.id for e in full.model.edges if (e.source in fin) != (e.target in fin)}
    shown = {i for e in g["edges"] for i in e["edge_ids"] if "lane:finance" in (e["source"], e["target"])}
    assert crossing == shown
    assert {("lane:finance", "check-stock"), ("order-valid", "lane:finance"), ("send-delivery-info", "lane:finance")} <= flows(g)
    v.collapsed_roles = []
    assert project_view(full, v) == before


def test_collapsing_a_lead_lane_does_not_hide_other_teams_work(full):
    v = preset_view(full, "operational")
    v.collapsed_roles = ["warehouse"]  # leads "Resolve shortage", in which Sales and the customer take part
    g = project_view(full, v)
    n = next(n for n in g["nodes"] if n["id"] == "resolve-shortage")
    assert n["lane_id"] in ("sales", "customer")
    assert "pick-and-pack" not in ids(g)


def test_cross_lane_subprocess_expands_across_lanes(full):
    v = preset_view(full, "operational")
    v.expanded.append("resolve-shortage")
    g = project_view(full, v)
    lanes = {n["lane_id"] for n in g["nodes"] if n.get("parent") == "resolve-shortage"}
    assert lanes == {"warehouse", "sales", "customer"}


def test_role_group_merges_into_one_black_box(full):
    v = preset_view(full, "operational")
    v.collapsed_groups = ["Office"]
    g = project_view(full, v)
    assert "group:Office" in {x["id"] for x in g["lanes"]} and not {"sales", "finance"} & {x["id"] for x in g["lanes"]}
    assert ("lane:group:Office", "check-stock") in flows(g)


def test_hiding_exceptions_is_only_a_view(full):
    dump = full.model_dump()
    v = preset_view(full, "detailed")
    v.show_exceptions = False
    g = project_view(full, v)
    assert "resolve-discrepancy" not in ids(g) and "resolve-shortage" not in ids(g) and ("verify-items", "quantities-match") in flows(g)
    assert next(n for n in g["nodes"] if n["id"] == "quantities-match")["hidden_exceptions"] == 1
    v.show_exceptions = True
    assert "resolve-discrepancy" in ids(project_view(full, v))
    assert full.model_dump() == dump


def test_draft_shows_unassigned_lane_and_open_questions(draft):
    g = project_view(draft, preset_view(draft, "detailed"))
    assert "unassigned" in {x["id"] for x in g["lanes"]} and g["provisional"]
    n = next(n for n in g["nodes"] if n["id"] == "credit-decision")
    assert n["status"] == "unresolved" and n["question_ids"] == ["q-credit-release"]


def test_collapsed_lead_lane_takes_its_unowned_steps_along(draft):
    """Before clarification nobody owns the credit release. Collapsing Finance must
    not leave its credit check on show under "Unassigned"."""
    v = preset_view(draft, "operational")
    v.collapsed_roles = ["finance"]
    g = project_view(draft, v)
    assert "check-credit" not in ids(g)
    assert any("check-credit" in str(p) for n in g["nodes"] if n["id"] == "lane:finance" for p in n["ports"])
    assert any(e["target"] == "lane:finance" for e in g["edges"])


def test_summaries_leave_out_steps_of_collapsed_lanes(full):
    v = preset_view(full, "operational")
    v.collapsed_roles = ["sales"]
    for n in project_view(full, v)["nodes"]:
        if n.get("auto_summary"):
            hidden = {x.label for x in full.model.nodes if x.role_id == "sales" and x.parent_id == n["id"]}
            assert not [x for x in hidden if x in n["auto_summary"]]


@pytest.mark.parametrize("seed", range(40))
def test_any_view_is_consistent(full, seed):
    """No dangling connection, no lost boundary connection, for random combinations of view settings."""
    r = random.Random(seed)
    idx = Index(full.model)
    comps = [n.id for n in full.model.nodes if idx.is_composite(n.id)]
    pick = lambda xs: [x for x in xs if r.random() < 0.5]  # noqa: E731
    v = ViewState(scope_id=r.choice([None, None, *comps]), expanded=pick(comps), show_lanes=r.random() < 0.8,
                  collapsed_roles=pick([x.id for x in full.model.roles]), collapsed_groups=pick(["Office", "Operations"]),
                  show_exceptions=r.random() < 0.7, show_detail=True, show_systems=True)
    g = project_view(full, v)
    ViewGraph.model_validate(g)  # the published frontend contract
    known = ids(g)
    ports = {p["id"] for n in g["nodes"] if n["kind"] == "lanebox" for p in n["ports"]}
    assert len(known) == len(g["nodes"])
    for e in g["edges"]:
        assert e["source"] in known and e["target"] in known
        assert all(p is None or p in ports for p in (e["source_port"], e["target_port"]))
    shown = list(itertools.chain.from_iterable(e["edge_ids"] for e in g["edges"]))
    assert len(shown) == len(set(shown))
    if v.show_exceptions and v.scope_id is None:
        # An edge may only vanish if both ends fall inside the same box or the same black-boxed lane.
        where = {}
        for n in g["nodes"]:
            members = [x for p in n["ports"] for x in p["node_ids"]] if n["kind"] == "lanebox" else [n["id"]]
            for x in members:
                for y in [x, *idx.descendants(x)]:
                    where[y] = n["id"]
        for e in full.model.edges:
            if where[idx.exit(e.source)] != where[idx.entry(e.target)]:
                assert e.id in shown, e.id
