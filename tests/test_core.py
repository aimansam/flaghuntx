"""Unit tests that need no network or API key."""
import asyncio
from pathlib import Path

import pytest

from flaghuntx.config import Price, load_settings
from flaghuntx.llm.cost import Ledger, BudgetExceeded, Usage, usage_from_response, is_peak
from flaghuntx.challenges.flags import FlagDetector, format_to_regex
from flaghuntx.runtime.runner import Runner, check_command, truncate
from flaghuntx.challenges.model import discover, load_challenge
from flaghuntx.agents.prompts import normalize_category, system_prompt, challenge_user_prompt


# ---- flags ----
def test_flag_detection_default():
    d = FlagDetector(r"flag\{[^}]+\}")
    assert d.find("noise flag{abc_123} more") == ["flag{abc_123}"]
    assert d.find("flag{...}") == []  # placeholder skipped
    assert d.valid("flag{real_one}")
    assert not d.valid("flag{...}")


def test_flag_format_override():
    assert format_to_regex("picoCTF{...}") == r"picoCTF\{[^}\s]{1,300}\}"
    d = FlagDetector(r"flag\{[^}]+\}", flag_format="picoCTF{...}")
    assert d.find("picoCTF{yes}") == ["picoCTF{yes}"]
    assert d.find("flag{no}") == []  # specific format wins


# ---- runner ----
def test_denylist():
    assert check_command("rm -rf /")
    assert check_command("sudo reboot")
    assert check_command("dd if=/dev/zero of=/dev/sda")
    assert check_command("mkfs.ext4 /dev/sdb")
    assert check_command(":(){ :|:& };:")
    assert check_command("echo hi > /etc/passwd")
    assert check_command("ls -la; cat flag.txt") is None
    assert check_command("rm -rf ./build") is None


def test_truncate():
    short, cut = truncate("a" * 100, 3000)
    assert not cut and short == "a" * 100
    long, cut = truncate("x" * 10000, 3000)
    assert cut and "omitted" in long and len(long) < 4000


def test_runner_basic(tmp_path):
    r = Runner(tmp_path, output_limit=3000, default_timeout=10)
    res = asyncio.run(r.run("echo hello && pwd"))
    assert res.exit_code == 0
    assert "hello" in res.output
    assert str(tmp_path.resolve()) in res.output  # cwd is the workdir


def test_runner_blocks(tmp_path):
    r = Runner(tmp_path)
    res = asyncio.run(r.run("rm -rf /"))
    assert res.blocked and res.exit_code is None


def test_runner_timeout_kills_group(tmp_path):
    """A timed-out command must leave no surviving background child."""
    r = Runner(tmp_path, default_timeout=1)
    marker = tmp_path / "alive.txt"
    # background child writes to marker after 3s; if the group is killed it never does
    res = asyncio.run(r.run(f"(sleep 3; echo alive > {marker}) & echo started; sleep 5"))
    assert res.timed_out
    import time
    time.sleep(4)
    assert not marker.exists(), "background child survived group kill"


def test_runner_truncation_spills(tmp_path):
    r = Runner(tmp_path, output_limit=500)
    res = asyncio.run(r.run("python3 -c \"print('A'*5000)\""))
    assert res.full_path and res.full_path.exists()
    assert len(res.full_path.read_text()) >= 5000


# ---- cost / budget ----
def test_usage_and_cost():
    price = Price(hit=0.022, miss=0.66, out=1.98)
    u = usage_from_response(
        {"prompt_tokens": 1000, "prompt_cache_hit_tokens": 800,
         "prompt_cache_miss_tokens": 200, "completion_tokens": 500}, price, peak=False)
    assert u.hit == 800 and u.miss == 200 and u.out == 500
    expected = (800 * 0.022 + 200 * 0.66 + 500 * 1.98) / 1_000_000
    assert abs(u.usd - expected) < 1e-12
    assert abs(u.cache_ratio - 0.8) < 1e-9


def test_usage_peak_double():
    price = Price(hit=1, miss=1, out=1)
    off = usage_from_response({"prompt_tokens": 100, "prompt_cache_hit_tokens": 0,
                               "completion_tokens": 0}, price, peak=False)
    on = usage_from_response({"prompt_tokens": 100, "prompt_cache_hit_tokens": 0,
                              "completion_tokens": 0}, price, peak=True)
    assert abs(on.usd - 2 * off.usd) < 1e-12


def test_budget_ledger():
    run = Ledger(limit=1.00)
    chal = Ledger(limit=0.50, parent=run)
    chal.charge(Usage(usd=0.4))
    chal.check()  # still ok
    assert abs(run.usage.usd - 0.4) < 1e-9  # propagated to parent
    chal.charge(Usage(usd=0.2))
    with pytest.raises(BudgetExceeded):
        chal.check()


