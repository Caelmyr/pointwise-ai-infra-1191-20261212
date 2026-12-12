from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cyclemark.workbench.contracts import MAX_BYTES, read_payload
from cyclemark.workbench.observe import SAMPLE, bench, demo, fuzz
from cyclemark.workbench.service import Workbench, respond
from cyclemark.ledger.service import Store
from contextlib import closing
import json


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

    def test_http_and_cli_share_one_business_path(self):
        events = [
            ("open", {"run": "nightly", "policy": {"domain": {"axis": "2", "side": "1"}}}),
            ("ingest", {"run": "nightly", "producer": "collector", "source": "collector",
                        "rows": SAMPLE}),
            ("fit", {"run": "nightly", "block_size": 2}),
            ("compile", {"run": "nightly", "plan": "joint"}),
            ("compile", {"run": "nightly", "plan": "axis"}),
            ("images", {"run": "nightly"}),
            ("configure", {"board": "edge-1", "capability": {"fast": 1, "review": 2}}),
        ]
        http = []
        for name, payload in events:
            http.append(self.send(name, json.dumps(payload).encode()).body)
        other = Path(self.path).with_name("cli.db")
        with closing(Store(other)) as store:
            workbench = Workbench(store)
            direct = []
            for name, payload in events:
                answer = workbench.action(name, payload)
                self.assertEqual(answer.status, 200)
                direct.append(answer.body)
        self.assertEqual(http, direct)
        self.assertEqual(direct[2]["reference_error"], {"axis": "5/3", "joint": "0"})

    def test_ledger_operation_is_advertised_and_paged(self):
        operations = respond("/routes", "GET", b"", self.path).body["operations"]
        self.assertIn("ledger", operations)
        self.send("open", b'{"run":"r","policy":{"domain":{"axis":"2","side":"1"}}}')
        self.assertEqual(self.send("ledger", b'{"board":"absent"}').status, 404)

    def test_read_only_coverage_reports_empty_stored_run(self):
        self.send("open", b'{"run":"r","policy":{"domain":{"axis":"2","side":"1"}}}')
        response = self.send("coverage", b'{"run":"r","maximum":0}')
        self.assertEqual(response.body, {"run": "r", "epoch": 0, "sources": {}})
