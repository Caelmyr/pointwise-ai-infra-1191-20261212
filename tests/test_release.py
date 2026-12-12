import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from cyclemark.boardlink.service import Device
from cyclemark.imagebank.service import Cabinet
from cyclemark.ledger.contracts import Conflict
from cyclemark.ledger.service import Store
from cyclemark.transport.contracts import LayoutError
from cyclemark.workbench.observe import call
from cyclemark.workbench.service import Workbench


SAMPLE = [
    {"x": -1, "z": -1, "y": -3},
    {"x": -1, "z": 1, "y": -1},
    {"x": 1, "z": -1, "y": 1},
    {"x": 1, "z": 1, "y": 3},
    {"x": 2, "z": 1, "y": 5, "weight": 2},
]


def seed(bench):
    call(bench, "open", run="nightly", policy={"domain": {"axis": "2", "side": "1"}})
    call(bench, "ingest", run="nightly", producer="collector", source="collector", rows=SAMPLE)
    axis = call(bench, "compile", run="nightly", plan="axis")["image"]
    joint = call(bench, "compile", run="nightly", plan="joint")["image"]
    board = call(bench, "configure", board="edge-1", capability={"fast": 1, "review": 2})
    return axis, joint, board


class TestJointRelease(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.bench = Workbench(self.store)
        self.axis, self.joint, self.board = seed(self.bench)

    def install(self, image, generation=1):
        return call(self.bench, "install", board="edge-1", generation=generation, image=image["id"])

    def test_joint_plan_certificate_is_exact_and_zero(self):
        self.assertEqual(self.joint["mode"], "joint")
        self.assertEqual(self.joint["cycles"], 2)
        self.assertEqual(self.joint["coefficients"], ["2", "1"])
        self.assertEqual(self.joint["reference_error"], "0")
        self.assertEqual(self.joint["reference"]["coefficients"], ["2", "1"])
        self.assertEqual(self.joint["snapshot"], self.axis["snapshot"])

    def test_axis_plan_certificate_is_the_guaranteed_domain_bound(self):
        self.assertEqual(self.axis["mode"], "axis")
        self.assertEqual(self.axis["cycles"], 1)
        self.assertEqual(self.axis["reference_error"], "5/3")
        self.assertEqual(self.axis["reference"]["coefficients"], ["2", "1"])
        self.assertEqual(self.axis["reference"]["error"], "5/3")

    def test_two_plans_can_be_archived_for_the_same_evidence(self):
        archive = call(self.bench, "images", run="nightly")["images"]
        response = self.bench.action("images", {"run": "nightly"})
        self.assertEqual(response.status, 200)
        self.assertEqual(
            {item["mode"]: item["terms"] for item in response.body["images"]},
            {"axis": ["7/3"], "joint": ["2", "1"]},
        )
        by_mode = {item["mode"]: item for item in archive}
        self.assertEqual(set(by_mode), {"axis", "joint"})
        self.assertEqual(by_mode["joint"]["snapshot"], by_mode["axis"]["snapshot"])
        delta = call(self.bench, "compare", first=self.axis["id"], second=self.joint["id"])
        self.assertTrue(delta["same_snapshot"])
        self.assertFalse(delta["same_code"])
        self.assertEqual(delta["cycles"], [1, 2])

    def test_fast_install_issues_axis_value_and_review_install_issues_joint_value(self):
        self.install(self.axis)
        call(self.bench, "prepare", board="edge-1", ticket="fast-ticket",
             request={"channel": "fast", "x": 1, "z": -1, "tolerance": 2})
        fast = call(self.bench, "complete", ticket="fast-ticket")["decision"]
        self.assertEqual(fast["mode"], "axis")
        self.assertEqual(fast["cycles"], 1)
        self.assertEqual(fast["value"], "7/3")
        self.assertEqual(fast["reference_error"], "5/3")

        self.install(self.joint)
        call(self.bench, "prepare", board="edge-1", ticket="review-ticket",
             request={"channel": "review", "x": 1, "z": -1, "tolerance": 0})
        review = call(self.bench, "complete", ticket="review-ticket")["decision"]
        self.assertEqual(review["mode"], "joint")
        self.assertEqual(review["cycles"], 2)
        self.assertEqual(review["value"], "1")
        self.assertEqual(review["reference_error"], "0")

    def test_fast_channel_cannot_afford_a_joint_plan(self):
        self.install(self.joint)
        call(self.bench, "prepare", board="edge-1", ticket="cheap",
             request={"channel": "fast", "x": 1, "z": -1, "tolerance": 2})
        decision = call(self.bench, "complete", ticket="cheap")["decision"]
        self.assertEqual((decision["code"], decision["cycles"], decision["value"]),
                         ("cycles", 0, None))

    def test_prepare_reports_plan_without_spending_cycles(self):
        self.install(self.joint)
        prepared = call(self.bench, "prepare", board="edge-1", ticket="info",
                        request={"channel": "review", "x": 1, "z": -1, "tolerance": 0})
        self.assertEqual(prepared["mode"], "joint")
        self.assertEqual(prepared["required_cycles"], 2)
        self.assertEqual(prepared["reported_cycles"], 2)
        self.assertIsNone(prepared["decision"])
        self.assertIsNone(call(self.bench, "read", ticket="info")["decision"])

    def test_request_above_plan_reference_error_is_held(self):
        self.install(self.axis)
        call(self.bench, "prepare", board="edge-1", ticket="strict",
             request={"channel": "fast", "x": 1, "z": -1, "tolerance": 1})
        decision = call(self.bench, "complete", ticket="strict")["decision"]
        self.assertEqual((decision["code"], decision["cycles"], decision["value"]),
                         ("tolerance", 0, None))

    def test_joint_plan_rejects_relaxed_tolerance_is_still_exact(self):
        self.install(self.joint)
        call(self.bench, "prepare", board="edge-1", ticket="loose",
             request={"channel": "review", "x": 2, "z": 1, "tolerance": 0})
        self.assertEqual(call(self.bench, "complete", ticket="loose")["decision"]["value"], "5")

    def test_both_archived_plans_stay_readable_after_installing_one(self):
        self.install(self.joint)
        self.assertEqual(call(self.bench, "image", image=self.axis["id"]), self.axis)
        self.assertEqual(call(self.bench, "image", image=self.joint["id"]), self.joint)

    def test_install_twice_does_not_rewrite_the_archived_blob(self):
        before = call(self.bench, "image", image=self.axis["id"])
        call(self.bench, "install", board="edge-1", generation=1, image=self.joint["id"])
        call(self.bench, "install", board="edge-1", generation=1, image=self.axis["id"])
        self.assertEqual(call(self.bench, "image", image=self.axis["id"]), before)

    def test_qualification_separates_cycles_from_certificate_accuracy(self):
        cheap = call(self.bench, "qualification", image=self.joint["id"], cycles=1, tolerance=0)
        self.assertEqual((cheap["matches"], cheap["cycle_shortage"]), (False, 1))
        strict = call(self.bench, "qualification", image=self.axis["id"], cycles=1, tolerance=0)
        self.assertEqual((strict["matches"], strict["accuracy_adequate"]), (False, False))
        self.assertEqual(strict["cycle_shortage"], 0)
        ok = call(self.bench, "qualification", image=self.axis["id"], cycles=1, tolerance=2)
        self.assertTrue(ok["matches"])


class TestDurableDelivery(unittest.TestCase):
    def setUp(self):
        self.area = TemporaryDirectory()
        self.addCleanup(self.area.cleanup)
        self.path = Path(self.area.name) / "board.db"
        store = Store(self.path)
        try:
            self.axis, self.joint, board = seed(Workbench(store))
        finally:
            store.close()
        self.axis_id = self.axis["id"]
        self.joint_id = self.joint["id"]

    def test_lane_downgrade_then_restart_consumes_zero_cycles(self):
        store = Store(self.path)
        try:
            bench = Workbench(store)
            call(bench, "install", board="edge-1", generation=1, image=self.joint_id)
            prepared = call(bench, "prepare", board="edge-1", ticket="job",
                            request={"channel": "review", "x": 1, "z": -1, "tolerance": 0})
            self.assertEqual(prepared["required_cycles"], 2)
            call(bench, "configure", board="edge-1", capability={"fast": 1, "review": 1},
                 previous=1)
        finally:
            store.close()
        store = Store(self.path)
        try:
            bench = Workbench(store)
            decision = call(bench, "complete", ticket="job")["decision"]
            self.assertEqual((decision["code"], decision["cycles"]), ("cycles", 0))
            self.assertEqual(call(bench, "board", board="edge-1")["capability"],
                             {"fast": 1, "review": 1})
            self.assertEqual(call(bench, "ledger", board="edge-1")["entries"],
                             [{"ticket": "job", "image": self.joint_id, "channel": "review",
                               "cycles": 0, "state": "held"}])
        finally:
            store.close()

    def test_completed_ticket_survives_restart_downgrade_and_resend(self):
        store = Store(self.path)
        try:
            bench = Workbench(store)
            call(bench, "install", board="edge-1", generation=1, image=self.axis_id)
            call(bench, "prepare", board="edge-1", ticket="done",
                 request={"channel": "fast", "x": 1, "z": -1, "tolerance": 2})
            original = call(bench, "complete", ticket="done")
            self.assertEqual(original["decision"]["cycles"], 1)
        finally:
            store.close()
        store = Store(self.path)
        try:
            bench = Workbench(store)
            call(bench, "configure", board="edge-1", capability={"fast": 0, "review": 0},
                 previous=1)
            replay = call(bench, "complete", ticket="done")
            self.assertEqual(replay, original)
            self.assertEqual(call(bench, "read", ticket="done"), original)
            entries = call(bench, "ledger", board="edge-1")["entries"]
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["cycles"], 1)
            self.assertEqual(entries[0]["state"], "completed")
        finally:
            store.close()

    def test_old_receipt_reads_back_while_new_ticket_cannot_use_old_quota(self):
        store = Store(self.path)
        try:
            bench = Workbench(store)
            call(bench, "install", board="edge-1", generation=1, image=self.joint_id)
            call(bench, "prepare", board="edge-1", ticket="review-job",
                 request={"channel": "review", "x": 1, "z": -1, "tolerance": 0})
            call(bench, "complete", ticket="review-job")
            call(bench, "configure", board="edge-1", capability={"fast": 1, "review": 1},
                 previous=1)
        finally:
            store.close()
        store = Store(self.path)
        try:
            bench = Workbench(store)
            self.assertEqual(call(bench, "read", ticket="review-job")["decision"]["cycles"], 2)
            call(bench, "prepare", board="edge-1", ticket="later",
                 request={"channel": "review", "x": 1, "z": -1, "tolerance": 0})
            later = call(bench, "complete", ticket="later")["decision"]
            self.assertEqual((later["code"], later["cycles"]), ("cycles", 0))
            self.assertEqual(call(bench, "read", ticket="review-job")["decision"]["cycles"], 2)
        finally:
            store.close()

    def test_reinstall_between_prepare_and_complete_holds_without_switching(self):
        store = Store(self.path)
        try:
            bench = Workbench(store)
            call(bench, "install", board="edge-1", generation=1, image=self.axis_id)
            call(bench, "prepare", board="edge-1", ticket="pinned",
                 request={"channel": "fast", "x": 1, "z": -1, "tolerance": 2})
            call(bench, "install", board="edge-1", generation=1, image=self.joint_id)
            decision = call(bench, "complete", ticket="pinned")["decision"]
            self.assertEqual((decision["code"], decision["image"], decision["cycles"]),
                             ("image-changed", self.axis_id, 0))
        finally:
            store.close()

    def test_uncertified_axis_archive_cannot_deliver(self):
        store = Store(self.path)
        try:
            bench = Workbench(store)
            call(bench, "open", run="line", policy={"domain": {"axis": "2", "side": "1"}})
            call(bench, "ingest", run="line", producer="c", source="c",
                 rows=[{"x": value, "z": 0, "y": 2 * value} for value in (-2, -1, 1, 2)])
            legacy = call(bench, "compile", run="line")["image"]
            self.assertIsNone(legacy["reference_error"])
            check = call(bench, "qualification", image=legacy["id"], cycles=1, tolerance=99)
            self.assertEqual((check["matches"], check["certified"]), (False, False))
            call(bench, "configure", board="legacy", capability={"fast": 2, "review": 2})
            call(bench, "install", board="legacy", generation=1, image=legacy["id"])
            call(bench, "prepare", board="legacy", ticket="old",
                 request={"channel": "fast", "x": 1, "z": 0, "tolerance": 99})
            decision = call(bench, "complete", ticket="old")["decision"]
            self.assertEqual((decision["code"], decision["cycles"], decision["value"]),
                             ("uncertified", 0, None))
        finally:
            store.close()


