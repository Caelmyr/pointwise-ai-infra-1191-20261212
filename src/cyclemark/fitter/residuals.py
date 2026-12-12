"""Source-wise residual accounting for already fitted coefficients."""
from dataclasses import dataclass
from fractions import Fraction

from ..transport.contracts import wire_number


@dataclass
class Support:
    count: int = 0
    negative: int = 0
    positive: int = 0
    mass: Fraction = Fraction(0)
    signed: Fraction = Fraction(0)
    absolute: Fraction = Fraction(0)
    energy: Fraction = Fraction(0)
    worst: Fraction = Fraction(0)
    worst_key: str | None = None

    def append(self, residual, mass, key):
        absolute = abs(residual)
        self.count += 1
        self.mass += mass
        self.signed += mass*residual
        self.absolute += mass*absolute
        self.energy += mass*residual*residual
        if residual < 0:
            self.negative += 1
        if residual > 0:
            self.positive += 1
        if self.worst_key is None or absolute > self.worst or (absolute == self.worst and key < self.worst_key):
            self.worst = absolute
            self.worst_key = key

    def serialize(self):
        return {
            "count": self.count,
            "zero": self.count-self.positive-self.negative,
            "positive": self.positive,
            "negative": self.negative,
            "mass": wire_number(self.mass),
            "mean_error": wire_number(self.signed/self.mass) if self.mass else None,
            "mean_absolute_error": wire_number(self.absolute/self.mass) if self.mass else None,
            "mean_square_error": wire_number(self.energy/self.mass) if self.mass else None,
            "worst": wire_number(self.worst),
            "worst_position": self.worst_key,
        }


def _breakdown(rows, residual_of, *, state):
    if state is not None:
        return {"state": state, "sources": {}, "overall": None}
    sources = {}
    overall = Support()
    for row in rows:
        key = row.key.text()
        residual = residual_of(row)
        summary = sources.get(row.key.source)
        if summary is None:
            summary = sources[row.key.source] = Support()
        summary.append(residual, row.weight, key)
        overall.append(residual, row.weight, key)
    return {
        "state": "available",
        "overall": overall.serialize(),
        "sources": {name: report.serialize() for name, report in sorted(sources.items())},
    }


def breakdown(rows, fit):
    return _breakdown(
        rows,
        lambda row: row.y-row.x*fit.slope,
        state=None if fit.available else fit.reason,
    )


def joint_breakdown(rows, fit):
    return _breakdown(
        rows,
        lambda row: row.y-fit.first*row.x-fit.second*row.z,
        state=None if fit.available else fit.reason,
    )
