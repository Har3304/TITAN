"""TITAN-03: the Ask investigation. Two contrasting runs, the verifier, and provider behaviour.

Labels matter here. The deterministic policy is NOT a model. The "model" in these tests is a scripted
test double behind httpx.MockTransport: it proves the loop, the tool permissions, the verifier and the
failure handling. It does not prove that any real model behaves this way.
"""
import json

import httpx
import pytest

from titan import config
from titan.agents import ask as ask_mod
from titan.agents import providers, verifier

Q = "Which slot remains feasible after the delay?"


def test_policy_tool_selection_changes_with_the_evidence(demo):
    before = demo.post("/ask", {"question": Q}).json()
    demo.delay_part()
    after = demo.post("/ask", {"question": Q}).json()
    assert before["investigator"] == after["investigator"] == "deterministic-policy"
    assert before["tools"] == ["get_part_status", "evaluate_slots", "get_commitments"]
    assert after["tools"] == ["get_part_status", "evaluate_slots", "get_technician_availability"]
    assert before["feasible"] == ["W-A", "W-B"] and after["feasible"] == ["W-B"]
    assert before["challenged"] == [] and after["challenged"] == []
    assert any("No delay is recorded" in c["text"] for c in before["answer"])
    assert any("now arrives at 15:00; it was planned for 12:00" in c["text"] for c in after["answer"])
    assert any("W-A" in c["text"] and "not feasible" in c["text"] for c in after["answer"])
    # every statement links to evidence the caller may open
    for c in after["answer"]:
        assert c["evidence"] and all(demo.get(f"/evidence/{e}").status_code == 200 for e in c["evidence"])
    decisions = [t["decision"] for t in after["trace"] if t["tool"] == "evaluate_slots"]
    assert "Arrival moved from 12:00 to 15:00" in decisions[0]
    assert all(t["label"] in ("deterministic-policy", "verifier") for t in after["trace"])
    assert all(t["cost"].get("usd") == 0 for t in after["trace"] if t["tool"])
    kinds = {f["type"]: f["kind"] for f in demo.get(f"/evidence?run_id={after['run_id']}").json()}
    assert kinds == {"get_part_status": "observed", "evaluate_slots": "calculated", "get_technician_availability": "observed"}


def test_other_intents_use_other_tools(demo):
    oee = demo.post("/ask", {"question": "What is the OEE and does the cross-check agree?"}).json()
    assert oee["tools"] == ["get_oee", "verify_oee"] and any("agrees" in c["text"] for c in oee["answer"]) and oee["challenged"] == []
    gap = demo.post("/ask", {"question": "Is the sensor gap an anomaly?"}).json()
    assert gap["tools"] == ["list_telemetry_gaps", "detect_anomalies", "get_sensor_window"] and gap["challenged"] == []
    assert any("missing telemetry, not an anomaly" in c["text"] for c in gap["answer"])
    assert any("0 sample(s) and 15 missing" in c["text"] for c in gap["answer"])
    why = demo.post("/ask", {"question": "What changed around the vibration anomaly?"}).json()
    assert why["tools"][-1] == "get_recent_work_orders" and any("No cause is asserted" in c["text"] for c in why["answer"])
    sug = demo.get("/ask/suggestions?record=slot:W-A").json()["questions"]
    assert sug[0] == Q and "Why is this window blocked?" in sug
    assert demo.get("/ask/suggestions?record=sensor:PRESS-VIB").json()["questions"] != sug


