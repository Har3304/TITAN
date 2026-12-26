"""Pure domain functions: OEE arithmetic, telemetry gaps, anomaly baseline, constraint solver."""
from datetime import datetime, timedelta
from fractions import Fraction

import pytest

from titan.domain import anomaly, oee, solver, telemetry

T0 = datetime(2026, 12, 14, 8, 30)


def at(hm: str) -> datetime:
    return datetime(2026, 12, 14, int(hm[:2]), int(hm[3:]))


def test_oee_is_exact_and_rounded_only_for_display():
    r = oee.compute_oee(480, 420, 1, 400, 380)
    assert r.oee == Fraction(19, 24) and r.identity == r.oee and r.cross_check_ok
    assert (r.availability, r.performance, r.quality) == (Fraction(7, 8), Fraction(20, 21), Fraction(19, 20))
    assert oee.pct(r.oee) == "79.17" and oee.pct(Fraction(1, 8), 1) == "12.5" and oee.pct(Fraction(5, 1000), 2) == "0.50"
    assert sum(r.losses_min.values()) == 480 - 380 * 1


@pytest.mark.parametrize("args,status", [
    ((0, 0, 1, 0, 0), "undefined"), ((480, 420, 0, 400, 380), "invalid"), ((480, 500, 1, 400, 380), "invalid"),
    ((480, 420, 1, 380, 400), "invalid"), ((-1, 0, 1, 0, 0), "invalid"), ((480, 0, 1, 5, 5), "invalid"),
    ((480, "nan", 1, 1, 1), "invalid"), ((480, 420, 1, 400.5, 380), "invalid"), ((480, True, 1, 1, 1), "invalid"),
])
def test_oee_boundaries(args, status):
    r = oee.compute_oee(*args)
    assert r.status == status and r.oee is None and r.reasons


def test_oee_degenerate_but_defined_cases():
    assert oee.compute_oee(480, 0, 1, 0, 0).oee == 0  # planned but never ran
    r = oee.compute_oee(480, 420, 1, 0, 0)
    assert r.oee == 0 and r.quality is None and r.warnings
    fast = oee.compute_oee(480, 400, 2, 250, 250)
    assert fast.performance > 1 and any("ideal cycle" in w for w in fast.warnings)
    assert oee.compute_oee(480, 480, "0.5", 960, 960).oee == 1


def test_units_are_normalised_and_unknown_units_rejected():
    assert telemetry.to_canonical("temperature", "degF", 212) == pytest.approx(100)
    assert telemetry.to_canonical("vibration_velocity", "in/s", 0.1) == pytest.approx(2.54)
    with pytest.raises(ValueError):
        telemetry.to_canonical("temperature", "mm/s", 1)


def test_gap_detection_and_alignment_never_interpolate():
    ts = [T0 + timedelta(minutes=i) for i in range(60) if not 20 <= i < 35]
    gaps = telemetry.find_gaps(ts, T0, T0 + timedelta(minutes=60), 60)
    assert [(g.start, g.end, g.minutes) for g in gaps] == [(T0 + timedelta(minutes=20), T0 + timedelta(minutes=35), 15)]
    assert telemetry.find_gaps([], T0, T0 + timedelta(minutes=5), 60)[0].minutes == 5
    assert telemetry.find_gaps(ts[:20], T0, T0 + timedelta(minutes=60), 60)[0].start == T0 + timedelta(minutes=20)  # trailing gap
    assert telemetry.find_gaps([T0 + timedelta(minutes=i) for i in range(60) if i != 7], T0, T0 + timedelta(minutes=60), 60)[0].minutes == 1
    vals = telemetry.align([(t, 1.0) for t in ts], T0, T0 + timedelta(minutes=60), 60)
    assert vals[19] == 1.0 and vals[20] is None and vals[34] is None and vals[35] == 1.0


