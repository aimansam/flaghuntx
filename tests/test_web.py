"""Dashboard endpoint smoke tests (no API key, no network)."""
from pathlib import Path

from starlette.testclient import TestClient

from flaghuntx.config import load_settings
from flaghuntx.web.app import create_app


def _client(tmp_path):
    settings = load_settings("nonexistent.toml")
    settings.db_path = tmp_path / "t.db"
    return TestClient(create_app(settings))


def test_status(tmp_path):
    c = _client(tmp_path)
    j = c.get("/api/status").json()
    assert "running" in j and "budget" in j and "has_api_key" in j


def test_doctor(tmp_path):
    j = _client(tmp_path).get("/api/doctor").json()
    assert "cli" in j and "py" in j and "file" in j["cli"]


def test_challenges_lists_examples(tmp_path):
    j = _client(tmp_path).get("/api/challenges", params={"path": "examples"}).json()
    names = {c["name"] for c in j["challenges"]}
    assert {"warmup-encoding", "baby-rsa"} <= names
    assert "last_fetch" in j


def test_challenges_missing_path(tmp_path):
    j = _client(tmp_path).get("/api/challenges", params={"path": "nope"}).json()
    assert j["error"] and j["challenges"] == []


def test_solve_requires_api_key(tmp_path):
    j = _client(tmp_path).post("/api/solve", json={"path": "examples"}).json()
    assert "DEEPSEEK_API_KEY" in j.get("error", "")


def test_runs_empty(tmp_path):
    j = _client(tmp_path).get("/api/runs").json()
    assert j["runs"] == []
