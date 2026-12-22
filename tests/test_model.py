"""Schema, integrity, validation and edits."""
import pytest
from pydantic import TypeAdapter, ValidationError

from workfriend.domain.commands import Command, apply_commands
from workfriend.domain.models import DomainError, Edge, Index, Node, ProcessModel, Project, Role, check_integrity
from workfriend.domain.validation import validate


def run(p, *cmds):
    ta = TypeAdapter(list[Command])
    return apply_commands(p, ta.validate_python(list(cmds)))[0]


def nodes(p):
    return {n.id: n for n in p.model.nodes}


def pairs(p):
    return {(e.source, e.target) for e in p.model.edges}


def make(nodes_, edges=(), **kw):
    m = ProcessModel(roles=[Role(id="r", name="R")],
                     nodes=[Node(**{"role_id": "r", "label": n["id"], **n}) for n in nodes_],
                     edges=[Edge(id=f"e{i}", source=a, target=b, label=label) for i, (a, b, label) in enumerate(edges)])
    return Project(id="p", name="P", model=m, **kw)


def codes(p):
    return {(f.code, f.element_ids[0]) if f.element_ids else (f.code, None) for f in validate(p)}


def test_schema_rejects_unknown_fields_bad_ids_and_empty_labels():
    for bad in ({"id": "a", "label": "x", "colour": "red"}, {"id": "../etc", "label": "x"}, {"id": "a", "label": "  "},
                {"id": "a", "label": "x", "type": "magic"}):
        with pytest.raises(ValidationError):
            Node(**bad)


@pytest.mark.parametrize("ns,es,text", [
    ([{"id": "a"}, {"id": "a"}], [], "Duplicate"),
    ([{"id": "a", "parent_id": "zz"}], [], "parent that does not exist"),
    ([{"id": "a"}, {"id": "b", "parent_id": "a"}], [], "not a subprocess"),
    ([{"id": "a", "role_id": "zz"}], [], "role that does not exist"),
    ([{"id": "a"}], [("a", "zz", "")], "does not exist"),
    ([{"id": "a"}], [("a", "a", "")], "to itself"),
    ([{"id": "a", "type": "subprocess", "parent_id": "b"}, {"id": "b", "type": "subprocess", "parent_id": "a"}], [], "contained in itself"),
    ([{"id": "a", "type": "subprocess"}, {"id": "b", "parent_id": "a"}], [("a", "b", "")], "own content"),
])
def test_integrity(ns, es, text):
    with pytest.raises(DomainError, match=text):
        check_integrity(make(ns, es).model)


def test_validation_names_each_problem():
    p = make([{"id": "s", "type": "start"}, {"id": "a", "role_id": None}, {"id": "d", "type": "decision"}, {"id": "dead"},
              {"id": "lost"}, {"id": "x"}, {"id": "y"}], [("s", "a", ""), ("a", "d", ""), ("d", "dead", ""), ("x", "y", ""), ("y", "x", "")])
    c = codes(p)
    assert {("missing_owner", "a"), ("decision_outcomes", "d"), ("unlabelled_outcome", "d"), ("dead_end", "dead"), ("orphan", "lost"),
            ("unreachable", "x"), ("endless_loop", "x"), ("no_end", None)} <= c


def test_loops_and_external_handovers_are_legitimate():
    p = make([{"id": "s", "type": "start"}, {"id": "v", "type": "decision"}, {"id": "fix"}, {"id": "out", "external_handover": True},
              {"id": "e", "type": "end"}], [("s", "v", ""), ("v", "fix", "No"), ("fix", "v", ""), ("v", "out", "Refer"), ("v", "e", "Yes")])
    assert codes(p) == set()


def test_reviewed_finding_is_kept_not_deleted(draft):
    f = next(f for f in validate(draft) if f.code == "dead_end")
    p = run(draft, {"op": "review_finding", "key": f.key, "note": "Handled by the credit team"})
    again = next(x for x in validate(p) if x.key == f.key)
    assert again.reviewed == "Handled by the credit team"
    assert nodes(p).keys() == nodes(draft).keys()


def test_sample_is_clean_once_clarified(full):
    assert validate(full) == []


