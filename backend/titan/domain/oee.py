"""OEE arithmetic in exact rationals. Rounding happens only at presentation (``pct``).

Definitions (minutes and units):
  availability = running / planned
  performance  = ideal_cycle * total / running
  quality      = good / total
  OEE          = availability * performance * quality
               = good * ideal_cycle / planned      (identity used as the independent cross-check)
Zero planned time is UNDEFINED, never 0 % and never 100 %.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

VERSION = "oee/1"
Number = int | float | str | Fraction


def _frac(x: Number, name: str) -> Fraction:
    if isinstance(x, bool):
        raise ValueError(f"{name} must be a number")
    try:
        f = Fraction(str(x)) if not isinstance(x, Fraction) else x
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError(f"{name} must be a finite number") from exc
    return f


def pct(x: Fraction | None, places: int = 2) -> str | None:
    """Presentation rounding: half-up on the exact value."""
    if x is None:
        return None
    q = Decimal(1).scaleb(-places)
    d = (Decimal(x.numerator) * 100 / Decimal(x.denominator)).quantize(q, rounding=ROUND_HALF_UP)
    return f"{d}"


@dataclass(frozen=True)
class OeeResult:
    status: str  # ok | undefined | invalid
    availability: Fraction | None = None
    performance: Fraction | None = None
    quality: Fraction | None = None
    oee: Fraction | None = None
    identity: Fraction | None = None  # good * ideal / planned
    cross_check_ok: bool | None = None
    reasons: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    losses_min: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        def f(x: Fraction | None) -> dict | None:
            return None if x is None else {"num": x.numerator, "den": x.denominator, "pct": pct(x)}

        return {
            "status": self.status,
            "availability": f(self.availability),
            "performance": f(self.performance),
            "quality": f(self.quality),
            "oee": f(self.oee),
            "identity": f(self.identity),
            "cross_check_ok": self.cross_check_ok,
            "reasons": list(self.reasons),
            "warnings": list(self.warnings),
            "losses_min": self.losses_min,
            "version": VERSION,
        }


def compute_oee(planned_min: Number, running_min: Number, ideal_cycle_min: Number, total: Number, good: Number) -> OeeResult:
    try:
        planned, running = _frac(planned_min, "planned_min"), _frac(running_min, "running_min")
        ideal, tot, gd = _frac(ideal_cycle_min, "ideal_cycle_min"), _frac(total, "total"), _frac(good, "good")
    except ValueError as exc:
        return OeeResult(status="invalid", reasons=(str(exc),))
    reasons: list[str] = []
    if planned < 0 or running < 0 or tot < 0 or gd < 0:
        reasons.append("negative input")
    if ideal <= 0:
        reasons.append("ideal cycle must be greater than zero")
    if tot.denominator != 1 or gd.denominator != 1:
        reasons.append("unit counts must be whole numbers")
    if gd > tot:
        reasons.append("good units exceed total units")
    if running > planned and planned >= 0:
        reasons.append("running time exceeds planned time")
    if reasons:
        return OeeResult(status="invalid", reasons=tuple(reasons))
    if planned == 0:
        return OeeResult(status="undefined", reasons=("planned time is zero, so OEE is undefined",))

    warnings: list[str] = []
    availability = running / planned
    performance = (ideal * tot / running) if running > 0 else None
    quality = (gd / tot) if tot > 0 else None
    identity = gd * ideal / planned
    if running == 0 and tot > 0:
        return OeeResult(status="invalid", reasons=("units were counted while running time is zero",))
    if performance is None:
        warnings.append("performance is undefined because running time is zero")
    if quality is None:
        warnings.append("quality is undefined because no units were produced")
    if performance is not None and performance > 1:
        warnings.append("performance above 100 %: the ideal cycle is probably too long")
    product = availability * performance * quality if performance is not None and quality is not None else None
    oee = product if product is not None else identity  # identity is 0 in every degenerate case
    losses = {
        "availability": float(planned - running),
        "performance": float(running - ideal * tot),
        "quality": float((tot - gd) * ideal),
    }
    return OeeResult(
        status="ok", availability=availability, performance=performance, quality=quality, oee=oee, identity=identity,
        cross_check_ok=(product == identity) if product is not None else None,
        warnings=tuple(warnings), losses_min=losses,
    )
