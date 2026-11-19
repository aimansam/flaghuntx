"""SQLite persistence for runs, challenge results and events (sync sqlite3; writes are tiny)."""
from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from pathlib import Path

from .events import EventBus

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, started REAL, args TEXT);
CREATE TABLE IF NOT EXISTS results (
  run_id TEXT, challenge TEXT, category TEXT, status TEXT, flag TEXT,
  usd REAL, hit INTEGER, miss INTEGER, out INTEGER, agents INTEGER, seconds REAL,
  PRIMARY KEY (run_id, challenge));
CREATE TABLE IF NOT EXISTS events (run_id TEXT, ts REAL, kind TEXT, data TEXT);
CREATE INDEX IF NOT EXISTS ev_run ON events(run_id, ts);
"""

SKIP_KINDS = {"agent_text_delta"}


class Store:
    def __init__(self, path: Path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript(SCHEMA)

    def start_run(self, run_id: str, args: dict) -> None:
        self.db.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?)", (run_id, time.time(), json.dumps(args)))
        self.db.commit()

    def save_result(self, run_id: str, r: dict) -> None:
        u = r.get("usage", {})
        self.db.execute(
            "INSERT OR REPLACE INTO results VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, r["challenge"], r.get("category", ""), r["status"], r.get("flag"),
             u.get("usd", 0), u.get("hit", 0), u.get("miss", 0), u.get("out", 0),
             r.get("agents", 0), r.get("seconds", 0)))
        self.db.commit()

    def solved_flags(self) -> dict[str, str]:
        rows = self.db.execute("SELECT challenge, flag FROM results WHERE status='solved'").fetchall()
        return {c: f for c, f in rows}

    def list_runs(self, limit: int = 50) -> list[dict]:
        rows = self.db.execute(
            "SELECT r.id, r.started, r.args, "
            "  (SELECT COUNT(*) FROM results x WHERE x.run_id=r.id) total, "
            "  (SELECT COUNT(*) FROM results x WHERE x.run_id=r.id AND x.status='solved') solved, "
            "  (SELECT COALESCE(SUM(usd),0) FROM results x WHERE x.run_id=r.id) usd "
            "FROM runs r ORDER BY r.started DESC LIMIT ?", (limit,)).fetchall()
        return [{"id": i, "started": s, "args": json.loads(a or "{}"),
                 "total": t, "solved": sv, "usd": round(u, 4)}
                for i, s, a, t, sv, u in rows]

    def run_detail(self, run_id: str) -> dict:
        rows = self.db.execute(
            "SELECT challenge, category, status, flag, usd, hit, miss, out, agents, seconds "
            "FROM results WHERE run_id=? ORDER BY status, challenge", (run_id,)).fetchall()
        cols = ["challenge", "category", "status", "flag", "usd", "hit", "miss", "out", "agents", "seconds"]
        results = [dict(zip(cols, r)) for r in rows]
        return {"run_id": run_id, "results": results,
                "solved": sum(1 for r in results if r["status"] == "solved"),
                "total": len(results), "usd": round(sum(r["usd"] for r in results), 4)}

    async def consume(self, run_id: str, bus: EventBus) -> None:
        q = bus.subscribe()
        try:
            while True:
                ev = await q.get()
                if ev["kind"] in SKIP_KINDS:
                    continue
                data = {k: v for k, v in ev.items() if k not in ("ts", "kind")}
                self.db.execute("INSERT INTO events VALUES (?,?,?,?)",
                                (run_id, ev["ts"], ev["kind"], json.dumps(data, default=str)[:20000]))
                if q.empty():
                    self.db.commit()
        except asyncio.CancelledError:
            self.db.commit()
            raise
        finally:
            bus.unsubscribe(q)
