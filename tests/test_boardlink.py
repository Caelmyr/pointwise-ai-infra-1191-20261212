import unittest

from cyclemark.boardlink.contracts import Capabilities, Delivery
from cyclemark.boardlink.service import Device
from cyclemark.imagebank.service import Cabinet
from cyclemark.ledger.contracts import Conflict
from cyclemark.ledger.service import Store
from cyclemark.transport.contracts import LayoutError
from cyclemark.workbench.observe import open_fixture
from cyclemark.workbench.service import Workbench


INPUT = {"channel": "fast", "x": 1, "z": -1, "tolerance": 2}


class TestBoardlink(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.device = Device(self.store)
        open_fixture(Workbench(self.store))
        self.cabinet = Cabinet(self.store)
        self.image = self.cabinet.compile("nightly")["image"]
        self.device.configure("slot", {"fast": 1, "review": 2})
        self.cabinet.install("slot", 1, self.image["id"])

    def test_receipt_carries_real_measured_value_and_pinned_image(self):
        self.device.prepare("slot", "job", INPUT)
        decision = self.device.complete("job")["decision"]
        self.assertEqual(decision["value"], "7/3")
        self.assertEqual(decision["cycles"], 1)
        self.assertEqual(decision["image"], self.image["id"])

    def test_lane_downgrade_holds_before_spending_any_cycle(self):
        previous = self.device.prepare("slot", "job", INPUT)
        self.assertEqual(previous["reported_cycles"], 1)
        self.device.configure("slot", {"fast": 0, "review": 2}, previous=1)
        decision = self.device.complete("job")["decision"]
        self.assertEqual((decision["code"], decision["cycles"], decision["profile"]), ("lane-closed", 0, 2))

    def test_completed_receipt_does_not_follow_changed_profile(self):
        self.device.prepare("slot", "job", INPUT)
        original = self.device.complete("job")
        self.device.configure("slot", {"fast": 0, "review": 0}, previous=1)
        self.assertEqual(self.device.complete("job"), original)

    def test_stricter_tolerance_keeps_ticket_held(self):
        self.device.prepare("slot", "job", {**INPUT, "tolerance": 0})
        decision = self.device.complete("job")["decision"]
        self.assertEqual((decision["code"], decision["value"]), ("tolerance", None))

    def test_invalid_request_cannot_overwrite_ticket(self):
        self.device.prepare("slot", "job", INPUT)
        with self.assertRaisesRegex(Conflict, "another request"):
            self.device.prepare("slot", "job", {**INPUT, "x": 0})
        self.assertEqual(self.device.status("job")["input"]["x"], "1")

    def test_board_bounds_and_capability_validation(self):
        with self.assertRaisesRegex(LayoutError, "outside"):
            self.device.prepare("slot", "job", {**INPUT, "x": 3})
        with self.assertRaisesRegex(LayoutError, "cycles"):
            Capabilities.parse({"fast": -1, "review": 2})
        with self.assertRaisesRegex(LayoutError, "unknown"):
            Delivery.parse({**INPUT, "channel": "dev"})

    def test_ticket_history_accounts_real_cycles_and_hold_reasons(self):
        self.device.prepare("slot", "a", INPUT)
        self.device.complete("a")
        self.device.prepare("slot", "b", {**INPUT, "tolerance": 0})
        self.device.complete("b")
        self.device.prepare("slot", "c", {**INPUT, "channel": "review"})
        first = self.device.history("slot", 2)
        self.assertEqual(first["after"], "b")
        self.assertEqual(first["accounting"]["held_reasons"], {"tolerance": 1})
        self.assertEqual(first["accounting"]["channels"]["fast"]["average_cycles"], "1/2")
        second = self.device.history("slot", 2, after=first["after"])
        self.assertIsNone(second["after"])
        self.assertEqual(second["accounting"]["channels"]["review"]["pending"], 1)

    def test_history_without_requests_does_not_fake_usage(self):
        history = self.device.history("slot", 3)
        self.assertEqual(history["receipts"], [])
        self.assertIsNone(history["after"])
        self.assertEqual(history["accounting"]["channels"], {})

    def test_new_image_with_smaller_domain_cannot_invalidate_old_receipt(self):
        self.device.prepare("slot", "job", {**INPUT, "x": 2})
        original = self.device.complete("job")
        self.store.create_run("shrink", {"domain": {"axis": "1", "side": "1"}})
        self.store.insert_points("shrink", [
            {"source": "smaller", "index": 0, "x": "1", "z": "0", "y": "2", "weight": "1"}
        ])
        newer = self.cabinet.compile("shrink")["image"]
        self.cabinet.install("slot", 1, newer["id"])
        self.assertEqual(self.device.prepare("slot", "job", {**INPUT, "x": 2}), original)
        with self.assertRaises(LayoutError):
            self.device.prepare("slot", "new", {**INPUT, "x": 2})

    def test_unsettled_request_never_changes_to_new_active_image(self):
        pending = self.device.prepare("slot", "job", INPUT)
        self.store.insert_points("nightly", [
            {"source": "fresh", "index": 0, "x": "1", "z": "0", "y": "1", "weight": "1"}
        ])
        newer = self.cabinet.compile("nightly")["image"]
        self.cabinet.install("slot", 1, newer["id"])
        outcome = self.device.complete("job")["decision"]
        self.assertEqual((outcome["code"], outcome["image"]), ("image-changed", pending["image"]))
        self.assertEqual(outcome["cycles"], 0)
