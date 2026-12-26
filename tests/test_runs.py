"""Durable runs: idempotency, sequenced events, step-through, cancel, crash recovery, replay, failures."""
from conftest import register
from titan import runs


def events(demo, run_id, after=0):
    return demo.get(f"/runs/{run_id}/events?after={after}").json()["events"]


def test_idempotency_key_returns_the_same_run(demo):
    a = demo.post("/runs", {}, headers={"Idempotency-Key": "k1"}).json()
    b = demo.post("/runs", {}, headers={"Idempotency-Key": "k1"}).json()
    c = demo.post("/runs", {}, headers={"Idempotency-Key": "k2"}).json()
    assert a["id"] == b["id"] and b["idempotent_replay"] is True and c["id"] != a["id"]
    assert len([r for r in demo.get("/runs").json() if r["kind"] == "pipeline"]) == 2


def test_events_are_sequenced_and_resumable(demo):
    run = demo.run()
    ev = events(demo, run["id"])
    seqs = [e["seq"] for e in ev]
    assert seqs == list(range(1, len(seqs) + 1)), "gap-free, strictly increasing"
    types = [e["type"] for e in ev]
    assert types[0] == "run.queued" and types[-1] == "run.completed"
    assert [e["payload"]["step"] for e in ev if e["type"] == "step.completed"] == runs.STEPS
    tools = [e["payload"]["tool"] for e in ev if e["type"] == "tool.called"]
    assert tools[:2] == ["list_telemetry_gaps", "detect_anomalies"] and tools[-2:] == ["get_oee", "verify_oee"]
    tail = events(demo, run["id"], after=seqs[5])
    assert [e["seq"] for e in tail] == seqs[6:], "a reconnecting client gets only what it has not seen"
    # server-sent events: same sequence ids, then an explicit end
    body = demo.get(f"/runs/{run['id']}/stream?after={seqs[-3]}").text
    assert [int(line[4:]) for line in body.splitlines() if line.startswith("id: ")] == seqs[-2:]
    assert "event: end" in body and '"status": "completed"' in body
    via_header = demo.c.get(demo.url(f"/runs/{run['id']}/stream"), headers={**demo.h(), "Last-Event-ID": str(seqs[-2])}).text
    assert [int(line[4:]) for line in via_header.splitlines() if line.startswith("id: ")] == seqs[-1:]
    # every tool event points at an evidence record that exists
    for e in ev:
        if e["type"] == "tool.called":
            assert demo.get(f"/evidence/{e['payload']['evidence']}").status_code == 200


def test_step_through_pauses_after_each_role_and_cancel_stops_it(demo):
    r = demo.post("/runs", {"step_mode": True}).json()
    seen = []
    for expected_next in runs.STEPS[1:]:
        cur = demo.get(f"/runs/{r['id']}").json()
        assert cur["status"] == "paused"
        seen.append([s["name"] for s in cur["steps"]])
        assert events(demo, r["id"])[-1]["payload"] == {"next": expected_next}
        demo.post(f"/runs/{r['id']}/advance")
    assert seen == [runs.STEPS[:1], runs.STEPS[:2], runs.STEPS[:3]]
    assert demo.get(f"/runs/{r['id']}").json()["status"] == "completed"
    assert demo.post(f"/runs/{r['id']}/advance").status_code == 409
    r2 = demo.post("/runs", {"step_mode": True}).json()
    assert demo.post(f"/runs/{r2['id']}/cancel").json()["status"] == "cancelled"
    cur = demo.get(f"/runs/{r2['id']}").json()
    assert cur["status"] == "cancelled" and [s["name"] for s in cur["steps"]] == ["monitor"] and cur["result"] is None
    assert demo.post(f"/runs/{r2['id']}/advance").status_code == 409


