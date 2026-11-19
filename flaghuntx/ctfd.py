"""Minimal CTFd API client: list challenges, download files, submit flags.

Used by scripts/ctfd_fetch.py (download) and, with --submit, by the solver (submit).
Submission is rate/attempt limited by the caller.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx

log = logging.getLogger(__name__)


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
