"""Dashboard: the primary interface. Everything FlagHuntX can do is driven from here —
fetch challenges from CTFd, browse them, run solves with all options, check tooling,
and review past runs. One run at a time to keep it simple.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from ..challenges.model import discover
from ..config import Settings
from ..runtime.environment import detect, missing_report
from ..infra.events import EventBus
from ..infra.store import Store

STATIC = Path(__file__).parent / "static"


class RunState:
    def __init__(self) -> None:
        self.bus: EventBus | None = None
        self.task: asyncio.Task | None = None
        self.summary: dict | None = None
        self.path: str = ""
        self.controller = None  # agents.control.Controller while a run is active

    @property
    def running(self) -> bool:
        return self.task is not None and not self.task.done()


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="FlagHuntX")
    state = RunState()
    store = Store(settings.db_path)

    @app.get("/")
    async def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/status")
    async def status():
        return {
            "running": state.running,
            "running_path": state.path if state.running else "",
            "summary": state.summary,
            "budget": settings.budget.model_dump(),
            "team": settings.team.model_dump(),
            "concurrency": settings.concurrency.model_dump(),
            "has_api_key": bool(settings.deepseek_api_key),
            "has_ctfd": bool(settings.ctfd_url and settings.ctfd_token),
            "ctfd_url": settings.ctfd_url,
            "models": {k: v.model_dump() for k, v in
                       {"triage": settings.models.triage, "solver": settings.models.solver,
                        "planner": settings.models.planner, "compact": settings.models.compact}.items()},
        }

    @app.get("/api/doctor")
    async def doctor():
        env = detect()
        return {"cli": env["cli"], "py": env["py"],
                "missing": [{"name": n, "pkg": p} for n, p in missing_report()]}

    @app.get("/api/challenges")
    async def challenges(path: str = "challenges"):
        p = Path(path)
        if not p.exists():
            return {"error": f"path not found: {path}", "challenges": []}
        try:
            found = discover(p)
        except Exception as e:  # noqa: BLE001
            return {"error": str(e), "challenges": []}
        solved = store.solved_flags()
        metas = list(p.rglob("challenge.json"))
        last_fetch = max((m.stat().st_mtime for m in metas), default=0)
        return {"path": str(p), "last_fetch": last_fetch, "challenges": [
            {"name": c.name, "category": c.category, "points": c.points,
             "connection": c.connection, "files": [f.name for f in c.files],
             "solved": c.name in solved, "dir": str(c.path)}
            for c in found]}

    @app.post("/api/solve")
    async def solve(payload: dict):
        if state.running:
            return {"error": "a run is already in progress"}
        if not settings.deepseek_api_key:
            return {"error": "DEEPSEEK_API_KEY not set (put it in .env and restart)"}
        path = Path(payload.get("path", "challenges"))
        if not path.exists():
            return {"error": f"path not found: {path}"}
        # Apply per-run options onto settings (one run at a time, so this is safe).
        if payload.get("parallel"):
            settings.concurrency.challenges = int(payload["parallel"])
        if payload.get("max_agents"):
            settings.team.max_agents = int(payload["max_agents"])
        if payload.get("budget"):
            settings.budget.per_run = float(payload["budget"])
        if payload.get("per_challenge"):
            settings.budget.per_challenge = float(payload["per_challenge"])
        submit = bool(payload.get("submit", False))

        from ..agents.control import Controller
        bus = EventBus()
        ctrl = Controller()
        state.bus = bus
        state.controller = ctrl
        state.summary = None
        state.path = str(path)
        from ..run import solve_path

        async def go():
            try:
                state.summary = await solve_path(path, settings, submit=submit, bus=bus, control=ctrl)
            except asyncio.CancelledError:
                bus.emit("run_cancelled")
            except Exception as e:  # noqa: BLE001
                bus.emit("run_error", error=str(e))

        state.task = asyncio.create_task(go())
        return {"started": True, "path": str(path), "submit": submit}

    # --- live run + agent control -------------------------------------------
    @app.get("/api/run")
    async def run_live():
        if not state.controller:
            return {"active": False, "paused": False, "challenges": []}
        snap = state.controller.snapshot()
        return {"active": state.running, **snap}

    @app.post("/api/pause")
    async def pause(payload: dict | None = None):
        if not state.controller:
            return {"error": "no active run"}
        paused = True if payload is None else bool(payload.get("paused", True))
        killed = state.controller.set_paused(paused)
        if state.bus:
            state.bus.emit("paused" if paused else "resumed", interrupted=killed)
        return {"paused": state.controller.paused, "interrupted": killed}

    @app.post("/api/challenge/{name}/stop")
    async def stop_challenge(name: str):
        if not state.controller:
            return {"error": "no active run"}
        return {"ok": state.controller.stop_challenge(name)}

    @app.post("/api/challenge/{name}/add_agent")
    async def add_agent(name: str):
        if not state.controller:
            return {"error": "no active run"}
        return {"result": state.controller.add_agent(name)}

    @app.post("/api/challenge/{name}/hint")
    async def hint(name: str, payload: dict):
        if not state.controller:
            return {"error": "no active run"}
        text = (payload or {}).get("text", "").strip()
        if not text:
            return {"error": "empty hint"}
        return {"ok": await state.controller.hint(name, text)}

    @app.post("/api/challenge/{name}/agent/{agent}/stop")
    async def stop_agent(name: str, agent: str):
        if not state.controller:
            return {"error": "no active run"}
        return {"ok": state.controller.stop_agent(name, agent)}

    @app.post("/api/stop")
    async def stop():
        if state.task and not state.task.done():
            state.task.cancel()
            return {"stopped": True}
        return {"stopped": False}

    @app.get("/api/runs")
    async def runs(limit: int = 50):
        return {"runs": store.list_runs(limit)}

    @app.get("/api/runs/{run_id}")
    async def run_detail(run_id: str):
        return store.run_detail(run_id)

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
