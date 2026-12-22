"""Extraction, provenance, clarification, protection of confirmed and edited facts."""
import pytest

from workfriend.domain.commands import UpdateElement
from workfriend.domain.models import DomainError, Status
from workfriend.domain.proposal import Proposal, apply_proposal
from workfriend.outputs.documents import narrative, narrative_markdown, register
from workfriend.providers import ProviderError
from workfriend.providers.fixture import sample_text
from workfriend.service import Answer, Conflict


def by_id(p):
    return {x.id: x for c in ("nodes", "edges", "roles", "rules", "systems") for x in getattr(p.model, c)}


def test_every_stated_item_quotes_the_source(draft):
    text = draft.sources[0].text
    for x in by_id(draft).values():
        if x.status in ("stated", "confirmed"):
            assert x.evidence, x.id
        else:
            assert x.note or x.evidence, x.id
        for e in x.evidence:
            assert text[e.start:e.end] == e.quote


def test_gaps_are_not_filled_in(draft):
    d = by_id(draft)
    assert d["credit-decision"].role_id is None and d["credit-decision"].status == "unresolved"
    assert d["dispatch"].status == "unresolved"
    assert "£5,000" not in draft.model.model_dump_json() and "back order" not in draft.model.model_dump_json()


def test_answer_one_defer_one_leave_rest(svc, draft):
    q = {x.id: x for x in draft.questions}
    p, changes, warn = svc.clarify(draft.id, [
        Answer(question_id="q-discrepancy", action="answer", text=q["q-discrepancy"].options[0]),
        Answer(question_id="q-credit-release", action="defer"), Answer(question_id="q-no-stock", action="unknown")], draft.revision)
    s = {x.id: x.status for x in p.questions}
    assert (s["q-discrepancy"], s["q-credit-release"], s["q-no-stock"], s["q-dispatch"]) == ("answered", "deferred", "unknown", "open")
    d = by_id(p)
    assert d["resolve-discrepancy"].status == "confirmed" and d["resolve-discrepancy"].evidence[-1].question_id == "q-discrepancy"
    assert d["credit-decision"].status == "unresolved" and d["credit-decision"].role_id is None
    assert any(c.element_id == "resolve-discrepancy" for c in changes) and warn is None
    assert set(by_id(draft)) <= set(d)  # stable IDs
    assert "**deferred**" in narrative_markdown(p) and narrative(p)["provisional"]
    assert {x["status"] for x in register(p)["questions"]} >= {"deferred", "unknown"}
    assert {x.id for x in p.questions if x.round == 2}  # second round follows


def test_different_answer_gives_different_process(svc, draft):
    q = next(x for x in draft.questions if x.id == "q-dispatch")
    p, *_ = svc.clarify(draft.id, [Answer(question_id=q.id, action="answer", text=q.options[1])], draft.revision)
    assert "dispatch" not in {r.id for r in p.model.roles} and by_id(p)["update-order"].role_id == "warehouse"
    # changing the answer later replaces the fact, and both answers stay on file
    p, *_ = svc.clarify(p.id, [Answer(question_id=q.id, action="answer", text="Something else entirely")], p.revision)
    assert [s.id for s in p.sources if s.kind == "answer"] == ["ans-q-dispatch", "ans-q-dispatch-v2"]


def test_unrecognised_answer_is_saved_not_faked(svc, draft):
    before = draft.model.model_dump()
    p, changes, warn = svc.clarify(draft.id, [Answer(question_id="q-no-stock", action="answer", text="We phone our sister depot")], draft.revision)
    q = next(x for x in p.questions if x.id == "q-no-stock")
    assert q.status == "answered" and not q.incorporated and "not applied" in warn
    assert p.model.model_dump() == before and narrative(p)["provisional"]


def test_provider_cannot_overwrite_people(svc, draft):
    p, _ = svc.command(draft.id, [UpdateElement(op="update", kind="node", id="resolve-discrepancy", fields={"role_id": "sales"})], draft.revision)
    q = next(x for x in p.questions if x.id == "q-discrepancy")
    p, changes, _ = svc.clarify(p.id, [Answer(question_id=q.id, action="answer", text=q.options[0])], p.revision)
    assert by_id(p)["resolve-discrepancy"].role_id == "sales"
    assert any(i.kind == "conflict" and i.element_ids == ["resolve-discrepancy"] for i in p.issues)
    assert any(c.action == "skipped" for c in changes)


