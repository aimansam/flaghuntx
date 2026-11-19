"""Schedules challenges across the run and manages each challenge's agent team.

Escalation: start with 1 agent. If no flag after `escalate_after_steps` or `escalate_after_usd`,
add another agent (up to max_agents), each with a distinct angle. The first valid flag cancels
the whole team.
"""
from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path

from .loop import Agent
from .blackboard import Blackboard
from ..challenges.model import Challenge
from ..config import Settings
from ..llm.cost import Ledger
from ..infra.events import EventBus
from ..challenges.flags import FlagDetector
from ..llm import LLM
from ..runtime.runner import Runner
from .triage import classify

log = logging.getLogger(__name__)

DEFAULT_ANGLES = ["most-likely intended path", "an alternative technique", "careful source/static review"]


class ChallengeSolver:
    def __init__(self, ch: Challenge, settings: Settings, llm: LLM, bus: EventBus,
                 run_ledger: Ledger, run_dir: Path, submit_fn, controller=None):
        self.ch = ch
        self.settings = settings
        self.llm = llm
        self.bus = bus
        self.controller = controller
        self.ledger = Ledger(limit=settings.budget.per_challenge, parent=run_ledger)
        self.workdir = run_dir / ch.slug
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.detector = FlagDetector(settings.flag_regex, ch.flag_format)
        self.board = Blackboard(self.workdir / "notes.md")
        self.submit_fn = submit_fn  # async (challenge, flag) -> bool
        self.flag: str | None = None
        self._flag_lock = asyncio.Lock()
        self._tasks: list[asyncio.Task] = []
        self.agents: dict[str, Agent] = {}
        self._task_by_name: dict[str, asyncio.Task] = {}
        self.category: str = ch.category
        self.angles: list[str] = []

    async def _on_flag(self, flag: str, agent: str) -> bool:
        async with self._flag_lock:
            if self.flag:
                return flag == self.flag
            if not self.detector.valid(flag):
                return False
            accepted = await self.submit_fn(self.ch, flag)
            if accepted:
                self.flag = flag
                self.bus.emit("flag_accepted", challenge=self.ch.name, flag=flag, agent=agent)
                for t in self._tasks:
                    t.cancel()
            return accepted

    def _make_agent(self, idx: int, category: str, angles: list[str]) -> Agent:
        name = f"{self.ch.slug}#{idx}"
        agent_wd = self.workdir / f"agent{idx}"
        agent_wd.mkdir(parents=True, exist_ok=True)
        # stage challenge files into each agent's ./chal
        self.ch.stage(agent_wd)
        runner = Runner(agent_wd, self.settings.exec.output_limit, self.settings.exec.default_timeout,
                        self.settings.exec.max_timeout, self.settings.exec.run_as_user)
        angle = angles[(idx - 1) % len(angles)] if angles else DEFAULT_ANGLES[(idx - 1) % len(DEFAULT_ANGLES)]
        return Agent(name, category, self.ch, angle, self.llm, self.settings, runner,
                     self.board, self.detector, self.ledger, self.bus, self._on_flag,
                     controller=self.controller)

    async def solve(self) -> dict:
        t0 = time.time()
        self.bus.emit("challenge_start", challenge=self.ch.name, category=self.ch.category)
        info = await classify(self.ch, Runner(self.workdir / "_triage"), self.llm, self.settings, self.ledger)
        category = info["category"]
        angles = info.get("angles") or DEFAULT_ANGLES
        self.category, self.angles = category, angles
        if self.controller:
            self.controller.register(self)
        self.bus.emit("triaged", challenge=self.ch.name, category=category,
                      hypotheses=info.get("hypotheses", []))
        if info.get("hypotheses"):
            await self.board.append("triage", "hypotheses: " + "; ".join(info["hypotheses"]))

        agents_started = 0
        try:
            # First agent. If even this can't be set up, the challenge ends unsolved (not a crash).
            if self._try_spawn(1, category, angles):
                agents_started = 1
            # Escalation loop.
            while not self.flag and any(not t.done() for t in self._tasks):
                await self._wait_or_timeout(self.settings.team.escalate_after_steps)
                if self.flag:
                    break
                if (agents_started < self.settings.team.max_agents
                        and self.ledger.usage.usd >= self.settings.team.escalate_after_usd
                        and self.ledger.remaining > 0.02):
                    if self._try_spawn(agents_started + 1, category, angles):
                        agents_started += 1
                        self.bus.emit("escalate", challenge=self.ch.name, agents=agents_started)
                elif all(t.done() for t in self._tasks):
                    break
            await asyncio.gather(*self._tasks, return_exceptions=True)
        finally:
            for t in self._tasks:
                t.cancel()
            if self.controller:
                self.controller.unregister(self.ch.name)

        status = "solved" if self.flag else "unsolved"
        self.bus.emit("challenge_done", challenge=self.ch.name, status=status, flag=self.flag,
                      usd=round(self.ledger.usage.usd, 4))
        return {"challenge": self.ch.name, "category": category, "status": status, "flag": self.flag,
                "agents": agents_started, "seconds": round(time.time() - t0, 1),
                "usage": self.ledger.usage.as_dict()}

    def _try_spawn(self, idx: int, category: str, angles: list[str]) -> bool:
        """Build and start one agent; a setup failure (e.g. file staging) is logged, not fatal."""
        try:
            agent = self._make_agent(idx, category, angles)
        except Exception as e:  # noqa: BLE001
            log.exception("failed to start agent %d for %s", idx, self.ch.name)
            self.bus.emit("agent_error", agent=f"{self.ch.slug}#{idx}", error=f"setup: {e}")
            return False
        task = asyncio.create_task(agent.run(), name=agent.name)
        self._tasks.append(task)
        self.agents[agent.name] = agent
        self._task_by_name[agent.name] = task
        return True

    # --- live control (called from the dashboard via Controller) -------------
    def cancel_all(self) -> None:
        self.bus.emit("challenge_stopped", challenge=self.ch.name)
        for t in self._tasks:
            t.cancel()

    def stop_agent(self, name: str) -> bool:
        task = self._task_by_name.get(name)
        if task and not task.done():
            task.cancel()
            self.bus.emit("agent_stopped", challenge=self.ch.name, agent=name)
            return True
        return False

    def interrupt_running(self) -> int:
        """Kill any in-flight commands across this challenge's agents (used on pause)."""
        killed = 0
        for ag in self.agents.values():
            try:
                killed += ag.runner.interrupt()
            except Exception:  # noqa: BLE001
                pass
        return killed

    def add_agent(self) -> str:
        if self.flag:
            return "already solved"
        if self.ledger.remaining <= 0.02:
            return "challenge budget exhausted"
        idx = max((int(n.rsplit("#", 1)[-1]) for n in self._task_by_name), default=0) + 1
        if self._try_spawn(idx, self.category, self.angles):
            self.bus.emit("escalate", challenge=self.ch.name,
                          agents=sum(not t.done() for t in self._tasks), manual=True)
            return f"added agent #{idx}"
        return "failed to add agent"

    async def add_hint(self, text: str) -> None:
        await self.board.append("director", text.strip()[:600])
        self.bus.emit("hint", challenge=self.ch.name, text=text.strip()[:200])

    def snapshot(self) -> dict:
        agents = [{"name": n, "steps": getattr(self.agents.get(n), "steps", 0),
                   "running": not t.done()}
                  for n, t in self._task_by_name.items()]
        return {"name": self.ch.name, "category": self.category or self.ch.category,
                "flag": self.flag, "usd": round(self.ledger.usage.usd, 4),
                "remaining": round(self.ledger.remaining, 4), "agents": agents}

    async def _wait_or_timeout(self, steps: int) -> None:
        """Wait roughly until escalation should be reconsidered, or an agent finishes early."""
        if not self._tasks:
            await asyncio.sleep(1.0)
            return
        try:
            await asyncio.wait(self._tasks, timeout=max(20.0, steps * 2.0),
                               return_when=asyncio.FIRST_COMPLETED)
        except Exception:
            pass


