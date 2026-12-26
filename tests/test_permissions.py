"""Tenant isolation, roles, redaction and sessions. Guessing an id must never return another tenant's data."""
import re

from conftest import Demo, register


def ids_of(d: Demo) -> dict:
    run = d.run()
    did = run["result"]["draft_id"]
    act = d.post("/actions", {"kind": "select_slot", "payload": {"draft_id": did, "slot_key": "W-B"}}).json()
    fact = d.get(f"/evidence?run_id={run['id']}").json()[0]
    batch = d.get("/imports").json()[0]
    row = d.get(f"/imports/{batch['id']}").json()["rows"][0]
    return {"run_id": run["id"], "draft_id": did, "action_id": act["id"], "fact_id": fact["id"], "batch_id": batch["id"], "row_id": row["id"]}


def test_every_workspace_route_refuses_another_tenants_ids(client):
    a, b = Demo(client), Demo(client)
    ids = ids_of(a)
    checked = 0
    for path, item in client.app.openapi()["paths"].items():
        if "{ws_id}" not in path:
            continue
        url = path.replace("{ws_id}", a.ws).replace("{dataset}", "parts")
        for k, v in ids.items():
            url = url.replace("{" + k + "}", v)
        url = url.replace("{op}", "revert" if "/imports/" in path else "cancel" if "/runs/" in path else "apply")
        assert "{" not in url, url
        for method in sorted(item):
            body = {} if method in ("post", "patch", "put") else None
            r = client.request(method.upper(), url, headers=b.h(), json=body)
            assert r.status_code == 404, f"{method} {path} -> {r.status_code} for a non-member"
            assert client.request(method.upper(), url, json=body).status_code == 401, f"{method} {path} without a session"
            checked += 1
    assert checked >= 30
    # the owner still sees everything, and nothing was changed by the attempts
    assert a.get(f"/runs/{ids['run_id']}").json()["status"] == "completed"
    assert a.get("/imports").json()[0]["status"] == "committed"


def test_own_workspace_cannot_reach_foreign_objects_by_id(client):
    """A valid member of workspace B asks B's routes for A's object ids."""
    a, b = Demo(client), Demo(client)
    ids = ids_of(a)
    for path in (f"/runs/{ids['run_id']}", f"/runs/{ids['run_id']}/events", f"/runs/{ids['run_id']}/trace", f"/runs/{ids['run_id']}/stream",
                 f"/drafts/{ids['draft_id']}", f"/drafts/{ids['draft_id']}/export?format=json", f"/evidence/{ids['fact_id']}",
                 f"/imports/{ids['batch_id']}", f"/imports/{ids['batch_id']}/original"):
        assert b.get(path).status_code == 404, path
    assert b.get(f"/evidence?run_id={ids['run_id']}").json() == []
    assert b.post(f"/drafts/{ids['draft_id']}/submit").status_code == 404
    assert b.post(f"/drafts/{ids['draft_id']}/review", {"decision": "approved"}, role="operator").status_code == 404
    assert b.post(f"/runs/{ids['run_id']}/replay").status_code == 404
    assert b.post(f"/actions/{ids['action_id']}/apply").status_code == 404
    assert b.post("/actions", {"kind": "select_slot", "payload": {"draft_id": ids["draft_id"], "slot_key": "W-B"}}).status_code == 422
    assert b.post("/ask", {"question": "Which slot is feasible?", "draft_id": ids["draft_id"]}).status_code == 200  # foreign id is simply ignored
    assert a.get(f"/drafts/{ids['draft_id']}").json()["status"] == "draft"


def test_role_matrix(demo):
    run = demo.run()
    did = run["result"]["draft_id"]
    for role in ("presenter", "operator"):
        assert demo.post("/runs", {}, role=role).status_code == 403
        assert demo.post("/imports/preview", {"dataset": "parts", "content": "sku\nX"}, role=role).status_code == 403
        assert demo.post("/actions", {"kind": "select_slot", "payload": {}}, role=role).status_code == 403
        assert demo.post(f"/drafts/{did}/submit", role=role).status_code == 403
        assert demo.post("/demo/reset", {}, role=role).status_code == 403
    assert demo.post(f"/drafts/{did}/review", {"decision": "approved"}, role="operator").status_code == 409  # not submitted yet
    assert demo.post(f"/drafts/{did}/submit").status_code == 200
    assert demo.post(f"/drafts/{did}/review", {"decision": "approved"}, role="planner").status_code == 403
    assert demo.post(f"/drafts/{did}/review", {"decision": "approved"}, role="presenter").status_code == 403
    assert demo.get("/members", role="planner").status_code == 403 and demo.get("/members", role="admin").status_code == 200
    assert demo.c.patch(demo.url(""), json={"policy": {"allow_model_data": True}}, headers=demo.h("planner")).status_code == 403
    assert demo.c.patch(demo.url(""), json={"mode": "assisted"}, headers=demo.h("presenter")).status_code == 403
    assert demo.get(f"/imports/{demo.get('/imports').json()[0]['id']}/original", role="presenter").status_code == 403
    assert demo.post(f"/drafts/{did}/review", {"decision": "approved"}, role="operator").status_code == 200


