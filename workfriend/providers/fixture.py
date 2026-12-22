"""Deterministic demo provider for the supplied sample. Not AI, and says so.

If the text is not the sample, or an answer is not one of the prepared ones, it
declines instead of pretending to have understood.
"""
from __future__ import annotations

import json
from functools import lru_cache
from importlib import resources

from ..domain.models import Project
from ..domain.proposal import Proposal
from .base import ProviderError, answer_source


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


@lru_cache
def load(name: str) -> str:
    return resources.files("workfriend").joinpath("fixtures", "wholesale", name).read_text("utf-8")


def sample_text() -> str:
    return load("source.md").strip()


class FixtureProvider:
    id = "fixture"
    label = "Demo fixture (no AI)"

    def __init__(self) -> None:
        self.answers = json.loads(load("answers.json"))

    def extract(self, project: Project) -> Proposal:
        texts = [s for s in project.sources if s.kind == "narrative"]
        if len(texts) != 1 or _norm(texts[0].text) != _norm(sample_text()):
            raise ProviderError("The demo fixture only understands the supplied wholesale sample, unedited. For your own "
                                "text choose the rule-based draft, or configure AI extraction.")
        raw = load("extraction.json").replace("$SOURCE", texts[0].id)
        return Proposal.model_validate_json(raw)

    def _match(self, qid: str, answer: str) -> dict | None:
        return next((o for o in self.answers["answers"].get(qid, []) if _norm(o["answer"]) == _norm(answer)), None)

    def unhandled(self, project: Project, answers: dict[str, str]) -> set[str]:
        return {q for q, a in answers.items() if self._match(q, a) is None}

    def incorporate(self, project: Project, answers: dict[str, str]) -> Proposal:
        merged = Proposal(summary="Prepared demo answers applied")
        existing = {n.id for n in project.model.nodes}
        for qid in self.answers["answers"]:  # fixture order, so results do not depend on submission order
            if qid not in answers:
                continue
            opt = self._match(qid, answers[qid])
            if opt is None:
                continue
            part = Proposal.model_validate(opt["proposal"])
            # Only complete definitions (with a type) may create an activity; the rest are patches.
            part.nodes = [n for n in part.nodes if "type" in n or n["id"] in existing]
            existing |= {n["id"] for n in part.nodes}
            for coll in ("roles", "systems", "rules", "nodes", "edges"):
                for item in getattr(part, coll):
                    item.setdefault("status", "confirmed")
                    item["evidence"] = [{"source_id": answer_source(project, qid), "quote": answers[qid], "question_id": qid}]
                    getattr(merged, coll).append(item)
            merged.remove_ids += part.remove_ids
            merged.issues += part.issues
            merged.resolve_issue_ids += part.resolve_issue_ids
        edges = {e.id for e in project.model.edges}
        # A patch for something the user has since deleted is dropped, not resurrected half-built.
        merged.edges = [e for e in merged.edges if e["id"] in edges
                        or (e.get("source") in existing and e.get("target") in existing)]
        merged.remove_ids = [r for r in merged.remove_ids if r in edges or r in existing or
                             r in {x.id for x in project.model.roles}]
        if any(q.round == 1 for q in project.questions) and not any(q.round == 2 for q in project.questions):
            merged.questions = [q for q in Proposal.model_validate({"questions": self.answers["round_2"]}).questions]
        return merged
