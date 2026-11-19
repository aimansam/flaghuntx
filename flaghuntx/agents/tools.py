"""Tools exposed to agents. Schemas are a fixed module-level constant so the cached prompt
prefix (system + tools) is byte-identical across every call and every agent."""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Awaitable, Callable

from .blackboard import Blackboard
from ..runtime.runner import Runner, truncate


def _fn(name: str, desc: str, props: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props, "required": required}}}


TOOLS: list[dict] = [
    _fn("bash", "Run a bash command in your working directory (challenge files are in ./chal/). "
        "Non-interactive: stdin is closed; use pwntools/scripts for interaction. Long output is "
        "truncated and saved to a file you can grep.",
        {"cmd": {"type": "string"}, "timeout": {"type": "integer", "description": "seconds, default 120"}},
        ["cmd"]),
    _fn("python", "Write and run a Python 3 script (pwntools, pycryptodome, z3, sympy may be available).",
        {"code": {"type": "string"}, "timeout": {"type": "integer"}}, ["code"]),
    _fn("read_file", "Read a text file (or a slice of it).",
        {"path": {"type": "string"}, "offset": {"type": "integer"}, "length": {"type": "integer"}}, ["path"]),
    _fn("write_file", "Write a file inside your working directory.",
        {"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
    _fn("notes_read", "Read the team's shared notes (findings and dead ends from all agents).", {}, []),
    _fn("notes_append", "Share a short finding or dead end with teammates. Be concise and concrete.",
        {"note": {"type": "string"}}, ["note"]),
    _fn("submit_flag", "Submit the final flag once you have actually recovered it.",
        {"flag": {"type": "string"}}, ["flag"]),
    _fn("give_up", "Stop working when you are truly stuck; explain what you tried.",
        {"reason": {"type": "string"}}, ["reason"]),
    _fn("web_search", "Search the public web (read-only) for references — CVEs, advisories, "
        "documentation, writeups. Use to identify known vulnerabilities for a fingerprinted "
        "software/version. Returns titles, URLs and snippets.",
        {"query": {"type": "string"}}, ["query"]),
    _fn("web_fetch", "Fetch a public web page (read-only) and return its text — e.g. a CVE/NVD "
        "entry or advisory found via web_search. Public hosts only. Not for interacting with "
        "the challenge service (use bash/python for that).",
        {"url": {"type": "string"}}, ["url"]),
]

TOOL_NAMES = {t["function"]["name"] for t in TOOLS}


@dataclass
class ToolContext:
    agent: str
    runner: Runner
    board: Blackboard
    on_submit: Callable[[str, str], Awaitable[str]]  # (flag, agent) -> message for the model
    read_limit: int = 6000
    web_enabled: bool = True
    script_n: int = field(default=0)


@dataclass
class ToolOutcome:
    text: str
    stop: str | None = None   # "flag" | "give_up" when the agent should stop


async def dispatch(ctx: ToolContext, name: str, raw_args: str) -> ToolOutcome:
    try:
        args = json.loads(raw_args or "{}")
        if not isinstance(args, dict):
            raise ValueError("arguments must be an object")
    except (json.JSONDecodeError, ValueError) as e:
        return ToolOutcome(f"[error] invalid JSON arguments: {e}")
    try:
        return await _dispatch(ctx, name, args)
    except Exception as e:  # tool errors go back to the model, never crash the agent
        return ToolOutcome(f"[error] {type(e).__name__}: {e}")


async def _dispatch(ctx: ToolContext, name: str, a: dict) -> ToolOutcome:
    wd = ctx.runner.workdir
    if name == "bash":
        res = await ctx.runner.run(str(a["cmd"]), a.get("timeout"))
        return ToolOutcome(res.render())

    if name == "python":
        ctx.script_n += 1
        script = wd / f"script_{ctx.script_n}.py"
        script.write_text(a["code"])
        res = await ctx.runner.run(f"{sys.executable} {script.name}", a.get("timeout"))
        return ToolOutcome(f"(saved as {script.name})\n" + res.render())

    if name == "read_file":
        p = Path(a["path"])
        p = p if p.is_absolute() else wd / p
        data = p.read_bytes()
        off = int(a.get("offset") or 0)
        length = min(int(a.get("length") or ctx.read_limit), ctx.read_limit)
        chunk = data[off:off + length]
        if b"\x00" in chunk[:1024]:
            return ToolOutcome(f"[binary file, {len(data)} bytes] use bash (xxd, strings, file) instead")
        text = chunk.decode("utf-8", errors="replace")
        more = f"\n[showing bytes {off}-{off + len(chunk)} of {len(data)}]" if len(data) > off + len(chunk) or off else ""
        return ToolOutcome(text + more)

    if name == "write_file":
        p = (wd / a["path"]).resolve()
        if not p.is_relative_to(wd):
            return ToolOutcome("[error] write_file is limited to your working directory")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(a["content"])
        return ToolOutcome(f"wrote {len(a['content'])} chars to {p.relative_to(wd)}")

    if name == "notes_read":
        return ToolOutcome(ctx.board.read())

    if name == "notes_append":
        await ctx.board.append(ctx.agent, truncate(str(a["note"]), 600)[0])
        return ToolOutcome("noted")

    if name == "submit_flag":
        msg = await ctx.on_submit(str(a["flag"]).strip(), ctx.agent)
        return ToolOutcome(msg, stop="flag" if msg.startswith("ACCEPTED") else None)

    if name == "give_up":
        await ctx.board.append(ctx.agent, "GAVE UP: " + str(a.get("reason", ""))[:500])
        return ToolOutcome("ok", stop="give_up")

    if name in ("web_search", "web_fetch"):
        if not ctx.web_enabled:
            return ToolOutcome("[web research is disabled in config; rely on local analysis]")
        from ..runtime import research
        if name == "web_search":
            return ToolOutcome(await research.web_search(str(a["query"])))
        return ToolOutcome(await research.web_fetch(str(a["url"])))

    return ToolOutcome(f"[error] unknown tool {name}")
