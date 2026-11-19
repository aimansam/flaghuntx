# Cost model and tuning

FlagHuntX is designed around the DeepSeek pricing model, where **cached input tokens cost
a tiny fraction of fresh input tokens** and output tokens are the most expensive.

## Pricing (verify before trusting)

Prices live in `config.toml` under `[prices."<model>"]` as USD per 1M tokens (off-peak):

```toml
[prices."deepseek-v4-pro"]
hit = 0.022    # input served from cache
miss = 0.66    # input not in cache
out = 1.98     # output
```

- **Peak hours cost 2×.** DeepSeek peak is Mon–Fri 01:00–04:00 and 06:00–10:00 UTC;
  `cost.is_peak()` applies the multiplier automatically.
- Figures change. Always check the
  [official pricing page](https://api-docs.deepseek.com/quick_start/pricing) and update the
  config. The numbers shipped here are a starting point gathered in late 2026.

## Where the savings come from

1. **Prefix caching.** The system prompt (per category) and tool schemas are byte-stable,
   and history only ever grows at the end. After the first turn, the whole prefix is a cache
   hit at ~1% of the miss price. Teammates on the same challenge share that prefix too.
   `tests/test_core.py::test_system_prompt_is_stable` guards the stability the cache needs.

2. **Deterministic recon.** `triage.py` runs `file`/`strings`/`ls` locally and makes exactly
   one short classification call — no agent loop is spent discovering the category.

3. **Escalate, don't pre-provision.** One agent starts. More are added only after
   `team.escalate_after_steps` / `team.escalate_after_usd`, up to `team.max_agents`.

4. **Thinking only where it pays.** `solver` runs with thinking off (cheaper, no reasoning
   tokens). The agent turns thinking on every `team.replan_every` steps for a re-plan, and
   the `planner` role is thinking-on by design. Note: with tools, DeepSeek requires prior
   `reasoning_content` to be sent back, so thinking turns do add to later input size — use
   them sparingly.

5. **Output truncation.** `exec.output_limit` (default 3 KB) caps what returns to the model;
   the full output spills to `out/<n>.txt` for the agent to `grep`.

6. **History compaction.** At `compact_at_tokens`, the middle of the transcript is replaced
   by a short summary (via the cheap `compact` role), keeping the cached prefix intact.

7. **Hard budgets.** `budget.per_challenge` and `budget.per_run` are enforced by `Ledger`;
   exceeding either raises `BudgetExceeded` and the challenge/run stops gracefully.

8. **Cancel-on-flag.** The first accepted flag cancels the rest of the team immediately.

## Tuning knobs (`config.toml`)

| Key | Lower cost | Higher solve rate |
|---|---|---|
| `models.solver.model` | `deepseek-flash` | `deepseek-v4-pro` |
| `models.solver.thinking` | `false` | `true` |
| `team.max_agents` | `1` | `3`+ |
| `team.escalate_after_usd` | higher | lower |
| `team.max_steps` | lower | higher |
| `exec.output_limit` | lower | higher |
| `compact_at_tokens` | lower | higher |
| `budget.per_challenge` | lower | higher |

## Watching spend

- The CLI prints per-challenge `$` and a final total + cache ratio.
- The dashboard shows live spend and cache ratio.
- `runs/<id>/summary.json` has per-challenge `usage` (`hit`/`miss`/`out`/`usd`/`cache_ratio`).
- A healthy run shows a **cache ratio well above 50%** once challenges get past their first
  couple of turns. A low ratio means something is breaking prefix stability.
