"""FlagHuntX launcher. There is no CLI workflow — everything is driven from the web
dashboard. This just starts the server. (`flaghuntx` or `python -m flaghuntx`.)"""
from __future__ import annotations

import argparse
from pathlib import Path

from .config import load_settings


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="flaghuntx", description="Launch the FlagHuntX web dashboard.")
    ap.add_argument("--host", default="0.0.0.0", help="bind address (default 0.0.0.0)")
    ap.add_argument("--port", type=int, default=8000, help="port (default 8000)")
    ap.add_argument("--config", default="config.toml", help="config file (default config.toml)")
    args = ap.parse_args(argv)

    import uvicorn

    from .web.app import create_app
    settings = load_settings(args.config)
    display_host = "localhost" if args.host in ("0.0.0.0", "127.0.0.1") else args.host
    print(f"FlagHuntX dashboard → http://{display_host}:{args.port}  (Ctrl-C to stop)")
    uvicorn.run(create_app(settings), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