class Orchestrator:
    def __init__(self, settings: Settings, llm: LLM, bus: EventBus, run_dir: Path, submit_fn,
                 controller=None):
        self.settings = settings
        self.llm = llm
        self.bus = bus
        self.run_dir = run_dir
        self.submit_fn = submit_fn
        self.controller = controller
        self.run_ledger = Ledger(limit=settings.budget.per_run)
        self.sem = asyncio.Semaphore(settings.concurrency.challenges)

    async def run(self, challenges: list[Challenge], already_solved: dict[str, str] | None = None) -> list[dict]:
        already = already_solved or {}
        # Priority: lower solve count / known-hard last is unknown here, so order by points asc
        # (cheap wins first), then skip ones already solved in a previous run.
        queue = sorted(challenges, key=lambda c: (c.points or 9999))
        results: list[dict] = []

        async def worker(ch: Challenge) -> None:
            if ch.name in already:
                self.bus.emit("skip", challenge=ch.name, reason="already solved")
                results.append({"challenge": ch.name, "status": "solved", "flag": already[ch.name],
                                "category": ch.category, "agents": 0, "seconds": 0,
                                "usage": {"usd": 0}})
                return
            async with self.sem:
                if self.run_ledger.remaining <= 0:
                    self.bus.emit("skip", challenge=ch.name, reason="run budget exhausted")
                    results.append({"challenge": ch.name, "status": "skipped", "flag": None,
                                    "category": ch.category, "agents": 0, "seconds": 0, "usage": {"usd": 0}})
                    return
                solver = ChallengeSolver(ch, self.settings, self.llm, self.bus,
                                         self.run_ledger, self.run_dir, self.submit_fn,
                                         controller=self.controller)
                try:
                    results.append(await solver.solve())
                except Exception as e:  # noqa: BLE001
                    log.exception("challenge %s failed", ch.name)
                    self.bus.emit("challenge_done", challenge=ch.name, status="error", flag=None)
                    results.append({"challenge": ch.name, "status": "error", "flag": None,
                                    "category": ch.category, "agents": 0, "seconds": 0,
                                    "usage": solver.ledger.usage.as_dict()})

        await asyncio.gather(*(worker(c) for c in queue))
        return results