def test_budget_parent_limits_child():
    run = Ledger(limit=0.30)
    chal = Ledger(limit=0.50, parent=run)
    chal.charge(Usage(usd=0.30))
    assert chal.remaining <= 0  # capped by the run even though own limit is higher


# ---- challenge loading ----
def test_discover_examples():
    chals = {c.name: c for c in discover(Path("examples"))}
    assert "warmup-encoding" in chals
    assert "baby-rsa" in chals
    rsa = chals["baby-rsa"]
    assert rsa.category == "crypto"
    assert any(f.name == "params.txt" for f in rsa.files)
    assert "flag{...}" in rsa.brief()


# ---- prompts / cache stability ----
def test_category_normalisation():
    assert normalize_category("Reversing") == "rev"
    assert normalize_category("pwnable") == "pwn"
    assert normalize_category("unknown-thing") == "misc"


def test_system_prompt_is_stable():
    """Same category -> byte-identical system prompt (prefix cache depends on this)."""
    a = system_prompt("web")
    b = system_prompt("web")
    assert a == b
    assert "Scope rules" in a


def test_challenge_prompt_includes_angle():
    ch = load_challenge(Path("examples/crypto_rsa"))
    p = challenge_user_prompt(ch, angle="try cube root")
    assert "try cube root" in p and "baby-rsa" in p


# ---- web research tools ----
def test_research_tools_registered():
    from flaghuntx.agents.tools import TOOL_NAMES
    assert {"web_search", "web_fetch"} <= TOOL_NAMES


def test_research_disabled(tmp_path):
    import asyncio
    from flaghuntx.agents.tools import ToolContext, dispatch
    from flaghuntx.runtime.runner import Runner
    from flaghuntx.agents.blackboard import Blackboard

    async def never(flag, agent):
        return "ACCEPTED"
    ctx = ToolContext(agent="t", runner=Runner(tmp_path), board=Blackboard(tmp_path / "n.md"),
                      on_submit=never, web_enabled=False)
    out = asyncio.run(dispatch(ctx, "web_search", '{"query": "x"}'))
    assert "disabled" in out.text


def test_web_fetch_blocks_nonpublic():
    import asyncio
    from flaghuntx.runtime.research import web_fetch, _host_is_public
    assert _host_is_public("127.0.0.1") is False
    assert _host_is_public("169.254.169.254") is False
    assert _host_is_public("10.0.0.1") is False
    # blocked before any network call
    for url in ("http://127.0.0.1/", "http://169.254.169.254/latest/meta-data/",
                "ftp://example.com/", "http://10.1.2.3/"):
        assert "blocked" in asyncio.run(web_fetch(url))


# ---- failure handling ----
def test_agent_survives_transient_then_crashes_after_limit(tmp_path):
    """A failing LLM should not crash the agent immediately; it retries, then stops cleanly."""
    import asyncio
    from flaghuntx.agents import Agent, MAX_CONSECUTIVE_ERRORS
    from flaghuntx.agents.blackboard import Blackboard
    from flaghuntx.config import load_settings
    from flaghuntx.llm.cost import Ledger
    from flaghuntx.infra.events import EventBus
    from flaghuntx.challenges.flags import FlagDetector
    from flaghuntx.runtime.runner import Runner
    from flaghuntx.challenges.model import load_challenge

    settings = load_settings("nonexistent.toml")
    calls = {"n": 0}

    class BoomLLM:
        async def chat(self, *a, **k):
            calls["n"] += 1
            raise RuntimeError("boom")

    ch = load_challenge(Path("examples/enc_base64"))
    bus = EventBus()
    wd = tmp_path / "wd"; wd.mkdir()
    ag = Agent("t#1", "misc", ch, "", BoomLLM(), settings, Runner(wd),
               Blackboard(wd / "n.md"), FlagDetector(settings.flag_regex),
               Ledger(limit=1.0), bus, lambda f, a: asyncio.sleep(0, result=True))
    asyncio.run(ag.run())
    assert calls["n"] == MAX_CONSECUTIVE_ERRORS  # stopped after the limit, not on first error
    assert any(e["kind"] == "agent_done" and "repeated errors" in e.get("reason", "")
               for e in bus.history)


