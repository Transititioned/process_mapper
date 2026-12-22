"""Use the process mapper inside a Gradio (or any FastAPI) application.

The map is served by the same Python process and embedded as a same-origin frame.
Gradio callbacks share the Service with it, so both act on the same projects.
Gradio itself is not imported here and is not a dependency.
"""
from __future__ import annotations

from html import escape
from pathlib import Path
from urllib.parse import urlencode

from fastapi import FastAPI

from ..api import create_app
from ..service import Service
from ..storage import Store


def mount(parent: FastAPI, path: str = "/workfriend", data_dir: Path | str = "workfriend-data", *, service: Service | None = None,
          allowed_hosts: list[str] | None = None, frame_ancestors: str = "'self'") -> Service:
    """Mount the app under `path` and return the Service for use in callbacks.

    Behind a public hostname pass it in `allowed_hosts`. There is no login: put the parent app's own
    authentication in front of it before exposing it beyond one computer.
    """
    service = service or Service(Store(data_dir))
    parent.mount(path, create_app(service=service, allowed_hosts=allowed_hosts, frame_ancestors=frame_ancestors))
    return service


def frame(project_id: str | None = None, path: str = "/workfriend", tab: str = "map", height: int = 760) -> str:
    """HTML for gr.HTML(...)."""
    query = urlencode({"embed": 1, "tab": tab})
    src = f"{path.rstrip('/')}/?{query}" + (f"#{project_id}" if project_id else "")
    return (f'<iframe src="{escape(src, quote=True)}" title="Process map" style="width:100%;height:{int(height)}px;border:1px solid #d5dde6;'
            'border-radius:8px" allow="fullscreen"></iframe>')
