"""Review binding, stale approvals, proposed actions with preview, modes, themes and the product boundary."""
import re


def approved(demo) -> str:
    did = demo.run()["result"]["draft_id"]
    assert demo.post(f"/drafts/{did}/submit").json()["status"] == "submitted"
    assert demo.post(f"/drafts/{did}/review", {"decision": "approved", "note": "ok"}, role="operator").json()["status"] == "approved"
    return did


def test_approval_is_bound_to_inputs_and_goes_stale_when_data_changes(demo):
    did = approved(demo)
    d = demo.get(f"/drafts/{did}").json()
    assert d["approvals"][0]["valid"] and d["approvals"][0]["input_hash"] == d["input_hash"] and "approved" in d["label"]
    assert demo.get(f"/drafts/{did}/export?format=json").status_code == 200
    act = demo.delay_part()
    d = demo.get(f"/drafts/{did}").json()
    assert d["status"] == "stale" and d["outdated"] and d["window_feasible"] is False
    assert d["approvals"][0]["valid"] is False and d["approvals"][0]["invalid_reason"] == "inputs changed after the decision"
    assert demo.get(f"/drafts/{did}/export?format=json").status_code == 409
    assert demo.post(f"/drafts/{did}/review", {"decision": "approved"}, role="operator").status_code == 409
    # undoing the change does not resurrect the approval: a human must decide again on a fresh request
    assert demo.post(f"/actions/{act['id']}/undo").json()["status"] == "undone"
    assert demo.get(f"/drafts/{did}").json()["status"] == "stale"
    fresh = demo.run()["result"]["draft_id"]
    assert fresh != did and demo.get(f"/drafts/{fresh}").json()["slot_key"] == "W-A"
    rev = demo.get("/reviews").json()
    assert rev["approvals"][0]["valid"] is False and any(a["action"] == "draft.review" for a in rev["audit"])
    decisions = demo.get("/evidence?kind=decision").json()
    assert len(decisions) == 1 and decisions[0]["source"]["actor"] == "human reviewer"


def test_approval_expires(demo, monkeypatch):
    from titan import config

    monkeypatch.setattr(config.get_settings(), "approval_hours", -1)
    did = approved(demo)
    d = demo.get(f"/drafts/{did}").json()
    assert d["status"] == "stale" and d["approvals"][0]["invalid_reason"] == "approval expired"


def test_author_cannot_review_and_rejection_is_recorded(demo):
    did = demo.run()["result"]["draft_id"]
    demo.post(f"/drafts/{did}/submit")
    assert demo.post(f"/drafts/{did}/submit").status_code == 409
    assert demo.c.patch(demo.url(f"/drafts/{did}"), json={"notes": "late"}, headers=demo.h()).status_code == 409
    r = demo.post(f"/drafts/{did}/review", {"decision": "rejected", "note": "need the part first"}, role="admin").json()
    assert r["status"] == "rejected" and r["approvals"][0]["note"] == "need the part first"
    # an admin who authored a draft cannot approve it
    from titan import db
    from titan import models as m

    s = db.new_session()
    d2 = demo.run()["result"]["draft_id"]
    admin = demo.c.get("/api/me", headers=demo.h("admin")).json()["user"]["id"]
    s.get(m.Draft, d2).created_by = admin
    s.commit()
    s.close()
    demo.post(f"/drafts/{d2}/submit")
    assert "author" in demo.post(f"/drafts/{d2}/review", {"decision": "approved"}, role="admin").json()["detail"]


