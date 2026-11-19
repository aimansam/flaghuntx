# FlagHuntX

A cost-efficient, multi-agent CTF solver powered by the [DeepSeek API](https://api-docs.deepseek.com/).

FlagHuntX triages a challenge, picks a specialist, and runs one or more autonomous
agents that use real tools (`bash`, `python`, pwntools, z3, …) on your machine to recover
the flag. It is built to spend as little as possible: it reuses DeepSeek's prefix cache,
starts small and only escalates when needed, and enforces hard budgets.

> **Authorised use only.** FlagHuntX is for CTF competitions and security challenges you
> are permitted to solve. Agents are instructed to touch only the challenge files and the
> endpoints you give them. See [docs/SECURITY.md](docs/SECURITY.md).

## Features

- **Multi-agent teams** with step-by-step escalation — 1 agent first, more only if it stalls.
- **Specialist prompts** for web, crypto, pwn, rev, forensics, misc, osint.
- **Cost controls**: prefix-cache-friendly prompts, tiered thinking, output truncation,
  history compaction, and per-challenge / per-run budget caps.
- **Inputs**: a local folder, a single challenge, or CTFd (via `scripts/ctfd_fetch.py`).
- **Live web dashboard** showing agent activity, spend, cache ratio and flags.
- **Optional auto-submit** to CTFd, with a wrong-answer cap.

## How it saves money

See [docs/COST.md](docs/COST.md) for the full breakdown. In short:

| Technique | Effect |
|---|---|
| Stable system + tool prefix | DeepSeek cache hits (~1% of input price) on every turn after the first |
| Deterministic recon before any LLM call | Triage spends almost nothing |
| Start with 1 agent, escalate on stall | Easy challenges never pay for a team |
| Thinking mode only for planning / re-plans | Tool loops run on the cheaper non-thinking path |
| Output truncation + spill files | Long command output doesn't bloat context |
| History compaction | Bounds context growth on long challenges |
| Per-challenge & per-run budget caps | Hard spend ceiling |
| Cancel-on-flag | The whole team stops the moment a flag is accepted |

## Install

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e .
# CTF tooling the agents will use (install what you need):
pip install pwntools pycryptodome z3-solver sympy gmpy2 requests pillow volatility3
flaghuntx doctor         # see what's installed, get install hints
```

Create your config and secrets:

```bash
cp .env.example .env            # add DEEPSEEK_API_KEY (and CTFD_* if using CTFd)
cp config.example.toml config.toml
```

## Usage

```bash
# Solve a folder of challenges, 4 at a time, $2 total budget
flaghuntx solve challenges/ --parallel 4 --budget 2.00

# One challenge, verbose
flaghuntx solve challenges/web/login -v

# Fetch from CTFd, then solve and auto-submit
python scripts/ctfd_fetch.py --out challenges
flaghuntx solve challenges/ --submit

# Live dashboard
flaghuntx serve      # http://127.0.0.1:8000
```

Each run writes `runs/<timestamp>/summary.json` plus per-agent working directories and
shared `notes.md` files you can inspect afterwards.

## Challenge format

A challenge is a directory with a `challenge.json` and an optional `files/` folder:

```json
{
  "name": "baby-rsa",
  "category": "crypto",
  "points": 150,
  "description": "Small public exponent, no padding.",
  "connection": "nc chal.example.com 1337",
  "flag_format": "flag{...}",
  "ctfd_id": 42
}
```

A bare folder also works: the description is read from `description.txt`/`README.md` and
everything else is treated as a challenge file. See [`examples/`](examples/).

## Model configuration

Defaults to `deepseek-v4-pro` for every role. Each role (`triage`, `solver`, `planner`,
`compact`) can use a different model and toggle thinking in `config.toml`. Switch the
cheaper roles to `deepseek-flash` to spend less. **Prices in the config are a starting
point — verify them against the
[official pricing page](https://api-docs.deepseek.com/quick_start/pricing).**

## Docs

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — components and data flow
- [docs/COST.md](docs/COST.md) — cost model and tuning
- [docs/SECURITY.md](docs/SECURITY.md) — execution model and scope rules

## Development

```bash
pip install -e '.[dev]'
pytest
```

## License

MIT — see [LICENSE](LICENSE).
