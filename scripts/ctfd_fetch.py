#!/usr/bin/env python3
"""Download challenges from a CTFd instance into the local challenge folder layout.

    python scripts/ctfd_fetch.py --out challenges [--category web] [--url ... --token ...]

Reads CTFD_URL / CTFD_TOKEN from the environment or .env if not passed.
Writes challenges/<category>/<slug>/challenge.json and files/ for each challenge.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from flaghuntx.ctfd import CTFdClient  # noqa: E402


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def slugify(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_")[:60] or "challenge"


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

    client = CTFdClient(args.url, args.token, verify=not args.insecure)
    out_root = Path(args.out)
    try:
        challenges = client.list_challenges()
    except Exception as e:  # noqa: BLE001
        print(f"error listing challenges: {e}", file=sys.stderr)
        return 1

    n = 0
    for c in challenges:
        if args.category and c.category.lower() != args.category.lower():
            continue
        cdir = out_root / slugify(c.category or "misc") / slugify(c.name)
        files_dir = cdir / "files"
        files_dir.mkdir(parents=True, exist_ok=True)
        conn = c.connection
        m = re.search(r"\b([\w.-]+)\s+(\d{2,5})\b", conn)  # "nc host 1337" -> host:1337
        if m:
            conn = f"{m.group(1)}:{m.group(2)}"
        saved = []
        for f in c.files:
            try:
                name, content = client.download(f)
                (files_dir / name).write_bytes(content)
                saved.append(name)
            except Exception as e:  # noqa: BLE001
                print(f"  ! failed file {f} for {c.name}: {e}", file=sys.stderr)
        meta = {"name": c.name, "category": c.category, "points": c.value,
                "description": c.description, "connection": conn, "flag_format": "",
                "ctfd_id": c.id}
        (cdir / "challenge.json").write_text(json.dumps(meta, indent=2))
        n += 1
        print(f"[{c.category}] {c.name}  ({len(saved)} files){'  [already solved]' if c.solved else ''}")

    client.close()
    print(f"\nFetched {n} challenge(s) into {out_root}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
