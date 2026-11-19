"""Flag detection. A challenge may override the global regex via flag_format."""
from __future__ import annotations

import re

PLACEHOLDERS = {"flag{...}", "flag{example}", "flag{fake_flag}", "flag{test}", "ctf{...}"}


def format_to_regex(flag_format: str) -> str | None:
    """Turn a hint like 'picoCTF{...}' into a regex; None if it isn't prefix{...} shaped."""
    m = re.match(r"^\s*([A-Za-z0-9_\-]+)\{", flag_format or "")
    if not m:
        return None
    return re.escape(m.group(1)) + r"\{[^}\s]{1,300}\}"


class FlagDetector:
    def __init__(self, default_regex: str, flag_format: str = ""):
        specific = format_to_regex(flag_format)
        self.regex = re.compile(specific or default_regex)
        self.specific = specific is not None

    def find(self, text: str) -> list[str]:
        seen: list[str] = []
        for m in self.regex.finditer(text or ""):
            f = m.group(0)
            if f.lower() in PLACEHOLDERS or "..." in f:
                continue
            if f not in seen:
                seen.append(f)
        return seen

    def valid(self, flag: str) -> bool:
        return bool(self.regex.fullmatch(flag.strip())) and flag.strip().lower() not in PLACEHOLDERS