def test_proposed_action_shows_a_diff_and_changes_nothing_until_applied(demo):
    ov = demo.get("/overview?series=false").json()
    a = demo.post("/actions", {"kind": "set_part_eta", "payload": {"sku": "BRG-6204", "eta": "2026-12-14T15:00:00"}}).json()
    assert a["status"] == "proposed"
    assert {"record": "part BRG-6204", "field": "arrival", "from": "12:00", "to": "15:00"} in a["diff"]
    assert {"record": "window W-A", "field": "feasible", "from": "yes", "to": "no"} in a["diff"] and len(a["diff"]) == 2
    assert demo.get("/overview?series=false").json()["input_hash"] == ov["input_hash"], "a preview is not a change"
    assert demo.post(f"/actions/{a['id']}/reject").json()["status"] == "rejected"
    assert demo.post(f"/actions/{a['id']}/apply").status_code == 409
    assert demo.post("/actions", {"kind": "set_part_eta", "payload": {"sku": "NOPE", "eta": "2026-12-14T15:00:00"}}).status_code == 422
    assert demo.post("/actions", {"kind": "open_valve", "payload": {}}).status_code == 422


def test_dragged_window_is_checked_without_being_saved(demo):
    demo.delay_part()
    ok = demo.post("/plan/evaluate", {"start": "2026-12-14T15:00:00", "end": "2026-12-14T16:00:00"}).json()
    assert ok["feasible"] and ok["lost_units"] == 60 and ok["technician"] == "T-01"
    early = demo.post("/plan/evaluate", {"start": "2026-12-14T14:45:00", "end": "2026-12-14T15:45:00"}).json()
    assert not early["feasible"] and early["violations"][0]["code"] == "part_missing"
    in_stop = demo.post("/plan/evaluate", {"start": "2026-12-14T11:40:00", "end": "2026-12-14T12:40:00"}).json()
    assert in_stop["lost_units"] == 0, "a window inside an existing stop costs no planned output"
    assert len(demo.get("/overview?series=false").json()["plan"]["slots"]) == 2
    a = demo.post("/actions", {"kind": "add_slot", "payload": {"start": "2026-12-14T15:00:00", "end": "2026-12-14T16:00:00"}}).json()
    demo.post(f"/actions/{a['id']}/apply")
    slots = demo.get("/overview?series=false").json()["plan"]["slots"]
    assert [s["label"] for s in slots if s["feasible"]] == ["15:00–16:00", "15:30–16:30"]
    demo.post(f"/actions/{a['id']}/undo")
    assert len(demo.get("/overview?series=false").json()["plan"]["slots"]) == 2


def set_mode(demo, mode, role="planner"):
    return demo.c.patch(demo.url(""), json={"mode": mode}, headers=demo.h(role))


def test_mode_switch_keeps_validated_work_and_rechecks_pending_actions(demo):
    run = demo.run()
    did = run["result"]["draft_id"]
    pending = demo.post("/actions", {"kind": "select_slot", "payload": {"draft_id": did, "slot_key": "W-B"}}).json()
    demo.delay_part()  # data changes while the proposal is waiting
    r = set_mode(demo, "assisted").json()
    assert r["mode"] == "assisted" and r["recheck"]["pending_marked_stale"] == 1 and r["recheck"]["drafts_rechecked"] >= 1
    assert next(a for a in demo.get("/actions").json() if a["id"] == pending["id"])["status"] == "stale"
    assert demo.get(f"/runs/{run['id']}").json()["status"] == "completed", "completed work survives a mode switch"
    assert demo.get(f"/drafts/{did}").json()["outdated"] is True
    assert set_mode(demo, "warp").status_code == 422
    assert "No model provider" in r["provider"]["detail"]


