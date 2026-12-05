# Architecture

```
Dashboard (React, web-only) ─► web.app ─► run.solve_path ─► Orchestrator
                                                                    │
                                                                    │ asyncio.Semaphore(challenges)
                                            per challenge ▼
                             ┌──────────────────────────────┐
                             │ ChallengeSolver               │
                             │  • triage (recon + 1 call)    │
                             │  • Blackboard (notes.md)      │
                             │  • FlagDetector               │
                             │  • Ledger (budget)            │
                             │  • Agent[1..N] team           │
                             └──────────────┬────────────────┘
                                            │
                                   each Agent (ReAct loop)
                                            │
                        LLM ◄──► tools ◄──► Runner (host subprocess)
                                            │
                                   EventBus ─► Store (SQLite) + WebSocket
```

## Modules

| File | Responsibility |
Top level: `config.py` (settings from `.env` + `config.toml`), `cli.py` (just launches the web
dashboard — `flaghuntx` / `python -m flaghuntx`; no CLI workflow), `run.py` (wires a run;
`SubmitManager` with flag validation + attempt cap).

Each subpackage re-exports its public names from its `__init__.py`, so callers import from the
package root (e.g. `from flaghuntx.agents import Agent, Orchestrator`).

| Subpackage | Modules | Responsibility |
|---|---|---|
| `llm/` | `client.py`, `cost.py` | DeepSeek client (retries, thinking toggle); `Usage`, peak/off-peak pricing, `Ledger` (parent chaining) + `BudgetExceeded`. |
| `agents/` | `loop.py`, `orchestrator.py`, `triage.py`, `tools.py`, `blackboard.py`, `control.py`, `prompts/` | ReAct loop (flag detection, compaction, error limit, pause gating); `ChallengeSolver` + `Orchestrator`; triage; tool schemas + dispatch; shared `notes.md`; `Controller` for live pause/stop/add-agent/hint; cacheable per-category system prompts. |
| `runtime/` | `runner.py`, `environment.py`, `research.py` | Host command runner (process group, timeout+kill, truncation + spill, denylist); CTF-tool detection; read-only `web_search`/`web_fetch` with SSRF guard. |
| `challenges/` | `model.py`, `flags.py`, `ctfd.py` | Challenge model + discovery + staging; flag regex detection/validation; CTFd API client (list/download/submit, `fetch_to_dir`). |
| `infra/` | `events.py`, `store.py` | In-process pub/sub `EventBus`; SQLite persistence of runs, results, events. |
| `web/` | `app.py`, `static/` | FastAPI backend (the only interface): status, doctor, challenges, runs, solve/stop, WebSocket stream, and live control (`/api/run`, `/api/pause`, `/api/challenge/{name}/{stop,add_agent,hint}`, `/api/challenge/{name}/agent/{agent}/stop`). The UI is a single-file **React** SPA (`static/index.html`) with React/ReactDOM/Babel vendored in `static/vendor/` — JSX is transpiled in-browser, so there is **no build step** and it works offline in the container. |

Standalone: `scripts/ctfd_fetch.py` + `scripts/fetch_cron.sh` + `scripts/fetch_loop.sh` —
CTFd fetch run by cron (or the compose `fetcher` service) every minute, not AI/UI driven.

## Key flows

**Prefix caching.** Every agent's message list is `[system, challenge+angle, …transcript]`.
`system_prompt(category)` is memoised and byte-stable, tool schemas are a module constant,
and history only grows at the end. So the second turn onward — and every teammate on the
same challenge/category — hits DeepSeek's cache. Compaction rewrites only the tail.

**Escalation.** `ChallengeSolver.solve()` spawns agent 1, then waits. If no flag after
`escalate_after_steps`/`escalate_after_usd` and budget remains, it adds another agent (up
to `max_agents`), each with a distinct `angle` drawn from triage. The first accepted flag
cancels all sibling tasks.

**Flag handling.** Agents can call `submit_flag`, but every tool output is also scanned by
`FlagDetector`. A candidate is format-validated, then passed to `submit_fn` (local accept,
or CTFd submit with a 3-wrong-answer cap). Acceptance is latched under a lock so the team
submits once.

**Budgets.** A run-level `Ledger` is the parent of each challenge `Ledger`. Every LLM
response charges both. `remaining` is the min of own and parent remaining, so a challenge
also stops when the run budget is gone.
