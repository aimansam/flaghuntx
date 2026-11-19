"""Live control of a running solve from the dashboard.

The web layer holds one Controller per run. Each ChallengeSolver registers itself so the
dashboard can pause/resume the whole run, stop a challenge, stop or add a single agent, or
post a hint to a challenge's team.
"""
from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .orchestrator import ChallengeSolver


class Controller:
    def __init__(self) -> None:
        self._resume = asyncio.Event()
        self._resume.set()  # set == running
        self.solvers: dict[str, "ChallengeSolver"] = {}

    # pause / resume ----------------------------------------------------------
    @property
    def paused(self) -> bool:
        return not self._resume.is_set()

    def set_paused(self, paused: bool) -> int:
        """Pause/resume the run. Pausing also interrupts any in-flight commands.
        Returns the number of commands interrupted (0 when resuming)."""
        if not paused:
            self._resume.set()
            return 0
        self._resume.clear()
        killed = 0
        for s in list(self.solvers.values()):
            try:
                killed += s.interrupt_running()
            except Exception:  # noqa: BLE001
                pass
        return killed

    async def wait_if_paused(self) -> None:
        await self._resume.wait()

    # registry ----------------------------------------------------------------
    def register(self, solver: "ChallengeSolver") -> None:
        self.solvers[solver.ch.name] = solver

    def unregister(self, name: str) -> None:
        self.solvers.pop(name, None)

    def snapshot(self) -> dict:
        return {"paused": self.paused,
                "challenges": [s.snapshot() for s in self.solvers.values()]}

    # actions -----------------------------------------------------------------
    def stop_challenge(self, name: str) -> bool:
        s = self.solvers.get(name)
        if not s:
            return False
        s.cancel_all()
        return True

    def stop_agent(self, name: str, agent: str) -> bool:
        s = self.solvers.get(name)
        return bool(s and s.stop_agent(agent))

    def add_agent(self, name: str) -> str:
        s = self.solvers.get(name)
        return s.add_agent() if s else "no such challenge"

    async def hint(self, name: str, text: str) -> bool:
        s = self.solvers.get(name)
        if not s:
            return False
        await s.add_hint(text)
        return True