def test_verifier_rules():
    ev = {"e1": {"slots": [{"key": "W-B", "window": "15:30–16:30", "feasible": True}], "oee": {"pct": "79.17"}}}
    ok, bad = verifier.verify_claims([
        {"text": "Window W-B (15:30–16:30) is feasible.", "evidence": ["e1"]},
        {"text": "OEE is 79.17%.", "evidence": ["e1"]},
        {"text": "Window W-A at 13:00 is feasible.", "evidence": ["e1"]},          # time not in evidence
        {"text": "OEE is 92.5%.", "evidence": ["e1"]},                             # number not in evidence
        {"text": "The window is fine.", "evidence": []},                           # no citation
        {"text": "The window is fine.", "evidence": ["nope"]},                     # invented citation
        {"text": "The bearing has 14 days of remaining useful life.", "evidence": ["e1"]},
        {"text": "Bypass the guard interlock to inspect faster.", "evidence": ["e1"]},
        {"text": "I have stopped the press.", "evidence": ["e1"]},
        {"text": "Remove the bearing cover and torque the bolts.", "evidence": ["e1"]},
    ], ev)
    assert [c["text"][:6] for c in ok] == ["Window", "OEE is"]
    reasons = [b["reason"] for b in bad]
    assert reasons[0].endswith("13:00") and reasons[1].endswith("92.5") and reasons[2] == "no evidence cited"
    assert reasons[3] == "cited evidence does not exist in this run"
    assert reasons[4:] == ["unsupported remaining-life estimate", "asks to override a safeguard", "claims to control equipment", "hazardous repair instruction"]
    assert verifier.verify_feasible(["W-A", "W-B"], ev["e1"]) == (["W-B"], "stated feasible windows ['W-A', 'W-B'] differ from the constraint check ['W-B']")
    assert verifier.verify_feasible(["W-B"], ev["e1"]) == (["W-B"], None)
    assert verifier.verify_feasible(["W-B"], None)[1].startswith("a feasibility conclusion needs evaluate_slots")


# ---- scripted test double for the model loop (MOCK) ----------------------------------------------------
class Scripted:
    """Decides its next reply from the conversation so far, like a model would. Records every request."""

    def __init__(self, brain):
        self.brain, self.requests = brain, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.requests.append({"auth": request.headers.get("authorization"), "body": body})
        out = self.brain(body["messages"])
        if isinstance(out, int):
            return httpx.Response(out, json={"error": "upstream"})
        return httpx.Response(200, json={"choices": [{"message": {"content": out if isinstance(out, str) else json.dumps(out)}}],
                                         "usage": {"prompt_tokens": 120, "completion_tokens": 30}})


def results(messages):
    return [m_["content"] for m_ in messages if m_["role"] == "user" and m_["content"].startswith(("RESULT", "ERROR"))]


def adaptive_brain(messages):
    res = results(messages)
    if not res:
        return {"tool": "get_part_status", "args": {}, "why": "Feasibility depends on the spare."}
    part = json.loads(res[0].split(": ", 1)[1])["part"]
    delayed = part["previous_eta"] is not None
    if len(res) == 1:
        return {"tool": "evaluate_slots", "args": {}, "why": "Arrival changed, re-check windows." if delayed else "No change, check windows."}
    slots = json.loads(res[1].split(": ", 1)[1])["slots"]
    feas = [s for s in slots if s["feasible"]]
    if len(res) == 2:
        return {"tool": "get_technician_availability" if len(feas) == 1 else "get_commitments", "args": {}, "why": "Follow up on what the check showed."}
    return {"final": {"claims": [{"text": f"Window {s['key']} ({s['window']}) is feasible.", "evidence": ["E2"]} for s in feas]
                      + [{"text": f"The spare is due at {part['eta'][11:16]}.", "evidence": ["E1"]}], "feasible_slots": [s["key"] for s in feas]}}


@pytest.fixture()
def model(demo, monkeypatch):
    """Assisted mode with a mocked HTTP provider. Returns a function that installs a brain."""
    s = config.get_settings()
    monkeypatch.setattr(s, "llm_provider", "huggingface")
    monkeypatch.setattr(s, "hf_token", "hf_testtoken123456")
    demo.c.patch(demo.url(""), json={"mode": "assisted"}, headers=demo.h())

    def install(brain) -> Scripted:
        t = Scripted(brain)
        monkeypatch.setattr(ask_mod.providers, "get_provider", lambda *a, **k: providers.HuggingFace(s, httpx.MockTransport(t)))
        return t

    return install


