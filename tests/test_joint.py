import unittest
from fractions import Fraction

from cyclemark.fitter.contracts import Domain
from cyclemark.fitter.service import fit, fit_joint, joint_bound, report
from cyclemark.ledger.service import Store
from cyclemark.transport.contracts import Point, RowKey
from cyclemark.transport.service import envelope
from cyclemark.workbench.observe import call
from cyclemark.workbench.service import Workbench


DOMAIN = Domain(Fraction(2), Fraction(1))
SAMPLE = [
    {"x": -1, "z": -1, "y": -3},
    {"x": -1, "z": 1, "y": -1},
    {"x": 1, "z": -1, "y": 1},
    {"x": 1, "z": 1, "y": 3},
    {"x": 2, "z": 1, "y": 5, "weight": 2},
]


def point(source, index, x, z, y, mass=1):
    return Point(RowKey(source, index), Fraction(x), Fraction(z), Fraction(y), Fraction(mass))


def sample_points():
    return [
        point("collector", 0, -1, -1, -3),
        point("collector", 1, -1, 1, -1),
        point("collector", 2, 1, -1, 1),
        point("collector", 3, 1, 1, 3),
        point("collector", 4, 2, 1, 5, 2),
    ]


class TestJointFit(unittest.TestCase):
    def test_both_models_share_one_exact_evidence_report(self):
        points = sample_points()
        axis, joint = fit(points, DOMAIN), fit_joint(points, DOMAIN)
        self.assertEqual(axis.slope, Fraction(7, 3))
        self.assertEqual(axis.training_error, Fraction(4, 3))
        self.assertEqual(axis.square_loss, Fraction(7, 9))
        self.assertEqual((joint.first, joint.second), (Fraction(2), Fraction(1)))
        self.assertEqual(joint.training_error, 0)
        self.assertEqual(joint.square_loss, 0)
        self.assertEqual(joint.moments.mass, 6)
        self.assertEqual(joint.moments.xx, 12)
        self.assertEqual(joint.moments.zz, 6)
        self.assertEqual(joint.moments.xz, 4)
        self.assertEqual(joint.determinant, 56)

    def test_axis_reference_bound_is_a_domain_guarantee_not_a_sample_maximum(self):
        points = sample_points()
        axis, joint = fit(points, DOMAIN), fit_joint(points, DOMAIN)
        bound = joint_bound(axis, joint, DOMAIN)
        self.assertEqual(bound, Fraction(5, 3))
        # The seen samples differ by at most 4/3, so a sample-only estimate would
        # understate the promise.  Every corner of the rectangle is checked.
        corners = [
            (x, z) for x in (-2, 2) for z in (-1, 1)
        ]
        worst = max(
            abs(axis.slope * x - (joint.first * x + joint.second * z))
            for x, z in corners
        )
        self.assertEqual(worst, bound)
        for x in range(-20, 21):
            for z in (-1, 0, 1):
                gap = abs(axis.slope * Fraction(x, 10)
                          - (joint.first * Fraction(x, 10) + joint.second * z))
                self.assertLessEqual(gap, bound)

    def test_order_shards_and_retransmissions_do_not_change_report(self):
        points = sample_points()
        baseline = report(type("S", (), {
            "run": type("R", (), {"run": "r", "epoch": 0})(),
            "rows": tuple(row.to_wire() for row in points),
        })(), DOMAIN, size=2)
        shuffled = points[::-1] + points[:2]
        variants = [
            report(type("S", (), {
                "run": type("R", (), {"run": "r", "epoch": 9})(),
                "rows": tuple(row.to_wire() for row in shuffled),
            })(), DOMAIN, size=1),
            report(type("S", (), {
                "run": type("R", (), {"run": "r", "epoch": 3})(),
                "rows": tuple(row.to_wire() for row in points),
            })(), DOMAIN, size=5),
        ]
        for variant in variants:
            self.assertEqual(variant["fit"], baseline["fit"])
            self.assertEqual(variant["joint"], baseline["joint"])
            self.assertEqual(variant["reference_error"], baseline["reference_error"])
            self.assertEqual(variant["snapshot"], baseline["snapshot"])

    def test_joint_data_must_be_unique_or_report_says_so(self):
        collinear = [point("s", i, x, 0, 2 * x) for i, x in enumerate((-2, -1, 1, 2))]
        joint = fit_joint(collinear, DOMAIN)
        self.assertFalse(joint.available)
        self.assertEqual(joint.reason, "degenerate-features")
        self.assertEqual(joint.determinant, 0)
        self.assertIsNone(joint.first)
        self.assertIsNone(joint_bound(fit(collinear, DOMAIN), joint, DOMAIN))

    def test_constant_feature_column_is_also_degenerate(self):
        column = [point("s", i, 1, 1, 2 + i, 1) for i in range(3)]
        joint = fit_joint(column, DOMAIN)
        self.assertEqual(joint.reason, "degenerate-features")
        self.assertEqual(joint.determinant, 0)

    def test_single_point_cannot_separate_two_features(self):
        joint = fit_joint([point("s", 0, 1, 1, 3)], DOMAIN)
        self.assertFalse(joint.available)
        self.assertEqual(joint.reason, "degenerate-features")


