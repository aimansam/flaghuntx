#!/usr/bin/env python3
"""Download challenges from a CTFd instance into the local challenge folder layout.

    python scripts/ctfd_fetch.py --out challenges [--category web] [--url ... --token ...]

Reads CTFD_URL / CTFD_TOKEN from the environment or .env if not passed.
Writes challenges/<category>/<slug>/challenge.json and files/ for each challenge.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from flaghuntx.challenges.ctfd import fetch_to_dir  # noqa: E402


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def main() -> int:
    load_dotenv(Path(".env"))
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="challenges")
    ap.add_argument("--url", default=os.environ.get("CTFD_URL", ""))
    ap.add_argument("--token", default=os.environ.get("CTFD_TOKEN", ""))
    ap.add_argument("--category", default="", help="only this category (case-insensitive)")
    ap.add_argument("--insecure", action="store_true", help="skip TLS verification")
    args = ap.parse_args()

    if not args.url or not args.token:
        print("error: set --url/--token or CTFD_URL/CTFD_TOKEN", file=sys.stderr)
        return 2
    try:
        fetched = fetch_to_dir(args.url, args.token, args.out, args.category,
                               verify=not args.insecure, on_progress=print)
    except Exception as e:  # noqa: BLE001
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"\nFetched {len(fetched)} challenge(s) into {args.out}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
