import unittest

from cyclemark.imagebank.contracts import Manifest, fitted_image
from cyclemark.imagebank.service import Cabinet, explain
from cyclemark.ledger.contracts import Conflict
from cyclemark.ledger.service import Store
from cyclemark.transport.contracts import LayoutError
from cyclemark.workbench.observe import open_fixture
from cyclemark.workbench.service import Workbench


class TestImageBank(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.workbench = Workbench(self.store)
        self.cabinet = Cabinet(self.store)
        open_fixture(self.workbench)

    def test_fit_compiles_and_cabinet_reads_unchanged(self):
        output = self.cabinet.compile("nightly", 2)
        payload = output["image"]
        self.assertEqual(self.cabinet.read(payload["id"]), payload)
        self.assertEqual(payload["coefficients"], ["7/3"])
        self.assertEqual(explain(payload)["instructions"], 1)

    def test_same_snapshot_builds_identical_instruction_blob(self):
        left = self.cabinet.compile("nightly", 2)["image"]
        right = self.cabinet.compile("nightly", 5)["image"]
        self.assertEqual(left, right)

    def test_fingerprint_rejects_wrong_numeric_payload(self):
        payload = self.cabinet.compile("nightly")["image"]
        altered = {**payload, "coefficients": ["3"]}
        with self.assertRaisesRegex(LayoutError, "fingerprint"):
            Manifest.read(altered)

    def test_empty_or_unsupported_fit_cannot_be_installed(self):
        self.store.create_run("empty", {"domain": {"axis": "2", "side": "1"}})
        report = self.cabinet.show_fit("empty", block_size=4)
        with self.assertRaisesRegex(LayoutError, "empty"):
            fitted_image(report)

    def test_stale_controller_cannot_install_other_generation(self):
        image = self.cabinet.compile("nightly")["image"]
        self.store.configure_board("slot", {"fast": 1, "review": 2}, None)
        self.store.configure_board("slot", {"fast": 0, "review": 1}, 1)
        with self.assertRaisesRegex(Conflict, "board generation"):
            self.cabinet.install("slot", 1, image["id"])
        self.assertIsNone(self.cabinet.view("slot")["active"])

    def test_install_replaces_the_only_active_image(self):
        old = self.cabinet.compile("nightly")["image"]
        self.store.configure_board("slot", {"fast": 1, "review": 2}, None)
        self.cabinet.install("slot", 1, old["id"])
        self.store.insert_points("nightly", [
            {"source": "extra", "index": 0, "x": "2", "z": "0", "y": "4", "weight": "2"}
        ])
        new = self.cabinet.compile("nightly")["image"]
        self.cabinet.install("slot", 1, new["id"])
        self.assertEqual(self.cabinet.view("slot")["active"], new["id"])
        self.assertEqual(self.cabinet.read(old["id"]), old)

    def test_catalog_marks_historical_snapshot_after_new_evidence(self):
        historic = self.cabinet.compile("nightly")["image"]
        self.store.insert_points("nightly", [
            {"source": "fresh", "index": 0, "x": "1", "z": "0", "y": "2", "weight": "1"}
        ])
        current = self.cabinet.compile("nightly")["image"]
        snapshots = self.cabinet.list("nightly")["images"]
        self.assertEqual([record["id"] for record in snapshots], [current["id"], historic["id"]])
        self.assertEqual([record["current_samples"] for record in snapshots], [True, False])
        change = self.cabinet.compare(historic["id"], current["id"])
        self.assertTrue(change["same_domain"])
        self.assertFalse(change["same_code"])

    def test_qualification_separates_latency_and_accuracy(self):
        image = self.cabinet.compile("nightly")["image"]
        fast = self.cabinet.qualification(image["id"], 1, 2)
        offline = self.cabinet.qualification(image["id"], 2, 0)
        paused = self.cabinet.qualification(image["id"], 0, 2)
        self.assertTrue(fast["matches"])
        self.assertFalse(offline["accuracy_adequate"])
        self.assertEqual(offline["cycle_shortage"], 0)
        self.assertTrue(paused["accuracy_adequate"])
        self.assertEqual(paused["cycle_shortage"], 1)
