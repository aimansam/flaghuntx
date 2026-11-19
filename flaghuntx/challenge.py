"""Local challenge format: <dir>/challenge.json (+ optional files/ dir).

A bare directory without challenge.json is also accepted: description is read from
description.txt / README.md if present and every other file counts as a challenge file.
"""
from __future__ import annotations

import json
import re
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path

DESC_FILES = ("description.txt", "description.md", "README.md", "readme.txt")


@dataclass
class Challenge:
    name: str
    path: Path
    category: str = ""
    description: str = ""
    points: int = 0
    connection: str = ""
    flag_format: str = ""
    ctfd_id: int | None = None
    files: list[Path] = field(default_factory=list)

    @property
    def slug(self) -> str:
        return re.sub(r"[^A-Za-z0-9_.-]+", "_", self.name).strip("_")[:60] or "challenge"

    def brief(self) -> str:
        parts = [f"Name: {self.name}"]
        if self.category:
            parts.append(f"Category (from organisers): {self.category}")
        if self.points:
            parts.append(f"Points: {self.points}")
        if self.connection:
            parts.append(f"Connection: {self.connection}")
        if self.flag_format:
            parts.append(f"Flag format: {self.flag_format}")
        parts.append(f"Description:\n{self.description.strip() or '(none)'}")
        names = [f.name for f in self.files]
        parts.append("Files (copied into ./chal/): " + (", ".join(names) if names else "(none)"))
        return "\n".join(parts)

    def to_json(self) -> dict:
        d = asdict(self)
        d["path"] = str(self.path)
        d["files"] = [str(f) for f in self.files]
        return d

    def stage(self, workdir: Path) -> Path:
        """Copy challenge files to <workdir>/chal and return that dir."""
        dest = workdir / "chal"
        dest.mkdir(parents=True, exist_ok=True)
        for f in self.files:
            target = dest / f.name
            if f.is_dir():
                shutil.copytree(f, target, dirs_exist_ok=True)
            else:
                shutil.copy2(f, target)
        return dest


def load_challenge(d: Path) -> Challenge:
    d = d.resolve()
    meta_path = d / "challenge.json"
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    files_dir = d / "files"
    if files_dir.is_dir():
        files = sorted(files_dir.iterdir())
    else:
        skip = {"challenge.json", *DESC_FILES}
        files = sorted(p for p in d.iterdir() if p.name not in skip and not p.name.startswith("."))
    desc = meta.get("description", "")
    if not desc:
        for name in DESC_FILES:
            if (d / name).exists():
                desc = (d / name).read_text(errors="replace")
                break
    return Challenge(
        name=meta.get("name") or d.name, path=d, category=meta.get("category", ""),
        description=desc, points=int(meta.get("points") or 0),
        connection=meta.get("connection", ""), flag_format=meta.get("flag_format", ""),
        ctfd_id=meta.get("ctfd_id"), files=files,
    )


def discover(root: Path) -> list[Challenge]:
    """A dir with challenge.json is a challenge; otherwise search below it.
    A dir with no challenge.json anywhere below is treated as a single bare challenge."""
    root = root.resolve()
    if (root / "challenge.json").exists():
        return [load_challenge(root)]
    found = sorted({p.parent for p in root.rglob("challenge.json")})
    if found:
        return [load_challenge(p) for p in found]
    return [load_challenge(root)]