class TestEvidenceIdentity(unittest.TestCase):
    def test_rechunked_and_interleaved_retries_produce_identical_reports(self):
        first_store = Store(":memory:")
        second_store = Store(":memory:")
        self.addCleanup(first_store.close)
        self.addCleanup(second_store.close)
        fresh = Workbench(first_store)
        other = Workbench(second_store)
        seed(fresh)
        seed(other)
        left = call(fresh, "fit", run="nightly", block_size=1)
        right = call(other, "fit", run="nightly", block_size=4)
        self.assertEqual(left, right)
        self.assertEqual(len(left["snapshot"]), 64)

    def test_identical_retransmissions_do_not_change_epoch_or_digest(self):
        store = Store(":memory:")
        self.addCleanup(store.close)
        bench = Workbench(store)
        call(bench, "open", run="nightly", policy={"domain": {"axis": "2", "side": "1"}})
        call(bench, "ingest", run="nightly", producer="a", source="a", rows=SAMPLE)
        first = call(bench, "fit", run="nightly")
        again = call(bench, "ingest", run="nightly", producer="b", source="a", rows=SAMPLE)
        self.assertEqual((again["inserted"], again["duplicate"]), (0, 5))
        second = call(bench, "fit", run="nightly")
        self.assertEqual(first, second)

    def test_conflicting_retransmission_rejects_the_whole_upload(self):
        store = Store(":memory:")
        self.addCleanup(store.close)
        bench = Workbench(store)
        call(bench, "open", run="nightly", policy={"domain": {"axis": "2", "side": "1"}})
        call(bench, "ingest", run="nightly", producer="a", source="a", rows=SAMPLE)
        with self.assertRaises(Exception):
            call(bench, "ingest", run="nightly", producer="b", source="a",
                 rows=[{**SAMPLE[0], "y": -4}, {"x": 1, "z": 1, "y": 3}],
                 offset=0, mask=[True, True])
        self.assertEqual(call(bench, "census", run="nightly")["rows"], 5)


if __name__ == "__main__":
    unittest.main()
