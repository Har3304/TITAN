"""Unit normalisation, grid alignment and missing-telemetry detection."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

VERSION = "telemetry/1"

# quantity -> canonical unit, and converters from accepted units into the canonical one
CANONICAL = {"vibration_velocity": "mm/s", "temperature": "degC", "pressure": "kPa", "current": "A", "speed": "rpm"}
_CONVERT = {
    ("vibration_velocity", "mm/s"): lambda v: v,
    ("vibration_velocity", "in/s"): lambda v: v * 25.4,
    ("vibration_velocity", "m/s"): lambda v: v * 1000.0,
    ("temperature", "degC"): lambda v: v,
    ("temperature", "degF"): lambda v: (v - 32.0) * 5.0 / 9.0,
    ("temperature", "K"): lambda v: v - 273.15,
    ("pressure", "kPa"): lambda v: v,
    ("pressure", "bar"): lambda v: v * 100.0,
    ("pressure", "psi"): lambda v: v * 6.894757,
    ("current", "A"): lambda v: v,
    ("speed", "rpm"): lambda v: v,
}
_ALIASES = {"c": "degC", "°c": "degC", "degc": "degC", "f": "degF", "°f": "degF", "degf": "degF", "k": "K",
            "mm/s": "mm/s", "in/s": "in/s", "ips": "in/s", "m/s": "m/s", "kpa": "kPa", "bar": "bar", "psi": "psi",
            "a": "A", "rpm": "rpm"}


def normalise_unit(unit: str) -> str | None:
    return _ALIASES.get(unit.strip().lower())


def to_canonical(quantity: str, unit: str, value: float) -> float:
    u = normalise_unit(unit)
    fn = _CONVERT.get((quantity, u or ""))
    if fn is None:
        raise ValueError(f"unit '{unit}' is not valid for {quantity}")
    return fn(value)


@dataclass(frozen=True)
class Gap:
    start: datetime
    end: datetime

    @property
    def minutes(self) -> float:
        return (self.end - self.start).total_seconds() / 60


def find_gaps(timestamps: list[datetime], start: datetime, end: datetime, interval_s: int, tolerance: float = 1.5) -> list[Gap]:
    """Intervals inside [start, end) with no sample. A gap is reported when the distance between
    consecutive samples exceeds ``tolerance`` sample intervals. The gap spans the first missing
    sample time to the next present sample, so it is a statement about missing DATA, not about the
    machine."""
    step = timedelta(seconds=interval_s)
    limit = step * tolerance
    ts = sorted(t for t in timestamps if start <= t < end)
    gaps: list[Gap] = []
    if not ts:
        return [Gap(start, end)] if end > start else []
    if ts[0] - start >= limit:
        gaps.append(Gap(start, ts[0]))
    for a, b in zip(ts, ts[1:], strict=False):
        if b - a > limit:
            gaps.append(Gap(a + step, b))
    if end - ts[-1] > limit:
        gaps.append(Gap(ts[-1] + step, end))
    return gaps


def align(points: list[tuple[datetime, float]], start: datetime, end: datetime, interval_s: int) -> list[float | None]:
    """Resample to a fixed grid: last sample inside each bucket, None where the bucket is empty.
    Nothing is interpolated: a missing value stays missing."""
    n = max(0, int((end - start).total_seconds() // interval_s))
    out: list[float | None] = [None] * n
    for t, v in points:
        i = int((t - start).total_seconds() // interval_s)
        if 0 <= i < n:
            out[i] = v
    return out
