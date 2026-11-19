"""Run agent commands on the host, inside a per-agent working directory.

There is no sandbox. Safety measures here are about accidents, not a security boundary:
- each command gets its own process group, killed entirely on timeout/cancel;
- stdin is /dev/null, HOME/TMPDIR point into the workdir;
- a denylist rejects obviously host-destructive commands.
"""
from __future__ import annotations

import asyncio
import os
import re
import shlex
import signal
from dataclasses import dataclass
from pathlib import Path

DENYLIST = [
    (r"\brm\s+(-[a-zA-Z]*\s+)*(/|~|\$HOME|/\*)(\s|$)", "recursive delete of / or home"),
    (r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*\s+.*\s/(bin|boot|etc|lib|lib64|usr|var|root|home|opt|sbin)\b", "delete of system dir"),
    (r"\bmkfs(\.\w+)?\b", "filesystem format"),
    (r"\bdd\b.*\bof=/dev/(sd|nvme|vd|hd|mmcblk)", "raw disk write"),
    (r"\b(shutdown|reboot|halt|poweroff)\b", "power control"),
    (r"\binit\s+[06]\b", "power control"),
    (r"\bchmod\s+(-[a-zA-Z]*\s+)*[0-7]*\s+/(\s|$)", "chmod of /"),
    (r"\bchown\s+-R\b.*\s/(\s|$)", "chown of /"),
    (r">\s*/(etc|boot|bin|sbin|usr|lib)/", "write into system dir"),
    (r"\b(userdel|passwd|visudo)\b", "account changes"),
    (r"\bsystemctl\s+(stop|disable|mask)\b", "service control"),
    (r":\(\)\s*\{\s*:\|:&\s*\};:", "fork bomb"),
    (r"\bkill(all)?\s+(-\d+\s+)?-1\b", "kill all processes"),
    (r"\biptables\s+-F\b", "firewall flush"),
]
_DENY = [(re.compile(p), why) for p, why in DENYLIST]


def check_command(cmd: str) -> str | None:
    """Return a reason string if the command is blocked, else None."""
    for rx, why in _DENY:
        if rx.search(cmd):
            return why
    return None


@dataclass
class ExecResult:
    exit_code: int | None
    output: str          # possibly truncated
    full_path: Path | None  # where the untruncated output was saved, if truncated
    timed_out: bool = False
    blocked: str | None = None
    interrupted: bool = False

    def render(self) -> str:
        if self.blocked:
            return f"[blocked by safety guard: {self.blocked}]"
        if self.interrupted:
            flags = " INTERRUPTED (run paused — rerun after resume)"
        elif self.timed_out:
            flags = " TIMEOUT"
        else:
            flags = ""
        head = f"[exit={self.exit_code}{flags}]"
        tail = f"\n[truncated; full output saved to {self.full_path}]" if self.full_path else ""
        return f"{head}\n{self.output}{tail}"


def truncate(text: str, limit: int) -> tuple[str, bool]:
    if len(text) <= limit:
        return text, False
    half = limit // 2
    omitted = len(text) - 2 * half
    return f"{text[:half]}\n... [{omitted} chars omitted] ...\n{text[-half:]}", True


class Runner:
    def __init__(self, workdir: Path, output_limit: int = 3000, default_timeout: int = 120,
                 max_timeout: int = 600, run_as_user: str = ""):
        self.workdir = workdir.resolve()
        self.output_limit = output_limit
        self.default_timeout = default_timeout
        self.max_timeout = max_timeout
        self.run_as_user = run_as_user
        self.out_dir = self.workdir / "out"
        (self.workdir / "tmp").mkdir(parents=True, exist_ok=True)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self._n = 0
        self._active: set = set()          # live processes, for interrupt()
        self._interrupted_pids: set[int] = set()

    def interrupt(self) -> int:
        """Kill any command currently running in this runner (used by dashboard pause).
        Returns how many processes were signalled."""
        procs = list(self._active)
        for proc in procs:
            self._interrupted_pids.add(proc.pid)
            self._kill(proc)
        return len(procs)

    def _env(self) -> dict:
        env = dict(os.environ)
        for k in list(env):
            if k.endswith("_API_KEY") or k.startswith("CTFD_") or k == "DEEPSEEK_API_KEY":
                env.pop(k)  # never leak our secrets into agent commands
        env.update(HOME=str(self.workdir), TMPDIR=str(self.workdir / "tmp"),
                   PWNLIB_NOTERM="1", TERM="dumb", PYTHONUNBUFFERED="1")
        return env

    async def run(self, cmd: str, timeout: int | None = None) -> ExecResult:
        if reason := check_command(cmd):
            return ExecResult(None, "", None, blocked=reason)
        timeout = max(1, min(timeout or self.default_timeout, self.max_timeout))
        argv_cmd = cmd
        if self.run_as_user:
            argv_cmd = f"sudo -n -u {shlex.quote(self.run_as_user)} bash -c {shlex.quote(cmd)}"
        proc = await asyncio.create_subprocess_exec(
            "bash", "-c", argv_cmd, cwd=self.workdir, env=self._env(),
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT, start_new_session=True,
        )
        self._active.add(proc)
        timed_out = False
        try:
            raw, _ = await asyncio.wait_for(proc.communicate(), timeout)
        except asyncio.TimeoutError:
            timed_out = True
            self._kill(proc)
            raw = b""
            try:
                raw = await asyncio.wait_for(proc.stdout.read(), 2)
            except Exception:
                pass
            await proc.wait()
        except asyncio.CancelledError:
            self._kill(proc)
            raise
        finally:
            self._active.discard(proc)
            self._kill(proc)  # reap leftover background children of this group
        interrupted = proc.pid in self._interrupted_pids
        self._interrupted_pids.discard(proc.pid)
        text = raw.decode("utf-8", errors="replace")
        return self._finish(proc.returncode, text, timed_out and not interrupted, interrupted)

    def _finish(self, code, text: str, timed_out: bool, interrupted: bool = False) -> ExecResult:
        short, cut = truncate(text, self.output_limit)
        path = None
        if cut:
            self._n += 1
            path = self.out_dir / f"{self._n}.txt"
            path.write_text(text)
        return ExecResult(code, short, path, timed_out=timed_out, interrupted=interrupted)

    @staticmethod
    def _kill(proc) -> None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