def test_anomaly_baseline_is_time_split_and_ignores_missing_samples():
    import math

    hist = [3 + 0.3 * math.sin(i / 6) for i in range(600)]
    base = anomaly.train(hist)
    assert base and base.n_train == 600
    assert anomaly.train(hist[:50]) is None, "too little history is reported, not papered over"
    shift = [3 + 0.3 * math.sin(i / 6) for i in range(200)]
    for i in range(60, 75):
        shift[i] = None  # outage
    for i in range(120, 160):
        shift[i] += 2.5  # fault
    alarms = anomaly.detect(base, shift)
    assert len(alarms) == 1 and 120 <= alarms[0].start_idx <= 124 and alarms[0].confirm_idx == alarms[0].start_idx + base.persist - 1
    assert all(s is None for s in anomaly.score(base, shift)[60:75])
    spike = list(hist[:200])
    spike[50] += 9  # a single sample does not persist
    assert anomaly.detect(base, spike) == []
    fixed = anomaly.detect_fixed(5.0, shift)
    assert [(a.start_idx, a.end_idx) for a in fixed] == [(120, 159)]
    assert anomaly.detect_fixed(100.0, shift) == []


def problem(**kw) -> solver.Problem:
    base = dict(candidates=[solver.Candidate("A", at("13:00"), at("14:00")), solver.Candidate("B", at("15:30"), at("16:30"))],
                shift=(at("08:30"), at("16:30")), ideal_cycle_min=Fraction(1), part=solver.PartReq("P", True, 1, 0, at("12:00")),
                qualification="vib", technicians=[solver.TechWindow("T1", "vib", at("08:30"), at("16:30"))])
    return solver.Problem(**{**base, **kw})


def codes(sol: solver.Solution) -> dict:
    return {v.key: [x.code for x in v.violations] for v in sol.verdicts}


def test_solver_part_delay_removes_only_the_window_before_arrival():
    assert codes(solver.solve(problem())) == {"A": [], "B": []}
    late = solver.solve(problem(part=solver.PartReq("P", True, 1, 0, at("15:00"))))
    assert codes(late) == {"A": ["part_missing"], "B": []} and late.recommended == "B"
    assert codes(solver.solve(problem(part=solver.PartReq("P", True, 1, 1, None)))) == {"A": [], "B": []}  # in stock
    assert codes(solver.solve(problem(part=solver.PartReq("P", False)))) == {"A": ["part_unknown"], "B": ["part_unknown"]}
    assert codes(solver.solve(problem(part=solver.PartReq("P", True, 2, 1, None)))) == {"A": ["part_missing"], "B": ["part_missing"]}


def test_solver_technician_deadline_asset_and_commitment_constraints():
    assert codes(solver.solve(problem(technicians=[solver.TechWindow("T1", "mech", at("08:30"), at("16:30"))]))) == {"A": ["no_technician"], "B": ["no_technician"]}
    assert codes(solver.solve(problem(busy={"T1": [(at("13:30"), at("13:45"))]}))) == {"A": ["no_technician"], "B": []}
    assert codes(solver.solve(problem(deadline=at("15:00")))) == {"A": [], "B": ["past_deadline"]}
    assert codes(solver.solve(problem(asset_busy=[(at("15:00"), at("15:45"))]))) == {"A": [], "B": ["asset_busy"]}
    tight = problem(commitments=[solver.CommitmentReq("C", 430, at("16:30"))])
    assert codes(solver.solve(tight)) == {"A": ["commitment_at_risk"], "B": ["commitment_at_risk"]}
    assert codes(solver.solve(problem(commitments=[solver.CommitmentReq("C", 420, at("16:30"))]))) == {"A": [], "B": []}  # exactly enough
    early = problem(commitments=[solver.CommitmentReq("C", 300, at("14:00"))])  # due before window B starts
    assert codes(solver.solve(early)) == {"A": ["commitment_at_risk"], "B": []}


def test_solver_prefers_the_window_that_loses_least_output():
    sol = solver.solve(problem(stops=[(at("15:30"), at("16:00"))]))
    lost = {v.key: v.lost_units for v in sol.verdicts}
    assert lost == {"A": 60, "B": 30} and sol.recommended == "B"
    assert solver.solve(problem(ideal_cycle_min=Fraction(2))).verdicts[0].lost_units == 30
    bad = solver.evaluate(problem(), solver.Candidate("X", at("14:00"), at("13:00")))
    assert not bad.feasible and bad.violations[0].code == "window_invalid"
    assert solver.evaluate(problem(), solver.Candidate("X", at("16:00"), at("17:00"))).violations[0].code == "outside_shift"
    assert solver.solve(problem(candidates=[])).recommended is None
