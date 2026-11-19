"""One solver agent: a ReAct loop over the DeepSeek tool API.

Message layout (kept stable for prefix caching):
  [0] system (constant per category)
  [1] user: challenge brief + angle (constant for this agent)
  [2:] growing transcript of assistant/tool turns
Compaction only ever rewrites the tail (index >= 2), never [0] or [1].
"""
from __future__ import annotations

import asyncio
import logging

from .blackboard import Blackboard
from ..config import RoleModel, Settings
from ..llm.cost import BudgetExceeded, Ledger
from ..infra.events import EventBus
from ..challenges.flags import FlagDetector
from ..llm import LLM
from .prompts import challenge_user_prompt, system_prompt
from .tools import TOOLS, ToolContext, ToolOutcome, dispatch
from ..runtime.runner import Runner

log = logging.getLogger(__name__)
MAX_CONSECUTIVE_ERRORS = 3


class StopSolving(Exception):
    def __init__(self, reason: str):
        self.reason = reason


class Agent:
    def __init__(self, name: str, category: str, challenge, angle: str,
                 llm: LLM, settings: Settings, runner: Runner, board: Blackboard,
                 detector: FlagDetector, ledger: Ledger, bus: EventBus, on_flag, controller=None):
        self.name = name
        self.category = category
        self.challenge = challenge
        self.llm = llm
        self.settings = settings
        self.runner = runner
        self.board = board
        self.detector = detector
        self.ledger = ledger
        self.bus = bus
        self.on_flag = on_flag  # async (flag, agent) -> bool accepted
        self.controller = controller
        self.messages: list[dict] = [
            {"role": "system", "content": system_prompt(category)},
            {"role": "user", "content": challenge_user_prompt(challenge, angle)},
        ]
        self.steps = 0
        self._last_notes_size = -1

    async def _submit(self, flag: str, agent: str) -> str:
        if not self.detector.valid(flag):
            return (f"That flag does not match the expected format "
                    f"({self.challenge.flag_format or self.detector.regex.pattern}). Double-check it.")
        accepted = await self.on_flag(flag, agent)
        return f"ACCEPTED: {flag}" if accepted else "REJECTED by the platform; keep looking or refine."

    def _role(self, thinking: bool) -> RoleModel:
        base = self.settings.models.solver
        return RoleModel(model=base.model, thinking=thinking)

    async def run(self) -> None:
        ctx = ToolContext(agent=self.name, runner=self.runner, board=self.board,
                          on_submit=self._submit, web_enabled=self.settings.web_research)
        self.bus.emit("agent_start", agent=self.name, category=self.category)
        errors = 0
        try:
            while self.steps < self.settings.team.max_steps:
                if self.controller:
                    await self.controller.wait_if_paused()  # dashboard pause (cancellable)
                self.steps += 1
                try:
                    await self._maybe_compact()
                    thinking = (self.steps % self.settings.team.replan_every == 0)
                    reply = await self.llm.chat(self._role(thinking), self.messages, self.ledger,
                                                tools=TOOLS, max_tokens=8000)
                except (BudgetExceeded, asyncio.CancelledError):
                    raise
                except Exception as e:  # transient: a blip shouldn't abort the whole agent
                    errors += 1
                    log.warning("agent %s step %d failed (%s)", self.name, self.steps, e)
                    self.bus.emit("agent_error", agent=self.name, step=self.steps, error=str(e)[:300])
                    if errors >= MAX_CONSECUTIVE_ERRORS:
                        self.bus.emit("agent_done", agent=self.name, reason=f"repeated errors: {e}")
                        return
                    await asyncio.sleep(min(2 ** errors, 10))
                    continue
                errors = 0
                self.messages.append(reply.message)
                self.bus.emit("agent_step", agent=self.name, step=self.steps,
                              text=(reply.message.get("content") or "")[:2000],
                              usd=round(self.ledger.usage.usd, 4))
                calls = reply.message.get("tool_calls")
                if not calls:
                    # No tool call: nudge once, then treat as stuck.
                    self.messages.append({"role": "user",
                        "content": "Continue: use a tool, or submit_flag / give_up."})
                    continue
                stop = await self._run_tools(ctx, calls)
                if stop:
                    return
            self.bus.emit("agent_done", agent=self.name, reason="max_steps")
        except BudgetExceeded as e:
            self.bus.emit("agent_done", agent=self.name, reason=f"budget: {e}")
        except asyncio.CancelledError:
            self.bus.emit("agent_done", agent=self.name, reason="cancelled")
            raise
        except Exception as e:  # noqa: BLE001
            log.exception("agent %s crashed", self.name)
            self.bus.emit("agent_done", agent=self.name, reason=f"error: {type(e).__name__}: {e}")

    async def _run_tools(self, ctx: ToolContext, calls: list[dict]) -> bool:
        """Execute tool calls sequentially. Every tool_call id gets exactly one tool response
        (the DeepSeek API 400s otherwise), and a broken call yields an error result, not a crash."""
        async def one(call: dict) -> tuple[str, ToolOutcome]:
            call_id = call.get("id") or "unknown"
            try:
                fn = call["function"]
                name, args = fn["name"], fn.get("arguments", "{}")
            except (KeyError, TypeError) as e:
                return call_id, ToolOutcome(f"[error] malformed tool call: {e}")
            self.bus.emit("tool_call", agent=self.name, tool=name, args=str(args)[:500])
            try:
                outcome = await dispatch(ctx, name, args)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # dispatch already guards, but never let a tool crash the agent
                log.warning("tool %s raised: %s", name, e)
                outcome = ToolOutcome(f"[error] {type(e).__name__}: {e}")
            return call_id, outcome

        results = []
        for call in calls:  # sequential: commands may depend on each other / share files
            if self.controller:
                await self.controller.wait_if_paused()  # don't start a new command while paused
            results.append(await one(call))

        stop_reason = None
        for call_id, outcome in results:
            self.messages.append({"role": "tool", "tool_call_id": call_id, "content": outcome.text})
            self.bus.emit("tool_result", agent=self.name, text=outcome.text[:1500])
            if outcome.stop == "flag":
                stop_reason = "flag"
            elif outcome.stop == "give_up" and stop_reason is None:
                stop_reason = "give_up"
            # Passive flag detection on any tool output (not just submit_flag).
            for found in self.detector.find(outcome.text):
                self.bus.emit("flag_seen", agent=self.name, flag=found)
                if await self.on_flag(found, self.name):
                    stop_reason = "flag"

        if stop_reason:
            self.bus.emit("agent_done", agent=self.name, reason=stop_reason)
            return True
        await self._inject_notes()
        return False

    async def _inject_notes(self) -> None:
        size = self.board.size()
        if size != self._last_notes_size and self.steps > 1:
            self._last_notes_size = size
            self.messages.append({"role": "user",
                "content": "[teammates updated the shared notes; call notes_read if useful]"})

    async def _maybe_compact(self) -> None:
        approx = sum(len(str(m.get("content") or "")) + len(str(m.get("reasoning_content") or ""))
                     for m in self.messages) // 3
        if approx < self.settings.compact_at_tokens or len(self.messages) < 12:
            return
        head = self.messages[:2]
        tail = self.messages[-6:]
        # keep tail valid: if it starts with a 'tool' message, drop until an assistant/user boundary
        while tail and tail[0].get("role") == "tool":
            tail = tail[1:]
        middle = self.messages[2:len(self.messages) - len(tail)]
        transcript = "\n".join(
            f"{m['role']}: {str(m.get('content') or '')[:400]}" for m in middle if m.get("content"))[:12000]
        role = self.settings.models.compact
        try:
            reply = await self.llm.chat(role, [
                {"role": "system", "content": "Summarise this CTF solving transcript into dense notes: "
                 "facts established, what was tried, dead ends, current best lead, and next steps. "
                 "Preserve addresses, offsets, keys, URLs and payloads exactly."},
                {"role": "user", "content": transcript},
            ], self.ledger, max_tokens=1500, thinking=False)
            summary = reply.message.get("content") or "(compaction failed)"
        except Exception:
            summary = "(compaction unavailable; older steps omitted)"
        self.messages = head + [
            {"role": "user", "content": f"[earlier work compacted]\n{summary}"}] + tail
        self.bus.emit("compacted", agent=self.name, kept=len(self.messages))
