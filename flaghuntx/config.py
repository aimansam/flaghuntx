"""Settings: .env for secrets, config.toml for everything else."""
from __future__ import annotations

import tomllib
from pathlib import Path

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class RoleModel(BaseModel):
    model: str = "deepseek-v4-pro"
    thinking: bool = False


class Price(BaseModel):
    hit: float   # USD / 1M cached input tokens (off-peak)
    miss: float  # USD / 1M uncached input tokens (off-peak)
    out: float   # USD / 1M output tokens (off-peak)


class Models(BaseModel):
    triage: RoleModel = RoleModel()
    solver: RoleModel = RoleModel()
    planner: RoleModel = RoleModel(thinking=True)
    compact: RoleModel = RoleModel()


class Budget(BaseModel):
    per_challenge: float = 0.50
    per_run: float = 5.00


class Team(BaseModel):
    max_agents: int = 3
    escalate_after_steps: int = 15
    escalate_after_usd: float = 0.05
    max_steps: int = 60
    replan_every: int = 20


class Exec(BaseModel):
    default_timeout: int = 120
    max_timeout: int = 600
    output_limit: int = 3000
    run_as_user: str = ""


class Concurrency(BaseModel):
    challenges: int = 4
    llm_calls: int = 16


DEFAULT_PRICES = {
    "deepseek-v4-pro": Price(hit=0.022, miss=0.66, out=1.98),
    "deepseek-flash": Price(hit=0.003, miss=0.15, out=0.6),
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    deepseek_api_key: str = ""
    ctfd_url: str = ""
    ctfd_token: str = ""

    base_url: str = "https://api.deepseek.com"
    web_research: bool = True   # allow agents read-only web_search/web_fetch (CVE/advisory lookup)
    flag_regex: str = r"[A-Za-z0-9_]{2,20}\{[^}\s]{3,200}\}"
    context_tokens: int = 1_000_000
    compact_at_tokens: int = 120_000  # compact well before the window: long context costs money
    models: Models = Models()
    prices: dict[str, Price] = Field(default_factory=lambda: dict(DEFAULT_PRICES))
    budget: Budget = Budget()
    team: Team = Team()
    exec: Exec = Exec()
    concurrency: Concurrency = Concurrency()
    runs_dir: Path = Path("runs")
    db_path: Path = Path("flaghuntx.db")


def load_settings(path: str | Path = "config.toml", **overrides) -> Settings:
    data: dict = {}
    p = Path(path)
    if p.exists():
        data = tomllib.loads(p.read_text())
        prices = {**{k: v.model_dump() for k, v in DEFAULT_PRICES.items()}, **data.get("prices", {})}
        data["prices"] = prices
    data.update({k: v for k, v in overrides.items() if v is not None})
    return Settings(**data)
