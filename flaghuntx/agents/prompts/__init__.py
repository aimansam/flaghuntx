"""Load and assemble prompt text. The assembled system prompt is held constant per
(category) so the DeepSeek prefix cache applies across turns and across agents."""
from __future__ import annotations

import functools
from pathlib import Path

from ...challenges.model import Challenge
from ...runtime.environment import installed_summary

_DIR = Path(__file__).parent
CATEGORIES = ["web", "crypto", "pwn", "rev", "forensics", "misc", "osint"]


@functools.lru_cache(maxsize=None)
def _text(name: str) -> str:
    return (_DIR / f"{name}.md").read_text().strip()


def normalize_category(raw: str) -> str:
    r = (raw or "").lower()
    alias = {
        "reversing": "rev", "reverse": "rev", "re": "rev",
        "pwnable": "pwn", "binary": "pwn", "binexp": "pwn",
        "cryptography": "crypto", "forensic": "forensics", "stego": "forensics",
        "steganography": "forensics", "network": "forensics", "miscellaneous": "misc",
    }
    r = alias.get(r, r)
    return r if r in CATEGORIES else "misc"


@functools.lru_cache(maxsize=None)
def system_prompt(category: str) -> str:
    """Static per category -> cacheable. Challenge-specific text goes in the first user turn."""
    category = normalize_category(category)
    return "\n\n".join([_text("base"), _text(category), installed_summary()])


def challenge_user_prompt(ch: Challenge, angle: str = "") -> str:
    parts = ["Here is your challenge.\n", ch.brief()]
    if angle:
        parts.append(f"\nYour angle on this challenge: {angle}")
    parts.append("\nBegin with recon, then state your ranked hypotheses.")
    return "\n".join(parts)
