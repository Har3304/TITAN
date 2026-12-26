"""Time-split anomaly baseline and the fixed-threshold comparison method.

Baseline: robust location/scale (median, MAD) of a median-filtered, exponentially weighted mean, fitted ONLY on
samples before the split time. An alarm needs ``persist`` consecutive scored samples above ``k``.
Missing samples are never scored, and the smoother restarts after a gap so stale state cannot turn
a telemetry outage into an alarm.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

VERSION = "anomaly/2"
MIN_TRAIN = 120


@dataclass(frozen=True)
class Baseline:
    median: float
    scale: float
    alpha: float
    k: float
    persist: int
    n_train: int

    def as_dict(self) -> dict:
        return {"median": self.median, "scale": self.scale, "alpha": self.alpha, "k": self.k, "persist": self.persist,
                "n_train": self.n_train, "version": VERSION}


@dataclass(frozen=True)
class Alarm:
    start_idx: int  # first index of the run that crossed the limit
    confirm_idx: int  # index where the alarm was raised (after persistence)
    end_idx: int
    peak: float
    method: str


def _ewma(values: list[float | None], alpha: float) -> list[float | None]:
    """Median-of-3 then exponential smoothing. The median removes single-sample spikes, which would
    otherwise linger in the smoother long enough to look persistent."""
    out: list[float | None] = []
    state: float | None = None
    recent: list[float] = []
    for v in values:
        if v is None:
            state, recent = None, []  # restart after missing telemetry
            out.append(None)
            continue
        recent = [*recent[-2:], v]
        x = sorted(recent)[len(recent) // 2] if len(recent) == 3 else min(recent)
        state = x if state is None else alpha * x + (1 - alpha) * state
        out.append(state)
    return out


def train(values: list[float | None], alpha: float = 0.3, k: float = 5.0, persist: int = 3) -> Baseline | None:
    """Returns None when there is not enough history: the caller must surface that, not guess."""
    sm = np.array([v for v in _ewma(values, alpha) if v is not None], dtype=float)
    if sm.size < MIN_TRAIN:
        return None
    med = float(np.median(sm))
    mad = float(np.median(np.abs(sm - med)))
    scale = 1.4826 * mad
    if scale <= 1e-9:
        scale = float(np.std(sm)) or 1e-6
    return Baseline(median=med, scale=scale, alpha=alpha, k=k, persist=persist, n_train=int(sm.size))


def score(baseline: Baseline, values: list[float | None]) -> list[float | None]:
    return [None if v is None else (v - baseline.median) / baseline.scale for v in _ewma(values, baseline.alpha)]


def _runs(flags: list[bool | None], persist: int, peaks: list[float | None], method: str) -> list[Alarm]:
    alarms: list[Alarm] = []
    run_start: int | None = None
    for i, f in enumerate([*flags, False]):
        if f:
            if run_start is None:
                run_start = i
        else:
            if run_start is not None and i - run_start >= persist:
                seg = [p for p in peaks[run_start:i] if p is not None]
                alarms.append(Alarm(run_start, run_start + persist - 1, i - 1, max(seg) if seg else 0.0, method))
            run_start = None  # a missing sample (None) also ends the run
    return alarms


def detect(baseline: Baseline, values: list[float | None]) -> list[Alarm]:
    sc = score(baseline, values)
    flags = [None if s is None else s >= baseline.k for s in sc]
    return _runs(flags, baseline.persist, sc, "baseline")


def detect_fixed(limit: float, values: list[float | None]) -> list[Alarm]:
    flags = [None if v is None else v >= limit for v in values]
    return _runs(flags, 1, values, "fixed-threshold")
