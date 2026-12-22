"""Deterministic check that a quoted passage really appears in a source."""
from __future__ import annotations

import re

from .models import Evidence, Source


def locate(quote: str, text: str) -> tuple[int, int] | None:
    words = quote.split()
    if not words:
        return None
    m = re.search(r"\s+".join(re.escape(w) for w in words), text, re.IGNORECASE)
    return (m.start(), m.end()) if m else None


def verify(ev: Evidence, sources: dict[str, Source]) -> Evidence | None:
    """Return the evidence with real offsets, or None if the quote is not there."""
    src = sources.get(ev.source_id)
    if src is None:
        return None
    span = locate(ev.quote, src.text)
    if span is None:
        return None
    return ev.model_copy(update={"start": span[0], "end": span[1], "quote": src.text[span[0]:span[1]]})
