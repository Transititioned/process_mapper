"""Local JSON storage: one folder per project, process and view in separate files."""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from pydantic import ValidationError

from .domain.models import ID_PATTERN, DomainError, Project
from .projection.view import ViewState

KEEP_UNDO = 50


class NotFound(LookupError):
    pass


class Store:
    def __init__(self, root: Path | str):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _dir(self, pid: str) -> Path:
        if not re.match(ID_PATTERN, pid):
            raise NotFound(pid)
        return self.root / pid

    @staticmethod
    def _write(path: Path, text: str) -> None:
        """Atomic: a crash leaves the old file, never half a file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def exists(self, pid: str) -> bool:
        return (self._dir(pid) / "project.json").exists()

    def load(self, pid: str) -> Project:
        path = self._dir(pid) / "project.json"
        if not path.exists():
            raise NotFound(pid)
        try:
            return Project.model_validate_json(path.read_text("utf-8"))
        except ValidationError as exc:
            raise DomainError(f"The saved project '{pid}' is damaged or from another version and was left untouched.") from exc

    def save(self, project: Project, previous: Project | None = None) -> None:
        d = self._dir(project.id)
        if previous is not None:
            self._write(d / "undo" / f"{previous.revision:06d}.json", previous.model_dump_json())
            for old in sorted((d / "undo").glob("*.json"))[:-KEEP_UNDO]:
                old.unlink()
        self._write(d / "project.json", project.model_dump_json(indent=1))

    def can_undo(self, pid: str) -> bool:
        return any((self._dir(pid) / "undo").glob("*.json"))

    def pop_undo(self, pid: str) -> tuple[Project, Path]:
        files = sorted((self._dir(pid) / "undo").glob("*.json"))
        if not files:
            raise DomainError("There is nothing to undo.")
        return Project.model_validate_json(files[-1].read_text("utf-8")), files[-1]

    def load_view(self, pid: str) -> ViewState | None:
        path = self._dir(pid) / "view.json"
        try:
            return ViewState.model_validate_json(path.read_text("utf-8"))
        except (FileNotFoundError, ValidationError):
            return None  # a lost or damaged view only costs the user their zoom level

    def save_view(self, pid: str, view: ViewState) -> None:
        if not self.exists(pid):
            raise NotFound(pid)
        self._write(self._dir(pid) / "view.json", view.model_dump_json(indent=1))

    def list(self) -> list[dict]:
        out = []
        for path in self.root.glob("*/project.json"):
            try:
                d = json.loads(path.read_text("utf-8"))
                out.append({"id": d["id"], "name": d["name"], "updated_at": d["updated_at"],
                            "activities": len(d["model"]["nodes"])})
            except (ValueError, KeyError):
                out.append({"id": path.parent.name, "name": path.parent.name, "updated_at": "", "damaged": True})
        return sorted(out, key=lambda x: x["updated_at"], reverse=True)

    def delete(self, pid: str) -> None:
        d = self._dir(pid)
        if not d.exists():
            raise NotFound(pid)
        shutil.rmtree(d)
