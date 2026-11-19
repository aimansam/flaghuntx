"""Wires a run together: load challenges, build submit callback, drive the orchestrator."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path

from .challenges.model import Challenge, discover
from .config import Settings
from .challenges.ctfd import CTFdClient
from .infra.events import EventBus
from .llm import LLM
from .agents.orchestrator import Orchestrator
from .infra.store import Store

log = logging.getLogger(__name__)
MAX_WRONG_ATTEMPTS = 3


class SubmitManager:
    """Validates and (optionally) submits flags to CTFd, with a per-challenge attempt cap."""
    def __init__(self, settings: Settings, bus: EventBus, submit_remote: bool):
        self.submit_remote = submit_remote
        self.bus = bus
        self._wrong: dict[str, int] = {}
        self._client: CTFdClient | None = None
        if submit_remote and settings.ctfd_url and settings.ctfd_token:
            self._client = CTFdClient(settings.ctfd_url, settings.ctfd_token)
        self._lock = asyncio.Lock()

    async def __call__(self, ch: Challenge, flag: str) -> bool:
        # No remote submission configured: accept locally (detector already validated format).
        if not self._client or not ch.ctfd_id:
            if self.submit_remote:
                self.bus.emit("submit_skip", challenge=ch.name, reason="no ctfd id/client")
            return True
        async with self._lock:
            if self._wrong.get(ch.name, 0) >= MAX_WRONG_ATTEMPTS:
                self.bus.emit("submit_blocked", challenge=ch.name, reason="attempt cap")
                return False
            try:
                correct, status = await asyncio.to_thread(self._client.submit, ch.ctfd_id, flag)
            except Exception as e:  # noqa: BLE001
                self.bus.emit("submit_error", challenge=ch.name, error=str(e))
                return False
            self.bus.emit("submit_result", challenge=ch.name, status=status, flag=flag)
            if not correct:
                self._wrong[ch.name] = self._wrong.get(ch.name, 0) + 1
            return correct

    def close(self) -> None:
        if self._client:
            self._client.close()


async def solve_path(path: Path, settings: Settings, submit: bool = False,
                     console=None, bus: EventBus | None = None, control=None) -> dict:
    challenges = discover(path)
    if not challenges:
        raise SystemExit(f"no challenges found under {path}")

    run_id = time.strftime("%Y%m%d-%H%M%S")
    run_dir = settings.runs_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    bus = bus or EventBus()
    store = Store(settings.db_path)
    store.start_run(run_id, {"path": str(path), "submit": submit, "challenges": len(challenges)})
    already = store.solved_flags()

    llm = LLM(settings)
    submitter = SubmitManager(settings, bus, submit)
    consumer = asyncio.create_task(store.consume(run_id, bus))
    printer = asyncio.create_task(console(bus)) if console else None

    orch = Orchestrator(settings, llm, bus, run_dir, submitter, controller=control)
    try:
        results = await orch.run(challenges, already_solved=already)
    finally:
        submitter.close()
        await asyncio.sleep(0.2)
        consumer.cancel()
        if printer:
            printer.cancel()

    for r in results:
        store.save_result(run_id, r)
    summary = _summarise(run_id, run_dir, results, orch.run_ledger.usage.as_dict())
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    bus.emit("run_complete", **{k: summary[k] for k in ("solved", "total", "usd", "cache_ratio")})
    return summary


def _summarise(run_id: str, run_dir: Path, results: list[dict], run_usage: dict) -> dict:
    solved = [r for r in results if r["status"] == "solved"]
    return {
        "run_id": run_id, "run_dir": str(run_dir),
        "total": len(results), "solved": len(solved),
        "flags": {r["challenge"]: r["flag"] for r in solved},
        "usd": run_usage.get("usd", 0), "cache_ratio": run_usage.get("cache_ratio", 0),
        "results": results,
    }
