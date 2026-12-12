"""Shared command dispatcher and HTTP boundary for Cyclemark."""
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from ..boardlink.service import Device
from ..imagebank.service import Cabinet
from ..journal.service import IntakeJournal
from ..ledger.contracts import Conflict, Missing
from ..ledger.service import Store
from ..transport.contracts import integer
from .contracts import MAX_BYTES, OPERATIONS, Response, advertised, read_payload


class Workbench:
    def __init__(self, store):
        self.journal = IntakeJournal(store)
        self.cabinet = Cabinet(store)
        self.device = Device(store)
        self.dispatch = {
            "open": self.journal.open,
            "ingest": self.journal.add,
            "census": lambda data: self.journal.census(data["run"]),
            "samples": self.journal.list,
            "coverage": lambda data: self.journal.coverage(data["run"], data.get("maximum", 32)),
            "fit": self.show_fit,
            "compile": self.compile,
            "image": lambda data: self.cabinet.read(data["image"]),
            "images": lambda data: self.cabinet.list(data["run"], data.get("maximum", 50)),
            "compare": lambda data: self.cabinet.compare(data["first"], data["second"]),
            "qualification": lambda data: self.cabinet.qualification(
                data["image"], data["cycles"], data["tolerance"],
            ),
            "configure": lambda data: self.device.configure(
                data["board"], data["capability"], data.get("previous"),
            ),
            "install": lambda data: self.cabinet.install(
                data["board"], data["generation"], data["image"],
            ),
            "board": lambda data: self.cabinet.view(data["board"]),
            "prepare": lambda data: self.device.prepare(data["board"], data["ticket"], data["request"]),
            "complete": lambda data: self.device.complete(data["ticket"]),
            "read": lambda data: self.device.status(data["ticket"]),
            "receipts": lambda data: self.device.history(data["board"], data.get("limit", 50), data.get("after")),
            "ledger": lambda data: self.device.accounting(
                data["board"], data.get("limit", 100), data.get("after"), data.get("ticket"),
            ),
        }

    def show_fit(self, data):
        size = integer(data.get("block_size", 256), "block size", minimum=1, maximum=100000)
        return self.cabinet.show_fit(data["run"], block_size=size)

    def compile(self, data):
        size = integer(data.get("block_size", 256), "block size", minimum=1, maximum=100000)
        return self.cabinet.compile(data["run"], size, data.get("plan", "axis"))

    def action(self, name, request):
        operation = self.dispatch.get(name)
        if operation is None:
            return Response(404, {"error": "unknown operation"})
        try:
            if name != "ingest" or "blocks" not in request:
                for field in OPERATIONS[name]:
                    if field not in request:
                        raise ValueError(f"missing {field}")
            return Response(200, operation(request))
        except Conflict as error:
            return Response(409, {"error": str(error)})
        except Missing as error:
            return Response(404, {"error": f"not found: {error}"})
        except (KeyError, TypeError, ValueError) as error:
            return Response(400, {"error": str(error)})


def respond(path, method, body, database):
    path = urlsplit(path).path
    if method == "GET" and path == "/healthz":
        return Response(200, {"ready": True, "service": "cyclemark"})
    if method == "GET" and path == "/routes":
        return Response(200, advertised())
    if not path.startswith("/api/"):
        return Response(404, {"error": "unknown route"})
    if method != "POST":
        return Response(405, {"error": "operation requires POST"})
    try:
        request = read_payload(body)
    except (ValueError, UnicodeDecodeError, RecursionError) as error:
        return Response(400, {"error": str(error)})
    with closing(Store(database)) as store:
        return Workbench(store).action(path[5:], request)


def handler_for(database):
    class Handler(BaseHTTPRequestHandler):
        def send_response_body(self, response):
            data = response.encode()
            self.send_response(response.status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self.send_response_body(respond(self.path, "GET", b"", database))

        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = -1
            if not 0 <= length <= MAX_BYTES:
                self.send_response_body(Response(400, {"error": "invalid body size"}))
                return
            self.send_response_body(respond(self.path, "POST", self.rfile.read(length), database))

    return Handler


def serve(host, port, database):
    with ThreadingHTTPServer((host, port), handler_for(database)) as server:
        server.serve_forever()
