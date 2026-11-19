# Security & execution model

**Read this before running FlagHuntX.**

## What it does

FlagHuntX gives an LLM the ability to run `bash` and `python` **directly on the host
machine**, in a per-agent working directory. There is no container or VM isolation (this
was a deliberate choice for simplicity and tool availability). Treat the agents as code
that runs with your user's privileges.

### Run it where that is acceptable

- **Docker Compose (recommended).** `docker compose up -d --build` runs the dashboard and
  agents inside a container, so "the host" the agents act on is the disposable container,
  not your machine. This is the simplest way to get isolation without per-challenge
  sandboxing. The container still has outbound network and runs as root *inside itself* —
  treat it as throwaway and don't mount sensitive host paths into it.
- A disposable VM, a dedicated CTF box, or a throwaway cloud instance.
- A low-privilege user account, optionally via `exec.run_as_user` (commands then run as
  `sudo -u <user>`), ideally with `sudo` limited to that.
- Not on a machine holding anything you can't afford an LLM to read, change, or delete.

## Guardrails (defence in depth, not a sandbox)

- **Per-agent workdir.** `cwd`, `HOME` and `TMPDIR` are set inside `runs/<id>/<chal>/agentN/`.
  `write_file` refuses paths outside the workdir. Agents are told to stay there.
- **Process groups + timeouts.** Each command runs in its own session; on timeout or cancel
  the whole group is `SIGKILL`ed, so background servers/children don't leak.
- **Denylist.** `runner.check_command` blocks obviously destructive patterns (`rm -rf /`,
  `mkfs`, raw disk `dd`, `shutdown`/`reboot`, `chmod/chown` of `/`, writes into system dirs,
  fork bombs, `kill -1`, firewall flush). This stops accidents, **not** a determined model
  or adversarial challenge input. It is a safety net, not a boundary.
- **Secret scrubbing.** `DEEPSEEK_API_KEY`, `CTFD_*` and any `*_API_KEY` are removed from the
  environment handed to agent commands, so a challenge can't exfiltrate them via `env`.
- **Scope prompts.** Specialist prompts instruct agents to interact only with the challenge
  files and the given endpoint, never the scoreboard or other hosts, and to keep brute force
  bounded.

## Network

Agents can reach the network (needed for remote challenge services and OSINT). If you want to
restrict this, run inside a network namespace / firewall that allows only the challenge
endpoints. FlagHuntX does not firewall for you.

### Web research tools (`web_search` / `web_fetch`)

Agents can look up CVEs/advisories on the public web. These are **read-only reference**
lookups, not another way to attack:

- `web_fetch` allows only `http`/`https` and refuses non-public hosts — loopback, private,
  link-local (incl. the `169.254.169.254` cloud-metadata range), reserved and multicast — so
  it can't be turned into an SSRF primitive against internal infrastructure.
- Only the query or URL is sent, with a generic User-Agent; no user or project data leaves the
  machine.
- The scope prompt forbids sending exploits/credentials to any host discovered this way;
  exploitation still targets the challenge endpoint only.
- Turn the capability off entirely with `web_research = false` in `config.toml` (then both
  tools return a "disabled" message). It still reaches third-party sites when on, so disable it
  if that is not acceptable in your environment.

## CTFd submission

Auto-submit is **off** unless you pass `--submit`. Even then, only format-valid flags are
submitted and there is a **3-wrong-answer cap per challenge** to avoid lockouts or point
penalties. The CTFd token is only used for the host you configure.

## Responsible use

Only run FlagHuntX against challenges and infrastructure you are authorised to test
(your own, a CTF you've entered, or a lab you own). You are responsible for what the agents
do under your account.
