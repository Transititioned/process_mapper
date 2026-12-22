"""Rule-based first draft for any text. Not AI: a handful of sentence patterns.

It keeps to what the wording supports. Order is read from sentence order and
marked inferred; vague words and one-sided conditions become questions.
"""
from __future__ import annotations

import re

from ..domain.models import Issue, Project, Question, slug, unique_id
from ..domain.proposal import Proposal
from .base import ProviderError

VERBS = """accept add agree allocate allow amend approve archive arrange ask assess assign attach authorise authorize book
calculate call cancel check choose close collect compare complete confirm contact copy count create decide decline deliver
despatch dispatch distribute draft email enter escalate evaluate file fill flag forward generate give hand identify inform
inspect invoice issue load log mail match monitor notify obtain open order pack pass pay phone pick place plan post prepare
print process produce provide publish purchase raise receive reconcile record refund register reject release remind reply
report request resolve respond return review scan schedule select send ship sign sort store submit supply tell test track
transfer triage update upload validate verify visit weigh write""".split()


def _third(v: str) -> str:
    if v.endswith("y") and v[-2] not in "aeiou":
        return v[:-1] + "ies"
    return v + ("es" if v.endswith(("s", "x", "ch", "sh", "o")) else "s")


FORMS = {**{v: v for v in VERBS}, **{_third(v): v for v in VERBS}}
_V = "|".join(sorted(FORMS, key=len, reverse=True))
ACTOR = re.compile(rf"^(?:the |a |an |our )?(?P<actor>[a-z][\w&/' -]{{0,38}}?) (?:(?:must|will|should|can|may|then|also|needs? to|has to|have to) )*(?P<verb>{_V})\b(?P<rest>.*)$", re.I)
BARE = re.compile(rf"^(?:(?:then|and|also|next) )*(?P<verb>{_V})\b(?P<rest>.*)$", re.I)
VAGUE = re.compile(r"\b(sometimes|certain|usually|normally|may|might|appropriate|relevant|as needed|where necessary|etc|someone|somebody|they)\b", re.I)
COND = re.compile(r"^(?:if|when|where|unless)\s+(?P<cond>.+?),\s*(?:then )?(?P<then>.+)$", re.I)
ELSE = re.compile(r"^(?:otherwise|if not|else),?\s+(?P<then>.+)$", re.I)
NEGATIVE = re.compile(r"\b(?:not|never|cannot|don['’]t|doesn['’]t|can['’]t|won['’]t|mustn['’]t|no longer)\b", re.I)
PASSIVE = re.compile(r"^(?P<thing>.+?) (?:is|are|gets?|must be|should be|will be|can be|may be) (?P<how>(?:\w+ly |sometimes |usually |then |later |also )*\w+(?:ed|en|nt|ept|ld|id)\b.*)$", re.I)
PRONOUN = {"it", "they", "we", "he", "she", "this", "that", "you", "i", "who", "which", "there"}


def _sentences(text: str) -> list[tuple[str | None, str]]:
    out, heading = [], None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if m := re.match(r"^#{1,6}\s+(.+)$", line):
            heading = m[1].strip()
            continue
        line = re.sub(r"^(?:[-*•]|\d+[.)])\s+", "", line)
        out += [(heading, s.strip(" .;")) for s in re.split(r"(?<=[.!?;])\s+", line) if s.strip(" .;")]
    return out


def _clauses(s: str) -> list[str]:
    parts = re.split(rf",\s*(?:and |then )?(?=(?:then )?(?:{_V})\b)|\s+and (?:then )?(?=(?:{_V})\b)|,\s*(?:and then|then)\s+", s, flags=re.I)
    return [p.strip(" ,.") for p in parts if p and p.strip(" ,.")]


