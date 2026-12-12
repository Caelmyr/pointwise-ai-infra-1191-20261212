"""Exact weighted calibration of the axis and joint residual models."""

from fractions import Fraction
import hashlib
import json
from itertools import islice

from ..transport.contracts import LayoutError, Point, wire_number
from .contracts import AxisFit, AxisMoments, JointFit, JointMoments
from .residuals import breakdown, joint_breakdown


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


def accumulate_joint(rows):
    moments = JointMoments()
    for row in rows:
        moments = moments.add(row)
    return moments


def reduce_rows(rows, size):
    final = AxisMoments()
    for window in pieces(rows, size):
        final = final.merge(accumulate(window))
    return final


def reduce_joint(rows, size):
    final = JointMoments()
    for window in pieces(rows, size):
        final = final.merge(accumulate_joint(window))
    return final


def measurements(rows, domain):
    for row in rows:
        if not domain.contains(row.x, row.z):
            raise LayoutError(f"sample outside advertised domain: {row.key.text()}")
        yield row


def target_error(rows, slope):
    return max((abs(row.y-slope*row.x) for row in rows), default=Fraction(0))


def joint_target_error(rows, first, second):
    return max((abs(row.y-first*row.x-second*row.z) for row in rows), default=Fraction(0))


def prepare(rows, domain):
    return tuple(measurements(canonical_points(rows), domain))


def axis_model(rows, *, block_size=256):
    moments = reduce_rows(rows, block_size)
    if not moments.count:
        return AxisFit(None, None, None, moments, "empty")
    if not moments.xx:
        return AxisFit(None, None, None, moments, "unsupported-axis")
    slope = moments.xy / moments.xx
    loss = (moments.yy - slope * moments.xy) / moments.mass
    return AxisFit(slope, target_error(rows, slope), loss, moments, None)


def joint_model(rows, *, block_size=256):
    moments = reduce_joint(rows, block_size)
    if not moments.count:
        return JointFit(None, None, None, None, moments, "empty", None)
    determinant = moments.xx * moments.zz - moments.xz * moments.xz
    if not determinant:
        # The two columns are dependent: no unique pair of coefficients exists.
        return JointFit(None, None, None, None, moments, "degenerate-features", determinant)
    first = (moments.xy * moments.zz - moments.zy * moments.xz) / determinant
    second = (moments.zy * moments.xx - moments.xy * moments.xz) / determinant
    loss = (moments.yy - first * moments.xy - second * moments.zy) / moments.mass
    return JointFit(
        first, second,
        joint_target_error(rows, first, second), loss, moments, None, determinant,
    )


def fit(rows, domain, *, block_size=256):
    rows = prepare(rows, domain)
    return axis_model(rows, block_size=block_size)


def fit_joint(rows, domain, *, block_size=256):
    rows = prepare(rows, domain)
    return joint_model(rows, block_size=block_size)


def joint_bound(axis, joint, domain):
    """Guaranteed worst deviation of the axis plan from the joint plan over the domain.

    With one coefficient s and the unique joint pair (a, b), every admitted
    coordinate satisfies |y_axis - y_joint| = |(a-s)x + bz|.  The maximum of a
    linear function over the closed rectangle |x| <= A, |z| <= S sits on a
    corner, so the exact bound is A|a-s| + S|b| regardless of observed samples.
    """
    if axis.slope is None or joint.first is None:
        return None
    return domain.axis * abs(joint.first-axis.slope) + domain.side * abs(joint.second)


def snapshot_digest(points):
    """Evidence identity: canonical rows only, independent of arrival revision."""
    body = [point.to_wire() for point in points]
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def report(snapshot, domain, *, size=256):
    points = prepare(tuple(Point.from_wire(row) for row in snapshot.rows), domain)
    axis = axis_model(points, block_size=size)
    joint = joint_model(points, block_size=size)
    bound = joint_bound(axis, joint, domain) if axis.available else None
    return {
        "run": snapshot.run.run,
        "epoch": snapshot.run.epoch,
        "snapshot": snapshot_digest(points),
        "domain": domain.to_wire(),
        "fit": axis.to_wire(),
        "joint": joint.to_wire(),
        "reference_error": {
            "axis": None if bound is None else wire_number(bound),
            "joint": "0" if joint.available else None,
        },
        "residuals": breakdown(points, axis),
        "joint_residuals": joint_breakdown(points, joint),
    }


def predict(slope, axis):
    """The existing device target reads a single coefficient slot."""
    return Fraction(slope) * axis


def predict_joint(first, second, axis, side):
    return first * axis + second * side
