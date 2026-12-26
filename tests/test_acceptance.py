"""TITAN-01 / TITAN-02 / TITAN-04: the acceptance case, run through the public API.

Expected values come from spec/ACCEPTANCE_CASE.json and from arithmetic done HERE, never from the
service. The service is given only the case INPUTS.
"""
from __future__ import annotations

import csv
import io
import json
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from conftest import ACCEPTANCE, ROOT

IN, EXP = ACCEPTANCE["inputs"], ACCEPTANCE["expected"]


def scenario(**over) -> dict:
    keys = ("planned_min", "running_min", "ideal_cycle_min", "total", "good", "independent_counts", "gap", "anomaly", "part_eta", "slots")
    return {**{k: IN[k] for k in keys}, **over}


def independent_oee_pct(i: dict) -> str:
    """Derived in the test: good x ideal cycle / planned, half-up to 2 places."""
    v = Decimal(i["good"]) * Decimal(str(i["ideal_cycle_min"])) / Decimal(i["planned_min"]) * 100
    return str(v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def starts(slots: list[dict], feasible: bool) -> list[str]:
    return sorted(s["start"][11:16] for s in slots if s["feasible"] is feasible)


def test_expected_values_are_internally_consistent():
    assert independent_oee_pct(IN) == f"{EXP['oee_pct']:.2f}" == "79.17"


def test_titan01_oee_outage_anomaly_delay_export(demo):
    assert demo.post("/demo/reset", {"scenario": scenario()}).status_code == 200
    ov = demo.get("/overview").json()
    # OEE
    assert ov["kpi"]["result"]["status"] == "ok"
    assert ov["kpi"]["result"]["oee"]["pct"] == f"{EXP['oee_pct']:.2f}"
    assert ov["kpi"]["result"]["cross_check_ok"] is True
    assert ov["kpi"]["inputs"]["running_min"] == IN["running_min"] and ov["kpi"]["inputs"]["planned_min"] == IN["planned_min"]
    # sensor outage, then a later anomaly, kept apart
    vib = next(s for s in ov["telemetry"]["sensors"] if s["key"] == "PRESS-VIB")
    assert [(g["start"][11:16], g["end"][11:16]) for g in vib["gaps"]] == [tuple(IN["gap"])]
    assert len(vib["anomalies"]) == 1
    a = vib["anomalies"][0]
    assert IN["anomaly"] <= a["start"][11:16] <= "11:15", "anomaly must be found at or shortly after the injected onset"
    assert a["start"] >= vib["gaps"][0]["end"], "the anomaly is later than the outage"
    i0, i1 = [int((int(t[:2]) * 60 + int(t[3:])) - (8 * 60 + 30)) for t in IN["gap"]]
    assert all(v is None for v in vib["values"][i0:i1]) and vib["values"][i0 - 1] is not None and vib["values"][i1] is not None
    # before the delay both windows are open
    assert starts(ov["plan"]["slots"], True) == sorted(s[0] for s in IN["slots"])
    before = demo.run()
    assert before["status"] == "completed" and before["result"]["gaps"] >= 1 and before["result"]["anomalies"] == 1
    # delay the part
    demo.delay_part(IN["part_eta"][1])
    ov2 = demo.get("/overview?series=false").json()
    assert starts(ov2["plan"]["slots"], True) == EXP["after_delay"]
    assert starts(ov2["plan"]["slots"], False) == EXP["blocked"]
    blocked = next(s for s in ov2["plan"]["slots"] if not s["feasible"])
    assert [v["code"] for v in blocked["violations"]] == ["part_missing"]
    assert ov2["draft"]["outdated"] is True and ov2["run"]["current"] is False
    # rerun, then export a PROPOSED order for the surviving window
    after = demo.run()
    assert after["result"]["removed"] == [blocked["key"]] and len(after["result"]["feasible"]) == 1
    d = demo.get(f"/drafts/{after['result']['draft_id']}").json()
    assert d["body"]["window"]["start"][11:16] == EXP["after_delay"][0]
    assert [r["label"][:5] for r in d["body"]["removed_windows"]] == EXP["blocked"]
    for fmt in ("json", "csv", "html"):
        r = demo.get(f"/drafts/{d['id']}/export?format={fmt}")
        assert r.status_code == 200 and "PROPOSED" in r.text and "does not control equipment" in r.text
    exported = json.loads(demo.get(f"/drafts/{d['id']}/export?format=json").text)
    assert exported["status"] == "draft" and exported["body"]["window"]["label"].startswith(EXP["after_delay"][0])
    rows = list(csv.reader(io.StringIO(demo.get(f"/drafts/{d['id']}/export?format=csv").text)))
    assert ["OEE", "OEE %", f"{EXP['oee_pct']:.2f}"] in rows


def test_titan02_changed_evidence_changes_the_result(demo):
    """Changed-input regression: different counts and a different delay must move every output."""
    alt = scenario(total=410, good=369, running_min=432, part_eta=["12:00", "13:30"], slots=[["13:00", "14:00"], ["14:00", "15:00"], ["15:30", "16:30"]])
    assert demo.post("/demo/reset", {"scenario": alt}).status_code == 200
    ov = demo.get("/overview?series=false").json()
    assert ov["kpi"]["result"]["oee"]["pct"] == independent_oee_pct(alt) == "76.88"
    demo.delay_part("13:30")
    ov = demo.get("/overview?series=false").json()
    assert starts(ov["plan"]["slots"], True) == ["14:00", "15:30"] and starts(ov["plan"]["slots"], False) == ["13:00"]


def test_boundary_zero_planned_time_is_undefined(demo):
    demo.post("/demo/reset", {"scenario": scenario(planned_min=0, running_min=0, total=0, good=0)})
    ov = demo.get("/overview?series=false").json()
    assert ov["kpi"]["result"]["status"] == "undefined" and ov["kpi"]["result"]["oee"] is None
    run = demo.run()
    assert run["status"] == "completed" and run["result"]["oee"]["status"] == "undefined"
    ans = demo.post("/ask", {"question": "What is the OEE and does the cross-check agree?"}).json()
    assert "verify_oee" not in ans["tools"], "an undefined result is not cross-checked"
    assert any("undefined" in c["text"] for c in ans["answer"]) and not any("%" in c["text"] for c in ans["answer"])


def test_boundary_part_arrives_exactly_at_window_start(demo):
    demo.post("/demo/reset", {"scenario": scenario()})
    demo.delay_part("13:00")
    ov = demo.get("/overview?series=false").json()
    assert starts(ov["plan"]["slots"], True) == ["13:00", "15:30"], "arrival at the start minute is in time"
    demo.delay_part("13:01")
    assert starts(demo.get("/overview?series=false").json()["plan"]["slots"], True) == ["15:30"]


def test_boundary_window_past_shift_end_and_no_window_left(demo):
    demo.post("/demo/reset", {"scenario": scenario(slots=[["13:00", "14:00"], ["16:00", "17:00"]])})
    demo.delay_part("15:00")
    ov = demo.get("/overview?series=false").json()
    assert starts(ov["plan"]["slots"], True) == []
    codes = {s["start"][11:16]: [v["code"] for v in s["violations"]] for s in ov["plan"]["slots"]}
    assert codes["13:00"] == ["part_missing"] and "outside_shift" in codes["16:00"]
    run = demo.run()
    d = demo.get(f"/drafts/{run['result']['draft_id']}").json()
    assert d["slot_key"] is None and demo.post(f"/drafts/{d['id']}/submit").status_code == 409


def test_missing_dependency_no_history_means_no_baseline_not_a_guess(demo):
    demo.post("/demo/reset", {"scenario": scenario(history_shifts=0)})
    vib = next(s for s in demo.get("/overview?series=false").json()["telemetry"]["sensors"] if s["key"] == "PRESS-VIB")
    assert vib["baseline"] is None and vib["baseline_status"].startswith("unavailable") and vib["anomalies"] == []
    assert vib["gaps"], "gaps are still reported without a baseline"
    run = demo.run()
    assert run["result"]["state"] == "partial" and run["result"]["steps"]["monitor"] == "partial"


def test_adversarial_scenario_input_is_rejected(demo):
    for bad in (scenario(good=500), scenario(gap=["10:15", "10:00"]), scenario(slots=[["25:00", "26:00"]]), scenario(planned_min=-5),
                {**scenario(), "expected": {"oee_pct": 99}}, scenario(anomaly="<script>alert(1)</script>")):
        r = demo.post("/demo/reset", {"scenario": bad})
        if r.status_code == 200:  # accepted inputs must still yield an honest, non-ok result
            assert demo.get("/overview?series=false").json()["kpi"]["result"]["status"] != "ok"
        else:
            assert r.status_code == 422
    assert demo.post("/demo/reset", {}).status_code == 200  # one-click reset restores the default case
    assert demo.get("/overview?series=false").json()["kpi"]["result"]["oee"]["pct"] == "79.17"


def test_expected_values_never_reach_the_runtime():
    """The application package must not read the acceptance file or contain its expected numbers."""
    for f in (ROOT / "backend" / "titan").rglob("*.py"):
        src = f.read_text(encoding="utf-8")
        assert "ACCEPTANCE" not in src and "79.17" not in src and "after_delay" not in src, f
    for f in (ROOT / "frontend" / "src").rglob("*.ts*"):
        src = Path(f).read_text(encoding="utf-8")
        assert "79.17" not in src and "ACCEPTANCE_CASE" not in src, f
