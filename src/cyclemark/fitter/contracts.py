"""Versioned fit inputs and stable, exact report contracts."""
from dataclasses import dataclass
from fractions import Fraction

from ..transport.contracts import LayoutError, exact, wire_number


@dataclass(frozen=True)
class Domain:
    axis: Fraction
    side: Fraction

    @classmethod
    def parse(cls, payload):
        if not isinstance(payload, dict):
            raise LayoutError("feature limits must be an object")
        axis, side = (exact(payload.get(name), f"{name} limit") for name in ("axis", "side"))
        if min(axis, side) <= 0:
            raise LayoutError("feature limits must be positive")
        return cls(axis, side)

    @classmethod
    def from_wire(cls, payload):
        return cls(Fraction(payload["axis"]), Fraction(payload["side"]))

    def contains(self, axis, side):
        return abs(axis) <= self.axis and abs(side) <= self.side

    def to_wire(self):
        return {"axis": wire_number(self.axis), "side": wire_number(self.side)}


@dataclass(frozen=True)
class AxisMoments:
    count: int = 0
    mass: Fraction = Fraction(0)
    xx: Fraction = Fraction(0)
    xy: Fraction = Fraction(0)
    yy: Fraction = Fraction(0)

    def add(self, point):
        x, y, w = point.x, point.y, point.weight
        return AxisMoments(self.count+1, self.mass+w, self.xx+w*x*x, self.xy+w*x*y, self.yy+w*y*y)

    def merge(self, other):
        return AxisMoments(
            self.count+other.count, self.mass+other.mass, self.xx+other.xx,
            self.xy+other.xy, self.yy+other.yy,
        )

    def to_wire(self):
        return {"rows": self.count, **{
            field: wire_number(getattr(self, field)) for field in ("mass", "xx", "xy", "yy")
        }}


@dataclass(frozen=True)
class JointMoments:
    """Weighted sums shared by the axis and joint normal equations."""

    count: int = 0
    mass: Fraction = Fraction(0)
    xx: Fraction = Fraction(0)
    xz: Fraction = Fraction(0)
    zz: Fraction = Fraction(0)
    xy: Fraction = Fraction(0)
    zy: Fraction = Fraction(0)
    yy: Fraction = Fraction(0)

    def add(self, point):
        x, z, y, w = point.x, point.z, point.y, point.weight
        return JointMoments(
            self.count+1, self.mass+w,
            self.xx+w*x*x, self.xz+w*x*z, self.zz+w*z*z,
            self.xy+w*x*y, self.zy+w*z*y, self.yy+w*y*y,
        )

    def merge(self, other):
        return JointMoments(
            self.count+other.count, self.mass+other.mass,
            self.xx+other.xx, self.xz+other.xz, self.zz+other.zz,
            self.xy+other.xy, self.zy+other.zy, self.yy+other.yy,
        )

    def to_wire(self):
        return {"rows": self.count, **{
            field: wire_number(getattr(self, field))
            for field in ("mass", "xx", "xz", "zz", "xy", "zy", "yy")
        }}


@dataclass(frozen=True)
class AxisFit:
    slope: Fraction | None
    training_error: Fraction | None
    square_loss: Fraction | None
    moments: AxisMoments
    reason: str | None

    @property
    def available(self):
        return self.slope is not None

    def to_wire(self):
        return {
            "model": "axis",
            "available": self.available,
            "reason": self.reason,
            "moments": self.moments.to_wire(),
            **{
                name: None if getattr(self, name) is None else wire_number(getattr(self, name))
                for name in ("slope", "training_error", "square_loss")
            },
        }


@dataclass(frozen=True)
class JointFit:
    first: Fraction | None
    second: Fraction | None
    training_error: Fraction | None
    square_loss: Fraction | None
    moments: JointMoments
    reason: str | None
    determinant: Fraction | None

    @property
    def available(self):
        return self.first is not None

    def to_wire(self):
        return {
            "model": "joint",
            "available": self.available,
            "reason": self.reason,
            "moments": self.moments.to_wire(),
            "determinant": None if self.determinant is None else wire_number(self.determinant),
            "coefficients": (
                None if not self.available else [wire_number(self.first), wire_number(self.second)]
            ),
            **{
                name: None if getattr(self, name) is None else wire_number(getattr(self, name))
                for name in ("training_error", "square_loss")
            },
        }
