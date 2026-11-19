"""Execution environment: host command runner, tool detection, web research."""
from .environment import CLI_TOOLS, PY_MODULES, detect, installed_summary, missing_report
from .research import web_fetch, web_search
from .runner import ExecResult, Runner, check_command, truncate

__all__ = ["Runner", "ExecResult", "check_command", "truncate",
           "detect", "installed_summary", "missing_report", "CLI_TOOLS", "PY_MODULES",
           "web_search", "web_fetch"]
