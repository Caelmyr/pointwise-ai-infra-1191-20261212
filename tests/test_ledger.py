import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from cyclemark.ledger.contracts import Conflict, Missing, fingerprint
from cyclemark.ledger.service import Store


ROW = {"source": "f", "index": 4, "x": "1", "z": "0", "y": "2", "weight": "1"}
POLICY = {"domain": {"axis": "2", "side": "1"}}


class TestLedger(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.store.create_run("r", POLICY)

    def test_database_rolls_back_whole_upload_on_conflict(self):
        self.assertEqual(self.store.insert_points("r", [ROW]), (1, 1))
        other = {**ROW, "source": "other"}
        with self.assertRaisesRegex(Conflict, "conflicting sample"):
            self.store.insert_points("r", [other, {**ROW, "y": "9"}])
        state = self.store.snapshot("r")
        self.assertEqual(state.rows, (ROW,))
        self.assertEqual(state.run.epoch, 1)

    def test_exact_retry_keeps_sample_epoch(self):
        self.store.insert_points("r", [ROW])
        self.assertEqual(self.store.insert_points("r", [ROW]), (0, 1))
        self.assertEqual(self.store.create_run("r", POLICY).epoch, 1)

    def test_stale_snapshot_cannot_publish(self):
        self.store.insert_points("r", [ROW])
        with self.assertRaisesRegex(Conflict, "sample set changed"):
            self.store.publish("draft", "r", 0, {"run": "r"})
        with self.assertRaises(Missing):
            self.store.image("draft")

    def test_capabilities_use_compare_and_swap(self):
        self.store.configure_board("board", {"fast": 1}, None)
        self.assertEqual(self.store.configure_board("board", {"fast": 0}, 1).generation, 2)
        with self.assertRaisesRegex(Conflict, "generation"):
            self.store.configure_board("board", {"fast": 1}, 1)
        self.assertEqual(self.store.board("board").capability["fast"], 0)

    def test_canonical_fingerprint_ignores_dictionary_order(self):
        self.assertEqual(fingerprint({"a": 1, "b": 2}), fingerprint({"b": 2, "a": 1}))

    def test_receipt_persisted_and_completed_once(self):
        with TemporaryDirectory() as area:
            path = Path(area) / "journal.db"
            initial = Store(path)
            initial.create_run("r", POLICY)
            initial.publish("one", "r", 0, {"mode": "axis"})
            initial.configure_board("board", {"fast": 1}, None)
            initial.install("board", "one", 1)
            initial.prepare("ticket", "board", {"channel": "fast"})
            initial.finish("ticket", lambda *inputs: {"custom": "done"})
            initial.close()
            reopened = Store(path)
            try:
                replay = reopened.finish("ticket", lambda *inputs: self.fail("executed twice"))
                self.assertEqual(replay.decision, {"custom": "done"})
            finally:
                reopened.close()

    def test_failed_image_validation_has_no_request_side_effect(self):
        self.store.publish("one", "r", 0, {"mode": "axis"})
        self.store.configure_board("board", {"fast": 1}, None)
        self.store.install("board", "one", 1)
        calls = []

        def reject(image, inputs):
            calls.append((image["mode"], inputs["channel"]))
            raise ValueError("bad route")

        with self.assertRaisesRegex(ValueError, "bad route"):
            self.store.prepare("first", "board", {"channel": "fast"}, reject)
        self.assertEqual(calls, [("axis", "fast")])
        with self.assertRaises(Missing):
            self.store.request("first")
