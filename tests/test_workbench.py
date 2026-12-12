from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cyclemark.workbench.contracts import MAX_BYTES, read_payload
from cyclemark.workbench.observe import bench, demo, fuzz
from cyclemark.workbench.service import respond


class TestWorkbench(unittest.TestCase):
    def setUp(self):
        area = TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.path = Path(area.name)/"rpc.db"

    def send(self, route, payload):
        return respond("/api/" + route, "POST", payload, self.path)

    def test_advertises_health_operations_and_version(self):
        self.assertTrue(respond("/healthz", "GET", b"", self.path).body["ready"])
        operations = respond("/routes", "GET", b"", self.path).body["operations"]
        self.assertIn("complete", operations)
        self.assertIn("fit", operations)

    def test_validates_http_body_and_methods(self):
        self.assertEqual(self.send("fit", b"[]").status, 400)
        self.assertEqual(self.send("fit", b'{"a":').status, 400)
        self.assertEqual(respond("/api/fit", "GET", b"", self.path).status, 405)
        with self.assertRaises(ValueError):
            read_payload(b" " * (MAX_BYTES+1))

    def test_returns_not_found_for_unknown_rows_and_operations(self):
        self.assertEqual(self.send("unknown", b"{}").status, 404)
        self.assertEqual(self.send("read", b'{"ticket":"absent"}').status, 404)
        self.assertEqual(respond("/wrong", "GET", b"", self.path).status, 404)

    def test_http_new_run_and_empty_fit_share_storage(self):
        opened = self.send("open", b'{"run":"r","policy":{"domain":{"axis":"2","side":"1"}}}')
        report = self.send("fit", b'{"run":"r","block_size":1}')
        self.assertEqual(opened.status, 200)
        self.assertEqual(report.body["fit"]["reason"], "empty")

    def test_demo_emits_actual_restart_readback(self):
        output = demo(self.path)
        self.assertTrue(output["reopened"])
        self.assertEqual(output["upload"]["inserted"], 5)
        self.assertEqual(output["completed"]["decision"]["value"], "7/3")

    def test_small_observers_return_measured_results(self):
        self.assertTrue(fuzz(9, 3, 42)["equal"])
        metrics = bench(9, 1)
        self.assertGreater(metrics["rows_per_second"], 0)
        self.assertGreater(metrics["peak_bytes"], 0)

    def test_read_only_coverage_reports_empty_stored_run(self):
        self.send("open", b'{"run":"r","policy":{"domain":{"axis":"2","side":"1"}}}')
        response = self.send("coverage", b'{"run":"r","maximum":0}')
        self.assertEqual(response.body, {"run": "r", "epoch": 0, "sources": {}})
