"""Public operation names, status and payload limits."""

from dataclasses import dataclass
import json


OPERATIONS = {
    "open": ["run", "policy"],
    "ingest": ["run", "producer", "source", "rows"],
    "census": ["run"],
    "samples": ["run"],
    "coverage": ["run"],
    "fit": ["run"],
    "compile": ["run"],
    "image": ["image"],
    "images": ["run"],
    "compare": ["first", "second"],
    "qualification": ["image", "cycles", "tolerance"],
    "configure": ["board", "capability"],
    "install": ["board", "generation", "image"],
    "board": ["board"],
    "prepare": ["board", "ticket", "request"],
    "complete": ["ticket"],
    "read": ["ticket"],
    "receipts": ["board"],
    "ledger": ["board"],
}


MAX_BYTES = 1_048_576


@dataclass(frozen=True)
class Response:
    status: int
    body: dict

    def encode(self):
        return json.dumps(
            self.body, sort_keys=True, ensure_ascii=False, allow_nan=False,
        ).encode("utf-8")


def read_payload(payload):
    if len(payload) > MAX_BYTES:
        raise ValueError("request body is too large")
    result = json.loads(payload)
    if not isinstance(result, dict):
        raise ValueError("request must be an object")
    return result


def advertised():
    return {"operations": {name: fields for name, fields in OPERATIONS.items()}}