def test_insert_step_takes_over_flow_and_keeps_everything_else(full):
    p = run(full, {"op": "add_step", "label": "Weigh parcel", "after_id": "pack-order"})
    new = next(n for n in p.model.nodes if n.label == "Weigh parcel")
    assert {("pack-order", new.id), (new.id, "ship-order")} <= pairs(p)
    assert ("pack-order", "ship-order") not in pairs(p)
    assert new.parent_id == "pick-and-pack" and new.role_id == "warehouse"
    assert pairs(full) - pairs(p) == {("pack-order", "ship-order")}
    assert codes(p) == set()


def test_insert_on_connection_and_after_whole_subprocess(full):
    e = next(e for e in full.model.edges if (e.source, e.target) == ("credit-decision", "hold-order"))
    p = run(full, {"op": "add_step", "label": "Log hold", "edge_id": e.id})
    new = next(n.id for n in p.model.nodes if n.label == "Log hold")
    assert {("credit-decision", new), (new, "hold-order")} <= pairs(p)
    p = run(full, {"op": "add_step", "label": "Stage goods", "after_id": "pick-and-pack"})
    new = next(n for n in p.model.nodes if n.label == "Stage goods")
    assert {("pack-order", new.id), (new.id, "ship-order")} <= pairs(p) and new.parent_id == "fulfil-order"


def test_delete_heals_simple_steps_only(full):
    p = run(full, {"op": "delete_node", "id": "pick-items"})
    assert ("allocate-stock", "verify-items") in pairs(p) and codes(p) == set()
    p = run(full, {"op": "delete_node", "id": "quantities-match"})  # two onward paths: the exception is not guessed at
    assert ("verify-items", "pack-order") in pairs(p) and ("verify-items", "resolve-discrepancy") not in pairs(p)
    assert ("unreachable", "resolve-discrepancy") in codes(p)


def test_delete_subprocess_leaves_no_dangling_references(full):
    p = run(full, {"op": "delete_node", "id": "check-credit"})
    ids = {el.id for c in ("nodes", "edges", "roles", "rules", "systems") for el in getattr(p.model, c)}
    assert not {"check-credit", "credit-decision", "hold-order"} & ids
    assert all(i in ids for x in [*p.questions, *p.issues] for i in x.element_ids)
    assert ("order-valid", "check-stock") in pairs(p)


def test_move_after(full):
    p = run(full, {"op": "move_after", "id": "update-order", "after_id": "send-delivery-info"})
    assert {("ship-order", "send-delivery-info"), ("send-delivery-info", "update-order"), ("update-order", "invoice-order")} <= pairs(p)
    with pytest.raises(DomainError):
        run(full, {"op": "move_after", "id": "quantities-match", "after_id": "pack-order"})


def test_group_and_ungroup_round_trip(full):
    p = run(full, {"op": "group", "node_ids": ["pick-items", "verify-items"], "label": "Pick and verify"})
    sp = next(n for n in p.model.nodes if n.label == "Pick and verify")
    assert {k.id for k in Index(p.model).children[sp.id]} == {"pick-items", "verify-items"} and pairs(p) == pairs(full)
    p = run(p, {"op": "ungroup", "id": sp.id})
    assert nodes(p)["pick-items"].parent_id == "pick-and-pack" and pairs(p) == pairs(full)
    with pytest.raises(DomainError, match="same level"):
        run(full, {"op": "group", "node_ids": ["pick-items", "invoice-order"], "label": "X"})


def test_failed_edit_changes_nothing(full):
    before = full.model_dump()
    for bad in ({"op": "update", "kind": "node", "id": "pick-and-pack", "fields": {"parent_id": "pick-items"}},
                {"op": "update", "kind": "node", "id": "pick-items", "fields": {"id": "x"}},
                {"op": "update", "kind": "node", "id": "pick-items", "fields": {"label": ""}},
                {"op": "update", "kind": "node", "id": "pick-and-pack", "fields": {"type": "task"}},
                {"op": "add_edge", "source": "pick-items", "target": "nowhere"}):
        with pytest.raises(DomainError):
            run(full, {"op": "update", "kind": "node", "id": "pack-order", "fields": {"label": "Half done"}}, bad)
    assert full.model_dump() == before


def test_delete_role_unassigns_rather_than_deletes_work(full):
    p = run(full, {"op": "delete", "kind": "role", "id": "dispatch"})
    assert nodes(p)["ship-order"].role_id is None and ("missing_owner", "ship-order") in codes(p)