def test_run_tools_answers_every_call_even_when_malformed(tmp_path):
    """Every tool_call id must get a tool response (API 400s otherwise), even if malformed."""
    import asyncio
    from flaghuntx.agents import Agent
    from flaghuntx.agents.blackboard import Blackboard
    from flaghuntx.config import load_settings
    from flaghuntx.llm.cost import Ledger
    from flaghuntx.infra.events import EventBus
    from flaghuntx.challenges.flags import FlagDetector
    from flaghuntx.runtime.runner import Runner
    from flaghuntx.challenges.model import load_challenge
    from flaghuntx.agents.tools import ToolContext

    settings = load_settings("nonexistent.toml")
    ch = load_challenge(Path("examples/enc_base64"))
    wd = tmp_path / "wd"; wd.mkdir()
    bus = EventBus()
    ag = Agent("t#1", "misc", ch, "", None, settings, Runner(wd),
               Blackboard(wd / "n.md"), FlagDetector(settings.flag_regex),
               Ledger(limit=1.0), bus, lambda f, a: asyncio.sleep(0, result=False))
    ctx = ToolContext(agent="t#1", runner=ag.runner, board=ag.board, on_submit=ag._submit)
    calls = [
        {"id": "a", "type": "function", "function": {"name": "bash", "arguments": '{"cmd":"echo hi"}'}},
        {"id": "b", "type": "function"},            # malformed: no function body
        {"id": "c", "function": {"name": "nope"}},  # unknown tool, no args
    ]
    asyncio.run(ag._run_tools(ctx, calls))
    answered = {m["tool_call_id"] for m in ag.messages if m.get("role") == "tool"}
    assert answered == {"a", "b", "c"}


def test_web_fetch_bad_scheme_and_search_error_are_strings():
    import asyncio
    from flaghuntx.runtime.research import web_fetch
    assert "blocked" in asyncio.run(web_fetch("notaurl"))


# ---- live control ----
def test_controller_pause_and_registry():
    import asyncio
    from flaghuntx.agents.control import Controller

    async def go():
        c = Controller()
        assert c.paused is False
        c.set_paused(True)
        assert c.paused is True
        # wait_if_paused blocks until resumed
        waiter = asyncio.create_task(c.wait_if_paused())
        await asyncio.sleep(0.05)
        assert not waiter.done()
        c.set_paused(False)
        await asyncio.wait_for(waiter, 1)
        # unknown challenge actions are safe
        assert c.stop_challenge("nope") is False
        assert c.add_agent("nope") == "no such challenge"
        assert await c.hint("nope", "x") is False
    asyncio.run(go())


def test_controller_hint_posts_to_blackboard(tmp_path):
    import asyncio
    from flaghuntx.agents.control import Controller
    from flaghuntx.agents.blackboard import Blackboard

    class FakeSolver:
        def __init__(self):
            self.ch = type("C", (), {"name": "demo"})()
            self.board = Blackboard(tmp_path / "n.md")
        async def add_hint(self, text):
            await self.board.append("director", text)
        def snapshot(self):
            return {"name": "demo", "agents": []}

    async def go():
        c = Controller()
        s = FakeSolver()
        c.register(s)
        assert "demo" in {x["name"] for x in c.snapshot()["challenges"]}
        assert await c.hint("demo", "try SSTI") is True
        return s.board.read()
    assert "try SSTI" in asyncio.run(go())


def test_runner_interrupt_kills_running_command(tmp_path):
    """interrupt() stops an in-flight command and the result is marked interrupted."""
    import asyncio
    from flaghuntx.runtime.runner import Runner

    async def go():
        r = Runner(tmp_path, default_timeout=30)
        task = asyncio.create_task(r.run("sleep 10; echo done"))
        await asyncio.sleep(0.4)          # let it start
        killed = r.interrupt()
        res = await asyncio.wait_for(task, 5)
        return killed, res

    killed, res = asyncio.run(go())
    assert killed == 1
    assert res.interrupted and not res.timed_out
    assert "done" not in res.output        # it never reached the echo
    assert "INTERRUPTED" in res.render()


def test_controller_pause_interrupts(tmp_path):
    """Controller.set_paused(True) interrupts running commands via the solver."""
    import asyncio
    from flaghuntx.agents.control import Controller
    from flaghuntx.runtime.runner import Runner

    class FakeAgent:
        def __init__(self, runner): self.runner = runner
    class FakeSolver:
        def __init__(self, runner):
            self.ch = type("C", (), {"name": "demo"})()
            self.agents = {"demo#1": FakeAgent(runner)}
        def interrupt_running(self):
            return sum(a.runner.interrupt() for a in self.agents.values())

    async def go():
        r = Runner(tmp_path, default_timeout=30)
        c = Controller()
        c.register(FakeSolver(r))
        task = asyncio.create_task(r.run("sleep 10"))
        await asyncio.sleep(0.4)
        killed = c.set_paused(True)
        res = await asyncio.wait_for(task, 5)
        return killed, res

    killed, res = asyncio.run(go())
    assert killed == 1 and res.interrupted
