"""Capability and incoming request contracts for accelerator service."""

from dataclasses import dataclass
from fractions import Fraction

from ..transport.contracts import LayoutError, exact, identity, integer, wire_number


@dataclass(frozen=True)
class Capabilities:
    fast: int
    review: int

    @classmethod
    def parse(cls, value):
        if not isinstance(value, dict):
            raise LayoutError("board capabilities must be an object")
        return cls(*(integer(value.get(name), f"{name} cycles", maximum=2) for name in ("fast", "review")))

    def to_wire(self):
        return {"fast": self.fast, "review": self.review}

    def cycles(self, channel):
        if channel == "fast":
            return self.fast
        if channel == "review":
            return self.review
        raise LayoutError("unknown request channel")


@dataclass(frozen=True)
class Delivery:
    channel: str
    x: Fraction
    z: Fraction
    tolerance: Fraction

    @classmethod
    def parse(cls, payload):
        channel = identity(payload.get("channel"), "channel")
        Capabilities(0, 0).cycles(channel)
        tolerance = exact(payload.get("tolerance"), "tolerance")
        if tolerance < 0:
            raise LayoutError("tolerance must be nonnegative")
        return cls(channel, exact(payload.get("x"), "axis"), exact(payload.get("z"), "side"), tolerance)

    @classmethod
    def from_wire(cls, payload):
        return cls(payload["channel"], *(Fraction(payload[field]) for field in ("x", "z", "tolerance")))

    def to_wire(self):
        return {
            "channel": self.channel,
            **{name: wire_number(getattr(self, name)) for name in ("x", "z", "tolerance")},
        }


@dataclass(frozen=True)
class Outcome:
    code: str
    image: str
    profile: int
    cycles: int
    value: Fraction | None = None
    mode: str | None = None
    reference_error: Fraction | None = None

    def to_wire(self):
        return {
            "state": "completed" if self.value is not None else "held",
            "code": self.code,
            "image": self.image,
            "profile": self.profile,
            "cycles": self.cycles,
            "mode": self.mode,
            "reference_error": (
                None if self.reference_error is None else wire_number(self.reference_error)
            ),
            "value": wire_number(self.value) if self.value is not None else None,
        }
