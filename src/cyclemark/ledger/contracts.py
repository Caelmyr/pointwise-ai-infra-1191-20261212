"""Records and encoding for the local transactional workbench."""
from dataclasses import dataclass
import hashlib
import json


SCHEMA = """
    CREATE TABLE IF NOT EXISTS runs (
        run TEXT PRIMARY KEY,
        epoch INTEGER NOT NULL CHECK(epoch >= 0),
        policy TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS samples (
        run TEXT NOT NULL REFERENCES runs(run),
        source TEXT NOT NULL,
        position INTEGER NOT NULL,
        payload TEXT NOT NULL,
        PRIMARY KEY (run, source, position)
    );
    CREATE TABLE IF NOT EXISTS images (
        image TEXT PRIMARY KEY,
        run TEXT NOT NULL REFERENCES runs(run),
        epoch INTEGER NOT NULL,
        payload TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS boards (
        board TEXT PRIMARY KEY,
        generation INTEGER NOT NULL,
        capability TEXT NOT NULL,
        active TEXT REFERENCES images(image)
    );
    CREATE TABLE IF NOT EXISTS requests (
        ticket TEXT PRIMARY KEY,
        board TEXT NOT NULL REFERENCES boards(board),
        profile INTEGER NOT NULL,
        image TEXT NOT NULL REFERENCES images(image),
        input TEXT NOT NULL,
        decision TEXT
    );
    CREATE INDEX IF NOT EXISTS requests_by_board ON requests(board, ticket);
    CREATE TABLE IF NOT EXISTS accounting (
        ticket TEXT PRIMARY KEY REFERENCES requests(ticket),
        board TEXT NOT NULL REFERENCES boards(board),
        image TEXT NOT NULL,
        channel TEXT NOT NULL,
        cycles INTEGER NOT NULL,
        state TEXT NOT NULL
    );
"""


class Conflict(ValueError):
    """A stale generation or contradictory replay was presented."""


class Missing(LookupError):
    """A named resource is unavailable."""


def json_text(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def read_json(value):
    return json.loads(value) if value is not None else None


def fingerprint(payload):
    return hashlib.sha256(json_text(payload).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Run:
    run: str
    epoch: int
    policy: dict


@dataclass(frozen=True)
class Snapshot:
    run: Run
    rows: tuple


@dataclass(frozen=True)
class Board:
    board: str
    generation: int
    capability: dict
    active: str | None


@dataclass(frozen=True)
class RequestRecord:
    ticket: str
    board: str
    profile: int
    image: str
    inputs: dict
    decision: dict | None

    @classmethod
    def from_row(cls, row):
        return cls(*row[:4], read_json(row[4]), read_json(row[5]))

    def to_wire(self):
        return {
            "ticket": self.ticket,
            "board": self.board,
            "profile": self.profile,
            "image": self.image,
            "input": self.inputs,
            "decision": self.decision,
        }