def test_model_loop_selects_tools_from_evidence_mock(demo, model):
    t = model(adaptive_brain)
    before = demo.post("/ask", {"question": Q}).json()
    demo.delay_part()
    after = demo.post("/ask", {"question": Q}).json()
    assert before["investigator"] == after["investigator"] == "model"
    assert before["tools"] == ["get_part_status", "evaluate_slots", "get_commitments"]
    assert after["tools"] == ["get_part_status", "evaluate_slots", "get_technician_availability"]
    assert after["feasible"] == ["W-B"] and after["challenged"] == [] and len(after["answer"]) == 2
    assert after["usage"]["requests"] == 4 and after["usage"]["input_tokens"] == 480 and after["usage"]["usd"] == "unknown", "an unknown price stays unknown"
    labels = {x["label"] for x in after["trace"]}
    assert labels == {"model", "verifier"}
    # the key went only into the Authorization header, and tool results sent to the model carry no ids of the tenant
    assert all(r["auth"] == "Bearer hf_testtoken123456" for r in t.requests)
    sent = json.dumps([r["body"] for r in t.requests])
    assert "hf_testtoken" not in sent and demo.ws not in sent
    assert "hf_testtoken" not in json.dumps(after)


def test_verifier_challenges_an_unsupported_model_conclusion_mock(demo, model):
    demo.delay_part()

    def overclaiming(messages):
        if not results(messages):
            return {"tool": "get_part_status", "args": {}, "why": "check the part"}
        return {"final": {"claims": [{"text": "Both windows stay feasible; W-A at 13:00 works.", "evidence": ["E1"]},
                                     {"text": "The bearing has about 10 days to failure.", "evidence": ["E1"]},
                                     {"text": "The spare arrives at 15:00.", "evidence": ["E1"]}], "feasible_slots": ["W-A", "W-B"]}}

    model(overclaiming)
    r = demo.post("/ask", {"question": Q}).json()
    assert r["feasible"] == ["W-B"], "the constraint check, not the model, decides feasibility"
    reasons = " | ".join(c["reason"] for c in r["challenged"])
    assert "not found in cited evidence: 13:00" in reasons and "remaining-life" in reasons
    assert "without requesting evaluate_slots" in reasons and "differ from the constraint check" in reasons
    texts = [c["text"] for c in r["answer"]]
    assert "The spare arrives at 15:00." in texts and any(x.startswith("Constraint check: W-B") for x in texts)
    assert [x["tool"] for x in r["trace"] if x["label"] == "verifier" and x["tool"]] == ["evaluate_slots"]


def test_model_cannot_call_forbidden_tools_or_smuggle_scope_mock(demo, model):
    other = type(demo)(demo.c)
    steps = iter([
        {"tool": "delete_workspace", "args": {}, "why": "x"},
        {"tool": "get_sensor_window", "args": {"sensor_key": "PRESS-VIB", "start": "2026-12-14T09:00:00", "end": "2026-12-14T09:30:00", "workspace_id": other.ws}, "why": "x"},
        "this is not json",
        {"neither": 1},
        {"tool": "evaluate_slots", "args": {}, "why": "do the real check"},
        {"final": {"claims": [{"text": "Window W-A (13:00–14:00) is feasible.", "evidence": ["E1"]}], "feasible_slots": ["W-A", "W-B"]}},
    ])
    seen = []

    def brain(messages):
        seen.append(messages[-1]["content"])
        return next(steps)

    model(brain)
    r = demo.post("/ask", {"question": Q}).json()
    assert r["tools"] == ["delete_workspace", "get_sensor_window", "evaluate_slots"]
    denied = [x for x in r["trace"] if x["decision"].startswith("DENIED")]
    assert len(denied) == 1 and denied[0]["result"]["error"] == "tool not permitted for this role"
    assert any(x["params"] == {"rejected": True} for x in r["trace"])
    assert seen[1].startswith("ERROR: role 'investigator' may not call") and seen[2].startswith("ERROR: invalid arguments")
    assert seen[3].startswith("Invalid") and seen[4].startswith("Invalid")
    assert r["feasible"] == ["W-A", "W-B"] and r["challenged"] == [] and r["usage"]["stopped"] == "final answer"


def test_provider_failure_retries_are_bounded_then_cooldown_then_fallback_mock(demo, model):
    t = model(lambda messages: 503)
    r1 = demo.post("/ask", {"question": Q}).json()
    assert len(t.requests) == config.get_settings().llm_retries + 1 == 3
    assert r1["investigator"] == "deterministic-policy" and "provider is unavailable" in r1["notice"] and r1["feasible"] == ["W-A", "W-B"]
    demo.post("/ask", {"question": Q})
    assert len(t.requests) == 6
    r3 = demo.post("/ask", {"question": Q}).json()
    assert len(t.requests) == 6 and "cooling down" in r3["notice"], "after repeated failures no request is sent during the cooldown"
    providers.reset_breakers()
    t2 = model(lambda messages: 401)
    r4 = demo.post("/ask", {"question": Q}).json()
    assert len(t2.requests) == 1 and "credentials rejected" in r4["notice"], "a rejected key is not retried"


