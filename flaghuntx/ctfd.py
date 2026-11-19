"""Minimal CTFd API client: list challenges, download files, submit flags.

Used by scripts/ctfd_fetch.py (download) and, with --submit, by the solver (submit).
Submission is rate/attempt limited by the caller.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

import httpx

log = logging.getLogger(__name__)


def slugify(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_")[:60] or "challenge"


@dataclass
class CTFdChallenge:
    id: int
    name: str
    category: str
    value: int
    description: str
    connection: str
    files: list[str]
    solved: bool


class CTFdClient:
    def __init__(self, url: str, token: str, verify: bool = True):
        self.base = url.rstrip("/")
        self.http = httpx.Client(
            base_url=self.base,
            headers={"Authorization": f"Token {token}", "Content-Type": "application/json",
                     "Accept": "application/json"},
            timeout=30, verify=verify, follow_redirects=True)

    def close(self) -> None:
        self.http.close()

    def _get(self, path: str) -> dict:
        r = self.http.get(path)
        r.raise_for_status()
        return r.json()

    def list_challenges(self) -> list[CTFdChallenge]:
        data = self._get("/api/v1/challenges")["data"]
        out = []
        for c in data:
            detail = self._get(f"/api/v1/challenges/{c['id']}")["data"]
            conn = (detail.get("connection_info") or "").strip()
            out.append(CTFdChallenge(
                id=c["id"], name=detail["name"], category=detail.get("category", ""),
                value=detail.get("value") or 0, description=detail.get("description") or "",
                connection=conn, files=detail.get("files") or [],
                solved=c.get("solved_by_me", False)))
        return out

    def download(self, file_path: str) -> tuple[str, bytes]:
        # CTFd file URLs are like /files/<hash>/<name>?token=...
        url = file_path if file_path.startswith("http") else self.base + "/" + file_path.lstrip("/")
        r = self.http.get(url)
        r.raise_for_status()
        name = file_path.split("?")[0].rstrip("/").split("/")[-1]
        return name, r.content

    def submit(self, challenge_id: int, flag: str) -> tuple[bool, str]:
        """Return (correct, status). status is 'correct'|'incorrect'|'already_solved'|'ratelimited'|..."""
        r = self.http.post("/api/v1/challenges/attempt",
                           json={"challenge_id": challenge_id, "submission": flag})
        if r.status_code == 429:
            return False, "ratelimited"
        r.raise_for_status()
        data = r.json().get("data", {})
        status = data.get("status", "")
        return status in ("correct", "already_solved"), status


def fetch_to_dir(url: str, token: str, out: str | Path, category: str = "",
                 verify: bool = True, on_progress=None, skip_existing: bool = True) -> list[dict]:
    """Download CTFd challenges into the local folder layout. Returns a list of
    {name, category, points, files, solved, new} dicts. `on_progress(msg)` is optional.

    With skip_existing (default, for cron), files already on disk are not re-downloaded,
    so running this every minute is cheap and only picks up newly released challenges/files.
    """
    client = CTFdClient(url, token, verify=verify)
    out_root = Path(out)
    fetched: list[dict] = []
    try:
        challenges = client.list_challenges()
        for c in challenges:
            if category and c.category.lower() != category.lower():
                continue
            cdir = out_root / slugify(c.category or "misc") / slugify(c.name)
            files_dir = cdir / "files"
            files_dir.mkdir(parents=True, exist_ok=True)
            conn = c.connection
            m = re.search(r"\b([\w.-]+)\s+(\d{2,5})\b", conn)
            if m:
                conn = f"{m.group(1)}:{m.group(2)}"
            saved, new_files = [], 0
            for f in c.files:
                name = f.split("?")[0].rstrip("/").split("/")[-1]
                dest = files_dir / name
                if skip_existing and dest.exists() and dest.stat().st_size > 0:
                    saved.append(name)
                    continue
                try:
                    name, content = client.download(f)
                    (files_dir / name).write_bytes(content)
                    saved.append(name)
                    new_files += 1
                except Exception as e:  # noqa: BLE001
                    log.warning("failed file %s for %s: %s", f, c.name, e)
            meta = {"name": c.name, "category": c.category, "points": c.value,
                    "description": c.description, "connection": conn, "flag_format": "",
                    "ctfd_id": c.id}
            meta_path = cdir / "challenge.json"
            is_new = not meta_path.exists()
            meta_path.write_text(json.dumps(meta, indent=2))
            rec = {"name": c.name, "category": c.category, "points": c.value,
                   "files": saved, "solved": c.solved, "new": is_new or new_files > 0}
            fetched.append(rec)
            if on_progress and (is_new or new_files):
                on_progress(f"[{c.category}] {c.name} ({len(saved)} files, {new_files} new)")
    finally:
        client.close()
    return fetched
