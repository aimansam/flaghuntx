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
- **Live web dashboard** (React) showing agent activity, spend, cache ratio and flags.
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

## Quick start

One command sets everything up — Docker if it's available, otherwise a local `.venv`:

```bash
./install.sh            # zero-config; then edit .env to add DEEPSEEK_API_KEY
# ...
./clean.sh              # remove everything it generated (keeps .env/config/challenges)
```

`./install.sh --docker` or `--local` forces a mode; `./clean.sh --challenges` also drops
fetched challenges. The rest of this section explains the two modes.

## Docker (recommended)

Agents run their commands *inside* the container, so nothing executes on your host. The
image ships a focused toolchain — the Python stack (pwntools, pycryptodome, z3, sympy, gmpy2,
requests) plus basic tools (file, strings, binwalk, xxd, exiftool, foremost, steghide, gdb,
objdump, tshark, tcpdump, nc, curl, openssl). By design there are **no automated scanners,
fuzzers or crackers** (no nmap/sqlmap/ffuf/john) — agents hunt flags by reasoning and small,
targeted scripts.

```bash
cp .env.example .env     # set DEEPSEEK_API_KEY (and CTFD_URL / CTFD_TOKEN to fetch)
docker compose up -d --build
# open http://localhost:8000
```

Two services come up: `flaghuntx` (the dashboard) and `fetcher` (pulls new CTFd challenges
every minute). They share `./challenges` and `./runs`, so fetched challenges appear in the
dashboard and runs persist. First build takes a few minutes.

## Install (without Docker)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e .
# CTF tooling the agents will use (install what you need):
pip install pwntools pycryptodome z3-solver sympy gmpy2 requests pillow volatility3 capstone pyelftools
flaghuntx doctor         # see what's installed, get install hints
```

Create your config and secrets:

```bash
cp .env.example .env            # add DEEPSEEK_API_KEY (and CTFD_* if using CTFd)
cp config.example.toml config.toml
```

## Usage — everything runs from the web dashboard

There is no CLI workflow. The one command just launches the dashboard (Docker does this for
you):

```bash
flaghuntx          # or: python -m flaghuntx   → http://localhost:8000
```

From the browser you can:

- **Solve** — start a run over a folder with all options (budget, per-challenge cap,
  parallelism, max agents, CTFd submit) and watch agents, spend and flags live.
- **Control agents live** — while a run is active, each challenge shows its agents. You can:
  - **⏸ Pause / Resume** the whole run (agents stop before their next model call — no spend
    while paused),
  - **+ agent** to reinforce a challenge on demand,
  - **stop** a single agent or **stop challenge** to cancel all of its agents,
  - send a **hint** to a challenge's team (posted to their shared notes, which agents read).
- **Challenges** — browse what's on disk (auto-refreshes), see which are solved, and
  solve the selected path.
- **Runs** — review past runs and their flags/cost from the SQLite history.
- **Tools** — see which CTF tools are installed, with install hints.

Each run writes `runs/<timestamp>/summary.json` plus per-agent working directories and
shared `notes.md` files you can inspect afterwards.

### Fetching from CTFd (cron, not the UI)

Fetching is a plain script on a cron timer — no AI, no button. It downloads newly
released challenges into `challenges/` every minute so the dashboard always shows the
latest. Install the job once:

```bash
cp .env.example .env     # set CTFD_URL and CTFD_TOKEN
scripts/install_cron.sh  # adds: * * * * * .../scripts/fetch_cron.sh
```

`fetch_cron.sh` locks against overlapping runs, skips files already downloaded, and logs
to `runs/fetch.log`. You can still run it by hand: `python scripts/ctfd_fetch.py`.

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
- [docs/SKILLS.md](docs/SKILLS.md) — what each category specialist can do
- [docs/COST.md](docs/COST.md) — cost model and tuning
- [docs/SECURITY.md](docs/SECURITY.md) — execution model and scope rules

## Development

```bash
pip install -e '.[dev]'
pytest
```

The dashboard is a single React app in [`flaghuntx/web/static/index.html`](flaghuntx/web/static/index.html).
There is **no build step** — React, ReactDOM and Babel are vendored in
`flaghuntx/web/static/vendor/` and the JSX is transpiled in the browser, so the UI works
offline inside the container. Edit the file and reload.

## License

MIT — see [LICENSE](LICENSE).
