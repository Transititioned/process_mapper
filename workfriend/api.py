"""HTTP layer. Thin: parses requests, calls the service, maps errors."""
from __future__ import annotations

import mimetypes
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .domain.commands import Command
from .domain.models import DomainError
from .outputs.documents import narrative_markdown
from .projection.contract import ViewGraph
from .projection.view import ViewState, preset_view, project_view
from .providers import ProviderError, available
from .providers.fixture import sample_text
from .service import Answer, Conflict, Service
from .storage import NotFound, Store

STATIC = Path(__file__).parent / "static"
MAX_BODY = 5_000_000


class NewProject(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    text: str = Field(max_length=200_000)
    source_title: str = Field(default="Pasted text", max_length=200)


class Base(BaseModel):
    base_revision: int | None = None


class SourceIn(Base):
    text: str = Field(max_length=200_000)
    title: str = Field(default="Added text", min_length=1, max_length=200)


class ExtractIn(Base):
    provider: str


class ClarifyIn(Base):
    answers: list[Answer]


class CommandsIn(Base):
    commands: list[Command] = Field(min_length=1, max_length=100)


class PresetIn(BaseModel):
    preset: str
    role_id: str | None = None


def create_app(data_dir: Path | str | None = None, *, service: Service | None = None,
               allowed_hosts: list[str] | None = None, frame_ancestors: str = "'self'") -> FastAPI:
    svc = service or Service(Store(data_dir or os.environ.get("WORKFRIEND_DATA", "workfriend-data")))
    # Windows reads these from the registry, where .js is sometimes text/plain. Browsers then refuse to run it.
    for ext, kind in ((".js", "text/javascript"), (".css", "text/css"), (".wasm", "application/wasm"), (".svg", "image/svg+xml")):
        mimetypes.add_type(kind, ext)
    app = FastAPI(title="WorkFriend Process Mapper", version=__version__)
    # Local tool: refusing foreign Host headers stops other websites reaching it through DNS rebinding.
    hosts = allowed_hosts or os.environ.get("WORKFRIEND_ALLOWED_HOSTS", "127.0.0.1,localhost,testserver").split(",")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if int(request.headers.get("content-length") or 0) > MAX_BODY:
            return JSONResponse({"detail": "That file is too large (limit 5 MB)."}, 413)
        response = await call_next(request)
        # libavoid's WebAssembly bindings build functions at load time, hence 'unsafe-eval'. Scripts still only load
        # from this server, and the UI inserts user text as text nodes, never as HTML.
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; "
            f"img-src 'self' data: blob:; frame-ancestors {frame_ancestors}")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-cache"
        return response

    def fail(code: int):
        async def handler(_: Request, exc: Exception):
            return JSONResponse({"detail": str(exc)}, code)
        return handler

    app.add_exception_handler(DomainError, fail(422))
    app.add_exception_handler(ProviderError, fail(422))
    app.add_exception_handler(Conflict, fail(409))

    @app.exception_handler(NotFound)
    async def not_found(_: Request, __: Exception):
        return JSONResponse({"detail": "That project does not exist."}, 404)

    @app.get("/api/info")
    def info() -> dict:
        return {"version": __version__, "providers": available(), "sample": sample_text()}

    @app.get("/api/projects")
    def projects() -> list[dict]:
        return svc.store.list()

    @app.post("/api/projects", status_code=201)
    def create(body: NewProject) -> dict:
        return svc.bundle(svc.create(body.name, body.text, body.source_title or "Pasted text"))

    @app.post("/api/import", status_code=201)
    def import_(body: dict[str, Any]) -> dict:
        return svc.bundle(svc.import_(body))

    @app.get("/api/projects/{pid}")
    def get(pid: str) -> dict:
        p = svc.store.load(pid)
        return svc.bundle(p, view=svc.view(p).model_dump())

    @app.delete("/api/projects/{pid}", status_code=204)
    def delete(pid: str) -> None:
        svc.store.delete(pid)

    @app.post("/api/projects/{pid}/source")
    def source(pid: str, body: SourceIn) -> dict:
        return svc.bundle(svc.set_source(pid, body.text, body.base_revision, body.title))

    @app.post("/api/projects/{pid}/extract")
    def extract(pid: str, body: ExtractIn) -> dict:
        p, changes = svc.extract(pid, body.provider, body.base_revision)
        return svc.bundle(p, changes=[c.model_dump() for c in changes])

    @app.post("/api/projects/{pid}/clarify")
    def clarify(pid: str, body: ClarifyIn) -> dict:
        p, changes, warning = svc.clarify(pid, body.answers, body.base_revision)
        return svc.bundle(p, changes=[c.model_dump() for c in changes], warning=warning)

    @app.post("/api/projects/{pid}/retry-answers")
    def retry(pid: str, body: Base) -> dict:
        p, changes, warning = svc.retry_answers(pid, body.base_revision)
        return svc.bundle(p, changes=[c.model_dump() for c in changes], warning=warning)

    @app.post("/api/projects/{pid}/proceed")
    def proceed(pid: str, body: Base) -> dict:
        return svc.bundle(svc.proceed(pid, body.base_revision))

    @app.post("/api/projects/{pid}/commands")
    def commands(pid: str, body: CommandsIn) -> dict:
        p, changes = svc.command(pid, body.commands, body.base_revision)
        return svc.bundle(p, changes=[c.model_dump() for c in changes])

    @app.post("/api/projects/{pid}/undo")
    def undo(pid: str, body: Base) -> dict:
        return svc.bundle(svc.undo(pid, body.base_revision))

    @app.post("/api/projects/{pid}/preset")
    def preset(pid: str, body: PresetIn) -> dict:
        try:
            return preset_view(svc.store.load(pid), body.preset, body.role_id).model_dump()
        except ValueError as exc:
            raise DomainError(str(exc)) from exc

    @app.post("/api/projects/{pid}/graph")
    def graph(pid: str, view: ViewState) -> ViewGraph:
        return ViewGraph.model_validate(project_view(svc.store.load(pid), view))

    @app.put("/api/projects/{pid}/view", status_code=204)
    def save_view(pid: str, view: ViewState) -> None:
        svc.store.save_view(pid, view)

    @app.get("/api/projects/{pid}/export.json")
    def export(pid: str) -> JSONResponse:
        return JSONResponse(svc.export(pid), headers={"Content-Disposition": f'attachment; filename="{pid}.json"'})

    @app.get("/api/projects/{pid}/narrative.md")
    def narrative_md(pid: str) -> PlainTextResponse:
        return PlainTextResponse(narrative_markdown(svc.store.load(pid)), media_type="text/markdown",
                                 headers={"Content-Disposition": f'attachment; filename="{pid}.md"'})

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
