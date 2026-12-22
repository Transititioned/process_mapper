"""Use cases: the only place where storage, providers and domain rules meet."""
from __future__ import annotations

import threading
import uuid
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from .domain.commands import Command, apply_commands
from .domain.models import (Change, DomainError, Project, Revision, Source, check_integrity, now, slug, unique_id)
from .domain.proposal import Proposal, apply_proposal
from .domain.validation import validate
from .outputs.documents import narrative, register
from .projection.view import ViewState, is_provisional, preset_view
from .providers import ProviderError, get_provider
from .storage import Store

FORMAT = "workfriend-process"


class Conflict(RuntimeError):
    pass


class Answer(BaseModel):
    question_id: str
    action: Literal["answer", "defer", "unknown", "reopen"]
    text: str = Field(default="", max_length=4000)


class Service:
    def __init__(self, store: Store):
        self.store = store
        self.lock = threading.RLock()

    # ---- reading
    def bundle(self, p: Project, **extra) -> dict:
        findings = validate(p)
        open_q = [q for q in p.questions if q.status == "open"]
        data = p.model_dump(mode="json")
        data["history"] = data["history"][-30:]
        return {"project": data, "narrative": narrative(p), "register": register(p, findings),
                "gate": {"provisional": is_provisional(p), "open": len(open_q),
                         "open_high": sum(q.priority == "high" for q in open_q),
                         "deferred": sum(q.status in ("deferred", "unknown") for q in p.questions),
                         "not_in_map": sum(q.status == "answered" and not q.incorporated for q in p.questions)},
                "can_undo": self.store.can_undo(p.id), **extra}

    def _commit(self, before: Project, after: Project, actor: str, summary: str, changes: list[Change]) -> Project:
        after.revision = before.revision + 1
        after.updated_at = now()
        after.history = [*before.history, Revision(revision=after.revision, actor=actor, summary=summary,
                                                   changes=changes)][-200:]
        self.store.save(after, previous=before)
        return after

    def _load(self, pid: str, base: int | None) -> Project:
        p = self.store.load(pid)
        if base is not None and base != p.revision:
            raise Conflict("This project was changed in another window. The latest version has been loaded; please repeat "
                           "your last edit.")
        return p

    # ---- writing
    def create(self, name: str, text: str, source_title: str = "Pasted text") -> Project:
        if not text.strip():
            raise DomainError("Paste or import some text first.")
        p = Project(id=f"{slug(name, 30)}-{uuid.uuid4().hex[:6]}", name=name,
                    sources=[Source(id="src-1", title=source_title, text=text.strip())])
        self.store.save(p)
        return p

    def set_source(self, pid: str, text: str, base: int | None, title: str = "Added text") -> Project:
        """Replaces the only source while nothing is extracted; afterwards adds a new one, keeping the original."""
        with self.lock:
            p = self._load(pid, base)
            if not text.strip():
                raise DomainError("Paste or import some text first.")
            q = p.model_copy(deep=True)
            if not p.model.nodes:
                q.sources = [Source(id="src-1", title=title, text=text.strip())]
            else:
                sid = unique_id("src-2", [s.id for s in p.sources])
                q.sources.append(Source(id=sid, title=title, text=text.strip()))
            return self._commit(p, q, "user", "Source text updated", [])

    def extract(self, pid: str, provider_id: str, base: int | None) -> tuple[Project, list[Change]]:
        p = self._load(pid, base)
        provider = get_provider(provider_id)
        proposal = provider.extract(p)  # may be slow; no lock held
        with self.lock:
            p = self._load(pid, p.revision)
            q, changes = apply_proposal(p, proposal)
            q.provider = provider_id
            return self._commit(p, q, provider.label, proposal.summary or "Extracted process", changes), changes

    def clarify(self, pid: str, answers: list[Answer], base: int | None, provider_id: str | None = None):
        with self.lock:
            p = self._load(pid, base)
            q = p.model_copy(deep=True)
            byid = {x.id: x for x in q.questions}
            given: dict[str, str] = {}
            for a in answers:
                item = byid.get(a.question_id)
                if item is None:
                    raise DomainError(f"Question '{a.question_id}' does not exist.")
                if a.action == "answer":
                    if not a.text.strip():
                        raise DomainError(f"Type an answer to “{item.text}”, or defer it.")
                    item.status, item.answer, item.incorporated = "answered", a.text.strip(), False
                    n = sum(s.id == f"ans-{item.id}" or s.id.startswith(f"ans-{item.id}-v") for s in q.sources)
                    q.sources.append(Source(id=f"ans-{item.id}" + (f"-v{n + 1}" if n else ""), title=f"Answer: {item.text}"[:200],
                                            kind="answer", text=item.answer))
                    given[item.id] = item.answer
                else:
                    item.status = {"defer": "deferred", "unknown": "unknown", "reopen": "open"}[a.action]
                    item.answer, item.incorporated = "", False
            words = {"answer": "answered", "defer": "deferred", "unknown": "marked unknown", "reopen": "reopened"}
            counts = {w: sum(words[a.action] == w for a in answers) for w in words.values()}
            summary = "Questions: " + ", ".join(f"{n} {w}" for w, n in counts.items() if n)
            p = self._commit(p, q, "user", summary, [])
        # Answers are now safely stored. Interpreting them is a separate step that may fail.
        return self._incorporate(p, given, provider_id or p.provider or "rules")

    def retry_answers(self, pid: str, base: int | None):
        p = self._load(pid, base)
        given = {q.id: q.answer for q in p.questions if q.status == "answered" and not q.incorporated}
        return self._incorporate(p, given, p.provider or "rules")

    def _incorporate(self, p: Project, given: dict[str, str], provider_id: str):
        try:
            provider = get_provider(provider_id)
            unhandled = provider.unhandled(p, given)
            handled = {q: a for q, a in given.items() if q not in unhandled}
            proposal = provider.incorporate(p, handled) or Proposal()
            with self.lock:
                p = self._load(p.id, p.revision)
                q, changes = apply_proposal(p, proposal, answered=set(handled))
                for x in q.questions:
                    if x.id in handled:
                        x.incorporated = True
                if handled or changes or len(q.questions) != len(p.questions):
                    p = self._commit(p, q, provider.label, "Answers applied to the model", changes)
        except (ProviderError, DomainError) as exc:
            return p, [], f"Your answers are saved, but were not applied to the map. {exc}"
        note = None
        if unhandled:
            note = (f"{len(unhandled)} answer{'s' if len(unhandled) != 1 else ''} saved but not applied: this method cannot interpret free "
                    "text. Edit the map by hand, then mark the answer as done in the register.")
        return p, changes, note

    def command(self, pid: str, commands: list[Command], base: int | None) -> tuple[Project, list[Change]]:
        with self.lock:
            p = self._load(pid, base)
            q, changes = apply_commands(p, commands)
            return self._commit(p, q, "user", _describe(changes), changes), changes

    def proceed(self, pid: str, base: int | None) -> Project:
        with self.lock:
            p = self._load(pid, base)
            if p.provisional_accepted:
                return p
            q = p.model_copy(deep=True)
            q.provisional_accepted = True
            return self._commit(p, q, "user", "Went on to the map with gaps" if is_provisional(p) else "Went on to the map", [])

    def undo(self, pid: str, base: int | None) -> Project:
        with self.lock:
            p = self._load(pid, base)
            old, path = self.store.pop_undo(pid)
            undone = p.history[-1].summary if p.history else "last change"
            old.revision, old.updated_at = p.revision + 1, now()
            old.history = [*p.history, Revision(revision=old.revision, actor="user", summary=f"Undid: {undone.removeprefix('Undid: ')}")][-200:]
            self.store.save(old)
            path.unlink()
            return old

    def view(self, p: Project) -> ViewState:
        return self.store.load_view(p.id) or preset_view(p, "executive")

    # ---- whole-file exchange
    def export(self, pid: str) -> dict:
        p = self.store.load(pid)
        return {"format": FORMAT, "schema_version": p.schema_version, "exported_at": now(),
                "project": p.model_dump(mode="json"), "view": self.view(p).model_dump(mode="json")}

    def import_(self, data: dict) -> Project:
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            raise DomainError("This is not a WorkFriend process file.")
        try:
            p = Project.model_validate(data.get("project"))
            view = ViewState.model_validate(data.get("view") or {})
        except ValidationError as exc:
            e = exc.errors()[0]
            raise DomainError(f"The file does not match the expected format at {'.'.join(map(str, e['loc']))}: {e['msg']}") from exc
        check_integrity(p.model)
        if self.store.exists(p.id):
            p.id, p.name = f"{p.id[:60]}-{uuid.uuid4().hex[:6]}", f"{p.name[:180]} (imported)"
        self.store.save(p)
        self.store.save_view(p.id, view)
        return p


def _describe(changes: list[Change]) -> str:
    if not changes:
        return "Reviewed"
    c = changes[0]
    text = f"{c.action.capitalize()} {c.field.replace('_', ' ') + ' of ' if c.field else ''}“{c.label}”"
    return text + (f" and {len(changes) - 1} related" if len(changes) > 1 else "")