def test_unsupported_claims_are_downgraded(draft):
    p, _ = apply_proposal(draft, Proposal(nodes=[
        {"id": "n1", "label": "Made up", "status": "stated", "evidence": [{"source_id": "src-1", "quote": "The CEO signs it"}]},
        {"id": "n2", "label": "Sure of itself", "status": "confirmed", "evidence": [{"source_id": "src-1", "quote": "Sales validates it"}]}]))
    d = by_id(p)
    assert d["n1"].status == Status.inferred and not d["n1"].evidence and "no matching passage" in d["n1"].note
    assert d["n2"].status == Status.stated


def test_confirmed_facts_resist_later_proposals(full):
    p, ch = apply_proposal(full, Proposal(nodes=[{"id": "hold-order", "role_id": "sales"}], remove_ids=["resolve-discrepancy"]))
    d = by_id(p)
    assert d["hold-order"].role_id == "finance" and "resolve-discrepancy" in d
    assert sum(i.kind == "conflict" for i in p.issues) == 2


def test_bad_proposal_is_rejected_whole(draft):
    with pytest.raises(DomainError):
        apply_proposal(draft, Proposal(nodes=[{"id": "ok", "label": "Fine"}], edges=[{"id": "e", "source": "ok", "target": "ghost"}]))
    assert "ok" not in by_id(draft)


def test_edit_reaches_narrative_and_summaries(svc, full):
    from workfriend.projection.view import preset_view, project_view
    p, _ = svc.command(full.id, [UpdateElement(op="update", kind="node", id="invoice-order", fields={"label": "Raise invoice"})], full.revision)
    g = project_view(p, preset_view(p, "executive"))
    assert "Raise invoice" in next(n for n in g["nodes"] if n["id"] == "receive-payment")["summary"]
    assert "Finance: raise invoice" in " ".join(s["text"] for s in narrative(p)["sections"])
    p, _ = svc.command(p.id, [UpdateElement(op="update", kind="node", id="receive-payment", fields={"summary": "Get paid"})], p.revision)
    assert next(n for n in project_view(p, preset_view(p, "executive"))["nodes"] if n["id"] == "receive-payment")["summary"] == "Get paid"


def test_undo_and_stale_revision(svc, draft):
    cmd = [UpdateElement(op="update", kind="node", id="pick-items", fields={"label": "Pick"})]
    p, _ = svc.command(draft.id, cmd, draft.revision)
    with pytest.raises(Conflict):
        svc.command(draft.id, cmd, draft.revision)
    u = svc.undo(p.id, p.revision)
    assert u.revision == p.revision + 1 and u.model == draft.model and u.history[-1].summary.startswith("Undid")


# ---- rule-based provider
def extract(svc, text):
    p = svc.create("t", text)
    return svc.extract(p.id, "rules", 0)[0]


def test_rules_negation_is_a_rule_not_a_step(svc):
    p = extract(svc, sample_text())
    assert any("don't ship" in r.text for r in p.model.rules)
    assert not any("ship" in n.label.lower() for n in p.model.nodes)
    assert {"Sales", "Finance", "Warehouse"} <= {r.name for r in p.model.roles}


def test_rules_branches_passives_and_headings(svc):
    p = extract(svc, "# Intake\nThe receptionist logs the call. If the fault is urgent, the engineer visits the site. "
                     "Otherwise, the planner schedules a visit.\n# Close\nInvoices are sometimes sent.")
    labels = {n.label: n for n in p.model.nodes}
    e = {(by_id(p)[x.source].label, x.label, by_id(p)[x.target].label) for x in p.model.edges}
    assert ("The fault is urgent?", "Yes", "Visit the site") in e and ("The fault is urgent?", "No", "Schedule a visit") in e
    assert labels["Invoices are sometimes sent"].status == "unresolved" and labels["Invoices are sometimes sent"].parent_id == labels["Close"].id
    assert any("sometimes" in q.text for q in p.questions)


@pytest.mark.parametrize("text", ["Hello.", "???", "Lorem ipsum dolor sit amet."])
def test_rules_unreadable_text_is_an_error(svc, text):
    with pytest.raises(ProviderError, match="No steps"):
        extract(svc, text)


def test_fixture_refuses_other_text(svc):
    p = svc.create("t", "Sales checks the order.")
    with pytest.raises(ProviderError, match="only understands the supplied"):
        svc.extract(p.id, "fixture", 0)
