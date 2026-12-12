"""One-channel calibration fit with exact weighted reduction."""

from fractions import Fraction
from itertools import islice

from ..transport.contracts import LayoutError, Point
from .contracts import AxisFit, AxisMoments
from .residuals import breakdown


def canonical_points(rows):
    normalized = {}
    for row in rows:
        old = normalized.setdefault(row.key, row)
        if old != row:
            raise LayoutError(f"conflicting calibration position {row.key.text()}")
    return tuple(normalized[key] for key in sorted(normalized))


def pieces(rows, size):
    if not 1 <= size <= 100000:
        raise LayoutError("invalid reduction batch size")
    source = iter(rows)
    while segment := tuple(islice(source, size)):
        yield segment


def accumulate(rows):
    moments = AxisMoments()
    for row in rows:
        moments = moments.add(row)
    return moments


def reduce_rows(rows, size):
    final = AxisMoments()
    for window in pieces(rows, size):
        final = final.merge(accumulate(window))
    return final


def measurements(rows, domain):
    for row in rows:
        if not domain.contains(row.x, row.z):
            raise LayoutError(f"sample outside advertised domain: {row.key.text()}")
        yield row


def target_error(rows, slope):
    return max((abs(row.y-slope*row.x) for row in rows), default=Fraction(0))


def fit(rows, domain, *, block_size=256):
    rows = tuple(measurements(canonical_points(rows), domain))
    moments = reduce_rows(rows, block_size)
    if not moments.count:
        return AxisFit(None, None, None, moments, "empty")
    if not moments.xx:
        return AxisFit(None, None, None, moments, "unsupported-axis")
    slope = moments.xy / moments.xx
    loss = (moments.yy - slope * moments.xy) / moments.mass
    return AxisFit(slope, target_error(rows, slope), loss, moments, None)


def report(snapshot, domain, *, size=256):
    points = tuple(Point.from_wire(row) for row in snapshot.rows)
    result = fit(points, domain, block_size=size)
    return {
        "run": snapshot.run.run,
        "epoch": snapshot.run.epoch,
        "domain": domain.to_wire(),
        "fit": result.to_wire(),
        "residuals": breakdown(points, result),
    }


def predict(slope, axis):
    """The existing device target reads a single coefficient slot."""
    return Fraction(slope) * axis
