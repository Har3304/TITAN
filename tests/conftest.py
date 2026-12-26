"""Shared fixtures. Every test gets its own SQLite file, created by the real migrations."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
ACCEPTANCE = json.loads((ROOT / "spec" / "ACCEPTANCE_CASE.json").read_text(encoding="utf-8"))  # read by TESTS only


class Demo:
    def __init__(self, client: TestClient):
        self.c = client
        r = client.post("/api/demo/start")
        assert r.status_code == 200, r.text
        self.ws = r.json()["workspace_id"]
        self.tokens = {"planner": r.json()["token"]}

    def h(self, role: str = "planner", presenter: bool = False) -> dict:
        if role not in self.tokens:
            r = self.c.post(f"/api/workspaces/{self.ws}/demo/persona", json={"role": role}, headers=self.h())
            assert r.status_code == 200, r.text
            self.tokens[role] = r.json()["token"]
        h = {"Authorization": f"Bearer {self.tokens[role]}"}
        if presenter:
            h["X-Titan-View"] = "presenter"
        return h

    def url(self, path: str) -> str:
        return f"/api/workspaces/{self.ws}{path}"

    def get(self, path: str, role: str = "planner", **kw):
        return self.c.get(self.url(path), headers=self.h(role), **kw)

    def post(self, path: str, body: dict | None = None, role: str = "planner", headers: dict | None = None):
        return self.c.post(self.url(path), json=body or {}, headers={**self.h(role), **(headers or {})})

    def run(self, **body) -> dict:
        r = self.post("/runs", body)
        assert r.status_code == 200, r.text
        return self.get(f"/runs/{r.json()['id']}").json()

    def delay_part(self, hm: str = "15:00") -> dict:
        ov = self.get("/overview?series=false").json()
        day = ov["shift"]["start"][:10]
        r = self.post("/actions", {"kind": "set_part_eta", "payload": {"sku": ov["plan"]["part"]["sku"], "eta": f"{day}T{hm}:00"}})
        assert r.status_code == 200, r.text
        a = self.post(f"/actions/{r.json()['id']}/apply")
        assert a.status_code == 200, a.text
        return r.json()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TITAN_DB_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("TITAN_SYNC_RUNS", "1")
    monkeypatch.setenv("TITAN_FRONTEND_DIST", str(tmp_path / "no-dist"))
    for k in ("TITAN_LLM_PROVIDER", "HF_TOKEN", "GROQ_API_KEY", "TITAN_REPLAY_FILE", "TITAN_LLM_MODEL", "TITAN_LLM_BASE_URL"):
        monkeypatch.delenv(k, raising=False)
    from titan import config, db, runs
    from titan.agents import providers

    config.reset_settings()
    db.reset_engine()
    providers.reset_breakers()
    runs.crash_after_step = None
    from titan.main import create_app

    with TestClient(create_app()) as c:
        yield c
    db.reset_engine()
    config.reset_settings()


@pytest.fixture()
def demo(client) -> Demo:
    return Demo(client)


def register(client: TestClient, email: str, name: str = "User") -> tuple[dict, str]:
    r = client.post("/api/auth/register", json={"email": email, "password": "correct-horse-9", "display_name": name, "workspace_name": f"{name} plant"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}, r.json()["workspace_id"]


def pytest_configure(config):
    os.environ.setdefault("TITAN_SYNC_RUNS", "1")
