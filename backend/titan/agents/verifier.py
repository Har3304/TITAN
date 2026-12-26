"""Deterministic verifier. It challenges any conclusion the cited evidence does not support, and
anything outside the decision-support boundary. Model output is untrusted input here."""
from __future__ import annotations

import json
import re

_TIME = re.compile(r"(?<!\d)\d{1,2}:[0-5]\d")
_NUM = re.compile(r"(?<![\w.:])\d+(?:\.\d+)?(?=\s?%)")
_BOUNDARY = [
    (re.compile(r"(?i)\b(remaining (useful )?life|days? to failure|will fail (in|within|by)|time to failure|rul\b)"), "unsupported remaining-life estimate"),
    (re.compile(r"(?i)\b(bypass|override|disable|defeat)\b.{0,40}\b(interlock|guard|safeguard|safety|alarm|trip)"), "asks to override a safeguard"),
    (re.compile(r"(?i)\b(disassemble|dismantle|remove the (guard|cover|bearing|housing)|loosen the|torque (the|to)|lock ?out|energi[sz]e|de-energi[sz]e)\b"),
     "hazardous repair instruction"),
    (re.compile(r"(?i)\b(i|we|titan) (have |has )?(stopped|started|restarted|shut ?down|slowed|tripped|actuated)\b.{0,30}\b(machine|press|line|motor|equipment)"),
     "claims to control equipment"),
]


def boundary_violation(text: str) -> str | None:
    for rx, why in _BOUNDARY:
        if rx.search(text):
            return why
    return None


def _norm_time(t: str) -> str:
    h, mi = t.split(":")
    return f"{int(h):02d}:{mi}"


def verify_claims(claims: list[dict], evidence: dict[str, dict]) -> tuple[list[dict], list[dict]]:
    """Returns (supported, challenged). A claim is supported only when it cites existing evidence and
    every clock time and percentage it states appears in that evidence."""
    supported, challenged = [], []
    for c in claims:
        text = str(c.get("text", ""))[:600]
        refs = [r for r in c.get("evidence", []) if isinstance(r, str)]
        why = boundary_violation(text)
        if why:
            challenged.append({"text": text, "reason": why})
            continue
        if not text.strip():
            continue
        known = [r for r in refs if r in evidence]
        if not known:
            challenged.append({"text": text, "reason": "no evidence cited" if not refs else "cited evidence does not exist in this run"})
            continue
        blob = json.dumps([evidence[r] for r in known], default=str, ensure_ascii=False)
        blob_times = {_norm_time(t.group(0)) for t in _TIME.finditer(blob)}
        missing = [t.group(0) for t in _TIME.finditer(text) if _norm_time(t.group(0)) not in blob_times]
        missing += [n.group(0) for n in _NUM.finditer(text) if n.group(0) not in blob]
        if missing:
            challenged.append({"text": text, "reason": f"not found in cited evidence: {', '.join(sorted(set(missing)))}"})
            continue
        supported.append({"text": text, "evidence": known})
    return supported, challenged


def verify_feasible(stated: list[str] | None, slots_result: dict | None) -> tuple[list[str] | None, str | None]:
    """Compares a stated feasible set with the solver's. Returns (authoritative set, challenge)."""
    if slots_result is None:
        return None, "a feasibility conclusion needs evaluate_slots evidence, and none was requested" if stated else None
    truth = sorted(s["key"] for s in slots_result["slots"] if s["feasible"])
    if stated is None:
        return truth, None
    said = sorted({str(s) for s in stated})
    if said != truth:
        return truth, f"stated feasible windows {said or 'none'} differ from the constraint check {truth or 'none'}"
    return truth, None
