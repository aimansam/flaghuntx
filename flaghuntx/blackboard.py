"""Shared notes for agents working on the same challenge."""
from __future__ import annotations

import asyncio
import time
from pathlib import Path


class Blackboard:
    def __init__(self, path: Path):
        self.path = path
        self.lock = asyncio.Lock()
        self.path.touch(exist_ok=True)

    async def append(self, author: str, text: str) -> None:
        line = f"- [{time.strftime('%H:%M:%S')}] {author}: {text.strip()}\n"
        async with self.lock:
            with self.path.open("a") as f:
                f.write(line)

    def read(self, max_chars: int = 4000) -> str:
        text = self.path.read_text()
        if len(text) > max_chars:
            text = "...(older notes omitted)\n" + text[-max_chars:]
        return text or "(no notes yet)"

    def size(self) -> int:
        return self.path.stat().st_size
