"""Calibration run policy, upload reports and inspection filters."""

from dataclasses import dataclass

from ..fitter.contracts import Domain
from ..transport.contracts import LayoutError, RowKey, identity, integer


@dataclass(frozen=True)
class Policy:
    domain: Domain

    @classmethod
    def read(cls, value):
        if not isinstance(value, dict):
            raise LayoutError("run policy must be an object")
        return cls(Domain.parse(value.get("domain")))

    @classmethod
    def from_wire(cls, value):
        return cls(Domain.from_wire(value["domain"]))

    def to_wire(self):
        return {"domain": self.domain.to_wire()}


@dataclass(frozen=True)
class Upload:
    run: str
    era: int
    received: int
    distinct: int
    inserted: int
    masked: int
    producers: tuple[str, ...]

    def to_wire(self):
        return {
            "run": self.run,
            "epoch": self.era,
            "received": self.received,
            "distinct": self.distinct,
            "inserted": self.inserted,
            "duplicate": self.received - self.inserted,
            "masked": self.masked,
            "producers": list(self.producers),
        }


@dataclass(frozen=True)
class Cursor:
    start: RowKey | None
    source: str | None
    limit: int

    @classmethod
    def parse(cls, args):
        raw_start = args.get("after")
        source = args.get("source")
        return cls(
            RowKey.parse(raw_start) if raw_start else None,
            identity(source, "source") if source else None,
            integer(args.get("limit", 100), "limit", minimum=1, maximum=1000),
        )

    def accepts(self, key):
        return (self.source is None or key.source == self.source) and (self.start is None or key > self.start)
