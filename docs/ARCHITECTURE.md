# Architecture

```
CLI (flaghuntx solve) ─┐
                       ├─► run.solve_path ─► Orchestrator
Dashboard (serve) ─────┘                        │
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
|---|---|
| `config.py` | Settings from `.env` + `config.toml` (pydantic-settings). |
| `llm.py` | DeepSeek client (OpenAI-compatible). Retries, thinking toggle, usage → cost. |
| `cost.py` | `Usage`, peak/off-peak pricing, `Ledger` with parent chaining and `BudgetExceeded`. |
| `runner.py` | Runs commands on the host: own process group, timeout+kill, output truncation + spill, denylist. |
| `tools.py` | Tool JSON schemas (constant) and dispatch. |
| `environment.py` | Detects installed CLI tools / Python libs for `doctor` and the system prompt. |
| `prompts/` | `base.md` + per-category specialist prompts; `__init__.py` assembles a cacheable system prompt. |
| `agent.py` | The ReAct loop, passive flag detection, history compaction. |
| `triage.py` | Deterministic recon + one classification call → category, hypotheses, angles. |
| `orchestrator.py` | `ChallengeSolver` (team + escalation + cancel-on-flag) and `Orchestrator` (run scheduler). |
| `blackboard.py` | Shared `notes.md` for a challenge's agents. |
| `flags.py` | Flag regex detection/validation, format override. |
| `challenge.py` | Challenge model, discovery, staging files into agent workdirs. |
| `ctfd.py` | CTFd API client (list, download, submit). |
| `run.py` | Wires a run; `SubmitManager` (validation + attempt cap). |
| `store.py` | SQLite persistence of runs, results, events. |
| `events.py` | In-process pub/sub `EventBus`. |
| `web/app.py` + `web/static/` | FastAPI dashboard (primary interface): status, doctor, challenges, runs, solve/stop, WebSocket event stream. |
| `cli.py` | Launches the dashboard by default; `solve`/`doctor`/`serve` remain as a fallback. |
| `scripts/ctfd_fetch.py` + `scripts/fetch_cron.sh` | Standalone CTFd fetch, run by cron every minute (not AI/UI driven). |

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
