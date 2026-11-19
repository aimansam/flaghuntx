"""Token accounting and budgets. Prices are USD per 1M tokens; peak hours cost 2x."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from ..config import Price


def is_peak(now: datetime | None = None) -> bool:
    """DeepSeek peak: Mon-Fri 01:00-04:00 and 06:00-10:00 UTC."""
    now = now or datetime.now(timezone.utc)
    if now.weekday() >= 5:
        return False
    return 1 <= now.hour < 4 or 6 <= now.hour < 10


@dataclass
class Usage:
    hit: int = 0
    miss: int = 0
    out: int = 0
    usd: float = 0.0
    calls: int = 0

    def add(self, other: "Usage") -> None:
        self.hit += other.hit
        self.miss += other.miss
        self.out += other.out
        self.usd += other.usd
        self.calls += other.calls

    @property
    def cache_ratio(self) -> float:
        total = self.hit + self.miss
        return self.hit / total if total else 0.0

    def as_dict(self) -> dict:
        return {"hit": self.hit, "miss": self.miss, "out": self.out,
                "usd": round(self.usd, 5), "calls": self.calls,
                "cache_ratio": round(self.cache_ratio, 3)}


def usage_from_response(usage, price: Price, peak: bool | None = None) -> Usage:
    """Build Usage from an OpenAI-style usage object with DeepSeek cache fields."""
    get = (lambda k: usage.get(k, 0)) if isinstance(usage, dict) else (lambda k: getattr(usage, k, 0) or 0)
    prompt = get("prompt_tokens")
    hit = get("prompt_cache_hit_tokens")
    miss = get("prompt_cache_miss_tokens") or max(prompt - hit, 0)
    out = get("completion_tokens")
    mult = 2.0 if (is_peak() if peak is None else peak) else 1.0
    usd = mult * (hit * price.hit + miss * price.miss + out * price.out) / 1_000_000
    return Usage(hit=hit, miss=miss, out=out, usd=usd, calls=1)


class BudgetExceeded(Exception):
    pass


@dataclass
class Ledger:
    """Tracks spend for one scope (a challenge or the whole run), with an optional parent."""
    limit: float
    parent: "Ledger | None" = None
    usage: Usage = field(default_factory=Usage)

    def charge(self, u: Usage) -> None:
        self.usage.add(u)
        if self.parent:
            self.parent.charge(u)

    @property
    def remaining(self) -> float:
        own = self.limit - self.usage.usd
        return min(own, self.parent.remaining) if self.parent else own

    def check(self) -> None:
        if self.remaining <= 0:
            raise BudgetExceeded(f"budget exhausted (${self.usage.usd:.4f} of ${self.limit:.2f})")
