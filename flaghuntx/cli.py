"""FlagHuntX command line."""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Optional

import typer

from .config import load_settings
from .environment import detect, missing_report

app = typer.Typer(add_completion=False, invoke_without_command=True,
                  help="Cost-efficient multi-agent CTF solver (DeepSeek). Run with no command to open the dashboard.")


@app.callback()
def _default(ctx: typer.Context):
    """With no subcommand, launch the web dashboard (the primary interface)."""
    if ctx.invoked_subcommand is None:
        _serve_impl()


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(level=logging.DEBUG if verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")


async def _console(bus):
    """Pretty live log to stdout."""
    q = bus.subscribe()
    icons = {"challenge_start": "▶", "triaged": "🔎", "escalate": "➕", "agent_start": "·",
             "tool_call": "⚙", "flag_accepted": "🚩", "challenge_done": "■", "skip": "⏭",
             "submit_result": "📤"}
    try:
        while True:
            ev = await q.get()
            k = ev["kind"]
            if k == "challenge_start":
                typer.echo(f"\n▶ {ev['challenge']}")
            elif k == "triaged":
                typer.echo(f"  🔎 category={ev['category']}  {', '.join(ev.get('hypotheses', []))[:80]}")
            elif k == "escalate":
                typer.echo(f"  ➕ escalating to {ev['agents']} agents")
            elif k == "tool_call":
                typer.echo(f"    ⚙ {ev['agent']} {ev['tool']} {ev.get('args','')[:70]}")
            elif k == "flag_accepted":
                typer.secho(f"  🚩 {ev['challenge']}: {ev['flag']}", fg="green", bold=True)
            elif k == "submit_result":
                typer.echo(f"  📤 {ev['challenge']}: {ev['status']}")
            elif k == "challenge_done":
                color = "green" if ev["status"] == "solved" else "yellow"
                typer.secho(f"  ■ {ev['challenge']}: {ev['status']} (${ev.get('usd',0):.3f})", fg=color)
            elif k == "skip":
                typer.echo(f"  ⏭ {ev['challenge']}: {ev['reason']}")
    except asyncio.CancelledError:
        raise


@app.command()
def solve(
    path: Path = typer.Argument(..., help="Challenge dir, or a folder of challenges"),
    config: Path = typer.Option("config.toml", help="config file"),
    parallel: Optional[int] = typer.Option(None, help="challenges solved at once"),
    max_agents: Optional[int] = typer.Option(None, help="max agents per challenge"),
    budget: Optional[float] = typer.Option(None, help="USD cap for the whole run"),
    per_challenge: Optional[float] = typer.Option(None, help="USD cap per challenge"),
    submit: bool = typer.Option(False, help="submit accepted flags to CTFd"),
    verbose: bool = typer.Option(False, "-v", "--verbose"),
):
    """Solve a challenge or a folder of challenges."""
    _setup_logging(verbose)
    settings = load_settings(config)
    if not settings.deepseek_api_key:
        raise typer.BadParameter("DEEPSEEK_API_KEY not set (put it in .env)")
    if parallel:
        settings.concurrency.challenges = parallel
    if max_agents:
        settings.team.max_agents = max_agents
    if budget:
        settings.budget.per_run = budget
    if per_challenge:
        settings.budget.per_challenge = per_challenge

    from .run import solve_path
    summary = asyncio.run(solve_path(path, settings, submit=submit, console=_console))
    typer.echo("\n" + "=" * 60)
    typer.secho(f"Solved {summary['solved']}/{summary['total']}   "
                f"${summary['usd']:.3f}   cache {summary['cache_ratio']*100:.0f}%", bold=True)
    for name, flag in summary["flags"].items():
        typer.secho(f"  🚩 {name}: {flag}", fg="green")
    typer.echo(f"Details: {summary['run_dir']}/summary.json")


@app.command()
def doctor():
    """Report which CTF tools are installed and suggest what to install."""
    env = detect()
    typer.secho("CLI tools:", bold=True)
    for name, ok in sorted(env["cli"].items()):
        typer.secho(f"  {'✓' if ok else '✗'} {name}", fg="green" if ok else "red")
    typer.secho("Python libs:", bold=True)
    for name, ok in sorted(env["py"].items()):
        typer.secho(f"  {'✓' if ok else '✗'} {name}", fg="green" if ok else "red")
    missing = missing_report()
    if missing:
        typer.secho("\nMissing (install hints):", bold=True)
        apt = sorted({pkg for _, pkg in missing if pkg and "(" not in pkg and pkg.islower()})
        typer.echo("  apt:  sudo apt install " + " ".join(p for p in apt if p not in
                   {"pwntools", "pycryptodome", "z3-solver", "sympy", "gmpy2", "requests", "pillow", "volatility3"}))
        typer.echo("  pip:  pip install pwntools pycryptodome z3-solver sympy gmpy2 requests pillow volatility3")


def _serve_impl(config: Path = Path("config.toml"), host: str = "127.0.0.1", port: int = 8000):
    import uvicorn
    from .web.app import create_app
    settings = load_settings(config)
    typer.secho(f"FlagHuntX dashboard → http://{host}:{port}", fg="green", bold=True)
    uvicorn.run(create_app(settings), host=host, port=port)


@app.command()
def serve(
    config: Path = typer.Option("config.toml"),
    host: str = typer.Option("127.0.0.1"),
    port: int = typer.Option(8000),
):
    """Start the web dashboard."""
    _serve_impl(config, host, port)


if __name__ == "__main__":
    app()