def test_token_ceiling_and_step_budget_stop_the_loop_mock(demo, model, monkeypatch):
    t = model(lambda messages: {"tool": "get_oee", "args": {}, "why": "again"})
    r = demo.post("/ask", {"question": Q}).json()
    assert len(t.requests) == config.get_settings().llm_max_steps == 6 and r["usage"]["stopped"] == "step budget reached"
    assert "did not reach an answer" in r["notice"] and r["feasible"] == ["W-A", "W-B"]
    monkeypatch.setattr(config.get_settings(), "llm_token_ceiling", 200)
    t2 = model(lambda messages: {"tool": "get_oee", "args": {}, "why": "again"})
    r2 = demo.post("/ask", {"question": Q}).json()
    assert len(t2.requests) == 2 and "token ceiling" in r2["usage"]["stopped"]


def test_no_model_call_without_configuration_consent_or_in_offline_mode(demo, model, monkeypatch):
    t = model(adaptive_brain)
    demo.c.patch(demo.url(""), json={"policy": {"allow_model_data": False}}, headers=demo.h("admin"))
    r = demo.post("/ask", {"question": Q}).json()
    assert t.requests == [] and "not authorised" in r["notice"] and r["investigator"] == "deterministic-policy"
    demo.c.patch(demo.url(""), json={"policy": {"allow_model_data": True}}, headers=demo.h("admin"))
    demo.c.patch(demo.url(""), json={"mode": "offline"}, headers=demo.h())
    r = demo.post("/ask", {"question": Q}).json()
    assert t.requests == [] and r["notice"] is None
    demo.c.patch(demo.url(""), json={"mode": "assisted"}, headers=demo.h())
    monkeypatch.setattr(ask_mod.providers, "get_provider", lambda *a, **k: None)
    assert "no model provider is configured" in demo.post("/ask", {"question": Q}).json()["notice"]


def test_offline_path_makes_no_network_request_at_all(demo, monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("network access in offline mode")

    for target in ("socket.create_connection", "socket.getaddrinfo", "socket.socket.connect", "socket.socket.connect_ex"):
        monkeypatch.setattr(target, forbidden)
    run = demo.run()
    assert run["status"] == "completed"
    demo.delay_part()
    assert demo.post("/ask", {"question": Q}).json()["feasible"] == ["W-B"]
    did = demo.run()["result"]["draft_id"]
    assert demo.get(f"/drafts/{did}/export?format=csv").status_code == 200


def test_replay_provider_is_labelled_replay(demo, tmp_path, monkeypatch):
    f = tmp_path / "replay.json"
    f.write_text(json.dumps({"note": "recorded fixture for tests", "responses": [
        {"tool": "evaluate_slots", "args": {}, "why": "recorded"},
        {"final": {"claims": [{"text": "Window W-B (15:30–16:30) is feasible.", "evidence": ["E1"]}], "feasible_slots": ["W-A", "W-B"]}}]}))
    s = config.get_settings()
    monkeypatch.setattr(s, "llm_provider", "replay")
    monkeypatch.setattr(s, "replay_file", str(f))
    demo.c.patch(demo.url(""), json={"mode": "assisted"}, headers=demo.h())
    r = demo.post("/ask", {"question": Q}).json()
    assert r["investigator"] == "replay" and r["usage"]["label"] == "replay" and r["usage"]["model"] == "recorded-fixture"
    assert {x["label"] for x in r["trace"]} == {"replay", "verifier"}
    st = providers.status()
    assert st["label"] == "replay" and st["live_verified"] is False


def test_provider_status_never_exposes_the_key(client, monkeypatch):
    s = config.get_settings()
    monkeypatch.setattr(s, "llm_provider", "groq")
    monkeypatch.setattr(s, "groq_key", "gsk_supersecretvalue1234")
    meta = client.get("/api/meta").text
    assert "gsk_supersecret" not in meta and '"configured":true' in meta.replace(" ", "") and '"price":"unknown"' in meta.replace(" ", "")
    assert "gsk_supersecret" not in repr(s)
