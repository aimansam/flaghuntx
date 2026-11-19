"""Dashboard: start a run, stream live events over WebSocket, show flags and spend.

Single global run at a time (keeps it simple). Static page in web/static/index.html.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from ..config import Settings
from ..events import EventBus

STATIC = Path(__file__).parent / "static"


class RunState:
    def __init__(self) -> None:
        self.bus: EventBus | None = None
        self.task: asyncio.Task | None = None
        self.summary: dict | None = None

    @property
    def running(self) -> bool:
        return self.task is not None and not self.task.done()


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="FlagHuntX")
    state = RunState()

    @app.get("/")
    async def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/status")
    async def status():
        return {"running": state.running, "summary": state.summary,
                "budget": settings.budget.model_dump()}

    @app.post("/api/solve")
    async def solve(payload: dict):
        if state.running:
            return {"error": "a run is already in progress"}
        path = Path(payload.get("path", "challenges"))
        if not path.exists():
            return {"error": f"path not found: {path}"}
        submit = bool(payload.get("submit", False))
        if payload.get("budget"):
            settings.budget.per_run = float(payload["budget"])
        from ..run import solve_path

        # solve_path builds its own bus; to stream we build one here and inject via closure.
        bus = EventBus()
        state.bus = bus
        state.summary = None

        from ..run import solve_path

        async def go():
            state.summary = await solve_path(path, settings, submit=submit, bus=bus)

        state.task = asyncio.create_task(go())
        return {"started": True, "path": str(path)}

    @app.post("/api/stop")
    async def stop():
        if state.task and not state.task.done():
            state.task.cancel()
            return {"stopped": True}
        return {"stopped": False}

    @app.websocket("/ws")
    async def ws(sock: WebSocket):
        await sock.accept()
        bus = state.bus
        if bus is None:
            await sock.send_text(json.dumps({"kind": "idle"}))
            await sock.close()
            return
        for ev in bus.history[-500:]:
            await sock.send_text(json.dumps(ev, default=str))
        q = bus.subscribe()
        try:
            while True:
                ev = await q.get()
                await sock.send_text(json.dumps(ev, default=str))
        except (WebSocketDisconnect, asyncio.CancelledError):
            pass
        finally:
            bus.unsubscribe(q)
            with contextlib.suppress(Exception):
                await sock.close()

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
