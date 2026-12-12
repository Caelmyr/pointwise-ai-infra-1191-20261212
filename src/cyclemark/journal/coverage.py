"""Compact coverage of logical source positions already held by a run."""
from dataclasses import dataclass, field
from fractions import Fraction

from ..transport.contracts import wire_number


@dataclass
class Shape:
    first: int
    last: int
    limit: int
    count: int = 0
    holes: int = 0
    sections: int = 0
    missing: list = field(default_factory=list)
    total_mass: Fraction = Fraction(0)

    def note(self, position, weight):
        if self.count:
            if position <= self.last:
                raise ValueError("ledger positions must increase within a source")
            if position > self.last+1:
                left = self.last+1
                self.holes += position-left
                self.sections += 1
                if len(self.missing) < self.limit:
                    self.missing.append([left, position])
        self.last = position
        self.count += 1
        self.total_mass += Fraction(weight)

    def view(self):
        extent = self.last-self.first+1
        return {
            "first": self.first,
            "last": self.last,
            "span": extent,
            "observed": self.count,
            "missing_count": self.holes,
            "missing_ranges": self.missing,
            "omitted_ranges": self.sections-len(self.missing),
            "density": wire_number(Fraction(self.count, extent)),
            "mass": wire_number(self.total_mass),
        }


def observed_ranges(rows, maximum):
    shapes = {}
    for row in rows:
        name = row["source"]
        position = row["index"]
        if name not in shapes:
            shapes[name] = Shape(position, position, maximum)
        shapes[name].note(position, row["weight"])
    return {source: shape.view() for source, shape in shapes.items()}