SENSITIVE = ("A. Rao", "M. Iyer", "Synthetic Bearings", "Synthetic customer A", "148.0")  # "148" alone also occurs inside random hex ids


def test_presenter_view_is_redacted_at_the_api_boundary(demo):
    run = demo.run()
    did = run["result"]["draft_id"]
    demo.post(f"/drafts/{did}/submit")
    demo.post(f"/drafts/{did}/review", {"decision": "approved", "note": "ok"}, role="operator")
    paths = ["/overview?series=false", f"/runs/{run['id']}", f"/runs/{run['id']}/trace", f"/evidence?run_id={run['id']}", f"/drafts/{did}", "/drafts",
             "/reviews", f"/drafts/{did}/export?format=json", f"/drafts/{did}/export?format=csv", f"/drafts/{did}/export?format=html"]
    full = "".join(demo.get(p).text for p in paths)
    assert all(s in full for s in SENSITIVE[:4]), "the planner sees the detail"
    for headers in (demo.h("presenter"), demo.h("planner", presenter=True)):
        for p in paths:
            text = demo.c.get(demo.url(p), headers=headers).text
            assert not any(re.search(rf"(?<!\d){re.escape(s)}(?!\d)", text) for s in SENSITIVE), p
            assert "Omar Haddad" not in text and "Priya Nair" not in text, p
    ans = demo.post("/ask", {"question": "Which slot remains feasible after the delay?"}, role="presenter").json()
    assert "A. Rao" not in str(ans) and ans["feasible"] == ["W-A", "W-B"]
    assert demo.get("/reviews", role="presenter").json()["audit"] == []


def test_sessions_logout_and_demo_accounts(client):
    h, ws = register(client, "s@example.com")
    assert client.get("/api/me", headers=h).json()["workspaces"][0]["kind"] == "fresh"
    assert client.post("/api/auth/login", json={"email": "s@example.com", "password": "wrong-password"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "s@example.com", "password": "correct-horse-9"}).status_code == 200
    assert client.post("/api/auth/register", json={"email": "s@example.com", "password": "correct-horse-9", "display_name": "x"}).status_code == 409
    assert client.post("/api/auth/register", json={"email": "t@example.com", "password": "short", "display_name": "x"}).status_code == 422
    client.post("/api/auth/logout", headers=h)
    assert client.get("/api/me", headers=h).status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Bearer guessed"}).status_code == 401
    d = Demo(client)
    email = client.get("/api/me", headers=d.h()).json()["user"]["email"]
    assert client.post("/api/auth/login", json={"email": email, "password": ""}).status_code == 401, "demo personas have no password"
    assert client.post("/api/workspaces", json={"name": "x"}, headers=d.h()).status_code == 403
    h2, ws2 = register(client, "u@example.com")
    assert client.post(f"/api/workspaces/{ws2}/demo/persona", json={"role": "admin"}, headers=h2).status_code == 403
    assert client.post(f"/api/workspaces/{ws2}/members", json={"email": email, "role": "viewer"}, headers=h2).status_code == 404


def test_expired_session_is_refused(client, monkeypatch):
    from titan import config

    monkeypatch.setattr(config.get_settings(), "session_hours", -1)
    h, _ = register(client, "e@example.com")
    assert client.get("/api/me", headers=h).status_code == 401


def test_logs_redact_secrets():
    from titan.security import redact_text

    out = redact_text("Authorization: Bearer abc.def-123 token=hf_abcdefghijkl key gsk_ABCDEFGH1234 password: hunter2")
    assert "abc.def" not in out and "hf_abcdefghijkl" not in out and "gsk_ABCDEFGH1234" not in out and "hunter2" not in out
