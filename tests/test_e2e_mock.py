"""End-to-end flow with a mock LLM: no API key, no network, no spend.

Drives the real orchestrator/agent/tools/runner against the base64 example and
asserts the flag is found via passive detection on tool output.
"""
import json
from pathlib import Path

import pytest

from flaghuntx.challenges.model import discover
from flaghuntx.config import load_settings
from flaghuntx.llm.cost import Ledger, Usage
from flaghuntx.infra.events import EventBus
from flaghuntx.llm import Reply
from flaghuntx.agents.orchestrator import Orchestrator


class MockLLM:
    """Scripted assistant: triage returns JSON; solver decodes the base64 file then stops."""
    def __init__(self, settings):
        self.settings = settings
        self.price = lambda m: settings.prices["deepseek-v4-pro"]
        self._step = {}

    async def chat(self, role, messages, ledger, tools=None, max_tokens=8192, thinking=None):
        ledger.charge(Usage(hit=0, miss=50, out=20, usd=0.0001, calls=1))
        sys = messages[0]["content"]
        # Triage call: no tools, asks for JSON
        if "triage CTF challenges" in sys:
            msg = {"role": "assistant",
                   "content": json.dumps({"category": "misc", "hypotheses": ["base64"],
                                          "angles": ["decode it"]})}
            return Reply(msg, Usage(calls=1), "stop")
        # Solver agent: step 1 decode via bash, step 2 nothing (flag already detected)
        key = id(messages)
        n = self._step.get(key, 0) + 1
        self._step[key] = n
        if n == 1:
            msg = {"role": "assistant", "content": "Decoding the file.",
                   "tool_calls": [{"id": "c1", "type": "function",
                                   "function": {"name": "bash",
                                                "arguments": json.dumps({"cmd": "base64 -d chal/message.txt"})}}]}
            return Reply(msg, Usage(calls=1), "tool_calls")
        msg = {"role": "assistant", "content": "done",
               "tool_calls": [{"id": "c2", "type": "function",
                               "function": {"name": "give_up",
                                            "arguments": json.dumps({"reason": "flag already surfaced"})}}]}
        return Reply(msg, Usage(calls=1), "tool_calls")


@pytest.mark.asyncio
async def test_end_to_end_base64(tmp_path):
    settings = load_settings("nonexistent.toml")
    settings.runs_dir = tmp_path / "runs"
    settings.team.max_agents = 1
    bus = EventBus()
    submitted = []

    async def submit(ch, flag):
        submitted.append((ch.name, flag))
        return True

    llm = MockLLM(settings)
    orch = Orchestrator(settings, llm, bus, tmp_path / "runs", submit)
    chals = [c for c in discover(Path("examples")) if c.name == "warmup-encoding"]
    results = await orch.run(chals)

    assert len(results) == 1
    assert results[0]["status"] == "solved"
    assert results[0]["flag"] == "flag{base64_is_not_encryption}"
    assert submitted and submitted[0][1] == "flag{base64_is_not_encryption}"
    kinds = [e["kind"] for e in bus.history]
    assert "triaged" in kinds and "flag_accepted" in kinds