class RuleBasedProvider:
    id = "rules"
    label = "Rule-based draft (no AI)"

    def unhandled(self, project: Project, answers: dict[str, str]) -> set[str]:
        return set(answers)

    def incorporate(self, project: Project, answers: dict[str, str]) -> Proposal | None:
        return None

    def extract(self, project: Project) -> Proposal:
        p = Proposal(summary="Rule-based draft")
        ids: set[str] = {n.id for n in project.model.nodes}
        roles: dict[str, str] = {}
        stages: dict[str, str] = {}
        prev: str | None = None
        pending: tuple[str, str] | None = None  # (decision, label) awaiting its first step
        last_decision: str | None = None
        joins: list[str] = []
        in_else = False
        order = 0
        unmatched: list[str] = []

        def link(src: str, dst: str, label: str, ev: list[dict]) -> None:
            p.edges.append({"id": f"e-{src}--{dst}", "source": src, "target": dst, "label": label, "status": "inferred",
                            "evidence": ev, "note": "Order of steps read from the order of sentences."})

        def attach(nid: str, ev: list[dict]) -> None:
            nonlocal pending, prev
            if pending:
                link(pending[0], nid, pending[1], ev)
                pending = None
            elif prev:
                link(prev, nid, "", ev)
            if not in_else:
                for j in joins:
                    link(j, nid, "", ev)
                joins.clear()
            prev = nid

        for src in [s for s in project.sources if s.kind == "narrative"]:
            for heading, sent in _sentences(src.text):
                ev = [{"source_id": src.id, "quote": sent}]
                parent = None
                if heading:
                    if heading not in stages:
                        order += 10
                        stages[heading] = unique_id(slug(heading), ids)
                        ids.add(stages[heading])
                        p.nodes.append({"id": stages[heading], "label": heading[:200], "type": "subprocess", "order": order,
                                        "status": "stated", "evidence": [{"source_id": src.id, "quote": heading}]})
                    parent = stages[heading]
                body = sent
                branch_end = False
                if (m := ELSE.match(sent)) and last_decision:
                    if prev and prev != last_decision:
                        joins.append(prev)
                    prev, pending, body, branch_end = None, (last_decision, "No"), m["then"], True
                    in_else = True
                    p.questions = [q for q in p.questions if q.id != f"q-else-{slug(last_decision, 40)}"]
                elif m := COND.match(sent):
                    order += 10
                    did = unique_id(slug(m["cond"]), ids)
                    ids.add(did)
                    cond = m["cond"][0].upper() + m["cond"][1:]
                    p.nodes.append({"id": did, "label": f"{cond}?"[:200], "type": "decision", "parent_id": parent,
                                    "order": order, "status": "stated", "evidence": ev})
                    attach(did, ev)
                    unless = sent.lower().startswith("unless")
                    pending, body, last_decision = (did, "No" if unless else "Yes"), m["then"], did
                    p.questions.append(Question(
                        id=f"q-else-{slug(did, 40)}", priority="high", element_ids=[did],
                        text=f"What happens when this is {'the case' if unless else 'not the case'}: {m['cond']}?"[:200],
                        why="The text describes only one side of this condition."))
                if NEGATIVE.search(body):
                    # "We don't ship on hold" is a constraint. Reading it as a step would reverse its meaning.
                    p.rules.append({"id": unique_id(f"rule-{slug(sent, 40)}", [r["id"] for r in p.rules]), "text": sent,
                                    "status": "stated", "evidence": ev, "node_ids": [pending[0]] if pending else []})
                    pending = None
                    continue
                actor, found = None, False
                for i, clause in enumerate(_clauses(body)):
                    hit, bare, passive = ACTOR.match(clause), BARE.match(clause), PASSIVE.match(clause)
                    words = clause.lower().split()
                    # "Dispatch updates the order": the first word is a team, because a verb follows it.
                    named = bare and i == 0 and len(words) > 1 and FORMS.get(words[1], words[1]) != words[1]
                    if bare and not named:
                        hit = None
                    if passive and not (hit and not bare):
                        found, actor = True, None
                        order += 10
                        label = clause[0].upper() + clause[1:200]
                        nid = unique_id(slug(label), ids)
                        ids.add(nid)
                        p.nodes.append({"id": nid, "label": label, "type": "task", "parent_id": parent, "order": order,
                                        "status": "unresolved", "evidence": ev, "note": "The text does not say who does this."})
                        attach(nid, ev)
                        continue
                    if hit:
                        name = hit["actor"].strip()
                        actor = None if name.lower().split()[0] in PRONOUN else name
                        verb, rest = hit["verb"], hit["rest"]
                    elif bare:
                        verb, rest = bare["verb"], bare["rest"]
                    else:
                        continue
                    found = True
                    rid = None
                    if actor:
                        key = re.sub(r"^(the|a|an|our) ", "", actor.lower())
                        if key not in roles:
                            roles[key] = f"r-{slug(key)}"
                            p.roles.append({"id": roles[key], "name": key[0].upper() + key[1:], "status": "stated", "evidence": ev,
                                            "kind": "external" if key in {"customer", "supplier", "client", "applicant"} else "internal"})
                        rid = roles[key]
                    label = f"{FORMS[verb.lower()].capitalize()}{rest}".strip()[:200]
                    order += 10
                    nid = unique_id(slug(label), ids)
                    ids.add(nid)
                    p.nodes.append({"id": nid, "label": label, "type": "task", "parent_id": parent, "role_id": rid, "order": order,
                                    "status": "stated" if rid else "unresolved", "evidence": ev,
                                    "note": "" if rid else "The text does not say who does this."})
                    attach(nid, ev)
                if not found:
                    unmatched.append(sent)
                elif v := VAGUE.search(sent):
                    p.questions.append(Question(
                        id=f"q-vague-{slug(sent, 40)}", priority="medium", element_ids=[prev] if prev else [],
                        text=f"Can you be more specific about “{v[0]}” in: “{sent[:120]}”?", why="This wording can be read in more than one way."))
                if branch_end:
                    last_decision, in_else = None, False
        if not [n for n in p.nodes if n["type"] != "subprocess"]:
            raise ProviderError("No steps were recognised. Try sentences like 'Sales checks the order', one action at a time.")
        no_owner = [n["id"] for n in p.nodes if n["type"] == "task" and not n.get("role_id")]
        if no_owner:
            p.questions.insert(0, Question(id="q-owners", priority="high", element_ids=no_owner[:20],
                                           text=f"Who is responsible for the {len(no_owner)} step(s) with no named owner?",
                                           why="Every step needs an owner before it can be placed in a lane."))
        for q in {q.id: q for q in p.questions}.values():
            q.round = 1
        rank = {"high": 0, "medium": 1, "low": 2}
        p.questions = sorted({q.id: q for q in p.questions}.values(), key=lambda q: rank[q.priority])
        extra, p.questions = p.questions[7:], p.questions[:7]
        for q in extra:  # keep the batch short; the rest stays visible in the register
            p.issues.append(Issue(id=f"i-{q.id}"[:80], kind="ambiguity", title=q.text[:200], severity="low", element_ids=q.element_ids))
        for s in unmatched:
            p.issues.append(Issue(id=unique_id(f"i-unread-{slug(s, 40)}", [i.id for i in p.issues]), kind="gap", severity="medium",
                                  title="Sentence not turned into a step", detail=s[:4000]))
        return p
