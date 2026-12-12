import unittest
from fractions import Fraction

from cyclemark.fitter.contracts import AxisMoments, Domain
from cyclemark.fitter.service import fit, predict, reduce_rows
from cyclemark.transport.contracts import LayoutError, Point, RowKey


DOMAIN = Domain(Fraction(5), Fraction(2))


def point(index, x, z, y, mass=1):
    return Point(RowKey("source", index), Fraction(x), Fraction(z), Fraction(y), Fraction(mass))


class TestFitter(unittest.TestCase):
    def test_mixed_axis_and_side_reports_exact_model(self):
        sample = [point(0, 1, -1, 1), point(1, 1, 1, 3), point(2, 2, 1, 5, 2)]
        result = fit(sample, DOMAIN)
        self.assertEqual(result.slope, Fraction(12, 5))
        self.assertEqual(result.moments.mass, 4)
        self.assertEqual(result.training_error, Fraction(7, 5))

    def test_shards_and_tail_preserve_all_moments(self):
        sample = [point(i, i-2, -1 if i % 2 else 1, i+1, i+1) for i in range(5)]
        self.assertEqual(reduce_rows(sample, 2), reduce_rows(sample, 5))
        self.assertEqual(fit(sample, DOMAIN), fit(sample[::-1] + sample[:2], DOMAIN, block_size=2))

    def test_empty_runs_remain_unavailable(self):
        outcome = fit([], DOMAIN)
        self.assertEqual(outcome.reason, "empty")
        self.assertFalse(outcome.available)
        self.assertEqual(outcome.moments, AxisMoments())

    def test_no_supported_axis_never_divides_by_zero(self):
        outcome = fit([point(0, 0, -1, 4)], DOMAIN)
        self.assertEqual(outcome.reason, "unsupported-axis")
        self.assertIsNone(outcome.to_wire()["square_loss"])

    def test_no_noncanonical_duplicate_positions(self):
        with self.assertRaisesRegex(LayoutError, "conflicting"):
            fit([point(0, 1, 1, 3), point(0, 2, 1, 3)], DOMAIN)

    def test_excludes_samples_outside_declared_bounds(self):
        with self.assertRaisesRegex(LayoutError, "outside"):
            fit([point(1, 2, 3, 4)], DOMAIN)
        with self.assertRaisesRegex(LayoutError, "limits"):
            Domain.parse({"axis": 0, "side": 1})

    def test_exact_large_product_does_not_discard_low_bit(self):
        wide = Domain(Fraction(2), Fraction(2))
        model = fit([point(0, 1, 1, 2**53+1)], wide)
        self.assertEqual(predict(model.slope, Fraction(1, 2)), Fraction(2**53+1, 2))

    def test_residual_report_exposes_source_with_actual_nonzero_debt(self):
        from cyclemark.fitter.residuals import breakdown
        sample = [
            point(0, 1, -1, 1),
            Point(RowKey("other", 0), Fraction(1), Fraction(1), Fraction(3), Fraction(3)),
        ]
        model = fit(sample, DOMAIN)
        observed = breakdown(sample, model)
        self.assertEqual(observed["overall"]["mean_error"], "0")
        self.assertEqual(observed["overall"]["mean_square_error"], "3/4")
        self.assertEqual(observed["sources"]["source"]["worst"], "3/2")
        self.assertEqual(observed["sources"]["other"]["mass"], "3")
        self.assertEqual(observed["overall"]["worst_position"], "source:0")

    def test_residual_summary_is_exact_and_independent_of_order(self):
        from cyclemark.fitter.residuals import breakdown
        sample = [point(0, 1, 1, 5), point(1, 1, -1, 1)]
        model = fit(sample, DOMAIN)
        one = breakdown(sample, model)
        two = breakdown(sample[::-1], model)
        self.assertEqual(one, two)
        self.assertEqual(one["overall"]["worst_position"], "source:0")
        self.assertEqual(one["overall"]["mean_absolute_error"], "2")
