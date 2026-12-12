"""Canonical capabilities of the current board instruction image."""

from dataclasses import dataclass
from fractions import Fraction

from ..fitter.contracts import Domain
from ..ledger.contracts import fingerprint
from ..transport.contracts import LayoutError, identity, integer, wire_number


AXIS_MODE = "axis"
FORMAT = "cyclemark.v1"


@dataclass(frozen=True)
class Manifest:
    run: str
    epoch: int
    domain: Domain
    mode: str
    terms: tuple[Fraction, ...]
    cycles: int
    error: Fraction

    def body(self):
        return {
            "format": FORMAT,
            "run": self.run,
            "epoch": self.epoch,
            "domain": self.domain.to_wire(),
            "mode": self.mode,
            "coefficients": [wire_number(term) for term in self.terms],
            "cycles": self.cycles,
            "error": wire_number(self.error),
        }

    def payload(self):
        body = self.body()
        return {"id": fingerprint(body), **body}

    @classmethod
    def read(cls, payload):
        if payload["format"] != FORMAT:
            raise LayoutError("unsupported image format")
        mode = payload["mode"]
        terms = tuple(Fraction(term) for term in payload["coefficients"])
        cycles = integer(payload["cycles"], "instruction count", maximum=2)
        if (mode, len(terms), cycles) != (AXIS_MODE, 1, 1):
            raise LayoutError("incompatible image instruction plan")
        error = Fraction(payload["error"])
        if error < 0:
            raise LayoutError("invalid image error")
        manifest = cls(
            identity(payload["run"], "run"),
            integer(payload["epoch"], "sample epoch"),
            Domain.from_wire(payload["domain"]),
            mode, terms, cycles, error,
        )
        if manifest.payload() != payload:
            raise LayoutError("image fingerprint mismatch")
        return manifest


def fitted_image(report):
    fit = report["fit"]
    if not fit["available"]:
        raise LayoutError(f"run cannot produce an image: {fit['reason']}")
    return Manifest(
        report["run"], report["epoch"], Domain.from_wire(report["domain"]), AXIS_MODE,
        (Fraction(fit["slope"]),), 1, Fraction(fit["training_error"]),
    )
