"""Transport contracts for distributed calibration rows."""

from dataclasses import dataclass
from fractions import Fraction
import re


IDENTITY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?\Z")
MAX_SIGNAL = Fraction(10**18)
MAX_SCALE = 10**9


class LayoutError(ValueError):
    """An incoming envelope cannot describe a calibrated row."""


def identity(value, field):
    if not isinstance(value, str) or not IDENTITY.fullmatch(value):
        raise LayoutError(f"invalid {field}")
    return value


def integer(value, field, *, minimum=0, maximum=10**9):
    if type(value) is not int or not minimum <= value <= maximum:
        raise LayoutError(f"invalid {field}")
    return value


def exact(value, field, *, maximum=MAX_SIGNAL):
    if type(value) is int:
        result = Fraction(value)
    elif isinstance(value, str) and len(value) <= 40 and DECIMAL.fullmatch(value):
        mantissa, _, exponent = value.lower().partition("e")
        shift = int(exponent or 0)
        precision = len(mantissa.partition(".")[2])
        if not -25 <= shift - precision <= 25:
            raise LayoutError(f"{field} precision is out of range")
        result = Fraction(value)
    else:
        raise LayoutError(f"{field} must be an integer or decimal string")
    if abs(result) > maximum:
        raise LayoutError(f"{field} is out of range")
    return result


def wire_number(value):
    """Render canonical exact values suitable for persistence and equality."""
    value = Fraction(value)
    return str(value.numerator) if value.denominator == 1 else f"{value.numerator}/{value.denominator}"


def version(value):
    return integer(value, "schema version", minimum=1, maximum=2)


@dataclass(frozen=True, order=True)
class RowKey:
    source: str
    index: int

    def text(self):
        return f"{self.source}:{self.index}"

    @classmethod
    def parse(cls, value):
        source, sep, index = value.partition(":")
        if not sep or not index.isdigit():
            raise LayoutError("invalid stored position")
        return cls(identity(source, "source"), integer(int(index), "position"))


@dataclass(frozen=True)
class Point:
    key: RowKey
    x: Fraction
    z: Fraction
    y: Fraction
    weight: Fraction

    def to_wire(self):
        return {
            "source": self.key.source,
            "index": self.key.index,
            "x": wire_number(self.x),
            "z": wire_number(self.z),
            "y": wire_number(self.y),
            "weight": wire_number(self.weight),
        }

    @classmethod
    def from_wire(cls, row):
        return cls(
            RowKey(row["source"], row["index"]),
            *(Fraction(row[name]) for name in ("x", "z", "y", "weight")),
        )


@dataclass(frozen=True)
class Block:
    run: str
    producer: str
    points: tuple[Point, ...]
    slots: int
    masked: int
    schema: int


def sequence(value, field, maximum):
    if not isinstance(value, list) or len(value) > maximum:
        raise LayoutError(f"invalid {field}")
    return value
