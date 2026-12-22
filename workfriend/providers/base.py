"""Provider contract. Providers read a project and return a Proposal; they never edit it."""
from __future__ import annotations

from typing import Protocol

from ..domain.models import Project
from ..domain.proposal import Proposal


class ProviderError(RuntimeError):
    """Message is safe to show to the user; never contains credentials."""


class Provider(Protocol):
    id: str
    label: str

    def extract(self, project: Project) -> Proposal: ...

    def incorporate(self, project: Project, answers: dict[str, str]) -> Proposal | None:
        """`answers` maps question ID to the answer text. Return what the answers change.
        Answers the provider cannot interpret are listed in `unhandled(...)`."""

    def unhandled(self, project: Project, answers: dict[str, str]) -> set[str]: ...


def answer_source(project: Project, question_id: str) -> str:
    """ID of the latest source holding the answer to a question."""
    return [s.id for s in project.sources if s.id == f"ans-{question_id}" or
            s.id.rpartition("-v")[0] == f"ans-{question_id}"][-1]


def get_provider(pid: str) -> Provider:
    from .anthropic_provider import AnthropicProvider
    from .fixture import FixtureProvider
    from .rules import RuleBasedProvider
    makers = {"fixture": FixtureProvider, "rules": RuleBasedProvider, "anthropic": AnthropicProvider}
    if pid not in makers:
        raise ProviderError(f"Unknown extraction method '{pid}'.")
    return makers[pid]()


def available() -> list[dict]:
    from .anthropic_provider import AnthropicProvider
    ready, why = AnthropicProvider.ready()
    return [
        {"id": "fixture", "label": "Demo fixture (no AI)", "ready": True,
         "detail": "Prepared answers for the supplied wholesale sample only. Works offline."},
        {"id": "rules", "label": "Rule-based draft (no AI)", "ready": True,
         "detail": "Simple sentence patterns for any text. Expect a rough, flat draft to edit. Works offline."},
        {"id": "anthropic", "label": "AI extraction (Claude)", "ready": ready, "detail": why},
    ]
