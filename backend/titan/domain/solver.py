"""A small finite-domain constraint solver for inspection windows.

Variables: ``start`` (candidate window) and ``tech`` (technician). Constraints are named predicates
that return a violation or None. The search is exhaustive (domains are tiny), so every candidate
gets a full explanation, and the recommendation minimises lost planned output, then start time.
Nothing here schedules or actuates anything: the output is a proposal.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from fractions import Fraction

VERSION = "solver/1"
Interval = tuple[datetime, datetime]


def overlap_min(a: Interval, b: Interval) -> Fraction:
    s, e = max(a[0], b[0]), min(a[1], b[1])
    return Fraction(int((e - s).total_seconds()), 60) if e > s else Fraction(0)


def subtract(base: list[Interval], cuts: list[Interval]) -> list[Interval]:
    out = list(base)
    for c in cuts:
        nxt: list[Interval] = []
        for s, e in out:
            if c[1] <= s or c[0] >= e:
                nxt.append((s, e))
                continue
            if c[0] > s:
                nxt.append((s, c[0]))
            if c[1] < e:
                nxt.append((c[1], e))
        out = nxt
    return out


@dataclass(frozen=True)
class Candidate:
    key: str
    start: datetime
    end: datetime


@dataclass(frozen=True)
class PartReq:
    sku: str
    known: bool
    qty_required: int = 1
    on_hand: int = 0
    eta: datetime | None = None


@dataclass(frozen=True)
class TechWindow:
    key: str
    qualification: str
    start: datetime
    end: datetime


@dataclass(frozen=True)
class CommitmentReq:
    key: str
    units_due: int
    due_at: datetime


@dataclass
class Problem:
    candidates: list[Candidate]
    shift: Interval
    ideal_cycle_min: Fraction
    part: PartReq | None = None
    qualification: str = ""
    technicians: list[TechWindow] = field(default_factory=list)
    busy: dict[str, list[Interval]] = field(default_factory=dict)  # technician key -> booked intervals
    asset_busy: list[Interval] = field(default_factory=list)  # other work on the same asset
    stops: list[Interval] = field(default_factory=list)  # known non-productive time
    commitments: list[CommitmentReq] = field(default_factory=list)
    quality_ratio: Fraction = Fraction(1)
    deadline: datetime | None = None


@dataclass(frozen=True)
class Violation:
    code: str
    message: str
    data: dict


@dataclass
class Verdict:
    key: str
    start: datetime
    end: datetime
    feasible: bool
    technician: str | None
    violations: list[Violation]
    lost_units: Fraction
    lost_minutes: Fraction

    def as_dict(self) -> dict:
        return {
            "key": self.key, "start": self.start.isoformat(), "end": self.end.isoformat(), "feasible": self.feasible,
            "technician": self.technician,
            "violations": [{"code": v.code, "message": v.message, "data": v.data} for v in self.violations],
            "lost_units": float(self.lost_units), "lost_minutes": float(self.lost_minutes),
        }


def _hm(t: datetime) -> str:
    return t.strftime("%H:%M")


def productive(problem: Problem) -> list[Interval]:
    return subtract([problem.shift], problem.stops)


def lost_minutes(problem: Problem, c: Candidate) -> Fraction:
    return sum((overlap_min((c.start, c.end), p) for p in productive(problem)), Fraction(0))


# ---- constraints on the window alone -------------------------------------------------------------
def c_order(p: Problem, c: Candidate) -> Violation | None:
    if c.end <= c.start:
        return Violation("window_invalid", "The window ends before it starts.", {})
    return None


def c_shift(p: Problem, c: Candidate) -> Violation | None:
    if c.start < p.shift[0] or c.end > p.shift[1]:
        return Violation("outside_shift", f"Outside the shift {_hm(p.shift[0])}–{_hm(p.shift[1])}.", {})
    return None


def c_part(p: Problem, c: Candidate) -> Violation | None:
    if p.part is None:
        return None
    if not p.part.known:
        return Violation("part_unknown", f"Part {p.part.sku} is not in inventory data.", {"sku": p.part.sku})
    if p.part.on_hand >= p.part.qty_required:
        return None
    if p.part.eta is None:
        return Violation("part_missing", f"Part {p.part.sku} is out of stock with no arrival date.", {"sku": p.part.sku})
    if p.part.eta > c.start:
        return Violation("part_missing", f"Part {p.part.sku} arrives {_hm(p.part.eta)}, after the window starts {_hm(c.start)}.",
                         {"sku": p.part.sku, "eta": p.part.eta.isoformat()})
    return None


def c_deadline(p: Problem, c: Candidate) -> Violation | None:
    if p.deadline is not None and c.end > p.deadline:
        return Violation("past_deadline", f"Ends after the inspection deadline {_hm(p.deadline)}.", {"deadline": p.deadline.isoformat()})
    return None


def c_asset(p: Problem, c: Candidate) -> Violation | None:
    for iv in p.asset_busy:
        if overlap_min((c.start, c.end), iv) > 0:
            return Violation("asset_busy", f"Overlaps other work on this asset {_hm(iv[0])}–{_hm(iv[1])}.", {})
    return None


def c_commitments(p: Problem, c: Candidate) -> Violation | None:
    for cm in p.commitments:
        horizon = (p.shift[0], min(cm.due_at, p.shift[1]))
        if horizon[1] <= horizon[0]:
            continue
        prod = subtract([horizon], [*p.stops, (c.start, c.end)])
        minutes = sum((overlap_min(iv, horizon) for iv in prod), Fraction(0))
        expected = minutes / p.ideal_cycle_min * p.quality_ratio
        if expected < cm.units_due:
            return Violation("commitment_at_risk",
                             f"Commitment {cm.key}: {float(expected):.0f} good units expected by {_hm(cm.due_at)}, {cm.units_due} due.",
                             {"commitment": cm.key, "expected_units": float(expected), "units_due": cm.units_due})
    return None


WINDOW_CONSTRAINTS: list[Callable[[Problem, Candidate], Violation | None]] = [c_order, c_shift, c_part, c_deadline, c_asset, c_commitments]


# ---- constraint on (window, technician) -----------------------------------------------------------
def tech_ok(p: Problem, c: Candidate, t: TechWindow) -> bool:
    if p.qualification and t.qualification != p.qualification:
        return False
    if not (t.start <= c.start and t.end >= c.end):
        return False
    return all(overlap_min((c.start, c.end), b) == 0 for b in p.busy.get(t.key, []))


def evaluate(problem: Problem, c: Candidate) -> Verdict:
    violations = [v for v in (fn(problem, c) for fn in WINDOW_CONSTRAINTS) if v is not None]
    tech: str | None = None
    if problem.technicians or problem.qualification:
        fits = sorted(t.key for t in problem.technicians if tech_ok(problem, c, t))
        if fits:
            tech = fits[0]
        else:
            need = problem.qualification or "any"
            violations.append(Violation("no_technician", f"No technician qualified for '{need}' is free for the whole window.", {"qualification": need}))
    lm = lost_minutes(problem, c) if c.end > c.start else Fraction(0)
    return Verdict(c.key, c.start, c.end, not violations, tech, violations, lm / problem.ideal_cycle_min, lm)


@dataclass
class Solution:
    verdicts: list[Verdict]
    recommended: str | None

    def as_dict(self) -> dict:
        return {"verdicts": [v.as_dict() for v in self.verdicts], "recommended": self.recommended, "version": VERSION}


def solve(problem: Problem) -> Solution:
    verdicts = [evaluate(problem, c) for c in sorted(problem.candidates, key=lambda c: (c.start, c.key))]
    feasible = sorted((v for v in verdicts if v.feasible), key=lambda v: (v.lost_units, v.start, v.key))
    return Solution(verdicts, feasible[0].key if feasible else None)
