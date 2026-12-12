"""Canonical capabilities of the current board instruction image."""

from dataclasses import dataclass
from fractions import Fraction

from ..fitter.contracts import Domain
from ..ledger.contracts import fingerprint
from ..transport.contracts import LayoutError, identity, integer, wire_number


AXIS_MODE = "axis"
JOINT_MODE = "joint"
FORMAT = "cyclemark.v2"
CYCLES = {AXIS_MODE: 1, JOINT_MODE: 2}
TERMS = {AXIS_MODE: 1, JOINT_MODE: 2}


def _optional_fraction(value):
    if value is None:
        return None
    return Fraction(value)


@dataclass(frozen=True)
class Manifest:
    run: str
    epoch: int
    domain: Domain
    mode: str
    terms: tuple[Fraction, ...]
    cycles: int
    reference_error: Fraction | None
    reference: dict
    snapshot: str

    @property
    def certified(self):
        return self.reference_error is not None

    def body(self):
        return {
            "format": FORMAT,
            "run": self.run,
            "epoch": self.epoch,
            "domain": self.domain.to_wire(),
            "mode": self.mode,
            "coefficients": [wire_number(term) for term in self.terms],
            "cycles": self.cycles,
            "reference_error": None if self.reference_error is None else wire_number(self.reference_error),
            "reference": self.reference,
            "snapshot": self.snapshot,
        }

    def payload(self):
        body = self.body()
        return {"id": fingerprint(body), **body}

    @classmethod
    def read(cls, payload):
        if payload["format"] != FORMAT:
            raise LayoutError("unsupported image format")
        mode = payload["mode"]
        if mode not in CYCLES:
            raise LayoutError("incompatible image instruction plan")
        terms = tuple(Fraction(term) for term in payload["coefficients"])
        cycles = integer(payload["cycles"], "instruction count", maximum=2)
        if (len(terms), cycles) != (TERMS[mode], CYCLES[mode]):
            raise LayoutError("incompatible image instruction plan")
        error = _optional_fraction(payload["reference_error"])
        if error is not None and error < 0:
            raise LayoutError("invalid image reference error")
        reference = payload["reference"]
        if not isinstance(reference, dict) or reference.get("mode") != JOINT_MODE:
            raise LayoutError("image must reference the joint calibration")
        reference_terms = reference.get("coefficients")
        if reference.get("unique") and (
            not isinstance(reference_terms, list) or len(reference_terms) != 2
        ):
            raise LayoutError("reference joint calibration is incomplete")
        if mode == JOINT_MODE and (error != 0 or not reference.get("unique")):
            raise LayoutError("joint plan must carry an exact zero reference error")
        if not reference.get("unique") and payload["reference_error"] is not None:
            raise LayoutError("an uncertified reference cannot carry an error bound")
        snapshot = payload["snapshot"]
        if (
            not isinstance(snapshot, str) or len(snapshot) != 64
            or any(character not in "0123456789abcdef" for character in snapshot)
        ):
            raise LayoutError("invalid sample snapshot digest")
        manifest = cls(
            identity(payload["run"], "run"),
            integer(payload["epoch"], "sample epoch"),
            Domain.from_wire(payload["domain"]),
            mode, terms, cycles, error, reference, snapshot,
        )
        if manifest.payload() != payload:
            raise LayoutError("image fingerprint mismatch")
        return manifest


def _reference(report, error, unique):
    joint = report["joint"]
    coefficients = joint["coefficients"]
    return {
        "mode": JOINT_MODE,
        "unique": unique,
        "coefficients": None if coefficients is None else [
            wire_number(coefficients[0]), wire_number(coefficients[1]),
        ],
        "determinant": joint["determinant"],
        "error": None if error is None else wire_number(error),
    }


def fitted_image(report):
    """One-term axis plan; its certificate is bounded against the joint calibration.

    When the joint model is degenerate the certificate cannot exist.  The axis
    image is still archived so historical/legacy runs remain inspectable, but it
    is explicitly uncertified and can never settle a delivery.
    """
    fit = report["fit"]
    if not fit["available"]:
        raise LayoutError(f"run cannot produce an image: {fit['reason']}")
    bound = report["reference_error"]["axis"]
    error = None if bound is None else Fraction(bound)
    return Manifest(
        report["run"], report["epoch"], Domain.from_wire(report["domain"]), AXIS_MODE,
        (Fraction(fit["slope"]),), CYCLES[AXIS_MODE], error,
        _reference(report, error, bound is not None), report["snapshot"],
    )


def joint_image(report):
    """Two-term plan; exact against its own calibration so the bound is zero."""
    joint = report["joint"]
    if not joint["available"]:
        raise LayoutError(f"run cannot produce a joint image: {joint['reason']}")
    first, second = (Fraction(term) for term in joint["coefficients"])
    return Manifest(
        report["run"], report["epoch"], Domain.from_wire(report["domain"]), JOINT_MODE,
        (first, second), CYCLES[JOINT_MODE], Fraction(0),
        _reference(report, Fraction(0), True), report["snapshot"],
    )