class TestJointWorkbench(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.bench = Workbench(self.store)

    def ingest(self, *blocks):
        return call(self.bench, "ingest", blocks=list(blocks))

    def test_duplicate_conflict_and_masked_slots_follow_old_invariants(self):
        call(self.bench, "open", run="nightly", policy={"domain": DOMAIN.to_wire()})
        tail = envelope("nightly", "collector", [None], offset=5, mask=[False])
        first = envelope("nightly", "collector", SAMPLE[:3], producer="replica1")
        again = envelope("nightly", "collector", SAMPLE[:3], producer="replica2")
        upload = self.ingest(first, tail, again)
        self.assertEqual((upload["received"], upload["inserted"], upload["masked"]), (6, 3, 1))
        conflict = envelope("nightly", "collector", [{**SAMPLE[0], "y": 99}], producer="replica3")
        with self.assertRaises(Exception):
            self.ingest(conflict)
        self.assertEqual(call(self.bench, "census", run="nightly")["rows"], 3)

    def test_fit_report_carries_both_models_and_certificates(self):
        call(self.bench, "open", run="nightly", policy={"domain": DOMAIN.to_wire()})
        self.ingest(envelope("nightly", "collector", SAMPLE))
        observed = call(self.bench, "fit", run="nightly", block_size=2)
        self.assertEqual(observed["fit"]["slope"], "7/3")
        self.assertEqual(observed["joint"]["coefficients"], ["2", "1"])
        self.assertEqual(observed["joint"]["training_error"], "0")
        self.assertEqual(observed["reference_error"], {"axis": "5/3", "joint": "0"})
        self.assertEqual(observed["residuals"]["state"], "available")
        self.assertEqual(observed["joint_residuals"]["state"], "available")
        self.assertEqual(observed["joint_residuals"]["overall"]["mean_square_error"], "0")

    def test_degenerate_joint_is_reported_and_blocks_joint_image(self):
        call(self.bench, "open", run="line", policy={"domain": DOMAIN.to_wire()})
        rows = [{"x": value, "z": 0, "y": 2 * value} for value in (-2, -1, 1, 2)]
        self.ingest(envelope("line", "collector", rows))
        observed = call(self.bench, "fit", run="line")
        self.assertTrue(observed["fit"]["available"])
        self.assertFalse(observed["joint"]["available"])
        self.assertEqual(observed["joint"]["reason"], "degenerate-features")
        self.assertIsNone(observed["reference_error"]["joint"])
        self.assertIsNone(observed["reference_error"]["axis"])
        with self.assertRaises(Exception):
            call(self.bench, "compile", run="line", plan="joint")
        archived = call(self.bench, "compile", run="line")
        self.assertIsNone(archived["image"]["reference_error"])
        self.assertFalse(archived["image"]["reference"]["unique"])


if __name__ == "__main__":
    unittest.main()
