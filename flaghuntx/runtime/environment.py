"""Detect which CTF tools are installed, so the system prompt can tell agents the truth
and `flaghuntx doctor` can advise. Cached once per process (part of the cache prefix)."""
from __future__ import annotations

import functools
import shutil

# Python + basic tools only. No automated scanners/fuzzers/crackers
# (nmap/sqlmap/ffuf/john/hashcat) by design — agents probe manually with curl/requests/Python.
CLI_TOOLS = {
    "file": "", "strings": "binutils", "xxd": "xxd", "binwalk": "binwalk",
    "exiftool": "libimage-exiftool-perl", "foremost": "foremost", "checksec": "checksec",
    "gdb": "gdb", "objdump": "binutils", "nm": "binutils", "readelf": "binutils", "ltrace": "ltrace",
    "tshark": "tshark", "tcpdump": "tcpdump", "steghide": "steghide", "zsteg": "zsteg (gem)",
    "nc": "netcat", "curl": "curl", "wget": "wget", "openssl": "openssl", "sage": "sagemath",
    "volatility3": "volatility3", "vol": "volatility3",
}
PY_MODULES = {
    "pwn": "pwntools", "Crypto": "pycryptodome", "z3": "z3-solver",
    "sympy": "sympy", "gmpy2": "gmpy2", "requests": "requests", "PIL": "pillow",
    "capstone": "capstone", "elftools": "pyelftools",
}


@functools.lru_cache(maxsize=1)
def detect() -> dict:
    cli = {name: bool(shutil.which(name)) for name in CLI_TOOLS}
    py = {}
    import importlib.util
    for mod in PY_MODULES:
        py[mod] = importlib.util.find_spec(mod) is not None
    return {"cli": cli, "py": py}


def installed_summary() -> str:
    env = detect()
    cli = sorted(n for n, ok in env["cli"].items() if ok)
    py = sorted(PY_MODULES[m] for m, ok in env["py"].items() if ok)
    return (f"Installed CLI tools: {', '.join(cli) or 'none'}.\n"
            f"Installed Python libs: {', '.join(py) or 'none'}.\n"
            "If a tool you want is missing, use an alternative rather than trying to install it system-wide.")


def missing_report() -> list[tuple[str, str]]:
    env = detect()
    out = [(n, CLI_TOOLS[n]) for n, ok in env["cli"].items() if not ok and CLI_TOOLS[n]]
    out += [(m, PY_MODULES[m]) for m, ok in env["py"].items() if not ok]
    return out