def test_crash_after_checkpoint_resumes_without_repeating_work(demo):
    runs.crash_after_step = "diagnostic"
    r = demo.post("/runs", {}).json()
    runs.crash_after_step = None
    cur = demo.get(f"/runs/{r['id']}").json()
    assert cur["status"] == "running" and [s["name"] for s in cur["steps"]] == ["monitor", "diagnostic"], "the process died mid-run"
    assert runs.recover_interrupted() == 1
    assert demo.get(f"/runs/{r['id']}").json()["status"] == "interrupted"
    facts_before = len(demo.get(f"/evidence?run_id={r['id']}").json())
    demo.post(f"/runs/{r['id']}/resume")
    done = demo.get(f"/runs/{r['id']}").json()
    assert done["status"] == "completed" and done["result"]["recommended"] == "W-A"
    trace = demo.get(f"/runs/{r['id']}/trace").json()["trace"]
    tools = [t["tool"] for t in trace if t["tool"]]
    assert tools.count("list_telemetry_gaps") == 1 and tools.count("detect_anomalies") == 1, "completed steps are not re-executed"
    assert [t["seq"] for t in trace] == list(range(1, len(trace) + 1))
    assert len(demo.get(f"/evidence?run_id={r['id']}").json()) > facts_before
    types = [e["type"] for e in events(demo, r["id"])]
    assert "run.interrupted" in types and "run.resumed" in types and types.count("step.completed") == 4


def test_a_failing_step_leaves_no_partial_writes(demo, monkeypatch):
    def boom(tb, prior):
        tb.call("planner", "get_part_status", None, "about to fail")
        raise RuntimeError("disk full")

    monkeypatch.setitem(runs.STEP_FUNCS, "planner", boom)
    r = demo.run()
    assert r["status"] == "failed" and "planner" in r["error"] and "disk full" in r["error"]
    assert [s["name"] for s in r["steps"]] == ["monitor", "diagnostic"]
    types = {f["type"] for f in demo.get(f"/evidence?run_id={r['id']}").json()}
    assert "get_part_status" not in types and "list_telemetry_gaps" in types
    assert demo.get("/drafts").json() == []


def test_replay_reports_whether_inputs_changed(demo):
    first = demo.run()
    rp = demo.post(f"/runs/{first['id']}/replay").json()
    assert rp["inputs_unchanged"] is True and rp["replay_of"] == first["id"]
    assert demo.get(f"/runs/{rp['id']}").json()["result"]["feasible"] == first["result"]["feasible"]
    demo.delay_part()
    rp2 = demo.post(f"/runs/{first['id']}/replay").json()
    assert rp2["inputs_unchanged"] is False
    assert demo.get(f"/runs/{rp2['id']}").json()["result"]["feasible"] == ["W-B"]


def test_run_in_an_empty_workspace_fails_with_a_reason(client):
    h, ws = register(client, "r@example.com")
    r = client.post(f"/api/workspaces/{ws}/runs", json={}, headers=h).json()
    got = client.get(f"/api/workspaces/{ws}/runs/{r['id']}", headers=h).json()
    assert got["status"] == "failed" and "Import equipment first" in got["error"]


def test_role_tool_allowlist_and_budget(demo):
    from titan import analysis, db
    from titan import models as m
    from titan.agents.tools import StopCondition, Toolbox, ToolDenied

    s = db.new_session()
    try:
        run = m.Run(id=m.uid(), workspace_id=demo.ws, created_by="x", mode="offline")
        s.add(run)
        s.flush()
        tb = Toolbox(s, run, analysis.resolve_scope(s, demo.ws))
        for role, tool in (("monitor", "evaluate_slots"), ("diagnostic", "get_part_status"), ("planner", "get_oee"), ("monitor", "drop_table")):
            try:
                tb.call(role, tool, None, "probe")
                raise AssertionError("should be denied")
            except ToolDenied:
                pass
        for bad in ({"sensor_key": "PRESS-VIB", "start": "2026-12-14T09:00:00", "end": "2026-12-14T09:10:00", "workspace_id": "other"},
                    {"sensor_key": "x' OR 1=1", "start": "2026-12-14T09:00:00", "end": "2026-12-14T09:10:00"},
                    {"sensor_key": "PRESS-VIB", "start": "2026-12-14T00:00:00", "end": "2026-12-15T00:00:00"}):
            try:
                tb.call("diagnostic", "get_sensor_window", bad, "probe")
                raise AssertionError("should be rejected")
            except ValueError:
                pass
        for _ in range(4):
            tb.call("monitor", "list_telemetry_gaps", None, "budget")
        try:
            tb.call("monitor", "list_telemetry_gaps", None, "budget")
            raise AssertionError("budget not enforced")
        except StopCondition:
            pass
    finally:
        s.rollback()
        s.close()
