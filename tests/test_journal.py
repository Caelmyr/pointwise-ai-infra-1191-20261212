import unittest

from cyclemark.journal.service import IntakeJournal
from cyclemark.ledger.contracts import Conflict
from cyclemark.ledger.service import Store
from cyclemark.transport.contracts import LayoutError
from cyclemark.transport.service import envelope


POINT = {"x": 1, "z": 1, "y": 3, "weight": 2}


class TestJournal(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.journal = IntakeJournal(self.store)
        self.journal.open({"run": "r", "policy": {"domain": {"axis": "2", "side": "1"}}})

    def test_multiple_workers_replay_same_positions_once(self):
        first = envelope("r", "feed", [POINT, None], mask=[True, False], producer="replica1")
        other = envelope("r", "feed", [POINT], producer="replica2")
        result = self.journal.add({"blocks": [first, other]})
        self.assertEqual((result["received"], result["inserted"], result["masked"]), (2, 1, 1))
        self.assertEqual(result["producers"], ["replica1", "replica2"])

    def test_overlapping_revisions_rollback_an_upload(self):
        self.journal.add(envelope("r", "x", [POINT]))
        good = envelope("r", "y", [POINT])
        conflict = envelope("r", "x", [{**POINT, "y": 8}])
        with self.assertRaises(Conflict):
            self.journal.add({"blocks": [good, conflict]})
        self.assertEqual(self.journal.census("r")["rows"], 1)

    def test_sparse_cursor_returns_remaining_positions(self):
        self.journal.add(envelope("r", "source", [POINT, None, POINT], mask=[True, False, True], stride=2))
        first = self.journal.list({"run": "r", "source": "source", "limit": 1})
        second = self.journal.list({"run": "r", "source": "source", "after": first["after"]})
        self.assertEqual(first["after"], "source:0")
        self.assertEqual(second["rows"][0]["index"], 4)
        self.assertIsNone(second["after"])

    def test_empty_padded_upload_does_not_advance_epoch(self):
        self.assertEqual(
            self.journal.add(envelope("r", "source", [None], mask=[False]))["epoch"],
            0,
        )

    def test_out_of_envelope_never_persists(self):
        with self.assertRaisesRegex(LayoutError, "outside"):
            self.journal.add(envelope("r", "feed", [POINT, {**POINT, "z": 2}]))
        self.assertEqual(self.journal.census("r")["max_abs_target"], "0")

    def test_census_preserves_mass_and_old_epoch(self):
        self.journal.add(envelope("r", "001", [POINT, {**POINT, "weight": "0.5"}]))
        observed = self.journal.census("r")
        self.assertEqual(observed["sources"]["001"]["mass"], "5/2")
        self.assertFalse(self.journal.compare_epoch("r", 0)["current"])

    def test_coverage_limits_reported_ranges_but_not_hole_count(self):
        positions = envelope("r", "feed", [POINT, POINT, POINT], offset=2, stride=4)
        self.journal.add(positions)
        coverage = self.journal.coverage("r", 1)["sources"]["feed"]
        self.assertEqual(coverage["missing_count"], 6)
        self.assertEqual(coverage["density"], "1/3")
        self.assertEqual(coverage["missing_ranges"], [[3, 6]])
        self.assertEqual(coverage["omitted_ranges"], 1)

    def test_coverage_does_not_allocate_unobserved_positions(self):
        left = envelope("r", "feed", [POINT], offset=1)
        right = envelope("r", "feed", [POINT], offset=999999999)
        self.journal.add({"blocks": [right, left]})
        coverage = self.journal.coverage("r", 1)["sources"]["feed"]
        self.assertEqual(coverage["span"], 999999999)
        self.assertEqual(coverage["missing_ranges"], [[2, 999999999]])
        self.assertEqual(coverage["mass"], "4")
