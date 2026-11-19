"""In-process pub/sub. Subscribers (store, dashboard, console) each get a queue."""
from __future__ import annotations

import asyncio
import time
from typing import Any


class EventBus:
    def __init__(self) -> None:
        self._subs: set[asyncio.Queue] = set()
        self.history: list[dict] = []  # bounded replay buffer for late dashboard clients

    def emit(self, kind: str, **data: Any) -> dict:
        ev = {"ts": time.time(), "kind": kind, **data}
        self.history.append(ev)
        if len(self.history) > 5000:
            del self.history[:1000]
        for q in list(self._subs):
            try:
                q.put_nowait(ev)
            except asyncio.QueueFull:
                pass
        return ev

    def subscribe(self, maxsize: int = 10000) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=maxsize)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subs.discard(q)