def test_bounded_mode_auto_applies_only_allowlisted_reversible_steps(demo):
    did = demo.run()["result"]["draft_id"]
    q = {"question": "Please use window W-B for this request", "draft_id": did}
    offline = demo.post("/ask", q).json()
    assert offline["proposed"][0]["status"] == "proposed" and offline["proposed"][0]["auto_applied"] is False
    assert demo.get(f"/drafts/{did}").json()["slot_key"] == "W-A"
    set_mode(demo, "bounded")
    bounded = demo.post("/ask", q).json()
    assert bounded["proposed"][0]["auto_applied"] is True and demo.get(f"/drafts/{did}").json()["slot_key"] == "W-B"
    assert demo.post(f"/actions/{bounded['proposed'][0]['id']}/undo").json()["status"] == "undone"
    assert demo.get(f"/drafts/{did}").json()["slot_key"] == "W-A"
    # a data edit is never auto-applied, in any mode
    edit = demo.post("/ask", {"question": "Delay the spare arrival to 15:00"}).json()
    assert edit["proposed"][0]["kind"] == "set_part_eta" and edit["proposed"][0]["auto_applied"] is False
    assert demo.get("/overview?series=false").json()["plan"]["part"]["eta"].endswith("12:00:00")
    # policy cannot be widened beyond the eligible set
    p = demo.c.patch(demo.url(""), json={"policy": {"auto_apply": ["select_slot", "set_part_eta", "approve"], "allow_model_data": True}}, headers=demo.h("admin")).json()
    assert p["policy"] == {"auto_apply": ["select_slot"], "allow_model_data": True}
    # a viewer cannot cause a proposal
    v = demo.post("/ask", q, role="presenter").json()
    assert v["proposed"] == [] and any("cannot change data" in c["reason"] for c in v["challenged"])
    # an infeasible window can never be selected
    demo.delay_part()
    did2 = demo.run()["result"]["draft_id"]
    bad = demo.post("/ask", {"question": "use window W-A", "draft_id": did2}).json()
    assert bad["proposed"] == [] and any("not feasible" in c["reason"] for c in bad["challenged"])


def test_theme_preferences_are_validated_and_personal_choice_wins(demo):
    good = {"version": 1, "preset": "orchid", "mode": "dark", "contrast": "high", "density": "compact", "motion": "off", "fontScale": 1.2, "accent": "#AA33CC"}
    assert demo.c.put("/api/prefs/theme", json=good, headers=demo.h()).json() == good
    ws_default = {**good, "preset": "porcelain", "accent": None}
    demo.c.patch(demo.url(""), json={"theme_default": ws_default}, headers=demo.h("admin"))
    me = demo.c.get("/api/me", headers=demo.h()).json()
    assert me["theme"]["preset"] == "orchid" and me["workspaces"][0]["theme_default"]["preset"] == "porcelain"
    other = demo.c.get("/api/me", headers=demo.h("operator")).json()
    assert other["theme"] is None and other["workspaces"][0]["theme_default"]["preset"] == "porcelain"
    for bad in ({**good, "preset": "matrix"}, {**good, "accent": "red;background:url(x)"}, {**good, "fontScale": 9}, {**good, "version": 2},
                {**good, "tokens": {"--bg": "url(javascript:1)"}}, {**good, "accent": "#12345"}):
        assert demo.c.post("/api/themes/validate", json=bad).status_code == 422
    demo.c.delete("/api/prefs/theme", headers=demo.h())
    assert demo.c.get("/api/me", headers=demo.h()).json()["theme"] is None


def test_no_endpoint_can_actuate_equipment(client):
    spec = client.app.openapi()
    verbs = re.compile(r"(actuat|setpoint|start[-_ ]?machine|stop[-_ ]?machine|e[-_]?stop|plc|write[-_ ]?tag|command|override|interlock)", re.I)
    for path, item in spec["paths"].items():
        assert not verbs.search(path), path
        for op in item.values():
            assert not verbs.search(op.get("summary", "") + op.get("operationId", "")), path
    meta = client.get("/api/meta").json()
    assert "does not control equipment" in meta["boundary"]
    assert all(t["produces"] in ("observed", "calculated", "suggested") for t in meta["tools"]), "tools only read"
    assert client.get("/api/health").json()["status"] == "ok"
    r = client.get("/api/meta")
    assert r.headers["x-content-type-options"] == "nosniff" and "default-src 'self'" in r.headers["content-security-policy"]


def test_migrations_match_the_models(client):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from titan.db import Base, get_engine

    with get_engine().connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []
