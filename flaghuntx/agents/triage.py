"""Cheap recon (no LLM) + one classification call to pick a specialist category."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from ..challenges.model import Challenge
from ..config import Settings
from ..llm.cost import Ledger
from ..llm import LLM
from .prompts import CATEGORIES, normalize_category
from ..runtime.runner import Runner

log = logging.getLogger(__name__)

RECON_CMDS = [
    "ls -la chal/ 2>/dev/null",
    "file chal/* 2>/dev/null | head -40",
    "for f in chal/*; do [ -f \"$f\" ] && echo \"== $f ==\" && strings -n 6 \"$f\" 2>/dev/null | head -25; done 2>/dev/null | head -200",
]


async def recon(runner: Runner) -> str:
    chunks = []
    for cmd in RECON_CMDS:
        res = await runner.run(cmd, timeout=30)
        chunks.append(f"$ {cmd}\n{res.output}")
    return "\n\n".join(chunks)[:6000]


async def classify(ch: Challenge, runner: Runner, llm: LLM, settings: Settings, ledger: Ledger) -> dict:
    """Return {category, hypotheses, angles}. Falls back to the organiser category on error."""
    fallback = normalize_category(ch.category) if ch.category else "misc"
    recon_text = await recon(runner)
    sys = ("You triage CTF challenges. Given the brief and recon output, respond with STRICT JSON: "
           '{"category": one of ' + str(CATEGORIES) + ', '
           '"hypotheses": [up to 3 short strings], '
           '"angles": [up to 3 short distinct approaches for parallel solvers]}. No prose.')
    user = f"BRIEF:\n{ch.brief()}\n\nRECON:\n{recon_text}"
    try:
        reply = await llm.chat(settings.models.triage,
                               [{"role": "system", "content": sys}, {"role": "user", "content": user}],
                               ledger, max_tokens=500, thinking=False)
        content = reply.message.get("content") or "{}"
        data = json.loads(_extract_json(content))
        cat = normalize_category(data.get("category") or fallback)
        return {"category": cat,
                "hypotheses": [str(h) for h in data.get("hypotheses", [])][:3],
                "angles": [str(a) for a in data.get("angles", [])][:3],
                "recon": recon_text}
    except Exception as e:  # noqa: BLE001
        log.warning("triage classify failed (%s); using category=%s", e, fallback)
        return {"category": fallback, "hypotheses": [], "angles": [], "recon": recon_text}


def _extract_json(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("```", 2)[1].lstrip("json").strip()
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if start >= 0 and end > start else "{}"
